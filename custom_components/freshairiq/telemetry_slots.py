"""Automatic diagnostics send: daily assignment and upload slot from the hub, hourly retries, dropping and revocation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import secrets
from typing import Any, Mapping

from aiohttp import ClientError, ClientTimeout

from .const import VERSION
from .diagnostic_transport import (
    OUTAGE_MAX_ATTEMPTS,
    OUTAGE_RETRY_SECONDS,
    advance_schedule,
    build_upload_chunks,
    cursor_until,
    daily_schedule,
    effective_reporting_mode,
    first_scheduled_upload,
    retry_after_seconds,
    scheduled_phase,
    slot_phase,
    upload_slot,
)

_LOGGER = logging.getLogger(__name__)


def _utc(now: datetime) -> datetime:
    """Deadlines are computed in UTC, so a DST change neither shortens nor stretches them."""
    return now.astimezone(timezone.utc) if now.tzinfo is not None else now


class TelemetrySlotsMixin:
    """Slot, retry and stop handling of FreshAirIQDiagnosticsClient."""

    async def _async_load_state(self) -> bool:
        """Read the stored state; a failed read (unlike a missing store) keeps the store untouched until it is read."""
        try:
            stored = await self._store.async_load()
        except Exception:  # noqa: BLE001 - telemetry persistence must never block FreshAirIQ
            _LOGGER.debug("Could not load FreshAirIQ diagnostics-upload state", exc_info=True)
            self._state_unreadable = True
            return False
        self._state_unreadable = False
        self._state = dict(stored) if isinstance(stored, dict) else {}
        return True

    async def _async_upload_failed(self, now: datetime, err: BaseException) -> None:
        """Hub unreachable, timeout, a refused slot or an error without a time hint: try again in 60 minutes.

        Each automatic diagnosis has its first attempt and at most two retries;
        the third failed attempt ends this send silently.
        """
        failures = self._safe_failure_count(self._state.get("consecutive_failures")) + 1
        self._state.pop("upload_attempt", None)
        if failures >= OUTAGE_MAX_ATTEMPTS:
            await self._async_drop_upload(now)
            return
        self._state.update({
            "consecutive_failures": failures,
            "next_retry_at": (_utc(now) + timedelta(seconds=OUTAGE_RETRY_SECONDS)).isoformat(),
            "last_error_type": type(err).__name__,
        })
        self._runtime_state = "error"
        await self._save_state()

    async def _async_drop_upload(self, now: datetime) -> None:
        """Discard the open package, its slot and retry; this regular send counts as finished.

        The outcome of the last attempt may be unclear (a lost reply, a restart):
        the hub is asked for the exact batch first. A batch it accepted completely
        moves the cursor on. Otherwise no success is recorded and nothing is shown
        to the user; the package's records are not sent again (its cursor is kept
        apart), and the hub expires the incomplete batch with its normal clean-up.
        """
        opened = self._state.get("open_batch") if isinstance(self._state.get("open_batch"), dict) else {}
        if opened.get("batch_id") and await self._async_hub_has_batch(opened["batch_id"]):
            if opened.get("cursor_after"):
                self._state["last_record_cursor"] = opened["cursor_after"]
            self._state.pop("dropped_record_cursor", None)
            self._state["last_success_at"] = now.isoformat()
        elif opened.get("cursor_after"):
            self._state["dropped_record_cursor"] = opened["cursor_after"]
        elif not opened and self._state.get("package_bound_at"):
            # every attempt failed before the package was built: its records are those up to the first attempt
            known, bound = await self._async_package_bound(self._state["package_bound_at"])
            if bound is not None:
                self._state["dropped_record_cursor"] = bound
            elif not known:
                # without the local records the time bound stays and is applied with the next export
                self._state["dropped_record_bound_at"] = self._state["package_bound_at"]
        self._discard_open_upload()
        self._state.update({
            "upload_settled_at": now.isoformat(),
            "last_problem_fingerprint": self._current_problem,
            "consecutive_failures": 0,
            "last_error_type": None,
        })
        self._runtime_state = "waiting"
        await self._save_state()

    async def _async_package_bound(self, until: Any) -> tuple[bool, dict[str, Any] | None]:
        """Record boundary of a package that was never built: the last record up to its first attempt.

        ``(False, None)`` when the local records could not be read.
        """
        try:
            exported = await self.recorder.async_export()
            chunks = await self._async_cpu_job(
                build_upload_chunks, exported,
                include_client_context=bool(self.entry.options.get("diagnostics_include_client_context", True)),
                after_cursor=self._state.get("dropped_record_cursor") or self._state.get("last_record_cursor"),
                max_chunk_bytes=self.max_chunk_bytes,
            )
        except Exception:  # noqa: BLE001 - without the records the next package starts at the last cursor
            _LOGGER.debug("Could not determine the records of the dropped FreshAirIQ diagnostics package", exc_info=True)
            return False, None
        return True, cursor_until(chunks, until)

    async def _async_apply_dropped_bound(self, exported: Any) -> None:
        """Before a package is built from ``exported``: the records of a dropped package up to its time bound are
        taken out with the same export, so a later package never contains them."""
        until = self._state.get("dropped_record_bound_at")
        if not until:
            return
        chunks = await self._async_cpu_job(
            build_upload_chunks, exported,
            include_client_context=bool(self.entry.options.get("diagnostics_include_client_context", True)),
            after_cursor=self._state.get("dropped_record_cursor") or self._state.get("last_record_cursor"),
            max_chunk_bytes=self.max_chunk_bytes,
        )
        bound = cursor_until(chunks, until)
        # stored together with the new package; until then a restart applies the bound again
        self._state.pop("dropped_record_bound_at", None)
        if bound is not None:
            self._state["dropped_record_cursor"] = bound

    async def _async_settle_lost_package(self, now: datetime, current_problem: Any) -> bool | None:
        """The stored open batch without its package file: the hub's state of that batch decides.

        Complete there: the stored cursor counts as delivered (``True``, ``False``
        when that cannot be stored). Unknown there: the package is built again
        (``None``). An unclear answer is a failed attempt; no new batch is built
        from the same records.
        """
        opened = self._state.get("open_batch") if isinstance(self._state.get("open_batch"), dict) else {}
        if not opened.get("batch_id") or (self._open_upload or {}).get("batch_id") == opened["batch_id"]:
            return None
        loaded = await self._async_load_open_batch(opened)
        if loaded is not None:
            self._open_upload = loaded
            return None
        state = await self._async_hub_batch_state(opened["batch_id"])
        if state == "unclear":
            raise RuntimeError("hub_batch_unclear")
        if state == "absent":
            self._state.pop("open_batch", None)
            self._open_upload = None
            return None
        cursor = opened.get("cursor_after") or self._state.get("dropped_record_cursor")
        self._discard_open_upload()
        self._state.pop("dropped_record_cursor", None)
        if cursor:
            self._state["last_record_cursor"] = cursor
        self._state.update({"last_success_at": now.isoformat(), "last_problem_fingerprint": current_problem,
                            "consecutive_failures": 0, "next_retry_at": None, "last_error_type": None})
        if not await self._save_state():
            self._runtime_state = "store_failed"
            return False
        self._runtime_state = "sent"
        return True

    async def _async_hub_has_batch(self, batch_id: str) -> bool:
        """Whether the hub reports this exact batch of this installation as completely received."""
        return await self._async_hub_batch_state(batch_id) == "complete"

    async def _async_hub_batch_state(self, batch_id: str) -> str:
        """``complete``, ``absent`` (the hub has no such batch) or ``unclear`` (no answer, incomplete, unexpected)."""
        try:
            token = await self._async_client_token()
            headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": f"FreshAirIQ/{VERSION}"}
            session = self._status_session()
            async with session.get(self.status_endpoint, params={"batch_id": batch_id}, headers=headers,
                                   timeout=ClientTimeout(total=30)) as response:
                reply = await self._async_reply_json(response) if int(response.status) == 200 else {}
        except Exception:  # noqa: BLE001 - without an answer the outcome stays unclear
            _LOGGER.debug("Could not ask the hub for the FreshAirIQ diagnostics batch", exc_info=True)
            return "unclear"
        if "batch" in reply and reply["batch"] is None:
            return "absent"
        batch = reply.get("batch") if isinstance(reply.get("batch"), dict) else {}
        return "complete" if batch.get("batch_id") == batch_id and batch.get("complete") is True else "unclear"

    def _daily_upload_local(self, now: datetime) -> str | None:
        """The assigned daily time in Home Assistant's local time (HH:MM), planned in UTC."""
        schedule = daily_schedule(self._state.get("daily_schedule"))
        if schedule is None:
            return None
        return self._parse_dt(schedule["next_upload_at"]).astimezone(now.tzinfo).strftime("%H:%M")

    def _pending_begun(self) -> bool:
        """An automatic send that already made an attempt or holds a package."""
        return bool(self._state.get("upload_request_id")) and (
            isinstance(self._state.get("open_batch"), dict) or isinstance(self._state.get("upload_attempt"), dict)
            or bool(self._safe_failure_count(self._state.get("consecutive_failures"))))

    def _retire_legacy_daily(self) -> bool:
        """Switch-over to the hub's assignment: a regular send that only waited for its old time or
        one-time slot is dropped; a begun one keeps its package and retry counter."""
        keys = ("upload_slot",) if self._pending_begun() else ("upload_request_id", "upload_slot")
        changed = any(key in self._state for key in keys)
        for key in keys:
            self._state.pop(key, None)
        return changed

    async def _async_book_schedule(self, session: Any, installation_id: str, timeout: ClientTimeout, now: datetime) -> str:
        """Book this installation's permanent daily time once: ``booked`` or ``wait``.

        The old local daily time stops before; the regular send starts only once
        the assignment is stored. Without one (also a hub without the route) the
        daily send waits and the booking is asked again an hour later.
        """
        self._schedule_retry_at = _utc(now) + timedelta(seconds=OUTAGE_RETRY_SECONDS)
        self._cancel_slot_timer()
        # after a revoked assignment the open send goes on; otherwise the old plan is replaced
        if not self._state.get("daily_schedule_revoked") and self._retire_legacy_daily():
            await self._save_state()
        self._runtime_state = "booking_schedule"
        try:
            token = await self._async_ensure_enrolled(session, installation_id, timeout)
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json", "User-Agent": f"FreshAirIQ/{VERSION}"}
            async with session.post(self.schedule_endpoint, data=b"{}", headers=headers, timeout=timeout) as response:
                status = int(response.status)
                reply = await self._async_reply_json(response) if status == 200 else {}
        except (ClientError, TimeoutError, RuntimeError, ValueError, TypeError, OSError):
            self._runtime_state = "schedule_pending"
            return "wait"
        self._state["last_status_code"] = status
        if status == 401:
            self._state["hub_enrolled"] = False
        schedule = daily_schedule(reply)
        if schedule is None:
            self._runtime_state = "schedule_pending"
            return "wait"
        self._state["daily_schedule"] = first_scheduled_upload(schedule, now, self._last_settled())
        revoked = self._state.pop("daily_schedule_revoked", None)
        if not await self._save_state():
            self._state.pop("daily_schedule", None)
            if revoked:
                self._state["daily_schedule_revoked"] = True
            self._schedule_retry_at = None  # a failed local write is tried again with the next check
            self._runtime_state = "store_failed"
            return "wait"
        self._schedule_retry_at = None
        return "booked"

    async def _async_scheduled_daily(self, session: Any, installation_id: str, timeout: ClientTimeout, now: datetime) -> str:
        """Daily mode: ``wait`` or ``due`` (a send is open).

        A due send is opened together with moving the assignment on to the next
        day, in one save before any network attempt; a restart neither repeats it
        nor catches up a missed day.
        """
        schedule = daily_schedule(self._state.get("daily_schedule"))
        if schedule is None and self._schedule_retry_at is not None and _utc(now) < self._schedule_retry_at:
            self._runtime_state = "schedule_pending"
            return "wait"
        if schedule is None:
            booked = await self._async_book_schedule(session, installation_id, timeout, now)
            if booked != "booked":
                return booked
            schedule = self._state["daily_schedule"]
        if self._state.get("upload_request_id"):
            return "due"
        # after a start, a time that already passed is skipped (the next send is the next day's)
        phase = scheduled_phase(schedule, now, self._schedule_since)
        if phase == "wait":
            self._runtime_state = "waiting"
            return "wait"
        self._state["daily_schedule"] = advance_schedule(schedule, now)
        if phase == "due":
            self._state["upload_request_id"] = f"auto-{secrets.token_hex(12)}"
        if not await self._save_state():
            self._state["daily_schedule"] = schedule
            self._state.pop("upload_request_id", None)
            self._runtime_state = "store_failed"
            return "wait"
        if phase == "missed":
            self._runtime_state = "waiting"
            return "wait"
        return "due"

    def _discard_open_upload(self) -> None:
        """Forget the open package; its batch file is removed after the next successful save."""
        for key in ("upload_request_id", "upload_slot", "open_batch", "next_retry_at", "upload_attempt", "package_bound_at"):
            self._state.pop(key, None)
        self._open_upload = None
        self._batch_obsolete = True

    async def _async_remove_batch_file(self) -> None:
        try:
            await self._batch_store.async_remove()
        except Exception:  # noqa: BLE001 - a stale batch file is ignored by its batch id
            _LOGGER.debug("Could not remove the open FreshAirIQ diagnostics batch", exc_info=True)

    async def _async_begin_attempt(self, now: datetime) -> bool:
        """Store the attempt before anything is sent, apart from waiting for a slot.

        A restart or a failed write can then never hide an attempt: the third one
        is never followed by a fourth. Without a stored marker nothing is sent.
        """
        if isinstance(self._state.get("upload_attempt"), dict):
            return True
        failures = self._safe_failure_count(self._state.get("consecutive_failures"))
        self._state["upload_attempt"] = {"number": failures + 1, "at": _utc(now).isoformat()}
        if self._state.get("upload_request_id") and not isinstance(self._state.get("open_batch"), dict):
            self._state.setdefault("package_bound_at", self._state["upload_attempt"]["at"])
        if await self._save_state():
            return True
        self._state.pop("upload_attempt", None)
        self._runtime_state = "store_failed"
        return False

    async def _async_settle_unconfirmed_attempt(self, now: datetime) -> bool:
        """An attempt whose outcome was never stored (restart, failed write) counts as failed.

        Returns True when this ended the send (third attempt): it is dropped
        without sending again.
        """
        attempt = self._state.get("upload_attempt")
        if not isinstance(attempt, dict):
            return False
        number = self._safe_failure_count(attempt.get("number"))
        self._state["consecutive_failures"] = max(self._safe_failure_count(self._state.get("consecutive_failures")), number - 1)
        await self._async_upload_failed(self._parse_dt(attempt.get("at")) or now, RuntimeError("attempt_unconfirmed"))
        return "upload_request_id" not in self._state

    async def _async_upload_deferred(self, now: datetime, seconds: int | None, slot: Mapping[str, Any] | None = None) -> None:
        """Planned waiting (a later slot or Retry-After); the failure counter stays as it is."""
        self._state.pop("upload_attempt", None)
        if slot is not None:
            self._state["upload_slot"] = dict(slot)
            self._state["next_retry_at"] = None
            self._runtime_state = "slot_reserved"
        else:
            self._state["next_retry_at"] = (_utc(now) + timedelta(seconds=seconds or OUTAGE_RETRY_SECONDS)).isoformat()
            self._runtime_state = "backoff"
        await self._save_state()

    async def _async_stop_automatic(self) -> None:
        """Revoked consent or reporting switched off: end the open automatic send and its timer."""
        self._cancel_slot_timer()
        keys = ("upload_request_id", "upload_slot", "open_batch", "next_retry_at")
        if not any(self._state.get(key) for key in keys) and not self._safe_failure_count(self._state.get("consecutive_failures")):
            return
        self._discard_open_upload()
        self._state["consecutive_failures"] = 0
        await self._save_state()

    def _automatic_revoked(self) -> bool:
        return effective_reporting_mode(dict(self.entry.options)) == "off"

    async def _async_upload_slot(self, session: Any, now: datetime, timeout: ClientTimeout, *, rebooked: bool = False) -> tuple[bool, str | None]:
        """Ask the hub for free capacity first; ``(True, slot_id)`` once the upload is released.

        The caller has already handled a reserved slot that is not open yet.
        """
        slot = upload_slot(self._state.get("upload_slot"))
        if slot_phase(slot, now) == "open":
            return True, slot["slot_id"]
        token = await self._async_client_token()
        request = {"request_id": self._state.get("upload_request_id")}
        schedule = daily_schedule(self._state.get("daily_schedule"))
        opened = self._state.get("open_batch") if isinstance(self._state.get("open_batch"), dict) else {}
        if schedule is not None:
            request["schedule_id"] = schedule["schedule_id"]
        if opened.get("batch_id"):
            request["batch_id"] = opened["batch_id"]
        body = json.dumps(request, separators=(",", ":")).encode("utf-8")
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json", "User-Agent": f"FreshAirIQ/{VERSION}"}
        self._runtime_state = "requesting_slot"
        try:
            async with session.post(self.slot_endpoint, data=body, headers=headers, timeout=timeout) as response:
                status = int(response.status)
                wait = retry_after_seconds((getattr(response, "headers", None) or {}).get("Retry-After"))
                reply = await self._async_reply_json(response) if status in (200, 409) else {}
        except (ClientError, TimeoutError, OSError) as err:
            await self._async_upload_failed(now, err)
            return False, None
        self._state["last_status_code"] = status
        if status in (404, 405):
            return True, None  # hub without slot assignment (before 0.3.3.99)
        if status == 409 and reply.get("error") == "schedule_revoked":
            # The hub no longer has this assignment: a new one is booked and stored first; the open package and
            # its retry counter stay, no chunk goes out meanwhile, and waiting for it is no failure.
            self._state.pop("daily_schedule", None)
            self._state.pop("upload_attempt", None)
            self._state["daily_schedule_revoked"] = True
            self._runtime_state = "schedule_pending"
            await self._save_state()
            installation_id = str((await self.recorder.async_get_identity() or {}).get("installation_id") or "")
            if rebooked or not installation_id or await self._async_book_schedule(session, installation_id, timeout, now) != "booked":
                return False, None
            if not await self._async_begin_attempt(now):
                return False, None
            return await self._async_upload_slot(session, now, timeout, rebooked=True)
        slot = upload_slot(reply) if status == 200 else None
        if slot is not None:
            self._state["upload_slot"] = slot
            immediate = reply.get("immediate") is True or slot_phase(slot, now) == "open"
            if not immediate:
                self._state.pop("upload_attempt", None)  # waiting for a reserved slot is no attempt
            await self._save_state()
            # "immediate" follows the hub's clock, so a skewed Home Assistant clock cannot hold it back.
            if immediate:
                return True, slot["slot_id"]
            self._runtime_state = "slot_reserved"
            return False, None
        if status == 401:
            self._state["hub_enrolled"] = False
        if wait is not None:
            await self._async_upload_deferred(now, wait)
        else:
            await self._async_upload_failed(now, RuntimeError(f"hub_slot_http_{status}"))
        return False, None

    def _last_settled(self) -> Any:
        """The later of the last delivery and the last send dropped after its third failed attempt."""
        moments = [(self._parse_dt(value), value) for value in (self._state.get("last_success_at"), self._state.get("upload_settled_at"))]
        moments = [(moment.timestamp(), value) for moment, value in moments if moment is not None]
        return max(moments)[1] if moments else None

    async def _async_load_open_batch(self, opened: Mapping[str, Any]) -> dict[str, Any] | None:
        try:
            stored = await self._batch_store.async_load()
        except Exception:  # noqa: BLE001 - a lost batch file means a new package
            return None
        chunks = stored.get("chunks") if isinstance(stored, dict) else None
        if not isinstance(chunks, list) or stored.get("batch_id") != opened.get("batch_id"):
            return None
        if [chunk.get("chunk_id") for chunk in chunks if isinstance(chunk, dict)] != opened.get("chunk_ids"):
            return None
        return {"batch_id": stored["batch_id"], "chunks": chunks}
