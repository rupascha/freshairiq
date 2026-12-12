"""Backlog of the automatic diagnostics transport: the records still awaiting the hub's confirmation.

The automatic send selects from the locally retained JSONL history in write
order (daily file, then line), oldest first and in bounded batches,
independently of the size limits of the manual (browser) export. What the hub
confirmed is kept as a local position per daily file (``progress``): never a
timestamp, so records sharing a time or written late with an older time are
not passed over. The hub's record cursor is only the wire contract of a batch.
Nothing here touches files, Home Assistant or the network.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from typing import Any, Callable, Iterable, Mapping

from .diagnostic_transport import CURSOR_SCHEMA_VERSION, _parse_dt, _same_time_basis, _timestamp_at_or_after

TRANSPORT_CONTRACT_VERSION = 1
# One batch is never larger than the complete upload of earlier releases (the manual export budget).
TRANSPORT_BATCH_MAX_BYTES = 24 * 1024 * 1024
TRANSPORT_BATCH_MAX_RECORDS = 120000
# Batches of one regular send; each one waits for its own upload slot of the hub.
TRANSPORT_MAX_BATCHES_PER_CYCLE = 8
TRANSPORT_MAX_GAPS = 20
TRANSPORT_MAX_HELD_IDS = 512
# periods without consent; more are merged (never shortened), older ones fold into the leading floor period
CONSENT_MAX_GAPS = 64
CONSENT_FLOOR = "1970-01-01T00:00:00+00:00"
# migration from the timestamp cursor: records written within this many lines with the same time count as siblings
_SIBLING_WINDOW = 8
_RECOVERY_MERGE = timedelta(minutes=30)
_CURVE_LEAD = timedelta(minutes=10)
_UTC_REFERENCE = datetime(1970, 1, 1, tzinfo=timezone.utc)
# no record for longer than this (the idle interval is 15 minutes): the integration was not recording
SAMPLING_GAP = timedelta(minutes=60)
RECOVERY_CURSOR_ID = "recovery"
GAP_CAUSES = frozenset({
    "not_running", "recording_interrupted", "corrupted_records", "retention_rotation", "storage_limit",
    "export_limit", "transfer_failed", "server_rejected", "oversized_record", "historical_cursor_gap",
    "no_consent", "no_observation_basis",
})

_TIMESTAMP = re.compile(r'"timestamp":"([^"]{10,40})"')
SESSION_MARK = '"completed_sessions":[{'


def line_timestamp(line: str) -> str | None:
    match = _TIMESTAMP.search(line, 0, 600)
    return match.group(1) if match else None


def line_digest(line: str) -> str:
    return hashlib.sha256(line.rstrip("\r\n").encode("utf-8")).hexdigest()[:16]


def progress_entry(line: str, end: int) -> dict[str, Any]:
    """Local position after ``line`` (ending at byte ``end`` of its daily file), anchored by the line itself."""
    return {"bytes": end, "tail": line_digest(line), "tail_len": len(line.encode("utf-8"))}


def _sessions(record: Mapping[str, Any]) -> int:
    sessions = record.get("completed_sessions")
    return sum(1 for item in sessions if isinstance(item, Mapping)) if isinstance(sessions, list) else 0


def _in_ranges(timestamp: Any, ranges: Iterable[Mapping[str, Any]], *, inclusive: bool = False) -> bool:
    if _parse_dt(timestamp) is None:
        return False
    return any(not _before(timestamp, span.get("from")) and (_before(timestamp, span.get("until")) or (inclusive and not _before(span.get("until"), timestamp)))
               for span in ranges)


def _before(timestamp: Any, boundary: Any) -> bool:
    """``timestamp`` known to lie before ``boundary`` (unknown values are never before anything)."""
    return _parse_dt(timestamp) is not None and _parse_dt(boundary) is not None and not _timestamp_at_or_after(timestamp, boundary)


def _note_sampling_gap(out: dict[str, Any], previous: Any, raw: Mapping[str, Any]) -> None:
    """A gap between two selected records: after a restart baseline Home Assistant (or FreshAirIQ) was not running."""
    before, after = _parse_dt(previous), _parse_dt(raw.get("timestamp"))
    if before is None or after is None or _same_time_basis(after, after) - _same_time_basis(before, after) <= SAMPLING_GAP:
        return
    restart = raw.get("record_type") == "event" and raw.get("reason") == "state_change"
    gaps = out.setdefault("sampling_gaps", [])
    if len(gaps) < TRANSPORT_MAX_GAPS:
        gaps.append({"cause": "not_running" if restart else "recording_interrupted", "from": previous, "until": raw.get("timestamp")})


def first_day_to_read(cursor: Mapping[str, Any] | None) -> str | None:
    """Daily files named before this ISO date hold only records before the cursor time (one day of margin for zone changes)."""
    stamp = _parse_dt((cursor or {}).get("timestamp")) if isinstance(cursor, Mapping) else None
    return (stamp.date() - timedelta(days=1)).isoformat() if stamp is not None else None


def select_backlog(
    lines: Iterable[tuple[str, str, int]],
    *,
    compact: Callable[[dict[str, Any]], dict[str, Any]],
    ranges: Iterable[Mapping[str, Any]] | None = None,
    skip: Iterable[Mapping[str, Any]] = (),
    max_bytes: int = TRANSPORT_BATCH_MAX_BYTES,
    max_records: int = TRANSPORT_BATCH_MAX_RECORDS,
) -> dict[str, Any]:
    """Unconfirmed records in write order, oldest first, up to the batch budget.

    ``lines`` are ``(file name, line, end offset)`` triples of the retained
    daily files, each read on from its confirmed local position. Every line
    selected or passed over before the budget is reached moves ``progress`` on
    (stored only once the hub confirmed the batch). With ``ranges`` (a recovery)
    only records whose time lies in one of them are selected. Records in a
    ``skip`` range (no consent) are passed over and not counted; records without
    a readable time are kept, never lost. Behind the budget only the size of the
    remaining backlog is counted: lines are not parsed unless they report a
    completed session.
    """
    window = [dict(span) for span in ranges if isinstance(span, Mapping)] if ranges is not None else None
    skip = [dict(span) for span in skip if isinstance(span, Mapping)]
    records: list[dict[str, Any]] = []
    progress: dict[str, dict[str, Any]] = {}
    out: dict[str, Any] = {"records": records, "progress": progress, "selected_bytes": 0, "selected_sessions": 0,
                           "remaining_records": 0, "remaining_bytes": 0, "remaining_sessions": 0, "read_errors": 0}
    full = False
    previous: Any = None  # time of the record selected last; none across a passed-over period

    def passed(stamp: Any) -> bool:
        return (window is not None and not _in_ranges(stamp, window, inclusive=True)) or _in_ranges(stamp, skip)

    for name, line, end in lines:
        if not line.strip():
            continue
        weight = len(line.encode("utf-8"))
        if full:
            stamp = line_timestamp(line)
            if passed(stamp):
                continue
            count = 0
            if SESSION_MARK in line:
                try:
                    count = _sessions(json.loads(line))
                except (ValueError, TypeError):
                    out["read_errors"] += 1
                    continue
            out["remaining_records"] += 1
            out["remaining_bytes"] += weight
            out["remaining_sessions"] += count
            out.setdefault("first_remaining_at", stamp)
            continue
        try:
            raw = json.loads(line)
        except ValueError:
            raw = None
        if not isinstance(raw, dict):
            out["read_errors"] += 1
            progress[name] = progress_entry(line, end)
            continue
        stamp = raw.get("timestamp")
        if passed(stamp):
            previous = None
            progress[name] = progress_entry(line, end)
            continue
        if records and (out["selected_bytes"] + weight > max_bytes or len(records) >= max_records):
            full = True
            out["remaining_records"] = 1
            out["remaining_bytes"] = weight
            out["remaining_sessions"] = _sessions(raw)
            out["first_remaining_at"] = stamp
            continue
        record = compact(raw)
        _note_sampling_gap(out, previous, raw)
        records.append(record)
        previous = record.get("timestamp")
        progress[name] = progress_entry(line, end)
        out["selected_bytes"] += weight
        out["selected_sessions"] += _sessions(record)
    out["selected_records"] = len(records)
    if records:
        out["first_selected_at"] = records[0].get("timestamp")
        out["last_selected_at"] = records[-1].get("timestamp")
    return out


def migrated_progress(lines: Iterable[tuple[str, str, int]], cursor: Mapping[str, Any] | None) -> dict[str, Any]:
    """Local position of a store that knows only the hub's timestamp cursor (releases before this one).

    Daily files named before ``first_day_to_read`` count as confirmed; from there
    the position stops before the first record (write order) not lying before
    the cursor, so the cursor's own record, records sharing its time and
    records written after it with older times are selected again (the hub
    deduplicates what it has). Records before the position that the timestamp
    cursor may have passed over (a time shared with a neighbour, or older than a
    record written before them) become bounded recovery ranges; for a session the
    range reaches back to its start, so its curve is complete again.
    """
    cursor_at = cursor.get("timestamp") if isinstance(cursor, Mapping) else None
    first_day = first_day_to_read(cursor)
    progress: dict[str, dict[str, Any]] = {}
    suspects: list[dict[str, Any]] = []
    if first_day is None:
        return {"progress": progress, "ranges": suspects}
    recent: deque[str] = deque(maxlen=_SIBLING_WINDOW)
    latest: Any = None
    for name, line, end in lines:
        if not line.strip():
            continue
        stamp = line_timestamp(line)
        known = _parse_dt(stamp) is not None
        if known and name[:10] >= first_day and not _before(stamp, cursor_at):
            break
        progress[name] = progress_entry(line, end)  # a line without a readable time went out with every earlier selection
        if not known:
            continue
        if stamp in recent or _before(stamp, latest):
            suspects.append(_suspect_range(line, stamp))
        recent.append(stamp)
        if latest is None or _before(latest, stamp):
            latest = stamp
    return {"progress": progress, "ranges": merge_ranges(suspects)}


def _suspect_range(line: str, stamp: str) -> dict[str, Any]:
    start = stamp
    if SESSION_MARK in line:
        try:
            sessions = json.loads(line).get("completed_sessions") or []
        except (ValueError, TypeError, AttributeError):
            sessions = []
        for item in sessions if isinstance(sessions, list) else []:
            begun = _parse_dt(item.get("started_at")) if isinstance(item, Mapping) else None
            if begun is not None and _before((begun - _CURVE_LEAD).isoformat(), start):
                start = (begun - _CURVE_LEAD).isoformat()
    return {"from": start, "until": stamp}


def merge_ranges(ranges: Iterable[Mapping[str, Any]], *, limit: int = TRANSPORT_MAX_GAPS, join: timedelta = _RECOVERY_MERGE) -> list[dict[str, Any]]:
    """Time ranges sorted and joined where they overlap or lie within ``join``; at most ``limit``, the closest joined first."""
    rows = sorted(({"from": span["from"], "until": span["until"]} for span in ranges
                   if isinstance(span, Mapping) and _parse_dt(span.get("from")) is not None and _parse_dt(span.get("until")) is not None),
                  key=lambda span: _utc_key(span["from"]))
    merged: list[dict[str, Any]] = []
    for span in rows:
        if merged and _utc_key(span["from"]) <= _utc_key(merged[-1]["until"]) + join:
            if _before(merged[-1]["until"], span["until"]):
                merged[-1]["until"] = span["until"]
            continue
        merged.append(span)
    while len(merged) > limit:
        index = min(range(len(merged) - 1), key=lambda i: _utc_key(merged[i + 1]["from"]) - _utc_key(merged[i]["until"]))
        if _before(merged[index]["until"], merged[index + 1]["until"]):
            merged[index]["until"] = merged[index + 1]["until"]
        del merged[index + 1]
    return merged


def _utc_key(value: Any) -> datetime:
    return _same_time_basis(_parse_dt(value), _UTC_REFERENCE)


def recovery_ranges(recovery: Any) -> list[dict[str, Any]]:
    """Time ranges of a pending recovery (also the single ``from``/``until`` range stored by 1.1.1 before this hotfix)."""
    if not isinstance(recovery, Mapping):
        return []
    if isinstance(recovery.get("ranges"), list):
        return merge_ranges(recovery["ranges"])
    return merge_ranges([recovery]) if recovery.get("until") else []


def add_consent_gap(gaps: Any, entry: Mapping[str, Any], *, horizon: Any = None) -> list[dict[str, Any]]:
    """Periods without consent, oldest first and bounded; they are only ever widened, never shortened.

    Periods ending before ``horizon`` (older than every retained daily file)
    fold into one leading period from ``CONSENT_FLOOR``, so whatever they cover
    stays excluded. Beyond ``CONSENT_MAX_GAPS`` the two closest periods are
    joined, with the time between them.
    """
    rows = [row for row in gaps if isinstance(row, Mapping)] if isinstance(gaps, list) else []
    rows = merge_ranges([*rows, entry], limit=CONSENT_MAX_GAPS, join=timedelta(0))
    old = [row for row in rows if _before(row["until"], horizon)]
    if old:
        rows = merge_ranges([{"from": CONSENT_FLOOR, "until": old[-1]["until"]}, *rows[len(old):]], limit=CONSENT_MAX_GAPS, join=timedelta(0))
    return rows


def rejection_kind(status: int, reply: Mapping[str, Any]) -> str | None:
    """How the hub refused one chunk: ``content`` (this data is refused), ``conflict`` (this batch) or ``None``."""
    if status in (400, 413, 422):
        return "content"
    error = str((reply or {}).get("error") or (reply or {}).get("detail") or "")
    if status == 409 and error and not error.startswith(("slot_", "schedule_")) and error != "batch_foreign":
        return "conflict"
    return None


def add_gap(gaps: Any, entry: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Known gaps, newest last, bounded; an entry for the same cause and period replaces the older one."""
    rows = [dict(row) for row in gaps if isinstance(row, Mapping)] if isinstance(gaps, list) else []
    clean = {key: value for key, value in entry.items() if value is not None}
    if clean.get("cause") not in GAP_CAUSES:
        return rows
    same = (clean.get("cause"), clean.get("from"), clean.get("until"), clean.get("day"))
    rows = [row for row in rows if (row.get("cause"), row.get("from"), row.get("until"), row.get("day")) != same]
    rows.append(clean)
    return rows[-TRANSPORT_MAX_GAPS:]


