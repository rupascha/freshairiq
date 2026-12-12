"""Automatic diagnostics send: batches after the local position, confirmation, consent periods and older states.

Nothing recorded and not yet confirmed by the hub is given up because a send
failed: after its third failed attempt a regular send ends, the records stay and
the next regular send delivers them. A batch the hub has completely received
moves the local position (and the hub's record cursor) on; the remaining backlog
follows in further batches of the same send, each with its own upload slot.
After a participation, the time with automatic reporting switched off is never
sent automatically, also not after a renewed consent.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import secrets
from typing import Any

from .diagnostic_backlog import (
    CONSENT_FLOOR,
    TRANSPORT_CONTRACT_VERSION,
    TRANSPORT_MAX_BATCHES_PER_CYCLE,
    TRANSPORT_MAX_HELD_IDS,
    add_consent_gap,
    add_gap,
    completeness,
    merge_ranges,
    migrate_transport_state,
    recovery_cursor,
    recovery_ranges,
    rejection_kind,
    removal_gaps,
    rotation_gap,
)
from .diagnostic_chunks import build_upload_chunks
from .diagnostic_transport import _parse_dt, _same_time_basis, effective_reporting_mode, normalise_reporting_mode, upload_slot
from .diagnostics_limits import DIAGNOSTICS_RETENTION_DAYS
from .telemetry_hub import _encode_chunk_for_upload

_LOGGER = logging.getLogger(__name__)
# evidence of an earlier participation in a store written before the consent timeline was kept
_PARTICIPATION_KEYS = ("last_attempt_at", "last_success_at", "last_record_cursor", "upload_settled_at", "last_activity_heartbeat_at",
                       "hub_enrolled", "transport_failed_cycles", "reporting_paused_at", "consent_gaps")


class TelemetryBacklogMixin:
    """Batches, confirmation and the transport state of FreshAirIQDiagnosticsClient."""

    def _migrate_transport_state(self) -> None:
        """Record boundaries of packages dropped by earlier releases are no confirmation (once per store)."""
        self._migrate_consent_state()
        if not self._state or self._state.get("transport_contract_version") == TRANSPORT_CONTRACT_VERSION:
            return
        weekly = normalise_reporting_mode(self.entry.options.get("diagnostics_reporting_mode", "daily")) == "weekly"
        for gap in migrate_transport_state(self._state, weekly=weekly, now=datetime.now(timezone.utc)):
            self._state["transport_gaps"] = add_gap(self._state.get("transport_gaps"), gap)

    def _migrate_consent_state(self) -> None:
        """A store without the consent timeline, switched off after a participation: paused since the last time known to be on.

        Without such a time (no heartbeat) the pause starts with the first
        record time of the store, so nothing of a possible pause goes out.
        """
        if (not self._state or self._state.get("automatic_reporting_since")
                or not any(self._state.get(key) for key in _PARTICIPATION_KEYS)):
            return
        self._state["automatic_reporting_since"] = str(self._state.get("diagnostics_first_seen_at") or CONSENT_FLOOR)
        if effective_reporting_mode(dict(self.entry.options)) == "off" and "reporting_paused_at" not in self._state:
            self._state["reporting_paused_at"] = str(self._state.get("last_activity_heartbeat_at") or self._state.get("diagnostics_first_seen_at") or CONSENT_FLOOR)
        self._state_dirty = True

    def _share_transport_state(self) -> None:
        """The recorder protects unconfirmed records when its storage limit is reached."""
        try:
            self.recorder.transport_active = effective_reporting_mode(dict(self.entry.options)) != "off"
            self.recorder.transport_progress = self._state.get("transport_progress") if isinstance(self._state.get("transport_progress"), dict) else None
            self.recorder.transport_excluded = self._consent_gaps()
        except AttributeError:
            pass

    def _consent_gaps(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._state.get("consent_gaps") or [] if isinstance(row, dict)]

    def _note_reporting_mode(self, now: datetime, *, changed: bool = False) -> bool:
        """The mode seen now (``changed``: just set by the user); ``True`` when the consent timeline changed.

        On: the first participation is noted. Off after a participation: a pause
        starts. Either is stored with the next save of the state (each check
        retries a failed one).
        """
        on = effective_reporting_mode(dict(self.entry.options)) != "off"
        seen_on, self._reporting_seen_on = self._reporting_seen_on, on
        if self._state_unreadable:
            return False
        if on:
            self._reporting_on_at = now
            self._state["reporting_on_at"] = now.isoformat()  # stored with the next save, never on its own
            if self._state.get("automatic_reporting_since"):
                return False
            self._state["automatic_reporting_since"] = now.isoformat()
        elif not self._note_reporting_paused(now if changed and seen_on else None):
            return False
        self._state_dirty = True
        return True

    def _note_reporting_paused(self, start: datetime | None) -> bool:
        """Automatic reporting is off after a participation: the pause begins at ``start``.

        Without a known start it begins at the last time reporting was seen on
        (this run, else the stored evidence), never later: the period without
        consent may be longer than needed, never shorter.
        """
        if "reporting_paused_at" in self._state or not self._state.get("automatic_reporting_since"):
            return False
        if start is None and self._reporting_on_at is not None:
            start = self._reporting_on_at
        if start is None:
            known = [moment for moment in (_parse_dt(self._state.get(key)) for key in ("automatic_reporting_since", "reporting_on_at", "last_activity_heartbeat_at"))
                     if moment is not None]
            reference = datetime.now(timezone.utc)
            start = max(known, key=lambda moment: _same_time_basis(moment, reference)) if known else _parse_dt(CONSENT_FLOOR)
        self._state["reporting_paused_at"] = start.isoformat()
        return True

    async def _async_resume_reporting(self, now: datetime) -> None:
        """Automatic reporting is on: the time without it after a participation is never sent later.

        A package built meanwhile (a manual send) is built again without that time.
        """
        changed = self._note_reporting_mode(now)
        paused = self._state.pop("reporting_paused_at", None)
        if paused is not None:
            horizon = (now - timedelta(days=DIAGNOSTICS_RETENTION_DAYS + 2)).isoformat()
            self._state["consent_gaps"] = add_consent_gap(self._state.get("consent_gaps"), {"from": paused, "until": now.isoformat()}, horizon=horizon)
            self._state["transport_gaps"] = add_gap(self._state.get("transport_gaps"), {"cause": "no_consent", "from": paused, "until": now.isoformat()})
            if self._state.get("open_batch"):
                self._discard_open_upload()
            changed = True
        if changed:
            self._share_transport_state()
            await self._save_state()

    def _transport_gaps(self, selection: dict[str, Any], cursor: Any, now: datetime) -> list[dict[str, Any]]:
        gaps = list(self._state.get("transport_gaps") or [])
        for row in removal_gaps(selection.get("removals")):
            gaps = add_gap(gaps, row)
        rotated = rotation_gap(self._state.get("last_record_cursor"), selection.get("oldest_available_at"), now, DIAGNOSTICS_RETENTION_DAYS)
        if rotated is not None and not (isinstance(cursor, dict) and cursor.get("record_id") == "recovery"):
            gaps = add_gap(gaps, rotated)
        if selection.get("read_errors"):
            gaps = add_gap(gaps, {"cause": "corrupted_records", "records": int(selection["read_errors"])})
        for row in selection.get("sampling_gaps") or []:  # inside this batch: shown with it, not kept
            gaps = add_gap(gaps, row)
        if self._state.get("transport_failed_cycles"):
            gaps = add_gap(gaps, {"cause": "transfer_failed", "status": "pending", "cycles": int(self._state["transport_failed_cycles"])})
        return gaps

    async def _async_prepared_chunks(self, now: datetime) -> tuple[list[dict[str, Any]], int]:
        """Chunks of the open transmission and how many the hub already confirmed.

        The open batch is stored with its batch_id and chunk IDs, so an
        interrupted send - also after a restart - completes the same batch;
        chunks the hub already has are answered by its idempotent receive. A new
        batch holds the oldest records after the confirmed cursor (a pending
        recovery range first), without the records the hub refused.
        """
        opened = self._state.get("open_batch") if isinstance(self._state.get("open_batch"), dict) else {}
        current = self._open_upload  # loaded (or settled with the hub) by _async_settle_lost_package
        if current is None or not opened or current.get("batch_id") != opened.get("batch_id"):
            await self._async_migrate_progress()
            recovery = self._state.get("transport_recovery") if isinstance(self._state.get("transport_recovery"), dict) else None
            ranges = recovery_ranges(recovery) if recovery else None
            if recovery:
                cursor = recovery.get("cursor") or recovery_cursor(ranges[0]["from"] if ranges else None)
                position = recovery.get("progress")
            else:
                cursor, position = self._state.get("last_record_cursor"), self._state.get("transport_progress")
            # a failed read sends nothing
            exported = await self.recorder.async_transport_export(position, ranges=ranges or ([] if recovery else None), skip=self._consent_gaps())
            selection = exported.pop("transport_selection", None) or {}
            held = self._state.get("transport_suspects") if isinstance(self._state.get("transport_suspects"), dict) else {}
            contract = completeness(selection, cursor=cursor, gaps=self._transport_gaps(selection, cursor, now), now=now,
                                    oldest_available=selection.get("oldest_available_at"),
                                    failed_cycles=self._safe_failure_count(self._state.get("transport_failed_cycles")))
            omitted: list[dict[str, Any]] = []
            chunks = await self._async_cpu_job(
                build_upload_chunks,
                exported,
                include_client_context=bool(self.entry.options.get("diagnostics_include_client_context", True)),
                after_cursor=cursor,
                max_chunk_bytes=self.max_chunk_bytes,
                exclude_ids=list(held.get("ids") or []),
                omitted=omitted,
                completeness=contract,
                preselected=True,
            )
            current = self._open_upload = {"batch_id": chunks[0].get("batch_id") if chunks else None, "chunks": chunks}
            opened = {"batch_id": current["batch_id"], "chunk_ids": [chunk.get("chunk_id") for chunk in chunks], "acked": 0,
                      "cursor_after": next((c.get("cursor_after") for c in reversed(chunks) if c.get("cursor_after")), None),
                      "progress_after": selection.get("progress") or {},
                      "kind": "recovery" if recovery else "regular", "more": bool(selection.get("remaining_records")),
                      "cycle": self._state.get("upload_request_id"), "omitted": omitted[:TRANSPORT_MAX_HELD_IDS]}
            try:
                await self._batch_store.async_save(dict(current))
            except Exception as err:  # noqa: BLE001 - no chunk goes out before its package is stored
                self._open_upload = None
                raise RuntimeError("diagnostics_package_not_stored") from err
            self._state["open_batch"] = opened
            self._state["transport_completeness"] = {key: value for key, value in contract.items() if key != "known_gaps"}
            if not await self._save_state():
                raise RuntimeError("diagnostics_state_not_stored")
        return current["chunks"], min(self._safe_failure_count(opened.get("acked")), len(current["chunks"]))

    async def _async_migrate_progress(self) -> None:
        """A store that knows only the hub's timestamp cursor gets its local position once.

        Records the timestamp cursor may have passed over become a recovery
        (sent before the regular backlog); the hub keeps what it already has.
        """
        cursor = self._state.get("last_record_cursor")
        if isinstance(self._state.get("transport_progress"), dict) or not (isinstance(cursor, dict) and cursor.get("record_id")):
            return
        migrated = await self.recorder.async_transport_migration(cursor)
        ranges = merge_ranges([*recovery_ranges(self._state.get("transport_recovery")), *(migrated.get("ranges") or [])])
        self._state["transport_progress"] = migrated.get("progress") or {}
        if ranges:
            self._state["transport_recovery"] = {"ranges": ranges}
            self._state["transport_gaps"] = add_gap(self._state.get("transport_gaps"), {
                "cause": "historical_cursor_gap", "status": "recovering", "from": ranges[0]["from"], "until": ranges[-1]["until"]})
        self._share_transport_state()
        if not await self._save_state():
            raise RuntimeError("diagnostics_state_not_stored")

    def _batch_confirmed(self, batch_id: Any) -> bool:
        return self._hub_reply.get("complete") is True and self._hub_reply.get("batch_id") == batch_id

    async def _async_batch_refused(self, chunk: dict[str, Any], status: int, kind: str) -> None:
        """The hub refused this chunk for good: its records are held back once; the package is built again.

        A second refusal of a batch without them is no record problem (the
        metadata or the hub): they are released again and the data stays.
        """
        held = self._state.get("transport_suspects") if isinstance(self._state.get("transport_suspects"), dict) else {}
        if kind == "content" and not self._state.get("transport_rejection_systemic"):
            if held.get("ids") or not chunk.get("record_ids"):
                self._state.pop("transport_suspects", None)
                self._state["transport_rejection_systemic"] = True
            else:
                records = chunk.get("records") or []
                self._state["transport_suspects"] = {
                    "ids": list(chunk.get("record_ids") or [])[:TRANSPORT_MAX_HELD_IDS], "status": status,
                    "code": str(self._hub_reply.get("error") or f"http_{status}")[:64],
                    "from": records[0].get("timestamp") if records else None, "until": records[-1].get("timestamp") if records else None,
                    "sessions": sum(len(r.get("completed_sessions") or []) for r in records if isinstance(r.get("completed_sessions"), list)),
                }
        self._state.pop("open_batch", None)
        self._open_upload = None
        self._batch_obsolete = True
        await self._save_state()

    async def _async_send_chunks(
        self, chunks: list[dict[str, Any]], start: int, *, session: Any, token: str, installation_id: Any,
        timeout: Any, slot_id: str | None, automatic: bool, now: datetime,
    ) -> str | None:
        """POST ``chunks[start:]``; ``None`` once all were accepted, else ``slot_lost``, ``deferred`` or ``revoked``."""
        for index, chunk in enumerate(chunks[start:], start=start + 1):
            if automatic and self._automatic_revoked():
                return "revoked"  # switched off meanwhile: no further chunk of an automatic send
            compressed = await self._async_cpu_job(_encode_chunk_for_upload, chunk)
            status = await self._async_post_chunk(
                session,
                compressed=compressed,
                chunk=chunk,
                token=token,
                installation_id=installation_id,
                timeout=timeout,
                slot_id=slot_id,
                automatic=automatic,
            )
            if status == 409 and str(self._hub_reply.get("error") or "").startswith("slot_"):
                self._state.pop("upload_slot", None)
                self._runtime_state = "slot_lost"
                await self._save_state()
                return "slot_lost"
            offer = upload_slot(self._hub_reply.get("slot")) if status == 429 else None
            if status in (429, 503) and (offer is not None or self._retry_after_seconds):
                await self._async_upload_deferred(now, self._retry_after_seconds, offer)
                return "deferred"
            if (refused := rejection_kind(status, self._hub_reply)) is not None:
                await self._async_batch_refused(chunk, status, refused)
                raise RuntimeError(f"hub_refused_{status}")
            if status < 200 or status >= 300:
                raise RuntimeError(f"hub_http_{status}")

            # Persist the confirmed chunk count; the record cursor moves only
            # with a batch the hub reports as complete.
            self._state["open_batch"] = {**self._state["open_batch"], "acked": max(index, self._safe_failure_count(self._state["open_batch"].get("acked")))}
            self._state.update({
                "last_batch_id": chunk.get("batch_id"),
                "last_chunk_id": chunk.get("chunk_id"),
                "last_payload_sha256": chunk.get("content_sha256"),
            })
            await self._save_state()
        return None

    def _note_confirmed_gaps(self, opened: dict[str, Any]) -> None:
        """Records the confirmed batch passed without sending them: too large or refused by the hub."""
        gaps = self._state.get("transport_gaps")
        omitted = [row for row in opened.get("omitted") or [] if isinstance(row, dict)]
        if omitted:
            gaps = add_gap(gaps, {"cause": "oversized_record", "records": len(omitted), "from": omitted[0].get("timestamp"),
                                  "until": omitted[-1].get("timestamp")})
        held = self._state.pop("transport_suspects", None)
        if isinstance(held, dict) and held.get("ids"):
            gaps = add_gap(gaps, {"cause": "server_rejected", "records": len(held["ids"]), "sessions": held.get("sessions"),
                                  "code": held.get("code"), "from": held.get("from"), "until": held.get("until")})
        self._state.pop("transport_rejection_systemic", None)
        if gaps is not None:
            self._state["transport_gaps"] = gaps

    async def _async_confirm_batch(self, now: datetime, current_problem: Any, chunks: list[dict[str, Any]] | None, *, go_on: bool = True) -> bool:
        """The hub has the open batch completely: cursor, success and - with a remaining backlog - the next batch.

        Success and cursor are stored before the local batch file is removed;
        a crash in between leaves only a stale file that no state points to.
        """
        opened = dict(self._state.get("open_batch") or {}) if isinstance(self._state.get("open_batch"), dict) else {}
        cursor = opened.get("cursor_after") or next((c.get("cursor_after") for c in reversed(chunks or []) if c.get("cursor_after")), None)
        self._note_confirmed_gaps(opened)
        more = bool(opened.get("more"))
        position = opened.get("progress_after") if isinstance(opened.get("progress_after"), dict) else None
        if opened.get("kind") == "recovery":
            recovery = dict(self._state.get("transport_recovery") or {})
            ranges = recovery_ranges(recovery)
            if more:
                # a package of 1.1.1 before this hotfix carries no position: its ranges are read again from their start
                self._state["transport_recovery"] = {"ranges": ranges, **({"progress": position, "cursor": cursor} if position is not None else {})}
            else:
                self._state.pop("transport_recovery", None)
                self._state["transport_gaps"] = add_gap(self._state.get("transport_gaps"), {
                    "cause": "historical_cursor_gap", "status": "recovered_bounded",
                    "from": ranges[0]["from"] if ranges else None, "until": ranges[-1]["until"] if ranges else None})
            more = True  # the regular backlog follows the recovery
        else:
            if cursor:
                self._state["last_record_cursor"] = cursor
            if position is not None:
                self._state["transport_progress"] = position
            elif cursor:
                # a package of 1.1.1 before this hotfix: the position follows from the cursor once more
                self._state.pop("transport_progress", None)
        continuation = self._safe_failure_count(self._state.get("upload_continuation")) + 1
        self._discard_open_upload()
        self._state.pop("upload_continuation", None)
        self._state.pop("transport_failed_cycles", None)
        self._state.update({
            "last_success_at": now.isoformat(),
            "last_problem_fingerprint": current_problem,
            "last_batch_record_count": sum(len(chunk.get("records") or []) for chunk in chunks) if chunks is not None else self._state.get("last_batch_record_count"),
            "last_batch_chunk_count": len(chunks) if chunks is not None else len(opened.get("chunk_ids") or []),
            "consecutive_failures": 0,
            "next_retry_at": None,
            "last_error_type": None,
        })
        if chunks is not None:
            self._state["initial_snapshot_sent"] = bool(self._state.get("initial_snapshot_sent")) or any(bool(c.get("initial_snapshot")) for c in chunks)
            self._state["regular_upload_sent"] = bool(self._state.get("regular_upload_sent")) or any(not bool(c.get("initial_snapshot")) for c in chunks)
        if go_on and more and continuation < TRANSPORT_MAX_BATCHES_PER_CYCLE:
            # the next batch of this send asks the hub for an upload slot of its own
            self._state["upload_request_id"] = f"auto-{secrets.token_hex(12)}"
            self._state["upload_continuation"] = continuation
        self._share_transport_state()
        # Reported as sent only once cursor and success are stored; otherwise the
        # stored state still names the open batch (same batch ID) for the resume.
        if not await self._save_state():
            self._runtime_state = "store_failed"
            return False
        self._runtime_state = "sent"
        return True

    async def _async_settle_carried_package(self, now: datetime, current_problem: Any) -> bool | None:
        """An open batch from an earlier send: the hub's state of it decides before anything goes out.

        Complete there: delivered (no chunk is sent again). Unknown there (the hub
        removed the incomplete batch): every chunk goes out again. Refused there:
        built again. Partly there or no answer: resumed, its completion is checked.
        """
        opened = self._state.get("open_batch") if isinstance(self._state.get("open_batch"), dict) else {}
        if not opened.get("batch_id") or opened.get("cycle") == self._state.get("upload_request_id"):
            return None
        state, batch = await self._async_hub_batch(opened["batch_id"])
        if state == "complete":
            return await self._async_confirm_batch(now, current_problem, None)
        if state == "rejected":
            self._state.pop("open_batch", None)
            self._open_upload = None
            self._batch_obsolete = True
        else:
            acked = self._safe_failure_count(opened.get("acked"))
            if state == "absent":
                acked = 0
            elif state == "partial":
                acked = min(acked, self._safe_failure_count(batch.get("received_chunks")))
            self._state["open_batch"] = {**opened, "acked": acked, "cycle": self._state.get("upload_request_id")}
        await self._save_state()
        return None

    async def _async_end_cycle(self, now: datetime) -> None:
        """The third failed attempt ends this regular send; its records stay for the next one.

        The outcome of the last attempt may be unclear (a lost reply, a restart):
        the hub is asked for the exact batch first. A batch it accepted completely
        moves the cursor on. Otherwise no success is recorded and nothing is shown
        to the user; the open batch is kept for the next regular send (which
        checks it with the hub again), a refused one is built again.
        """
        opened = self._state.get("open_batch") if isinstance(self._state.get("open_batch"), dict) else {}
        if opened.get("batch_id"):
            state, _batch = await self._async_hub_batch(opened["batch_id"])
            if state == "complete":
                await self._async_confirm_batch(now, self._current_problem, None, go_on=False)
                self._state["upload_settled_at"] = now.isoformat()
                self._runtime_state = "waiting"
                await self._save_state()
                return
            if state == "rejected":
                self._state.pop("open_batch", None)
                self._open_upload = None
                self._batch_obsolete = True
        for key in ("upload_request_id", "upload_slot", "next_retry_at", "upload_attempt", "package_bound_at", "upload_continuation"):
            self._state.pop(key, None)
        self._state.update({
            "upload_settled_at": now.isoformat(),
            "last_problem_fingerprint": self._current_problem,
            "consecutive_failures": 0,
            "last_error_type": None,
            "transport_failed_cycles": self._safe_failure_count(self._state.get("transport_failed_cycles")) + 1,
        })
        self._runtime_state = "waiting"
        await self._save_state()
