"""Optional outbound diagnostics client for FreshAirIQ.

No data leaves Home Assistant unless the user explicitly selects a reporting
mode other than ``off``. The staging configuration is deliberately local: its
Hub base URL points only at the developer's private LAN endpoint. Public HTTP
endpoints are rejected; production rollout still requires HTTPS.
"""
from __future__ import annotations

import asyncio
from contextlib import suppress
from datetime import datetime, timedelta
import gzip
import json
import logging
import ipaddress
import secrets
from pathlib import Path
from functools import partial
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit, urlunsplit

from aiohttp import ClientError, ClientTimeout
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_point_in_time, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    DIAGNOSTICS_HUB_ENDPOINT,
    DIAGNOSTICS_SCHEMA_VERSION,
    DIAGNOSTICS_UPLOAD_MAX_BYTES,
    DIAGNOSTICS_UPLOAD_TIMEOUT_SECONDS,
    SUPPORT_DIAGNOSTICS_UPLOAD_TIMEOUT_SECONDS,
    SUPPORT_DIAGNOSTICS_COOLDOWN_SECONDS,
    SUPPORT_DIAGNOSTICS_MESSAGE_MAX_CHARS,
    DOMAIN,
    VERSION,
)
from .cooldown import FEEDBACK_COOLDOWN_SECONDS, cooldown_result, hub_retry_after, remaining_seconds, started_cooldown
from .runtime_health import HEALTH_CONTRACT_VERSION
from .diagnostic_transport import (
    _same_time_basis,
    build_upload_chunks,
    daily_schedule,
    effective_reporting_mode,
    next_upload_check,
    normalise_consent,
    normalise_reporting_mode,
    problem_fingerprint,
    retry_after_seconds,
    slot_phase,
    upload_due,
    upload_slot,
)
from .telemetry_slots import TelemetrySlotsMixin
from .telemetry_hub import _GZIP_COMPRESSLEVEL, _normalise_hub_base, _encode_chunk_for_upload  # noqa: F401 - re-exported
from .telemetry_reports import TelemetryReportsMixin

_LOGGER = logging.getLogger(__name__)
_STORE_VERSION = 1
_CHECK_INTERVAL = timedelta(minutes=15)
_INITIAL_UPLOAD_GRACE = timedelta(minutes=30)
_ACTIVITY_HEARTBEAT_INTERVAL = timedelta(hours=6)


class AutomaticUploadRevoked(Exception):
    """The automatic diagnostics consent was withdrawn during an upload."""