def recovery_cursor(start: Any) -> dict[str, Any]:
    """Cursor of a recovery batch: no record has this ID, so every record from ``start`` on is selected."""
    return {"schema_version": CURSOR_SCHEMA_VERSION, "timestamp": start, "record_id": RECOVERY_CURSOR_ID}


def migrate_transport_state(state: dict[str, Any], *, weekly: bool, now: datetime) -> list[dict[str, Any]]:
    """Retire the record boundaries of dropped packages (before transport contract 1).

    Earlier releases skipped the records of a send dropped after its third
    failed attempt. Its boundary is no confirmation: the records after the last
    confirmed cursor are selected again. When a later delivery had already moved
    the cursor past a drop, the skipped records lay before that drop; one bounded
    recovery batch (one send interval before it) delivers what is still local.
    Returns the gap evidence of the migration. Mutates ``state``.
    """
    evidence: list[dict[str, Any]] = []
    dropped = state.pop("dropped_record_cursor", None)
    bound = state.pop("dropped_record_bound_at", None)
    state.pop("package_bound_at", None)
    settled = _parse_dt(state.get("upload_settled_at"))
    if dropped or bound:
        # the open package (if any) was built behind the dropped records: built again from the confirmed cursor
        state.pop("open_batch", None)
        evidence.append({"cause": "historical_cursor_gap", "status": "resent", "until": (dropped or {}).get("timestamp") if isinstance(dropped, Mapping) else bound})
    elif settled is not None:
        confirmed = _parse_dt((state.get("last_record_cursor") or {}).get("timestamp")) if isinstance(state.get("last_record_cursor"), Mapping) else None
        last = _parse_dt(state.get("last_success_at"))
        later = [moment for moment in (confirmed, last) if moment is not None and _same_time_basis(moment, now) > _same_time_basis(settled, now)]
        if later and confirmed is not None:
            start = settled - (timedelta(days=7, hours=3) if weekly else timedelta(hours=27))
            state["transport_recovery"] = {"from": start.isoformat(), "until": settled.isoformat()}
            evidence.append({"cause": "historical_cursor_gap", "status": "recovering", "from": start.isoformat(), "until": settled.isoformat()})
    state["transport_contract_version"] = TRANSPORT_CONTRACT_VERSION
    return evidence


