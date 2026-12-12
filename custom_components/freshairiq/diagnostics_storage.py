"""Retained diagnostics files: rotation, the storage limit, removal evidence, streamed reads and D7 evidence.

With an active automatic send the storage limit removes data the hub has
already confirmed first, then routine idle samples of unconfirmed days, and only
then whole unconfirmed days; every removal is kept as evidence. What is
confirmed is the send's local position per daily file (a byte offset anchored by
the digest of the line before it), never a record time.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import json
from pathlib import Path
from threading import Lock
from typing import Any, BinaryIO, Iterator

from .diagnostic_backlog import SESSION_MARK, _in_ranges, line_digest, line_timestamp, migrated_progress
from .diagnostics_limits import (
    DIAGNOSTICS_IDENTITY_FILENAME,
    DIAGNOSTICS_MAX_REMOVALS,
    DIAGNOSTICS_MAX_TOTAL_BYTES,
    DIAGNOSTICS_REMOVALS_FILENAME,
    DIAGNOSTICS_RETENTION_DAYS,
    DIAGNOSTICS_RETENTION_FILENAME,
)
from .retention_evidence import advance_retention, note_retention_stop, retention_contract

_ROUTINE_REASONS = ('"reason":"idle_sample"',)


def _day(path: Path) -> date | None:
    try:
        return datetime.fromisoformat(path.stem).date()
    except ValueError:
        return None


def _write_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(path)


def _anchor(raw: bytes, tail: Any) -> bool:
    return raw.endswith(b"\n") and line_digest(raw.decode("utf-8", "replace")) == tail


def _resume_offset(handle: BinaryIO, entry: Any) -> int:
    """Byte offset after the confirmed lines; a rewritten file goes on after its anchor line, else from its start."""
    try:
        end, length = int(entry["bytes"]), int(entry["tail_len"])
    except (TypeError, KeyError, ValueError):
        return 0
    if 0 < length <= end:
        handle.seek(end - length)
        if _anchor(handle.read(length), entry.get("tail")):
            return end
    handle.seek(0)
    offset = 0
    for raw in handle:
        offset += len(raw)
        if _anchor(raw, entry.get("tail")):
            return offset
    return 0


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class DiagnosticsStorageMixin:
    """File handling of the diagnostics recorder (no Home Assistant objects)."""

    directory: Path
    # set by the diagnostics client: the time up to which the hub confirmed the records
    transport_active: bool = False
    # shared by the diagnostics client: the confirmed local position and the periods without consent
    transport_progress: dict[str, Any] | None = None
    transport_excluded: Any = ()
    _retention_evidence: Any = None
    _retention_lock = Lock()  # records, loads and unloads update the D7 evidence from executor threads

    def _confirmed_offset(self, path: Path) -> int:
        """Bytes of ``path`` the hub has confirmed (0 without an active automatic send)."""
        entry = (self.transport_progress or {}).get(path.name) if self.transport_active else None
        if entry is None:
            return 0
        with path.open("rb") as handle:
            return _resume_offset(handle, entry)

    def _fully_confirmed(self, path: Path) -> bool:
        try:
            offset = self._confirmed_offset(path)
            with path.open("rb") as handle:
                handle.seek(offset)
                return offset > 0 and not handle.read().strip()
        except OSError:
            return False

    def _file_summary(self, path: Path, *, keep: Any = None) -> dict[str, Any]:
        """Counts of one daily file; with ``keep`` the lines it returns False for are counted (and the rest returned).

        The last confirmed line is always kept: the send finds its position in
        the rewritten file again by it.
        """
        summary: dict[str, Any] = {"records": 0, "sessions": 0}
        kept: list[str] = []
        confirmed = self._confirmed_offset(path)
        offset = 0
        with path.open("rb") as handle:
            for raw in handle:
                offset += len(raw)
                line = raw.decode("utf-8")
                if keep is not None and offset == confirmed:
                    kept.append(line)
                    continue
                if not line.strip():
                    continue
                if keep is not None and keep(line):
                    kept.append(line)
                    continue
                stamp = line_timestamp(line)
                summary["records"] += 1
                summary["sessions"] += int(SESSION_MARK in line)
                summary.setdefault("from", stamp)
                summary["until"] = stamp
                if self.transport_active and offset > confirmed and not _in_ranges(stamp, self.transport_excluded):
                    summary["unconfirmed_records"] = summary.get("unconfirmed_records", 0) + 1
                    summary["unconfirmed_sessions"] = summary.get("unconfirmed_sessions", 0) + int(SESSION_MARK in line)
        summary["kept"] = kept
        return summary

    def _note_removal(self, path: Path, cause: str, now: datetime, summary: dict[str, Any], *, compacted: bool = False) -> None:
        row = {key: value for key, value in summary.items() if key != "kept" and value is not None}
        row.update({"cause": cause, "day": path.stem, "removed_at": now.isoformat()})
        if compacted:
            row["compacted"] = True
        rows = self._load_removals()
        rows.append(row)
        try:
            _write_json(self.directory / DIAGNOSTICS_REMOVALS_FILENAME, rows[-DIAGNOSTICS_MAX_REMOVALS:])
        except OSError:
            pass  # the evidence is lost, the removal itself goes on

    def _load_removals(self) -> list[dict[str, Any]]:
        rows = _read_json(self.directory / DIAGNOSTICS_REMOVALS_FILENAME)
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    def _remove_day_file(self, path: Path, cause: str, now: datetime) -> int:
        try:
            size = path.stat().st_size
        except OSError:
            if cause == "storage_limit":
                return 0  # an unreadable size frees nothing countable: the day stays
            size = 0
        try:
            summary = self._file_summary(path)
        except (OSError, UnicodeDecodeError):
            summary = {}
        path.unlink(missing_ok=True)
        self._note_removal(path, cause, now, summary)
        return size

    def _rotate_files(self, now: datetime) -> None:
        cutoff = now.date() - timedelta(days=DIAGNOSTICS_RETENTION_DAYS - 1)
        for path in sorted(self.directory.glob("*.jsonl")):
            day = _day(path)
            if day is not None and day < cutoff:
                self._remove_day_file(path, "retention_rotation", now)

    def _compact_routine(self, path: Path, now: datetime) -> int:
        """Remove the routine idle samples of one day file; returns the bytes freed."""
        try:
            before = path.stat().st_size
            summary = self._file_summary(path, keep=lambda line: not any(mark in line for mark in _ROUTINE_REASONS))
        except (OSError, UnicodeDecodeError):
            return 0
        if not summary["records"]:
            return 0
        temporary = path.with_suffix(path.suffix + ".tmp")
        try:
            temporary.write_text("".join(summary["kept"]), encoding="utf-8")
            temporary.replace(path)
            after = path.stat().st_size
        except OSError:
            temporary.unlink(missing_ok=True)
            return 0
        self._note_removal(path, "storage_limit", now, summary, compacted=True)
        return before - after

    def _apply_storage_limit(self, now: datetime) -> None:
        files = sorted(self.directory.glob("*.jsonl"))
        total = 0
        for path in files:
            try:
                total += path.stat().st_size
            except OSError:
                continue
        current_name = now.date().isoformat() + ".jsonl"
        files = [path for path in files if path.name != current_name]
        if total <= DIAGNOSTICS_MAX_TOTAL_BYTES:
            return
        if not self.transport_active:
            # without an automatic send every day counts the same: the oldest go first
            stages = [("delete", files)]
        else:
            done = [path for path in files if self._fully_confirmed(path)]
            open_days = [path for path in files if path not in done]
            stages = [("delete", done), ("compact", open_days), ("delete", open_days)]
        for action, paths in stages:
            for path in paths:
                if total <= DIAGNOSTICS_MAX_TOTAL_BYTES:
                    return
                # a day removed meanwhile frees nothing (both report 0 for a missing file)
                total -= self._compact_routine(path, now) if action == "compact" else self._remove_day_file(path, "storage_limit", now)

    def _record_lines(self, first_day: str | None = None, errors: list[str] | None = None) -> Iterator[tuple[str, str]]:
        """Lines of the retained daily files, oldest first, read one at a time."""
        if not self.directory.exists():
            return
        for path in sorted(self.directory.glob("*.jsonl")):
            if first_day is not None and _day(path) is not None and path.stem < first_day:
                continue
            try:
                with path.open(encoding="utf-8") as handle:
                    for line in handle:
                        yield path.name, line
            except (OSError, UnicodeDecodeError):
                if errors is not None:
                    errors.append(path.name)

    def _transport_lines(self, progress: Any, first_day: str | None = None, errors: list[str] | None = None) -> Iterator[tuple[str, str, int]]:
        """``(file name, line, end offset)`` of the retained daily files, each from its position in ``progress`` on.

        A last line without its line end is still being written and is left for the next read.
        """
        if not self.directory.exists():
            return
        progress = progress if isinstance(progress, dict) else {}
        for path in sorted(self.directory.glob("*.jsonl")):
            if first_day is not None and _day(path) is not None and path.stem < first_day:
                continue
            try:
                with path.open("rb") as handle:
                    offset = _resume_offset(handle, progress.get(path.name)) if path.name in progress else 0
                    handle.seek(offset)
                    for raw in handle:
                        if not raw.endswith(b"\n"):
                            break
                        offset += len(raw)
                        yield path.name, raw.decode("utf-8"), offset
            except (OSError, UnicodeDecodeError):
                if errors is not None:
                    errors.append(path.name)

    def _retained_progress(self, progress: Any, consumed: dict[str, Any]) -> dict[str, Any]:
        """``progress`` moved on by ``consumed``; positions of daily files that no longer exist are dropped."""
        names = {path.name for path in self.directory.glob("*.jsonl")} if self.directory.exists() else set()
        base = {name: entry for name, entry in progress.items() if name in names} if isinstance(progress, dict) else {}
        return {**base, **consumed}

    def _transport_migration_sync(self, cursor: Any) -> dict[str, Any]:
        """Local position (and recovery ranges) for a store that knows only the hub's timestamp cursor."""
        errors: list[str] = []
        migrated = migrated_progress(self._transport_lines({}, None, errors), cursor)
        migrated["read_errors"] = len(errors)
        return migrated

    def _oldest_record_timestamp(self, skip: Any = ()) -> str | None:
        for _name, line in self._record_lines():
            stamp = line_timestamp(line)
            if stamp and not _in_ranges(stamp, skip):
                return stamp
        return None

    def _retention_path(self) -> Path:
        return self.directory / DIAGNOSTICS_RETENTION_FILENAME

    def _note_retention_activity(self, now: datetime) -> None:
        """One analysis cycle of the running integration counts as activity (written at most twice)."""
        with self._retention_lock:
            self._advance_retention_evidence(now)

    def _advance_retention_evidence(self, now: datetime) -> None:
        if self._retention_evidence is None:
            self._retention_evidence = _read_json(self._retention_path()) or {}
        if self._retention_evidence.get("cohort_started_at"):
            changed = advance_retention(self._retention_evidence, now=now)
        else:
            identity = _read_json(self.directory / DIAGNOSTICS_IDENTITY_FILENAME)
            created = identity.get("created_at") if isinstance(identity, dict) else None
            fresh = identity is None and not any(path.stem < now.date().isoformat() for path in self.directory.glob("*.jsonl"))
            changed = advance_retention(self._retention_evidence, now=now, identity_created_at=created, fresh=fresh)
        if changed is None:
            return
        try:
            _write_json(self._retention_path(), changed)
        except OSError:
            # tried again with the next record; this run has seen FreshAirIQ running, an earlier unload shows nothing
            self._retention_evidence.pop("stopped_at", None)
            return
        self._retention_evidence = changed

    def _note_retention_unload(self, now: datetime) -> None:
        """The integration is unloaded: kept only while it may show that FreshAirIQ did not run in the D7 window."""
        with self._retention_lock:
            if self._retention_evidence is None:
                self._retention_evidence = _read_json(self._retention_path()) or {}
            changed = note_retention_stop(self._retention_evidence, now=now)
            if changed is None:
                return
            try:
                _write_json(self._retention_path(), changed)
            except OSError:
                return  # without the evidence an empty window stays unknown
            self._retention_evidence = changed

    def _append_activity(self, path: Path, line: str, now: datetime) -> None:
        self._append_line(path, line)
        if self._retention_evidence is None or not (self._retention_evidence.get("d7_activity_at") or self._retention_evidence.get("d7_absence")):
            self._note_retention_activity(now)

    def _retention_7d(self, now: datetime, excluded: Any = ()) -> dict[str, Any]:
        evidence = self._retention_evidence if self._retention_evidence is not None else _read_json(self._retention_path())
        return retention_contract(evidence, now=now, excluded=excluded)