class FreshAirIQDiagnosticsClient(TelemetrySlotsMixin, TelemetryReportsMixin):
    """Schedule and upload locally anonymised diagnostics bundles."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: Any,
        recorder: Any,
        *,
        endpoint: str = DIAGNOSTICS_HUB_ENDPOINT,
        health_provider: Callable[[], Mapping[str, Any]] | None = None,
        health_snapshot_provider: Callable[[datetime], Mapping[str, Any]] | None = None,
        max_chunk_bytes: int = DIAGNOSTICS_UPLOAD_MAX_BYTES,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.recorder = recorder
        self.endpoint = _normalise_hub_base(endpoint)
        self.enroll_endpoint = f"{self.endpoint}/v1/enroll" if self.endpoint else ""
        self.upload_endpoint = f"{self.endpoint}/v1/diagnostics/chunks" if self.endpoint else ""
        self.slot_endpoint = f"{self.endpoint}/v1/diagnostics/slot" if self.endpoint else ""
        self.schedule_endpoint = f"{self.endpoint}/v1/diagnostics/schedule" if self.endpoint else ""
        self.status_endpoint = f"{self.endpoint}/v1/status" if self.endpoint else ""
        self.health_provider = health_provider or (lambda: {})
        self.health_snapshot_provider = health_snapshot_provider
        self.max_chunk_bytes = max_chunk_bytes
        self._store = Store(hass, _STORE_VERSION, f"{DOMAIN}.diagnostics_upload.{entry.entry_id}")
        # The open batch (its chunks) lives in a store of its own, so a restart completes the same batch.
        self._batch_store = Store(hass, _STORE_VERSION, f"{DOMAIN}.diagnostics_open_batch.{entry.entry_id}")
        self._state: dict[str, Any] = {}
        self._state_unreadable = False
        self._unsub = None
        self._unsub_slot = None
        self._slot_armed_for: str | None = None
        self._retry_after_seconds: int | None = None
        self._hub_reply: dict[str, Any] = {}
        self._open_upload: dict[str, Any] | None = None
        self._next_check_at: str | None = None
        self._current_problem: Any = None
        self._state_dirty = False
        self._batch_obsolete = False
        # Daily mode waits for the hub's assignment; a failed booking is asked again from this time on.
        self._schedule_retry_at: datetime | None = None
        # A daily time that passed before the first check after a start is skipped.
        self._schedule_since: datetime | None = None
        self._task: asyncio.Task | None = None
        self._started = False
        self._runtime_state = "not_started"
        self._support_in_progress = self._feedback_in_progress = False   # one manual support send and one feedback at a time

    @staticmethod
    def _safe_failure_count(value: Any) -> int:
        try:
            return max(int(value), 0)
        except (TypeError, ValueError, OverflowError):
            return 0

    @property
    def status(self) -> dict[str, Any]:
        mode = effective_reporting_mode(dict(self.entry.options))
        return {
            "reporting_mode": mode,
            "configured_reporting_mode": normalise_reporting_mode(self.entry.options.get("diagnostics_reporting_mode", "daily")),
            "consent": normalise_consent(self.entry.options.get("diagnostics_consent")),
            "hub_configured": bool(self.endpoint),
            "hub_environment": "local_staging" if self.endpoint.startswith("http://") else "production",
            "hub_enrolled": bool(self._state.get("hub_enrolled")),
            "registered": bool(self._state.get("hub_enrolled")),
            "initial_snapshot_received": bool(self._state.get("initial_snapshot_sent")),
            "daily_upload_received": bool(self._state.get("regular_upload_sent")),
            "last_successful_upload": self._state.get("last_success_at"),
            "next_scheduled_upload": ((upload_slot(self._state.get("upload_slot")) or {}).get("upload_at") or self._state.get("next_retry_at") or self._next_check_at) if mode != "off" else None,
            "next_upload_slot": (upload_slot(self._state.get("upload_slot")) or {}).get("upload_at"),
            "daily_upload_time": self._daily_upload_local(dt_util.now()) if mode == "daily" else None,
            "upload_slot_valid_until": (upload_slot(self._state.get("upload_slot")) or {}).get("valid_until"),
            "upload_pending": bool(self._state.get("upload_request_id")),
            "open_transmission": self._state.get("open_batch"),
            "last_dropped_upload": self._state.get("upload_settled_at"),
            "initial_snapshot_sent": bool(self._state.get("initial_snapshot_sent")),
            "regular_upload_sent": bool(self._state.get("regular_upload_sent")),
            "state": self._runtime_state,
            "last_success_at": self._state.get("last_success_at"),
            "last_attempt_at": self._state.get("last_attempt_at"),
            "consecutive_failures": self._safe_failure_count(self._state.get("consecutive_failures")),
            "next_retry_at": self._state.get("next_retry_at"),
            "last_status_code": self._state.get("last_status_code"),
            "last_error_type": self._state.get("last_error_type"),
            "last_batch_id": self._state.get("last_batch_id"),
            "last_chunk_id": self._state.get("last_chunk_id"),
            "last_record_cursor": self._state.get("last_record_cursor"),
            "last_batch_record_count": self._state.get("last_batch_record_count"),
            "last_batch_chunk_count": self._state.get("last_batch_chunk_count"),
            "client_context_enabled": bool(self.entry.options.get("diagnostics_include_client_context", True)),
            "support_last_success_at": self._state.get("support_last_success_at"),
            "support_cooldown_until": self._state.get("support_cooldown_until"),
            "feedback_cooldown_until": self._state.get("feedback_cooldown_until"),
            "support_last_case_id": self._state.get("support_last_case_id"),
        }

    async def async_start(self) -> None:
        if self._started:
            return
        await self._async_load_state()
        if not self._state and not self._state_unreadable:
            self._state["diagnostics_first_seen_at"] = dt_util.now().isoformat()
            await self._save_state()
        self._started = True
        self._runtime_state = "idle"
        self._unsub = async_track_time_interval(self.hass, self._schedule_check, _CHECK_INTERVAL)
        self._schedule_check(dt_util.now())

    async def async_stop(self) -> None:
        self._started = False
        if self._unsub:
            self._unsub()
            self._unsub = None
        self._cancel_slot_timer()
        task = self._task
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self._task = None
        await self._save_state()
        self._runtime_state = "stopped"

    @callback
    def _schedule_check(self, _now: datetime) -> None:
        if not self._started or (self._task and not self._task.done()):
            return
        self._task = self.hass.async_create_task(self._async_periodic_check())

    @callback
    def request_check(self) -> None:
        """Request a non-blocking upload check after a live option change."""
        self._schedule_check(dt_util.now())

    async def _async_periodic_check(self) -> bool:
        """Run the privacy-safe activity heartbeat before the diagnostics cadence check."""
        if self._state_unreadable and not await self._async_load_state():
            return False  # read again with the next check; nothing is booked, registered or sent meanwhile
        if self._state_dirty:
            await self._save_state()
        await self.async_activity_heartbeat()
        result = await self.async_maybe_upload()
        await self._async_arm_slot_timer()
        return result

    def _cancel_slot_timer(self) -> None:
        if self._unsub_slot:
            self._unsub_slot()
        self._unsub_slot = None
        self._slot_armed_for = None

    async def _async_arm_slot_timer(self) -> None:
        """Wake up exactly at the next slot, retry or daily time (not on the 15-minute grid of the last start)."""
        mode = effective_reporting_mode(dict(self.entry.options))
        if not self._started or mode == "off":
            self._cancel_slot_timer()
            self._next_check_at = None
            return
        try:
            identity = await self.recorder.async_get_identity()
        except Exception:  # noqa: BLE001 - scheduling must never break the integration
            return
        installation_id = str((identity or {}).get("installation_id") or "")
        if not installation_id:
            return
        now = dt_util.now()
        # daily: the hub's assignment; the old local daily time never wakes a send
        schedule = daily_schedule(self._state.get("daily_schedule")) if mode == "daily" else None
        cadence = self._parse_dt(schedule["next_upload_at"]) if schedule else self._schedule_retry_at if mode == "daily" else next_upload_check(mode, now, installation_id)
        self._next_check_at = cadence.isoformat() if cadence else None
        # every candidate as an absolute instant (UTC), also across a DST change
        moments = [_same_time_basis(cadence, now)] + [_same_time_basis(self._parse_dt(value), now) for value in (
            (upload_slot(self._state.get("upload_slot")) or {}).get("upload_at"), self._state.get("next_retry_at"))]
        future = [moment for moment in moments if moment is not None and moment > _same_time_basis(now, now)]
        if not future:
            self._cancel_slot_timer()
            return
        target = min(future)
        key = target.isoformat()
        if key == self._slot_armed_for:
            return
        self._cancel_slot_timer()
        self._unsub_slot = async_track_point_in_time(self.hass, self._slot_reached, target)
        self._slot_armed_for = key

    @callback
    def _slot_reached(self, now: datetime) -> None:
        self._unsub_slot = None
        self._slot_armed_for = None
        self._schedule_check(now)

    async def async_activity_heartbeat(self) -> bool:
        """Refresh anonymous installation activity without sending diagnostics payload."""
        if not self.endpoint:
            return False
        # 0.26.3: even the minimal heartbeat (installation id + version) contacts the
        # hub and enrolls the installation, so it needs the same explicit consent.
        if normalise_consent(self.entry.options.get("diagnostics_consent")) != "granted":
            self._runtime_state = "disabled"
            return False
        # GitHub #10: automatic diagnostics switched off means no heartbeat either.
        if normalise_reporting_mode(self.entry.options.get("diagnostics_reporting_mode", "daily")) == "off":
            self._runtime_state = "disabled"
            return False
        now = dt_util.now()
        last = self._parse_dt(self._state.get("last_activity_heartbeat_at"))
        if last is not None:
            if now.tzinfo is not None and last.tzinfo is None: last = last.replace(tzinfo=now.tzinfo)
            elif now.tzinfo is None and last.tzinfo is not None: last = last.replace(tzinfo=None)
            if now - last < _ACTIVITY_HEARTBEAT_INTERVAL:
                return False
        identity = await self.recorder.async_get_identity()
        installation_id = str(identity.get("installation_id") or "")
        if not installation_id:
            return False
        session = async_get_clientsession(self.hass)
        timeout = ClientTimeout(total=DIAGNOSTICS_UPLOAD_TIMEOUT_SECONDS)
        try:
            token = await self._async_ensure_enrolled(session, installation_id, timeout)
            activity_url = f"{self.endpoint}/v1/activity"
            payload = {
                "anonymous_installation_id": installation_id,
                "client_token": token,
                "upload_schema_version": 2,
                "freshairiq_version": VERSION,
            }
            async with session.post(
                activity_url,
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
                timeout=timeout,
            ) as response:
                if response.status >= 400:
                    raise RuntimeError(f"activity_http_{response.status}")
        except (ClientError, TimeoutError, RuntimeError, ValueError, TypeError, OSError):
            _LOGGER.debug("FreshAirIQ activity heartbeat failed", exc_info=True)
            return False
        self._state["last_activity_heartbeat_at"] = now.isoformat()
        await self._save_state()
        return True

    def _health(self) -> Mapping[str, Any]:
        try:
            value = self.health_provider()
        except Exception:  # noqa: BLE001 - diagnostics must never affect FreshAirIQ runtime
            return {}
        return value if isinstance(value, Mapping) else {}

    def _health_snapshot(self, now: datetime) -> Mapping[str, Any]:
        """Return an explicit point-in-time health snapshot for support sends."""
        if self.health_snapshot_provider is None:
            return dict(self._health())
        try:
            value = self.health_snapshot_provider(now)
        except Exception:  # noqa: BLE001 - diagnostics must never affect FreshAirIQ runtime
            return dict(self._health())
        return value if isinstance(value, Mapping) else dict(self._health())

    @staticmethod
    def _parse_dt(value: Any) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError, OverflowError):
            return None

    async def _save_state(self) -> bool:
        if self._state_unreadable:
            return False  # a store that could not be read is never overwritten with an incomplete state
        try:
            await self._store.async_save(dict(self._state))
        except Exception:  # noqa: BLE001 - telemetry persistence is strictly non-critical
            _LOGGER.debug("Could not persist FreshAirIQ diagnostics-upload state", exc_info=True)
            self._state_dirty = True  # saved again with the next check
            return False
        self._state_dirty = False
        if self._batch_obsolete:
            # the open batch file goes only once the stored state no longer points to it
            self._batch_obsolete = False
            await self._async_remove_batch_file()
        return True

    async def _async_cpu_job(self, func: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        """Run diagnostics CPU work away from the Home Assistant event loop.

        Home Assistant exposes ``async_add_executor_job`` for this purpose. The
        ``asyncio.to_thread`` fallback keeps standalone unit tests and defensive
        non-HA execution safe without changing production behaviour.
        """
        job = partial(func, *args, **kwargs)
        executor = getattr(self.hass, "async_add_executor_job", None)
        if callable(executor):
            return await executor(job)
        return await asyncio.to_thread(job)

    async def _async_client_token(self) -> str:
        """Return the persistent installation credential used by the Hub.

        The token is saved *before* enrollment. This prevents a successful
        server-side enrollment from becoming unrecoverable if Home Assistant
        restarts between enrollment and the first diagnostic chunk. The token is
        never exposed through ``status`` or the diagnostic payload.
        """
        if self._state_unreadable:
            await self._async_load_state()
        existing = self._state.get("client_token")
        if isinstance(existing, str) and 32 <= len(existing) <= 256:
            return existing
        token = secrets.token_urlsafe(48)
        self._state["client_token"] = token
        self._state["hub_enrolled"] = False
        if not await self._save_state():
            self._state.pop("client_token", None)
            raise RuntimeError("hub_credential_persistence_failed")
        return token

    def _candidate_persisted_client_tokens(self) -> list[str]:
        """Return other locally persisted diagnostics tokens for this HA instance.

        The anonymous installation identity is shared across FreshAirIQ config
        entries, while older releases stored the Hub credential per config entry.
        A second/recreated entry could therefore hit HTTP 409 although this Home
        Assistant instance still owns the original credential.
        """
        storage = Path(self.hass.config.path(".storage"))
        current = str(self._state.get("client_token") or "")
        found: list[str] = []
        for path in storage.glob(f"{DOMAIN}.diagnostics_upload.*"):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeError):
                continue
            data = raw.get("data") if isinstance(raw, dict) else None
            token = str((data or {}).get("client_token") or "") if isinstance(data, dict) else ""
            if len(token) >= 32 and token != current and token not in found:
                found.append(token)
        return found

    async def _async_recover_enrollment_token(self, session: Any, installation_id: str, timeout: ClientTimeout) -> str | None:
        """Adopt a locally owned legacy credential that the Hub already knows."""
        candidates = await self.hass.async_add_executor_job(self._candidate_persisted_client_tokens)
        for token in candidates:
            body = json.dumps({
                "anonymous_installation_id": installation_id,
                "client_token": token,
                "upload_schema_version": 2,
                "freshairiq_version": VERSION,
            }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            headers = {"Content-Type":"application/json","Accept":"application/json","User-Agent":f"FreshAirIQ/{VERSION}"}
            try:
                async with session.post(self.enroll_endpoint, data=body, headers=headers, timeout=timeout) as response:
                    if 200 <= int(response.status) < 300:
                        self._state["client_token"] = token
                        self._state["hub_enrolled"] = True
                        self._state["last_enrolled_at"] = dt_util.now().isoformat()
                        self._state["enrollment_recovered_from_local_credential"] = True
                        await self._save_state()
                        return token
            except (ClientError, TimeoutError, OSError):
                continue
        return None

    async def _async_ensure_enrolled(
        self,
        session: Any,
        installation_id: str,
        timeout: ClientTimeout,
        *,
        force: bool = False,
    ) -> str:
        """Enroll this anonymous installation idempotently and return its token."""
        token = await self._async_client_token()
        if self._state.get("hub_enrolled") and not force:
            return token

        body = json.dumps(
            {
                "anonymous_installation_id": installation_id,
                "client_token": token,
                "upload_schema_version": 2,
                "freshairiq_version": VERSION,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"FreshAirIQ/{VERSION}",
        }
        self._runtime_state = "enrolling"
        async with session.post(self.enroll_endpoint, data=body, headers=headers, timeout=timeout) as response:
            status = int(response.status)
            self._state["last_status_code"] = status
            if status == 409:
                recovered = await self._async_recover_enrollment_token(session, installation_id, timeout)
                if recovered is not None:
                    return recovered
            if status < 200 or status >= 300:
                raise RuntimeError(f"hub_enroll_http_{status}")
        self._state["hub_enrolled"] = True
        self._state["last_enrolled_at"] = dt_util.now().isoformat()
        await self._save_state()
        return token

    async def _async_post_chunk(
        self,
        session: Any,
        *,
        compressed: bytes,
        chunk: Mapping[str, Any],
        token: str,
        installation_id: str,
        timeout: ClientTimeout,
        slot_id: str | None = None,
        automatic: bool = False,
    ) -> int:
        """Upload one chunk, re-enrolling once after an authentication loss."""
        for attempt in range(2):
            # A withdrawn consent stops an automatic send before every POST, also the retry.
            if automatic and self._automatic_revoked():
                raise AutomaticUploadRevoked()
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Content-Encoding": "gzip",
                "Accept": "application/json",
                "User-Agent": f"FreshAirIQ/{VERSION}",
                "X-FreshAirIQ-Upload-Schema": str(chunk.get("upload_schema_version") or 1),
                "X-FreshAirIQ-Batch-ID": str(chunk.get("batch_id") or ""),
                "X-FreshAirIQ-Chunk-ID": str(chunk.get("chunk_id") or ""),
                "X-FreshAirIQ-Chunk-Index": str(chunk.get("chunk_index") or 0),
                "X-FreshAirIQ-Chunk-Count": str(chunk.get("chunk_count") or 1),
                "Idempotency-Key": str(chunk.get("chunk_id") or ""),
            }
            if slot_id:
                headers["X-FreshAirIQ-Slot-ID"] = slot_id
            async with session.post(self.upload_endpoint, data=compressed, headers=headers, timeout=timeout) as response:
                status = int(response.status)
                self._state["last_status_code"] = status
                # E09: honour a server-side Retry-After (seconds) on 429/503.
                self._retry_after_seconds = retry_after_seconds((getattr(response, "headers", None) or {}).get("Retry-After")) if status in (429, 503) else None
                # 2xx replies carry the hub's batch state ("complete" for the batch_id); 409/429 a slot hint.
                self._hub_reply = await self._async_reply_json(response) if 200 <= status < 300 or status in (409, 429) else {}
            if status != 401 or attempt:
                break
            # A Hub database restore/reset can forget enrollments while the HA
            # client still has its credential. Re-enroll the same persisted
            # token exactly once and retry the same idempotent chunk.
            self._state["hub_enrolled"] = False
            await self._save_state()
            token = await self._async_ensure_enrolled(
                session, installation_id, timeout, force=True
            )
        return status

    def _status_session(self) -> Any:
        return async_get_clientsession(self.hass)

    @staticmethod
    async def _async_reply_json(response: Any) -> dict[str, Any]:
        try:
            value = await response.json(content_type=None)
        except Exception:  # noqa: BLE001 - a missing or broken body is just no hint
            return {}
        return value if isinstance(value, dict) else {}

    async def async_maybe_upload(self, *, force: bool = False, manual: bool = False) -> bool:
        """Upload once if the opt-in cadence is due.

        Returns ``True`` only after the hub accepted the payload.  Every failure
        is isolated from the coordinator and kept as a coarse error type only.
        An automatic upload asks the hub for a slot first and sends only once
        it is released; ``force``/``manual`` sends go out at once.
        """
        # Scheduled uploads require explicit consent (0.26.3); an explicit manual send is separate consent.
        mode = effective_reporting_mode(dict(self.entry.options))
        if mode == "off" and not manual:
            self._runtime_state = "disabled"
            await self._async_stop_automatic()
            return False
        if not self.endpoint:
            self._runtime_state = "hub_unconfigured"
            return False

        now = dt_util.now()
        self._schedule_since = self._schedule_since or now
        if not manual and await self._async_settle_unconfirmed_attempt(now):
            return False
        next_retry = _same_time_basis(self._parse_dt(self._state.get("next_retry_at")), now)
        if next_retry is not None and _same_time_basis(now, now) < next_retry and not force:
            self._runtime_state = "backoff"
            return False

        health = self._health()
        current_problem = self._current_problem = problem_fingerprint(health)
        identity = await self.recorder.async_get_identity()
        installation_id = str(identity.get("installation_id") or "")
        if not installation_id:
            self._runtime_state = "identity_unavailable"
            return False

        session = async_get_clientsession(self.hass)
        timeout = ClientTimeout(total=DIAGNOSTICS_UPLOAD_TIMEOUT_SECONDS)
        self._retry_after_seconds = None
        # 0.26.7.3: daily sends follow the hub's permanent assignment; a begun send goes on with its retries first.
        if mode == "daily" and not force and not manual and (not self._pending_begun() or self._state.get("daily_schedule_revoked")):
            if await self._async_scheduled_daily(session, installation_id, timeout, now) == "wait":
                return False
        # A due automatic upload stays pending (also across restarts) until it is delivered.
        pending = bool(self._state.get("upload_request_id"))
        # A send dropped after its last failed attempt counts as finished for the cadence.
        settled = self._last_settled()
        first_sync_due = not settled and (
            mode in {"daily", "weekly"} or current_problem is not None
        )
        if not force and not pending and not first_sync_due and not upload_due(
            mode,
            now,
            installation_id,
            last_success_at=settled,
            problem_fingerprint=current_problem,
            last_problem_fingerprint=self._state.get("last_problem_fingerprint"),
        ):
            self._runtime_state = "waiting"
            return False
        if not force and not manual and not pending:
            self._state["upload_request_id"] = f"auto-{secrets.token_hex(12)}"
            await self._save_state()

        # Register the anonymous installation immediately once reporting is due,
        # but deliberately keep diagnostic/device payloads out of the Hub during
        # the first 30 minutes of a brand-new installation. A needed registration
        # is part of the attempt: the attempt is stored before it goes out.
        if not force and not manual and slot_phase(self._state.get("upload_slot"), now) == "wait":
            self._runtime_state = "slot_reserved"  # waiting for the slot is no attempt
            return False
        if not manual and not self._state.get("hub_enrolled") and not await self._async_begin_attempt(now):
            return False
        try:
            await self._async_ensure_enrolled(session, installation_id, timeout)
        except (ClientError, TimeoutError, RuntimeError, ValueError, TypeError, OSError) as err:
            await self._async_upload_failed(now, err)
            return False
        first_seen = _same_time_basis(self._parse_dt(self._state.get("diagnostics_first_seen_at")), now)
        if not force and not self._state.get("last_success_at") and first_seen is not None:
            if now < first_seen + _INITIAL_UPLOAD_GRACE:
                if self._state.pop("upload_attempt", None) is not None:
                    await self._save_state()  # only the registration went out
                self._runtime_state = "onboarding_grace"
                return False

        # A slot that ran out during the upload is asked for once more; received chunks stay with the hub.
        for _attempt in range(2):
            slot_id = None
            if not manual and not await self._async_begin_attempt(now):
                return False
            if not force and not manual:
                released, slot_id = await self._async_upload_slot(session, now, timeout)
                if not released:
                    return False
            sent = await self._async_upload_due_diagnostics(
                current_problem=current_problem, installation_id=installation_id, now=now, session=session,
                timeout=timeout, slot_id=slot_id, automatic=not manual,
            )
            if self._runtime_state != "slot_lost":
                return sent
        # The hub refused the renewed slot as well: a failed attempt.
        await self._async_upload_failed(now, RuntimeError("hub_slot_rejected"))
        return False

    async def _async_prepared_chunks(self) -> tuple[list[dict[str, Any]], int]:
        """Chunks of the open transmission and how many the hub already confirmed.

        The open batch is stored with its batch_id and chunk IDs, so an
        interrupted send - also after a restart - completes the same batch;
        chunks the hub already has are answered by its idempotent receive.
        """
        opened = self._state.get("open_batch") if isinstance(self._state.get("open_batch"), dict) else {}
        current = self._open_upload  # loaded (or settled with the hub) by _async_settle_lost_package
        if current is None or not opened or current.get("batch_id") != opened.get("batch_id"):
            exported = await self.recorder.async_export()  # a failed read sends nothing; a dropped bound stays stored
            await self._async_apply_dropped_bound(exported)
            chunks = await self._async_cpu_job(
                build_upload_chunks,
                exported,
                include_client_context=bool(self.entry.options.get("diagnostics_include_client_context", True)),
                # records of a dropped package are not sent again
                after_cursor=self._state.get("last_record_cursor") if not self._state.get("dropped_record_cursor") else self._state["dropped_record_cursor"],
                max_chunk_bytes=self.max_chunk_bytes,
            )
            current = self._open_upload = {"batch_id": chunks[0].get("batch_id") if chunks else None, "chunks": chunks}
            opened = {"batch_id": current["batch_id"], "chunk_ids": [chunk.get("chunk_id") for chunk in chunks], "acked": 0,
                      "cursor_after": next((c.get("cursor_after") for c in reversed(chunks) if c.get("cursor_after")), None)}
            try:
                await self._batch_store.async_save(dict(current))
            except Exception as err:  # noqa: BLE001 - no chunk goes out before its package is stored
                self._open_upload = None
                raise RuntimeError("diagnostics_package_not_stored") from err
            self._state["open_batch"] = opened
            if not await self._save_state():
                raise RuntimeError("diagnostics_state_not_stored")
        return current["chunks"], min(self._safe_failure_count(opened.get("acked")), len(current["chunks"]))

    def _batch_confirmed(self, batch_id: Any) -> bool:
        return self._hub_reply.get("complete") is True and self._hub_reply.get("batch_id") == batch_id

    async def _async_send_chunks(
        self, chunks: list[dict[str, Any]], start: int, *, session: Any, token: str, installation_id: Any,
        timeout: Any, slot_id: str | None, automatic: bool, now: datetime,
    ) -> str | None:
        """POST ``chunks[start:]``; ``None`` once all were accepted, else ``slot_lost`` or ``deferred``."""
        for index, chunk in enumerate(chunks[start:], start=start + 1):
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

    async def _async_upload_due_diagnostics(
        self,
        *,
        current_problem: Any, installation_id: Any, now: Any, session: Any, timeout: Any, slot_id: str | None = None,
        automatic: bool = False,
    ) -> Any:
        """Build, encode and post the diagnostic chunks; record success or the retry schedule."""
        self._runtime_state = "preparing"
        self._state["last_attempt_at"] = now.isoformat()
        await self._save_state()
        try:
            # Enrollment already happened before the onboarding grace gate.
            # Reusing the persistent token here keeps installation registration
            # and diagnostic upload as two separate lifecycle stages.
            token = await self._async_client_token()
            if (settled := await self._async_settle_lost_package(now, current_problem)) is not None:
                return settled
            chunks, acked = await self._async_prepared_chunks()
            if automatic and self._automatic_revoked():
                raise AutomaticUploadRevoked()

            self._runtime_state = "uploading"
            batch_id = chunks[0].get("batch_id") if chunks else None
            send = dict(session=session, token=token, installation_id=installation_id, timeout=timeout,
                        slot_id=slot_id, automatic=automatic, now=now)
            self._hub_reply = {}
            outcome = await self._async_send_chunks(chunks, acked, **send)
            if outcome is None and not self._batch_confirmed(batch_id):
                # The hub does not report this batch as complete (a restored hub
                # database, or a lost confirmation): send the stored batch again
                # with the same chunk IDs; the hub keeps what it has.
                outcome = await self._async_send_chunks(chunks, 0, **send)
                if outcome is None and not self._batch_confirmed(batch_id):
                    raise RuntimeError("hub_batch_incomplete")
            if outcome is not None:
                return False

            error_headers={"Authorization":f"Bearer {token}","Content-Type":"application/json","Accept":"application/json","User-Agent":f"FreshAirIQ/{VERSION}"}
            await self._async_flush_client_error_queue(session, error_headers, timeout, automatic=automatic)

            # Success and cursor are stored before the local batch file is removed;
            # a crash in between leaves only a stale file that no state points to.
            cursor = next((c.get("cursor_after") for c in reversed(chunks) if c.get("cursor_after")), None)
            self._discard_open_upload()
            cursor = cursor or self._state.get("dropped_record_cursor")
            self._state.pop("dropped_record_cursor", None)
            if cursor:
                self._state["last_record_cursor"] = cursor
            self._state.update({
                "last_success_at": now.isoformat(),
                "last_problem_fingerprint": current_problem,
                "last_batch_record_count": sum(len(chunk.get("records") or []) for chunk in chunks),
                "last_batch_chunk_count": len(chunks),
                "initial_snapshot_sent": bool(self._state.get("initial_snapshot_sent")) or any(bool(c.get("initial_snapshot")) for c in chunks),
                "regular_upload_sent": bool(self._state.get("regular_upload_sent")) or any(not bool(c.get("initial_snapshot")) for c in chunks),
                "consecutive_failures": 0,
                "next_retry_at": None,
                "last_error_type": None,
            })
            # Reported as sent only once cursor and success are stored; otherwise the
            # stored state still names the open batch (same batch ID) for the resume.
            if not await self._save_state():
                self._runtime_state = "store_failed"
                return False
            self._runtime_state = "sent"
            return True
        except asyncio.CancelledError:
            raise
        except AutomaticUploadRevoked:
            self._runtime_state = "disabled"
            await self._async_stop_automatic()
            return False
        except (ClientError, TimeoutError, RuntimeError, ValueError, TypeError, OSError) as err:
            await self._async_upload_failed(now, err)
            _LOGGER.debug("FreshAirIQ diagnostics upload failed safely: %s", type(err).__name__)
            return False