def rotation_gap(cursor: Mapping[str, Any] | None, oldest_available: Any, now: datetime, retention_days: int) -> dict[str, Any] | None:
    """Records after the confirmed cursor that are no longer stored locally (their number is unknown)."""
    stamp = _parse_dt((cursor or {}).get("timestamp")) if isinstance(cursor, Mapping) else None
    oldest = _parse_dt(oldest_available)
    if stamp is None or oldest is None or oldest.date() <= stamp.date() + timedelta(days=1):
        return None
    aged = _same_time_basis(stamp, now) < _same_time_basis(now, now) - timedelta(days=retention_days)
    return {"cause": "retention_rotation" if aged else "storage_limit", "from": stamp.isoformat(), "until": oldest.isoformat()}


def removal_gaps(removals: Any) -> list[dict[str, Any]]:
    """Locally removed records that were never confirmed by the hub (rotation, storage limit)."""
    rows: list[dict[str, Any]] = []
    for row in removals if isinstance(removals, list) else []:
        if not isinstance(row, Mapping) or row.get("cause") not in ("retention_rotation", "storage_limit"):
            continue
        if not isinstance(row.get("unconfirmed_records"), int) or row["unconfirmed_records"] <= 0:
            continue
        rows.append({key: row[key] for key in ("cause", "day", "from", "until", "unconfirmed_records", "unconfirmed_sessions", "compacted", "removed_at")
                     if row.get(key) is not None})
    return rows


def completeness(
    selection: Mapping[str, Any],
    *,
    cursor: Mapping[str, Any] | None,
    gaps: Any,
    now: datetime,
    oldest_available: Any = None,
    failed_cycles: int = 0,
) -> dict[str, Any]:
    """Versioned completeness of the transport (sent in the batch metadata); unknown values are left out."""
    batch_records = int(selection.get("selected_records") or 0)
    unconfirmed = batch_records + int(selection.get("remaining_records") or 0)
    out: dict[str, Any] = {
        "contract_version": TRANSPORT_CONTRACT_VERSION,
        "selection": "cursor",
        "batch_records": batch_records,
        "batch_sessions": int(selection.get("selected_sessions") or 0),
        "unconfirmed_records": unconfirmed,
        "unconfirmed_sessions": int(selection.get("selected_sessions") or 0) + int(selection.get("remaining_sessions") or 0),
        "unconfirmed_bytes": int(selection.get("selected_bytes") or 0) + int(selection.get("remaining_bytes") or 0),
        "remaining_after_batch": int(selection.get("remaining_records") or 0),
        "backlog_complete_in_batch": not selection.get("remaining_records"),
        "read_errors": int(selection.get("read_errors") or 0),
        "failed_cycles": max(int(failed_cycles or 0), 0),
        "known_gaps": [dict(row) for row in gaps if isinstance(row, Mapping)][-TRANSPORT_MAX_GAPS:] if isinstance(gaps, list) else [],
    }
    if isinstance(cursor, Mapping) and cursor.get("timestamp") and cursor.get("record_id") != RECOVERY_CURSOR_ID:
        out["confirmed_until"] = cursor["timestamp"]
    if oldest_available:
        out["oldest_available_at"] = oldest_available
    oldest = selection.get("first_selected_at") or selection.get("first_remaining_at")
    if oldest:
        out["oldest_unconfirmed_at"] = oldest
        moment = _parse_dt(oldest)
        if moment is not None:
            out["backlog_age_seconds"] = max(int((_same_time_basis(now, now) - _same_time_basis(moment, now)).total_seconds()), 0)
    return out
