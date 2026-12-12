"""Standalone runtime tests for the HA-facing diagnostics client.

The real Home Assistant lifecycle remains covered by ha_tests in CI; these
stubs verify that the optional client fails closed and cannot break FreshAirIQ.
"""
from __future__ import annotations
from tests.release_version import CURRENT_RELEASE_VERSION
from tests.transport_fixture import transport_export, transport_migration

import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import importlib
import json
import sys
import types

import pytest

# Minimal Home Assistant surface telemetry.py needs to be imported. 0.26.7.2: these stand-ins exist only while telemetry is
# imported; the module is imported fresh and taken out of sys.modules again, so no other test module sees them (and none
# of theirs reaches these tests). Each test sets its fakes on the names telemetry.py actually imported (fixture below).
_MISSING = object()
_TELEMETRY_MODULES = (
    "custom_components.freshairiq.telemetry",
    "custom_components.freshairiq.telemetry_reports",
    "custom_components.freshairiq.telemetry_slots",
)


def _unpatched(*_args, **_kwargs):
    raise AssertionError("telemetry used a Home Assistant name the test did not provide")


def _stub_modules() -> dict[str, types.ModuleType]:
    modules = {name: types.ModuleType(name) for name in (
        "homeassistant", "homeassistant.core", "homeassistant.helpers", "homeassistant.helpers.aiohttp_client",
        "homeassistant.helpers.event", "homeassistant.helpers.storage", "homeassistant.util", "homeassistant.util.dt")}
    modules["homeassistant.core"].HomeAssistant = type("HomeAssistant", (), {})
    modules["homeassistant.core"].callback = lambda func: func
    modules["homeassistant.helpers.aiohttp_client"].async_get_clientsession = _unpatched
    modules["homeassistant.helpers.event"].async_track_time_interval = _unpatched
    modules["homeassistant.helpers.event"].async_track_point_in_time = _unpatched
    modules["homeassistant.helpers.storage"].Store = _unpatched
    modules["homeassistant.util.dt"].now = _unpatched
    for name, module in modules.items():
        parent, _, child = name.rpartition(".")
        if parent:
            setattr(modules[parent], child, module)
    return modules


@contextmanager
def _isolated_import():
    stubs = _stub_modules()
    names = (*stubs, *_TELEMETRY_MODULES)
    saved = {name: sys.modules.get(name, _MISSING) for name in names}
    package = importlib.import_module("custom_components.freshairiq")
    attributes = {name: getattr(package, name.rpartition(".")[2], _MISSING) for name in _TELEMETRY_MODULES}
    for name in _TELEMETRY_MODULES:
        sys.modules.pop(name, None)
    sys.modules.update(stubs)
    try:
        yield
    finally:
        for name, module in saved.items():
            if module is _MISSING:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
        for name, value in attributes.items():
            attribute = name.rpartition(".")[2]
            if value is _MISSING:
                package.__dict__.pop(attribute, None)
            else:
                setattr(package, attribute, value)


with _isolated_import():
    telemetry = importlib.import_module("custom_components.freshairiq.telemetry")
    telemetry_reports = sys.modules["custom_components.freshairiq.telemetry_reports"]
FreshAirIQDiagnosticsClient = telemetry.FreshAirIQDiagnosticsClient
TRACKED_POINTS = []


class _Store:
    def __init__(self, hass, version, key):
        self.hass = hass; self.version = version; self.key = key
        # 0.26.7.3: the open batch has a store of its own (hass.batch_stored).
        self.attribute = "batch_stored" if ".diagnostics_open_batch." in key else "stored"
    async def async_load(self):
        if getattr(self.hass, "load_raises", False):
            raise OSError("broken storage")
        return getattr(self.hass, self.attribute, None)
    async def async_save(self, value):
        if getattr(self.hass, "save_raises", False):
            raise OSError("broken storage")
        setattr(self.hass, self.attribute, dict(value))
    async def async_remove(self):
        if getattr(self.hass, "save_raises", False):
            raise OSError("broken storage")
        setattr(self.hass, self.attribute, None)


def _track_time_interval(hass, action, interval):
    hass.tracked = (action, interval)
    return lambda: setattr(hass, "unsubscribed", True)


def _track_point_in_time(hass, action, point):
    TRACKED_POINTS.append(point)
    return lambda: None


@pytest.fixture(autouse=True)
def _home_assistant(monkeypatch):
    """The fakes on the names telemetry.py imported – set for each test, restored after it."""
    clock = types.SimpleNamespace(now=lambda: datetime(2026, 9, 16, 23, 0, tzinfo=timezone.utc))
    for module in (telemetry, telemetry_reports):
        monkeypatch.setattr(module, "async_get_clientsession", lambda hass: hass.session)
        monkeypatch.setattr(module, "dt_util", clock)
    monkeypatch.setattr(telemetry, "async_track_time_interval", _track_time_interval)
    monkeypatch.setattr(telemetry, "async_track_point_in_time", _track_point_in_time)
    monkeypatch.setattr(telemetry, "Store", _Store)
    TRACKED_POINTS.clear()


class _Entry:
    entry_id = "entry"
    def __init__(self, options=None):
        # Since 0.26.3 scheduled uploads require an explicit consent decision.
        # These transport tests exercise an opted-in installation; the consent
        # gate itself is covered by the dedicated consent tests.
        self.options = {"diagnostics_consent": "granted", **(options or {})}


class _Recorder:
    transport_limits: dict = {}

    def __init__(self):
        self.identity_calls = 0
        self.export_calls = 0

    async def async_transport_export(self, progress=None, *, ranges=None, skip=()):
        return transport_export(await self.async_export(), progress, ranges=ranges, skip=skip, **self.transport_limits)
    async def async_transport_migration(self, cursor):
        return transport_migration(await self.async_export(), cursor)
    async def async_get_identity(self):
        self.identity_calls += 1
        return {"installation_id": "faiq-install-runtime"}
    async def async_export(self):
        self.export_calls += 1
        return {
            "schema_version": 10,
            "freshairiq_version": "0.25.1.19",
            "exported_at": "2026-09-16T23:00:00+00:00",
            "field_test": {
                "anonymous_installation_id": "faiq-install-runtime",
                "runtime_environment": {"home_assistant_version": "2026.9.2"},
                "observation": {"record_count": 1},
                "freshairiq_version_history": [],
                "home_assistant_version_history": [],
                "known_clients": [],
            },
            "test_dossier": {
                "record_count": 1,
                "configuration": {"rooms": [{"key": "living", "name": "Private Room"}]},
                "forecast_validation": {},
                "forecast_backtest": {},
            },
            "records": [{"rooms": [{"key": "living", "name": "Private Room"}]}],
        }


class _Response:
    def __init__(self, status, body=None, headers=None):
        self.status = status; self.body = body; self.headers = headers or {}
    async def json(self, content_type=None):
        if self.body is None:
            raise ValueError("no json body")
        return self.body


def _ack(endpoint, data, status):
    """The hub's chunk reply: in-order delivery completes the batch with its last chunk."""
    if not endpoint.endswith("/v1/diagnostics/chunks") or not 200 <= status < 300 or not data:
        return _Response(status)
    import gzip
    chunk = json.loads(gzip.decompress(data).decode())
    last = chunk["chunk_index"] + 1 == chunk["chunk_count"]
    return _Response(status, {"accepted": True, "batch_id": chunk["batch_id"], "chunk_id": chunk["chunk_id"],
                              "received_chunks": chunk["chunk_index"] + 1, "chunk_count": chunk["chunk_count"],
                              "complete": last, "status": "queued" if last else "receiving"})


def _slot_reply(start, minutes=0, slot_id="slot-runtime-0001"):
    upload_at = start + timedelta(minutes=minutes)
    return {"slot_id": slot_id, "upload_at": upload_at.isoformat(), "valid_until": (upload_at + timedelta(minutes=30)).isoformat()}


class _PostContext:
    def __init__(self, response): self.response = response
    async def __aenter__(self): return self.response
    async def __aexit__(self, exc_type, exc, tb): return False


class _Session:
    def __init__(self, status=204): self.status = status; self.calls = []
    def post(self, endpoint, *, data, headers, timeout):
        self.calls.append({"endpoint": endpoint, "data": data, "headers": headers, "timeout": timeout})
        if endpoint.endswith("/v1/diagnostics/slot"):  # 0.26.7.3: the hub releases the upload at once
            return _PostContext(_Response(200, _slot_reply(datetime(2026, 9, 16, 23, 0, tzinfo=timezone.utc))))
        if endpoint.endswith("/v1/diagnostics/schedule"):  # a hub without daily assignments: the local daily time
            return _PostContext(_Response(404))
        return _PostContext(_ack(endpoint, data, self.status))


class _Hass:
    def __init__(self, status=204):
        self.session = _Session(status)
        self.stored = None
        self.tracked = None
        self.unsubscribed = False
        self.load_raises = False
        self.save_raises = False
    def async_create_task(self, coro):
        return asyncio.create_task(coro)


def test_off_and_unconfigured_modes_never_prepare_or_send_payload():
    async def run():
        hass = _Hass(); recorder = _Recorder()
        off = FreshAirIQDiagnosticsClient(hass, _Entry({"diagnostics_reporting_mode": "off"}), recorder, endpoint="https://hub.example")
        assert await off.async_maybe_upload(force=True) is False
        assert off.status["state"] == "disabled"
        assert recorder.identity_calls == recorder.export_calls == 0
        assert hass.session.calls == []

        pending = FreshAirIQDiagnosticsClient(hass, _Entry({"diagnostics_reporting_mode": "daily"}), recorder, endpoint="")
        assert await pending.async_maybe_upload(force=True) is False
        assert pending.status["state"] == "hub_unconfigured"
        assert recorder.identity_calls == recorder.export_calls == 0
    asyncio.run(run())


def test_successful_force_upload_is_gzipped_minimised_and_persisted():
    async def run():
        hass = _Hass(); recorder = _Recorder(); entry = _Entry({
            "diagnostics_reporting_mode": "daily",
            "diagnostics_include_client_context": False,
        })
        client = FreshAirIQDiagnosticsClient(hass, entry, recorder, endpoint="https://hub.example")
        assert await client.async_maybe_upload(force=True) is True
        assert recorder.identity_calls == 1 and recorder.export_calls == 1
        assert len(hass.session.calls) == 2
        enroll_call, call = hass.session.calls
        assert enroll_call["endpoint"] == "https://hub.example/v1/enroll"
        enroll_body = json.loads(enroll_call["data"].decode())
        assert enroll_body["anonymous_installation_id"] == "faiq-install-runtime"
        assert enroll_body["upload_schema_version"] == 2
        assert enroll_body["freshairiq_version"] == CURRENT_RELEASE_VERSION
        assert len(enroll_body["client_token"]) >= 32
        assert call["endpoint"] == "https://hub.example/v1/diagnostics/chunks"
        assert call["headers"]["Authorization"] == f"Bearer {enroll_body['client_token']}"
        assert call["headers"]["Content-Encoding"] == "gzip"
        assert call["headers"]["User-Agent"] == f"FreshAirIQ/{CURRENT_RELEASE_VERSION}"
        import gzip
        body = json.loads(gzip.decompress(call["data"]).decode())
        text = json.dumps(body)
        assert "Private Room" not in text
        assert '"living"' not in text
        assert body["anonymous_installation_id"] == "faiq-install-runtime"
        assert client.status["state"] == "sent"
        assert client.status["consecutive_failures"] == 0
        assert hass.stored["last_success_at"]
        assert hass.stored["hub_enrolled"] is True
        assert hass.stored["client_token"] == enroll_body["client_token"]
        assert "client_token" not in client.status
        assert hass.stored["last_payload_sha256"] == body["content_sha256"]
    asyncio.run(run())


def test_http_failure_enters_backoff_without_raising():
    async def run():
        hass = _Hass(status=503); recorder = _Recorder(); entry = _Entry({"diagnostics_reporting_mode": "daily"})
        client = FreshAirIQDiagnosticsClient(hass, entry, recorder, endpoint="https://hub.example")
        assert await client.async_maybe_upload(force=True) is False
        assert client.status["state"] == "error"
        assert client.status["consecutive_failures"] == 1
        assert client.status["last_status_code"] == 503
        assert client.status["last_error_type"] == "RuntimeError"
        assert client.status["next_retry_at"]
        # A normal retry inside the backoff window does not hit the recorder/server.
        first_exports = recorder.export_calls
        assert await client.async_maybe_upload(force=False) is False
        assert client.status["state"] == "backoff"
        assert recorder.export_calls == first_exports
    asyncio.run(run())


def test_corrupt_state_and_storage_failures_are_non_fatal_and_lifecycle_is_idempotent():
    async def run():
        hass = _Hass(); hass.load_raises = True; hass.save_raises = True
        recorder = _Recorder(); entry = _Entry({"diagnostics_reporting_mode": "off"})
        client = FreshAirIQDiagnosticsClient(hass, entry, recorder, endpoint="")
        client._state["consecutive_failures"] = "corrupt"
        assert client.status["consecutive_failures"] == 0
        await client.async_start()
        await client.async_start()
        await asyncio.sleep(0)
        assert hass.tracked is not None
        await client.async_stop()
        assert hass.unsubscribed is True
        assert client.status["state"] == "stopped"
    asyncio.run(run())


def test_identity_failure_and_health_provider_failure_fail_closed():
    class BadRecorder(_Recorder):
        async def async_get_identity(self):
            return {"installation_id": None}
    async def run():
        hass = _Hass(); entry = _Entry({"diagnostics_reporting_mode": "errors"})
        client = FreshAirIQDiagnosticsClient(hass, entry, BadRecorder(), endpoint="https://hub.example", health_provider=lambda: (_ for _ in ()).throw(RuntimeError("health")))
        assert await client.async_maybe_upload(force=True) is False
        assert client.status["state"] == "identity_unavailable"
        assert client._health() == {}
    asyncio.run(run())



def test_chunk_progress_is_persisted_and_retry_completes_the_same_batch():
    class LargeRecorder(_Recorder):
        async def async_export(self):
            base = await super().async_export()
            base["records"] = [
                {
                    "timestamp": f"2026-09-16T{index:02d}:00:00+00:00",
                    "rooms": [{"key": "living", "name": "Private Room"}],
                    "blob": "x" * 1200,
                }
                for index in range(10)
            ]
            base["field_test"]["observation"]["record_count"] = 10
            base["test_dossier"]["record_count"] = 10
            return base

    class SequenceSession:
        def __init__(self, statuses):
            self.statuses = list(statuses)
            self.calls = []
        def post(self, endpoint, *, data, headers, timeout):
            status = self.statuses.pop(0) if self.statuses else 204
            self.calls.append({"endpoint": endpoint, "data": data, "headers": headers, "timeout": timeout})
            return _PostContext(_ack(endpoint, data, status))

    async def run():
        import gzip

        hass = _Hass(); recorder = LargeRecorder(); entry = _Entry({"diagnostics_reporting_mode": "daily"})
        hass.session = SequenceSession([204, 204, 503])
        client = FreshAirIQDiagnosticsClient(
            hass, entry, recorder, endpoint="https://hub.example", max_chunk_bytes=7500
        )
        assert await client.async_maybe_upload(force=True) is False
        assert len(hass.session.calls) == 3
        assert hass.session.calls[0]["endpoint"] == "https://hub.example/v1/enroll"
        accepted = json.loads(gzip.decompress(hass.session.calls[1]["data"]).decode())
        failed = json.loads(gzip.decompress(hass.session.calls[2]["data"]).decode())
        assert accepted["records"]
        assert failed["records"]
        # 0.26.7.3: the cursor moves only with a complete batch; the confirmed chunk count is kept.
        assert hass.stored.get("last_record_cursor") is None
        assert hass.stored["open_batch"]["acked"] == 1 and hass.stored["open_batch"]["batch_id"] == accepted["batch_id"]
        assert hass.stored.get("last_success_at") is None
        accepted_ids = set(accepted["record_ids"])

        # Clear backoff only for the deterministic retry test; a normal runtime
        # retry would wait for the stored backoff deadline.
        client._state["next_retry_at"] = None
        hass.session = SequenceSession([204] * 20)
        assert await client.async_maybe_upload(force=True) is True
        retry_bodies = [json.loads(gzip.decompress(call["data"]).decode()) for call in hass.session.calls]
        retry_ids = {record_id for body in retry_bodies for record_id in body["record_ids"]}
        assert accepted_ids.isdisjoint(retry_ids)
        assert len(accepted_ids) + len(retry_ids) == 10
        assert {body["batch_id"] for body in retry_bodies} == {accepted["batch_id"]}
        assert client.status["last_batch_record_count"] == 10
        assert client.status["last_batch_chunk_count"] == len(retry_bodies) + 1
        assert client.status["last_record_cursor"] == retry_bodies[-1]["cursor_after"]
        for body, call in zip(retry_bodies, hass.session.calls):
            assert call["headers"]["Idempotency-Key"] == body["chunk_id"]
            assert call["headers"]["X-FreshAirIQ-Batch-ID"] == body["batch_id"]
            assert call["headers"]["X-FreshAirIQ-Chunk-ID"] == body["chunk_id"]

        # Re-exporting unchanged history after the cursor was acknowledged sends
        # only a metadata snapshot, not the same diagnostic records again.
        hass.session = SequenceSession([204])
        assert await client.async_maybe_upload(force=True) is True
        body = json.loads(gzip.decompress(hass.session.calls[0]["data"]).decode())
        assert body["records"] == []
        assert body["incremental"] is True
    asyncio.run(run())


def test_cpu_heavy_transport_work_uses_home_assistant_executor_when_available():
    class ExecutorHass(_Hass):
        def __init__(self):
            super().__init__()
            self.executor_calls = 0
        async def async_add_executor_job(self, target, *args):
            self.executor_calls += 1
            return await asyncio.to_thread(target, *args)

    async def run():
        hass = ExecutorHass()
        recorder = _Recorder()
        client = FreshAirIQDiagnosticsClient(
            hass,
            _Entry({"diagnostics_reporting_mode": "daily"}),
            recorder,
            endpoint="https://hub.example",
        )
        assert await client.async_maybe_upload(force=True) is True
        # At least one executor job for privacy/chunk preparation and one for
        # JSON+gzip encoding. Network I/O itself remains asynchronous.
        assert hass.executor_calls >= 2

    asyncio.run(run())


def test_first_daily_opt_in_syncs_immediately_but_errors_mode_without_problem_waits():
    async def run():
        daily_hass = _Hass(); daily_recorder = _Recorder()
        daily = FreshAirIQDiagnosticsClient(
            daily_hass,
            _Entry({"diagnostics_reporting_mode": "daily"}),
            daily_recorder,
            endpoint="https://hub.example",
        )
        # a hub without daily assignments (404): no daily send without a stored assignment, no local fallback time
        assert await daily.async_maybe_upload(force=False) is False
        assert daily.status["state"] == "schedule_pending" and daily_recorder.export_calls == 0
        assert [call["endpoint"] for call in daily_hass.session.calls] == [
            "https://hub.example/v1/enroll",
            "https://hub.example/v1/diagnostics/schedule",
        ]
        assert "upload_request_id" not in daily_hass.stored and "daily_schedule" not in daily_hass.stored
        assert await daily.async_maybe_upload(force=False) is False and len(daily_hass.session.calls) == 2  # an hour later

        errors_hass = _Hass(); errors_recorder = _Recorder()
        errors = FreshAirIQDiagnosticsClient(
            errors_hass,
            _Entry({"diagnostics_reporting_mode": "errors"}),
            errors_recorder,
            endpoint="https://hub.example",
        )
        assert await errors.async_maybe_upload(force=False) is False
        assert errors.status["state"] == "waiting"
        assert errors_recorder.export_calls == 0
        assert errors_hass.session.calls == []

    asyncio.run(run())


def test_401_reenrolls_with_same_persisted_token_and_retries_once():
    class SequenceSession:
        def __init__(self):
            self.statuses = [204, 401, 204, 204]
            self.calls = []
        def post(self, endpoint, *, data, headers, timeout):
            status = self.statuses.pop(0)
            self.calls.append({"endpoint": endpoint, "data": data, "headers": headers, "timeout": timeout})
            return _PostContext(_ack(endpoint, data, status))

    async def run():
        hass = _Hass(); hass.session = SequenceSession()
        client = FreshAirIQDiagnosticsClient(
            hass,
            _Entry({"diagnostics_reporting_mode": "daily"}),
            _Recorder(),
            endpoint="https://hub.example",
        )
        assert await client.async_maybe_upload(force=True) is True
        assert [call["endpoint"] for call in hass.session.calls] == [
            "https://hub.example/v1/enroll",
            "https://hub.example/v1/diagnostics/chunks",
            "https://hub.example/v1/enroll",
            "https://hub.example/v1/diagnostics/chunks",
        ]
        first_enroll = json.loads(hass.session.calls[0]["data"].decode())
        second_enroll = json.loads(hass.session.calls[2]["data"].decode())
        assert first_enroll["client_token"] == second_enroll["client_token"]
        bearer = f"Bearer {first_enroll['client_token']}"
        assert hass.session.calls[1]["headers"]["Authorization"] == bearer
        assert hass.session.calls[3]["headers"]["Authorization"] == bearer
        assert client.status["hub_enrolled"] is True

    asyncio.run(run())



# 0.26.7.3: the hub assigns the upload slot; outages are retried hourly.
class _Clock:
    def __init__(self, start): self.value = start
    def now(self): return self.value


class _HubSession:
    """Scripted hub: ``slot`` answers the slot endpoint (callable or reply), ``chunk`` the chunk uploads.

    ``schedule`` answers the daily assignment (``None``: a hub before 0.3.3.99, 404), ``status`` the
    batch status query (``None``: 404).
    """
    def __init__(self, slot=None, chunk=204, schedule=None, status=None):
        self.slot = slot; self.chunk = chunk; self.calls = []; self.down = False
        self.schedule = schedule; self.status = status
    def get(self, endpoint, *, params=None, headers=None, timeout=None):
        self.calls.append({"endpoint": endpoint, "data": None, "json": params, "headers": headers or {}})
        if self.down:
            raise telemetry.ClientError("hub unreachable")
        reply = self.status(params) if callable(self.status) else self.status
        return _PostContext(_Response(404) if reply is None else _Response(200, reply))
    def post(self, endpoint, *, data=None, json=None, headers=None, timeout=None):
        self.calls.append({"endpoint": endpoint, "data": data, "json": json, "headers": headers or {}})
        if self.down:
            raise telemetry.ClientError("hub unreachable")
        if endpoint.endswith("/v1/diagnostics/schedule"):
            reply = self.schedule() if callable(self.schedule) else self.schedule
            return _PostContext(reply if isinstance(reply, _Response) else _Response(404) if reply is None else _Response(200, reply))
        if endpoint.endswith("/v1/diagnostics/slot"):
            reply = self.slot() if callable(self.slot) else self.slot
            return _PostContext(reply if isinstance(reply, _Response) else _Response(200, reply))
        if endpoint.endswith("/v1/diagnostics/chunks"):
            reply = self.chunk() if callable(self.chunk) else self.chunk
            return _PostContext(reply if isinstance(reply, _Response) else _ack(endpoint, data, reply))
        if endpoint.endswith("/v1/feedback"):
            return _PostContext(_Response(200, {"accepted": True, "feedback_id": "FAIQ-FB-1"}))
        return _PostContext(_Response(204))
    def endpoints(self):
        return [call["endpoint"].rsplit("/", 1)[-1] for call in self.calls]


def _schedule(at, schedule_id="sched-runtime-0001"):
    """The hub's daily assignment with its next time at ``at`` (a whole UTC minute)."""
    at = at.astimezone(timezone.utc)
    return {"schedule_id": schedule_id, "daily_minute_utc": at.hour * 60 + at.minute, "next_upload_at": at.isoformat()}


def _client(monkeypatch, start, session, *, options=None, stored=None, batch=None, recorder=None):
    clock = _Clock(start)
    for module in (telemetry, telemetry_reports):
        monkeypatch.setattr(module, "dt_util", clock)
    hass = _Hass(); hass.session = session; hass.stored = stored; hass.batch_stored = batch
    entry = _Entry({"diagnostics_reporting_mode": "daily", **(options or {})})
    client = FreshAirIQDiagnosticsClient(hass, entry, recorder or _Recorder(), endpoint="https://hub.example")
    # A fresh client already holds the hub's daily assignment, due at the start of the test.
    client._state = dict(stored or {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "daily_schedule": _schedule(start)})
    return client, clock, hass


START = datetime(2026, 11, 26, 3, 0, tzinfo=timezone.utc)


def test_automatic_upload_waits_for_a_later_slot_and_exports_only_once_released(monkeypatch):
    async def run():
        session = _HubSession(slot=_slot_reply(START, minutes=90, slot_id="slot-later-01"))
        client, clock, hass = _client(monkeypatch, START, session)
        client._started = True
        assert await client.async_maybe_upload() is False
        assert client.status["state"] == "slot_reserved"
        assert client.recorder.export_calls == 0 and "chunks" not in session.endpoints()
        assert client.status["next_upload_slot"] == (START + timedelta(minutes=90)).isoformat()
        assert client.status["next_scheduled_upload"] == client.status["next_upload_slot"]
        await client._async_arm_slot_timer()
        assert TRACKED_POINTS[-1] == START + timedelta(minutes=90)
        clock.value = START + timedelta(minutes=45)
        assert await client.async_maybe_upload() is False and session.endpoints().count("slot") == 1  # valid slot kept
        clock.value = START + timedelta(minutes=90)
        assert await client.async_maybe_upload() is True
        assert client.recorder.export_calls == 1
        assert session.calls[-1]["headers"]["X-FreshAirIQ-Slot-ID"] == "slot-later-01"
        assert session.endpoints().count("slot") == 1
        assert client.status["upload_pending"] is False and client.status["next_upload_slot"] is None
    asyncio.run(run())


def test_three_failed_attempts_drop_the_package_silently_also_across_a_restart(monkeypatch):
    async def run():
        session = _HubSession(slot=_slot_reply(START))
        session.down = True
        client, clock, hass = _client(monkeypatch, START, session)
        client._state.update({"hub_enrolled": True, "client_token": "t" * 48, "last_success_at": (START - timedelta(days=2)).isoformat()})
        assert await client.async_maybe_upload() is False  # first attempt
        assert client.status["consecutive_failures"] == 1
        assert client.status["next_retry_at"] == (START + timedelta(hours=1)).isoformat()
        request_id = client._state["upload_request_id"]
        clock.value = START + timedelta(minutes=59, seconds=59)
        assert await client.async_maybe_upload() is False and client.status["state"] == "backoff"
        clock.value = START + timedelta(hours=1)
        assert await client.async_maybe_upload() is False  # first retry
        assert client.status["consecutive_failures"] == 2
        assert client.status["next_retry_at"] == (START + timedelta(hours=2)).isoformat()
        # Home Assistant restarts: the stored state keeps the same package and its retry time.
        restarted, clock, hass = _client(monkeypatch, START + timedelta(hours=1, minutes=30), session, stored=dict(hass.stored))
        restarted._started = True
        assert await restarted.async_maybe_upload() is False and restarted.status["state"] == "backoff"
        await restarted._async_arm_slot_timer()
        assert TRACKED_POINTS[-1] == START + timedelta(hours=2)
        clock.value = START + timedelta(hours=2)
        assert await restarted.async_maybe_upload() is False  # second retry, third failed attempt
        assert session.endpoints().count("slot") == 3
        for key in ("upload_request_id", "upload_slot", "open_batch", "next_retry_at"):
            assert key not in hass.stored
        assert hass.stored["upload_settled_at"] == clock.value.isoformat()
        assert hass.stored["last_success_at"] == (START - timedelta(days=2)).isoformat()
        assert restarted.status["consecutive_failures"] == 0 and restarted.status["last_error_type"] is None
        assert restarted.status["state"] == "waiting" and restarted.status["next_retry_at"] is None
        # No fourth attempt for the same package, also not after another restart.
        session.down = False
        session.slot = lambda: {**_slot_reply(START), "immediate": True}
        settled = START + timedelta(hours=2)
        regular = START + timedelta(days=1)  # the same assigned minute on the next day
        assert hass.stored["daily_schedule"]["next_upload_at"] == regular.isoformat()
        again, clock, hass = _client(monkeypatch, settled + timedelta(seconds=1), session, stored=dict(hass.stored))
        for moment in (settled + timedelta(seconds=1), min(settled + timedelta(hours=1), regular - timedelta(seconds=1)), regular - timedelta(seconds=1)):
            clock.value = moment
            assert await again.async_maybe_upload() is False and again.status["state"] == "waiting"
        assert session.endpoints().count("slot") == 3
        # The next regular send starts with a new package.
        clock.value = regular
        assert await again.async_maybe_upload() is True
        assert again._state.get("last_success_at") == clock.value.isoformat()
        assert json.loads([c for c in session.calls if c["endpoint"].endswith("/slot")][-1]["data"].decode())["request_id"] != request_id
    asyncio.run(run())


def test_retry_deadlines_are_sixty_real_minutes_across_the_dst_change(monkeypatch):
    from zoneinfo import ZoneInfo

    async def run():
        berlin = ZoneInfo("Europe/Berlin")
        start = datetime(2026, 10, 25, 2, 30, tzinfo=berlin)  # CEST, the hour before the clocks go back
        session = _HubSession(slot=_slot_reply(START))
        session.down = True
        client, clock, hass = _client(monkeypatch, start, session)
        client._state.update({"hub_enrolled": True, "client_token": "t" * 48, "last_success_at": (start - timedelta(days=2)).isoformat()})
        assert await client.async_maybe_upload() is False
        retry = datetime.fromisoformat(client.status["next_retry_at"])
        assert retry.utcoffset() == timedelta(0) and retry - start == timedelta(hours=1)
        clock.value = datetime(2026, 10, 25, 2, 29, fold=1, tzinfo=berlin)  # CET: 59 real minutes later
        assert await client.async_maybe_upload() is False and client.status["state"] == "backoff"
        clock.value = datetime(2026, 10, 25, 2, 30, fold=1, tzinfo=berlin)  # CET: 60 real minutes later
        assert await client.async_maybe_upload() is False and client.status["consecutive_failures"] == 2
        spring = datetime(2026, 3, 29, 1, 30, tzinfo=berlin)  # the clocks go forward at 02:00
        clock.value = spring
        client._state["next_retry_at"] = None
        assert await client.async_maybe_upload() is False  # third failed attempt: dropped
        assert client.status["consecutive_failures"] == 0 and "upload_request_id" not in hass.stored
        session.down = False
        session.slot = lambda: {**_slot_reply(START), "immediate": True}
        state = {**client._state, "last_success_at": (spring - timedelta(days=2)).isoformat(),
                 "daily_schedule": _schedule(spring)}  # Home Assistant starts at the assigned time on that day
        state.pop("upload_settled_at")
        client, clock, hass = _client(monkeypatch, spring, session, stored=state)
        session.down = True
        assert await client.async_maybe_upload() is False
        assert datetime.fromisoformat(client.status["next_retry_at"]) == datetime(2026, 3, 29, 3, 30, tzinfo=berlin)
    asyncio.run(run())


class _TenRecords(_Recorder):
    async def async_export(self):
        base = await super().async_export()
        base["records"] = [{"timestamp": f"2026-11-26T0{i}:00:00+00:00", "rooms": [], "blob": "x" * 1200} for i in range(10)]
        return base


class _StatefulHub(_HubSession):
    """Idempotent receive like the Diagnostics Hub: chunks by batch, a batch with all chunks is analysed once."""
    def __init__(self):
        super().__init__(slot=lambda: {**_slot_reply(START), "immediate": True})
        self.batches = {}; self.analysed = []; self.fail_from = None
    def forget(self):
        """A restored hub database: chunks of unfinished batches are gone."""
        done = {batch for batch, _ in self.analysed}
        self.batches = {batch: chunks for batch, chunks in self.batches.items() if batch in done}
    def post(self, endpoint, *, data=None, json=None, headers=None, timeout=None):
        if not endpoint.endswith("/chunks"):
            return super().post(endpoint, data=data, json=json, headers=headers, timeout=timeout)
        import gzip
        self.calls.append({"endpoint": endpoint, "data": data, "json": None, "headers": headers or {}})
        body = __import__("json").loads(gzip.decompress(data).decode())
        if self.fail_from is not None and body["chunk_index"] >= self.fail_from:
            return _PostContext(_Response(503))
        chunks = self.batches.setdefault(body["batch_id"], {})
        duplicate = body["chunk_id"] in chunks
        chunks.setdefault(body["chunk_id"], body)
        complete = len(chunks) == body["chunk_count"]
        if complete and body["batch_id"] not in [b for b, _ in self.analysed]:
            self.analysed.append((body["batch_id"], [r for c in sorted(chunks.values(), key=lambda c: c["chunk_index"]) for r in c["record_ids"]]))
        return _PostContext(_Response(200, {"accepted": True, "duplicate": duplicate, "batch_id": body["batch_id"],
                                            "received_chunks": len(chunks), "chunk_count": body["chunk_count"], "complete": complete}))


def test_interrupted_batch_after_chunk_one_and_a_restart_reaches_the_hub_completely_once(monkeypatch):
    async def run():
        hub = _StatefulHub(); hub.fail_from = 1
        client, clock, hass = _client(monkeypatch, START, hub, recorder=_TenRecords())
        client.max_chunk_bytes = 7500
        assert await client.async_maybe_upload() is False
        opened = hass.stored["open_batch"]
        assert opened["acked"] == 1 and len(opened["chunk_ids"]) > 2 and hass.batch_stored["batch_id"] == opened["batch_id"]
        assert hass.stored.get("last_record_cursor") is None and hass.stored.get("last_success_at") is None
        # Restart: a new client with the stored state and batch completes the same batch.
        hub.fail_from = None
        restarted, clock, hass2 = _client(monkeypatch, START + timedelta(hours=1), hub, stored=dict(hass.stored),
                                          batch=dict(hass.batch_stored), recorder=_TenRecords())
        restarted.max_chunk_bytes = 7500
        assert await restarted.async_maybe_upload() is True
        assert restarted.recorder.export_calls == 0  # the stored batch is sent, not a new export
        assert len(hub.analysed) == 1 and hub.analysed[0][0] == opened["batch_id"]
        assert len(hub.analysed[0][1]) == 10 and len(set(hub.analysed[0][1])) == 10
        assert hass2.batch_stored is None and "open_batch" not in hass2.stored
        assert hass2.stored["last_record_cursor"] and restarted.status["last_batch_record_count"] == 10
    asyncio.run(run())


def test_a_restored_hub_gets_the_missing_chunks_again_before_anything_counts_as_sent(monkeypatch):
    async def run():
        hub = _StatefulHub(); hub.fail_from = 2
        client, clock, hass = _client(monkeypatch, START, hub, recorder=_TenRecords())
        client.max_chunk_bytes = 7500
        assert await client.async_maybe_upload() is False
        assert hass.stored["open_batch"]["acked"] == 2
        hub.forget(); hub.fail_from = None  # the hub lost the two confirmed chunks
        clock.value = START + timedelta(hours=1)
        posted = len(hub.calls)
        assert await client.async_maybe_upload() is True
        bodies = [__import__("json").loads(__import__("gzip").decompress(c["data"]).decode()) for c in hub.calls[posted:] if c["endpoint"].endswith("/chunks")]
        count = bodies[0]["chunk_count"]
        indexes = [b["chunk_index"] for b in bodies]
        assert indexes == list(range(2, count)) + list(range(count))  # the rest, then the stored batch again
        assert {b["chunk_id"] for b in bodies} == set(hass.stored.get("open_batch", {}).get("chunk_ids", [])) or len({b["batch_id"] for b in bodies}) == 1
        assert len(hub.analysed) == 1 and sorted(hub.analysed[0][1]) == sorted(set(hub.analysed[0][1])) and len(hub.analysed[0][1]) == 10
        assert hass.stored["last_success_at"] == clock.value.isoformat() and hass.stored["last_record_cursor"]
        # A hub that never reports the batch complete: no success, no cursor, a failed attempt.
        never = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True}, chunk=lambda: _Response(200, {"complete": False}))
        other, clock, hass3 = _client(monkeypatch, START, never, recorder=_TenRecords())
        assert await other.async_maybe_upload() is False
        assert other.status["last_error_type"] == "RuntimeError" and other.status["consecutive_failures"] == 1
        assert hass3.stored.get("last_record_cursor") is None and hass3.stored.get("last_success_at") is None
    asyncio.run(run())


def test_a_crash_after_storing_success_before_removing_the_batch_file_sends_nothing_twice(monkeypatch):
    async def run():
        hub = _StatefulHub()
        client, clock, hass = _client(monkeypatch, START, hub, recorder=_TenRecords())
        client.max_chunk_bytes = 7500

        async def crash():
            raise asyncio.CancelledError()
        client._batch_store.async_remove = crash
        with pytest.raises(asyncio.CancelledError):
            await client.async_maybe_upload()
        assert hass.stored["last_success_at"] == START.isoformat() and hass.stored["last_record_cursor"]
        assert "open_batch" not in hass.stored and hass.batch_stored is not None  # only a stale file is left
        posted = len(hub.calls)
        restarted, clock, hass2 = _client(monkeypatch, START + timedelta(minutes=5), hub, stored=dict(hass.stored),
                                          batch=dict(hass.batch_stored), recorder=_TenRecords())
        assert await restarted.async_maybe_upload() is False and len(hub.calls) == posted
        assert len(hub.analysed) == 1 and len(hub.analysed[0][1]) == 10
        # The next regular send (the assigned minute on the next day) is a new package behind the cursor, not the stale file.
        clock.value = START + timedelta(days=1)
        assert await restarted.async_maybe_upload() is True
        assert len(hub.analysed) == 2 and hub.analysed[1][0] != hub.analysed[0][0] and hub.analysed[1][1] == []
    asyncio.run(run())


def test_a_lost_or_foreign_batch_file_asks_the_hub_and_never_builds_a_new_batch_while_unclear(monkeypatch):
    async def run():
        session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True}, schedule=_hub_schedule(START + timedelta(days=3)))
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "upload_request_id": "auto-old",
                  "open_batch": {"batch_id": "batch-old", "chunk_ids": ["chunk-a"], "acked": 1}}
        client, clock, hass = _client(monkeypatch, START, session, stored=stored, batch={"batch_id": "batch-other", "chunks": []})
        # No answer about the stored batch (a hub without the status route): a failed attempt, no new batch.
        assert await client.async_maybe_upload() is False and client.recorder.export_calls == 0
        assert "chunks" not in session.endpoints() and client.status["consecutive_failures"] == 1
        assert hass.stored["open_batch"]["batch_id"] == "batch-old" and session.calls[-1]["json"] == {"batch_id": "batch-old"}
        # The hub reports that it has no such batch: only then is a package built from these records.
        session.status = {"installation": "authenticated", "batch": None}
        clock.value = START + timedelta(hours=1)
        assert await client.async_maybe_upload() is True and client.recorder.export_calls == 1
        clock.value = START
        hass.load_raises = True
        client._state["open_batch"] = {"batch_id": "batch-x", "chunk_ids": [], "acked": 0}
        client._open_upload = None
        assert await client._async_load_open_batch(client._state["open_batch"]) is None
        hass.load_raises = False
        hass.batch_stored = {"batch_id": "batch-x", "chunks": [{"chunk_id": "chunk-other"}]}
        assert await client._async_load_open_batch(client._state["open_batch"]) is None
        hass.save_raises = True  # without a stored attempt nothing is sent: a restart could not count it
        client._state.pop("open_batch")
        clock.value = START + timedelta(days=3)
        sent = [e for e in session.endpoints() if e in ("slot", "chunks")]
        assert await client.async_maybe_upload() is False  # (asking a hub for the daily assignment is no send)
        assert [e for e in session.endpoints() if e in ("slot", "chunks")] == sent
        assert client.status["state"] == "store_failed" and "upload_attempt" not in client._state
        hass.save_raises = False
        assert await client.async_maybe_upload() is True
    asyncio.run(run())


def test_a_lost_package_file_of_a_batch_the_hub_has_completely_takes_over_the_stored_cursor(monkeypatch):
    async def run():
        cursor = {"timestamp": "2026-11-26T02:00:00+00:00", "record_id": "rec-last"}
        session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True},
                              status=lambda params: {"batch": {"batch_id": params["batch_id"], "status": "queued", "complete": True}})
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                  "upload_request_id": "auto-old", "daily_schedule": _schedule(START + timedelta(days=1)),
                  "open_batch": {"batch_id": "batch-old", "chunk_ids": ["chunk-a", "chunk-b"], "acked": 2, "cursor_after": cursor}}
        client, clock, hass = _client(monkeypatch, START, session, stored=stored)
        assert await client.async_maybe_upload() is True and client.status["state"] == "sent"
        assert client.recorder.export_calls == 0 and "chunks" not in session.endpoints()
        assert hass.stored["last_record_cursor"] == cursor and "open_batch" not in hass.stored
        assert hass.stored["last_success_at"] == START.isoformat() and "upload_request_id" not in hass.stored
        # the same answer, but the cursor cannot be stored: not reported as sent; the restart asks again
        hass.stored = dict(stored); hass.save_raises = True
        client2, clock, hass2 = _client(monkeypatch, START, session, stored=dict(stored))
        hass2.save_raises = True
        assert await client2._async_settle_lost_package(START, None) is False and client2.status["state"] == "store_failed"
    asyncio.run(run())


def test_no_chunk_goes_out_before_package_and_state_are_stored_and_a_restart_sends_once(monkeypatch):
    class PickyStore(_Store):
        """``hass.batch_down``: the package file cannot be written; ``hass.refuse(value)``: this state write fails."""
        async def async_save(self, value):
            if self.attribute == "batch_stored" and getattr(self.hass, "batch_down", False):
                raise OSError("disk full")
            if self.attribute == "stored" and getattr(self.hass, "refuse", lambda _value: False)(value):
                raise OSError("disk full")
            await super().async_save(value)
    async def run():
        monkeypatch.setattr(telemetry, "Store", PickyStore)
        hub = _StatefulHub()
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                  "last_success_at": (START - timedelta(days=1)).isoformat(), "daily_schedule": _schedule(START)}
        client, clock, hass = _client(monkeypatch, START, hub, stored=dict(stored), recorder=_TenRecords())
        client.max_chunk_bytes = 7500
        hass.batch_down = True  # the package cannot be stored: nothing goes out, a failed attempt
        assert await client.async_maybe_upload() is False
        assert "chunks" not in hub.endpoints() and client.status["consecutive_failures"] == 1
        assert "open_batch" not in hass.stored and hass.batch_stored is None
        hass.batch_down = False
        hass.refuse = lambda value: "open_batch" in value  # the package is stored, its batch ID in the state is not
        clock.value = START + timedelta(hours=1)
        assert await client.async_maybe_upload() is False
        assert "chunks" not in hub.endpoints() and "open_batch" not in hass.stored
        # Restart: the stored state names no package, so a package is built and sent exactly once.
        hass.refuse = lambda value: False
        fresh, clock, hass = _client(monkeypatch, START + timedelta(hours=2), hub, stored=dict(hass.stored), recorder=_TenRecords())
        fresh.max_chunk_bytes = 7500
        assert await fresh.async_maybe_upload() is True and len(hub.analysed) == 1
        # Next day: every chunk is confirmed, but the final cursor cannot be stored; a restart sends nothing twice.
        recorder = _TenRecords()
        client, clock, hass = _client(monkeypatch, START, _StatefulHub(), stored=dict(stored), recorder=recorder)
        hub = client.hass.session
        client.max_chunk_bytes = 7500
        hass.refuse = lambda value: bool(value.get("last_record_cursor"))
        assert await client.async_maybe_upload() is False and client.status["state"] == "store_failed"
        assert len(hub.analysed) == 1 and hass.stored["open_batch"]["batch_id"] == hub.analysed[0][0]
        hass.refuse = lambda value: False
        restarted, clock, hass2 = _client(monkeypatch, START + timedelta(minutes=5), hub, stored=dict(hass.stored),
                                          batch=dict(hass.batch_stored), recorder=_TenRecords())
        restarted.max_chunk_bytes = 7500
        assert await restarted.async_maybe_upload() is False and restarted.status["state"] == "backoff"
        clock.value = datetime.fromisoformat(hass2.stored["next_retry_at"])
        assert await restarted.async_maybe_upload() is True
        assert len(hub.analysed) == 1 and hass2.stored["last_record_cursor"] and "open_batch" not in hass2.stored
        # ...and without the package file the hub's answer about the stored batch takes over its cursor.
        hub.status = lambda params: {"batch": {"batch_id": params["batch_id"], "complete": params["batch_id"] in [b for b, _ in hub.analysed]}}
        lost, clock, hass3 = _client(monkeypatch, START + timedelta(minutes=5), hub, stored=dict(hass.stored), recorder=_TenRecords())
        await lost._async_settle_unconfirmed_attempt(clock.value)
        clock.value = datetime.fromisoformat(hass3.stored["next_retry_at"])
        assert await lost.async_maybe_upload() is True and lost.recorder.export_calls == 0
        assert len(hub.analysed) == 1 and hass3.stored["last_record_cursor"] == hass.stored["open_batch"]["cursor_after"]
    asyncio.run(run())


def test_hub_accepts_but_the_local_write_fails_then_a_restart_resumes_the_same_batch_once(monkeypatch):
    async def run():
        hub = _StatefulHub()
        client, clock, hass = _client(monkeypatch, START, hub, recorder=_TenRecords())
        client.max_chunk_bytes = 7500
        accept = hub.post

        def post(endpoint, **kwargs):
            reply = accept(endpoint, **kwargs)
            if hub.analysed:
                hass.save_raises = True  # the hub confirmed the batch, the local disk is full
            return reply
        hub.post = post
        assert await client.async_maybe_upload() is False and client.status["state"] == "store_failed"
        batch_id = hass.stored["open_batch"]["batch_id"]
        assert hass.batch_stored["batch_id"] == batch_id  # the batch file stays for the resume
        assert hass.stored.get("last_success_at") is None and hass.stored.get("last_record_cursor") is None
        assert len(hub.analysed) == 1
        # Home Assistant restarts with working storage: the same batch is resumed, not exported again.
        hass.save_raises = False
        restarted, clock, hass2 = _client(monkeypatch, START + timedelta(minutes=10), hub, stored=dict(hass.stored),
                                          batch=dict(hass.batch_stored), recorder=_TenRecords())
        restarted.max_chunk_bytes = 7500
        hub.post = accept
        assert await restarted.async_maybe_upload() is False  # the unconfirmed attempt counts, no second send yet
        assert hass2.stored["open_batch"]["batch_id"] == batch_id and "upload_attempt" not in hass2.stored
        clock.value = datetime.fromisoformat(restarted.status["next_retry_at"])
        assert await restarted.async_maybe_upload() is True and restarted.recorder.export_calls == 0
        sent = [__import__("json").loads(__import__("gzip").decompress(c["data"]).decode())["batch_id"]
                for c in hub.calls if c["endpoint"].endswith("/chunks")]
        assert set(sent) == {batch_id} and len(hub.analysed) == 1 and len(hub.analysed[0][1]) == 10
        assert hass2.batch_stored is None and "open_batch" not in hass2.stored and hass2.stored["last_record_cursor"]
    asyncio.run(run())


def test_a_batch_file_that_cannot_be_removed_stays_behind_without_an_error(monkeypatch):
    async def run():
        hub = _StatefulHub()
        client, clock, hass = _client(monkeypatch, START, hub, recorder=_TenRecords())
        client.max_chunk_bytes = 7500

        async def read_only():
            raise OSError("read-only storage")
        client._batch_store.async_remove = read_only
        assert await client.async_maybe_upload() is True and client.status["state"] == "sent"
        assert "open_batch" not in hass.stored and hass.stored["last_record_cursor"]
        assert hass.batch_stored is not None and len(hub.analysed) == 1  # a stale file no state points to
    asyncio.run(run())


def test_the_attempt_is_stored_before_sending_but_waiting_for_a_slot_is_no_attempt(monkeypatch):
    async def run():
        seen = []
        hass_ref = {}

        def slot():
            seen.append(dict((hass_ref["hass"].stored or {}).get("upload_attempt") or {}))
            return _slot_reply(START, minutes=30, slot_id="slot-wait-01") if len(seen) == 1 else {**_slot_reply(START), "immediate": True}
        session = _HubSession(slot=slot)
        client, clock, hass = _client(monkeypatch, START, session)
        hass_ref["hass"] = hass
        assert await client.async_maybe_upload() is False and client.status["state"] == "slot_reserved"
        assert seen[0]["number"] == 1 and "upload_attempt" not in hass.stored
        clock.value = START + timedelta(minutes=10)
        assert await client.async_maybe_upload() is False and len(seen) == 1  # waiting: no request, no attempt
        assert "upload_attempt" not in hass.stored and client.status["consecutive_failures"] == 0
        clock.value = START + timedelta(minutes=30)
        assert await client.async_maybe_upload() is True
        assert "upload_attempt" not in hass.stored and client.status["consecutive_failures"] == 0
    asyncio.run(run())


def test_a_failed_save_of_the_drop_and_a_restart_never_lead_to_a_fourth_attempt(monkeypatch):
    async def run():
        session = _HubSession(slot=_slot_reply(START))
        session.down = True
        client, clock, hass = _client(monkeypatch, START, session)
        client._state.update({"hub_enrolled": True, "client_token": "t" * 48, "last_success_at": (START - timedelta(days=2)).isoformat()})
        for hours in (0, 1):
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        assert client.status["consecutive_failures"] == 2 and hass.stored["upload_request_id"]
        save = client._store.async_save

        async def fail_after_the_marker(value):
            if "upload_attempt" not in value:
                raise OSError("broken storage")
            await save(value)
        client._store.async_save = fail_after_the_marker
        clock.value = START + timedelta(hours=2)
        assert await client.async_maybe_upload() is False  # third failed attempt, the drop cannot be saved
        assert session.endpoints().count("slot") == 3
        assert hass.stored["upload_attempt"]["number"] == 3 and hass.stored["upload_request_id"]
        # Restart with working storage: the drop is finished without another send.
        restarted, clock, hass = _client(monkeypatch, START + timedelta(hours=2, minutes=5), session, stored=dict(hass.stored))
        session.down = False
        session.slot = lambda: {**_slot_reply(START), "immediate": True}
        assert await restarted.async_maybe_upload() is False and session.endpoints().count("slot") == 3
        for key in ("upload_request_id", "upload_slot", "open_batch", "next_retry_at", "upload_attempt"):
            assert key not in hass.stored
        assert hass.stored["upload_settled_at"] and restarted.status["consecutive_failures"] == 0
        assert restarted.status["last_error_type"] is None  # silently, no message
        regular = START + timedelta(days=1)  # the assigned minute stays for the next day
        assert hass.stored["daily_schedule"]["next_upload_at"] == regular.isoformat()
        clock.value = regular - timedelta(seconds=1)
        assert await restarted.async_maybe_upload() is False and session.endpoints().count("slot") == 3
        clock.value = regular
        assert await restarted.async_maybe_upload() is True  # the next regular daily send stays
    asyncio.run(run())


def test_retry_at_the_october_change_is_due_at_0230_cet_not_0245_cest(monkeypatch):
    from zoneinfo import ZoneInfo

    async def run():
        berlin = ZoneInfo("Europe/Berlin")
        for failed, early, due in (
            (datetime(2026, 10, 25, 2, 30, tzinfo=berlin), datetime(2026, 10, 25, 2, 45, tzinfo=berlin),
             datetime(2026, 10, 25, 2, 30, fold=1, tzinfo=berlin)),
            (datetime(2026, 3, 29, 1, 30, tzinfo=berlin), datetime(2026, 3, 29, 3, 29, tzinfo=berlin),
             datetime(2026, 3, 29, 3, 30, tzinfo=berlin)),
        ):
            TRACKED_POINTS.clear()
            session = _HubSession(slot=_slot_reply(START))
            session.down = True
            client, clock, hass = _client(monkeypatch, failed, session)
            client._started = True
            client._state.update({"hub_enrolled": True, "client_token": "t" * 48,
                                  "last_success_at": (failed - timedelta(days=2)).isoformat()})
            assert await client.async_maybe_upload() is False and session.endpoints().count("slot") == 1
            await client._async_arm_slot_timer()
            # aware datetimes in a repeated hour never compare equal across zones: compare instants
            assert TRACKED_POINTS[-1].astimezone(timezone.utc) == due.astimezone(timezone.utc)
            assert TRACKED_POINTS[-1] - failed == timedelta(hours=1)
            clock.value = early
            assert await client.async_maybe_upload() is False and session.endpoints().count("slot") == 1
            assert client.status["state"] == "backoff"
            clock.value = due
            assert await client.async_maybe_upload() is False and session.endpoints().count("slot") == 2
            assert client.status["consecutive_failures"] == 2
    asyncio.run(run())


def test_a_reserved_slot_survives_a_restart_and_no_body_goes_out_before_it(monkeypatch):
    async def run():
        session = _HubSession(slot=_slot_reply(START, minutes=2, slot_id="slot-minute-03"))
        client, clock, hass = _client(monkeypatch, START, session)
        assert await client.async_maybe_upload() is False and client.status["state"] == "slot_reserved"
        restarted, clock, hass2 = _client(monkeypatch, START + timedelta(seconds=30), session, stored=dict(hass.stored))
        restarted._started = True
        assert await restarted.async_maybe_upload() is False and restarted.status["state"] == "slot_reserved"
        await restarted._async_arm_slot_timer()
        assert TRACKED_POINTS[-1] == START + timedelta(minutes=2)
        assert "chunks" not in session.endpoints() and restarted.recorder.export_calls == 0
        assert session.endpoints().count("slot") == 1 and restarted.status["consecutive_failures"] == 0
        clock.value = START + timedelta(minutes=2)
        assert await restarted.async_maybe_upload() is True
        assert session.calls[-1]["headers"]["X-FreshAirIQ-Slot-ID"] == "slot-minute-03"
    asyncio.run(run())


def test_retry_after_and_a_busy_hub_are_planned_waiting_without_failures(monkeypatch):
    async def run():
        session = _HubSession(slot=_Response(429, None, {"Retry-After": "600"}))
        client, clock, hass = _client(monkeypatch, START, session)
        assert await client.async_maybe_upload() is False
        assert client.status["consecutive_failures"] == 0
        assert client.status["next_retry_at"] == (START + timedelta(seconds=600)).isoformat()
        clock.value = START + timedelta(seconds=600)
        session.slot = _slot_reply(clock.value)
        offer = _slot_reply(START, minutes=40, slot_id="slot-busy-02")
        session.chunk = _Response(429, {"error": "hub_busy", "slot": offer}, {"Retry-After": "1800"})
        assert await client.async_maybe_upload() is False
        assert client.status["consecutive_failures"] == 0 and client.status["state"] == "slot_reserved"
        assert client.status["next_upload_slot"] == offer["upload_at"]
        session.chunk = _Response(503)
        clock.value = START + timedelta(minutes=40)
        assert await client.async_maybe_upload() is False
        assert client.status["consecutive_failures"] == 1  # 503 without a time hint is an outage
        assert client.status["next_retry_at"] == (clock.value + timedelta(hours=1)).isoformat()
    asyncio.run(run())


def test_expired_slot_during_upload_completes_the_same_batch_with_a_new_slot(monkeypatch):
    class LargeRecorder(_Recorder):
        async def async_export(self):
            base = await super().async_export()
            base["records"] = [{"timestamp": f"2026-11-26T0{i}:00:00+00:00", "rooms": [], "blob": "x" * 1500} for i in range(6)]
            return base

    async def run():
        slots = iter([_slot_reply(START, slot_id="slot-first-01"), _slot_reply(START, slot_id="slot-second-1")])
        replies = iter([204, _Response(409, {"error": "slot_expired"})])
        session = _HubSession(slot=lambda: next(slots), chunk=lambda: next(replies, 204))
        client, clock, hass = _client(monkeypatch, START, session)
        client.recorder = LargeRecorder(); client.max_chunk_bytes = 7000
        assert await client.async_maybe_upload() is True
        import gzip
        chunks = [(c["headers"].get("X-FreshAirIQ-Slot-ID"), json.loads(gzip.decompress(c["data"]).decode()))
                  for c in session.calls if c["endpoint"].endswith("/chunks")]
        assert [slot for slot, _ in chunks[:2]] == ["slot-first-01", "slot-first-01"]
        assert {slot for slot, _ in chunks[2:]} == {"slot-second-1"}
        assert len({body["batch_id"] for _, body in chunks}) == 1
        sent_indexes = [body["chunk_index"] for _, body in chunks]
        assert sent_indexes[:2] == [0, 1] and sent_indexes[2:] == list(range(1, chunks[0][1]["chunk_count"]))
        assert client.recorder.export_calls == 1 and client.status["consecutive_failures"] == 0
    asyncio.run(run())


def test_hub_without_slots_still_receives_uploads(monkeypatch):
    async def run():
        session = _HubSession(slot=_Response(404))
        client, clock, hass = _client(monkeypatch, START, session)
        assert await client.async_maybe_upload() is True
        assert "X-FreshAirIQ-Slot-ID" not in session.calls[-1]["headers"]
    asyncio.run(run())


def test_revoked_consent_ends_the_automatic_but_feedback_stays_usable(monkeypatch):
    async def run():
        session = _HubSession(slot=_slot_reply(START, minutes=30))
        client, clock, hass = _client(monkeypatch, START, session)
        client._started = True
        client._state.update({"consecutive_failures": 4})
        assert await client.async_maybe_upload() is False and client._state.get("upload_slot")
        await client._async_arm_slot_timer()
        assert client._unsub_slot is not None
        client.entry.options["diagnostics_consent"] = "declined"
        calls = len(session.calls)
        assert await client.async_maybe_upload() is False
        assert client.status["state"] == "disabled" and len(session.calls) == calls
        assert client._unsub_slot is None
        for key in ("upload_slot", "upload_request_id", "next_retry_at", "open_batch"):
            assert key not in hass.stored
        assert hass.stored["consecutive_failures"] == 0
        clock.value = START + timedelta(days=2)
        assert await client.async_maybe_upload() is False and len(session.calls) == calls
        result = await client.async_submit_feedback("bug", "Fenster bleibt rot")
        assert result["accepted"] is True and session.calls[-1]["endpoint"].endswith("/v1/feedback")
    asyncio.run(run())


def test_consent_withdrawn_during_the_export_sends_no_further_chunk(monkeypatch):
    class Revoking(_Recorder):
        def __init__(self, entry):
            super().__init__(); self.entry = entry
        async def async_export(self):
            self.entry.options["diagnostics_consent"] = "declined"
            return await super().async_export()

    async def run():
        session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True})
        client, clock, hass = _client(monkeypatch, START, session)
        client.recorder = Revoking(client.entry)
        assert await client.async_maybe_upload() is False
        assert "chunks" not in session.endpoints()
        assert client.status["state"] == "disabled"
        assert "open_batch" not in hass.stored and hass.batch_stored is None and "upload_request_id" not in hass.stored
    asyncio.run(run())


def test_consent_withdrawn_before_the_retry_of_a_chunk_stops_the_send(monkeypatch):
    async def run():
        replies = iter([_Response(401)])
        session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True}, chunk=lambda: next(replies, 204))
        client, clock, hass = _client(monkeypatch, START, session)
        original = client._async_ensure_enrolled

        async def enroll_and_revoke(*args, force=False, **kwargs):
            token = await original(*args, force=force, **kwargs)
            if force:
                client.entry.options["diagnostics_consent"] = "declined"
            return token
        client._async_ensure_enrolled = enroll_and_revoke
        assert await client.async_maybe_upload() is False
        assert session.endpoints().count("chunks") == 1  # the retry after 401 is not sent
        assert client.status["state"] == "disabled" and "open_batch" not in hass.stored
        # A manual send is separate consent and still works.
        assert await client.async_maybe_upload(force=True, manual=True) is True
    asyncio.run(run())


def test_slot_request_errors_timer_edges_and_a_twice_lost_slot(monkeypatch):
    async def run():
        session = _HubSession(slot=_Response(401))
        client, clock, hass = _client(monkeypatch, START, session)
        assert await client.async_maybe_upload() is False
        assert hass.stored["hub_enrolled"] is False and client.status["consecutive_failures"] == 1
        assert client.status["next_retry_at"] == (START + timedelta(hours=1)).isoformat()
        assert client.status["last_error_type"] == "RuntimeError"
        # Broken JSON in a refusal is no hint; a slot lost twice ends this run without a failure.
        clock.value = START + timedelta(hours=1)
        session.slot = lambda: {**_slot_reply(clock.value), "immediate": True}
        broken = _Response(409, None)
        lost = iter([_Response(409, {"error": "slot_expired"}), broken])
        session.chunk = lambda: next(lost)
        assert await client.async_maybe_upload() is False
        assert client.status["state"] == "error" and client.status["consecutive_failures"] == 2
        lost = iter([_Response(409, {"error": "slot_expired"}), _Response(409, {"error": "slot_unknown"})])
        clock.value = START + timedelta(hours=2)
        assert await client.async_maybe_upload() is False  # the renewed slot is refused too: third failed attempt
        assert client.status["state"] == "waiting" and client.status["consecutive_failures"] == 0
        assert hass.stored["upload_settled_at"] == clock.value.isoformat()
        # Timer edges: no identity, nothing ahead, the same target twice.
        client._started = True
        client.entry.options["diagnostics_reporting_mode"] = "errors"
        client._state.pop("next_retry_at", None)
        client._state.pop("upload_slot", None)
        client._unsub_slot = lambda: None
        await client._async_arm_slot_timer()
        assert client._unsub_slot is None and client._next_check_at is None
        client._state["next_retry_at"] = (clock.value + timedelta(minutes=5)).isoformat()
        await client._async_arm_slot_timer()
        armed = client._unsub_slot
        await client._async_arm_slot_timer()
        assert client._unsub_slot is armed and TRACKED_POINTS.count(clock.value + timedelta(minutes=5)) == 1

        async def no_identity():
            return {}
        client.recorder.async_get_identity = no_identity
        await client._async_arm_slot_timer()

        async def broken_identity():
            raise OSError("store")
        client.recorder.async_get_identity = broken_identity
        await client._async_arm_slot_timer()
        assert client._unsub_slot is armed
    asyncio.run(run())


class _PrivateRecorder(_Recorder):
    """An export with room and floor labels, entity IDs and an exact device model."""
    async def async_export(self):
        base = await super().async_export()
        room = {"key": "kinderzimmer_lea", "name": "Kinderzimmer Lea", "floor": "Dachgeschoss Süd",
                "humidity_entity": "sensor.kinderzimmer_lea_luftfeuchte", "contacts": ["binary_sensor.fenster_lea_links"]}
        base["test_dossier"]["configuration"] = {"rooms": [room], "levels": ["Dachgeschoss Süd"]}
        base["field_test"]["known_clients"] = [{"current": {
            "platform_family": "android", "device_class": "phone", "companion_app": True, "browser_family": "chrome",
            "device_model": "SM-S928B", "device_name": "Pixel von Lea"}}]
        base["records"] = [{"timestamp": "2026-11-26T02:00:00+00:00", "rooms": [{
            "key": "kinderzimmer_lea", "name": "Kinderzimmer Lea", "floor": "Dachgeschoss Süd",
            "reason": "Kinderzimmer Lea: sensor.kinderzimmer_lea_luftfeuchte steigt", "humidity": 63.0}]}]
        return base


@pytest.mark.parametrize("client_context", [True, False])
def test_support_package_is_redacted_like_the_automatic_upload(monkeypatch, client_context):
    import gzip

    async def run():
        session = _HubSession()
        client, clock, hass = _client(monkeypatch, START, session, recorder=_PrivateRecorder(),
                                      options={"diagnostics_include_client_context": client_context})
        client._state.update({"hub_enrolled": True, "client_token": "t" * 48})
        result = await client.async_submit_support_diagnostics("Das Fenster bei Lea wird nie geschlossen gemeldet.")
        assert result["accepted"] is True and result["support_case_id"].startswith("support-")
        call = next(c for c in session.calls if c["endpoint"].endswith("/v1/support/diagnostics"))
        raw = gzip.decompress(call["data"]).decode()
        for private in ("Kinderzimmer Lea", "Dachgeschoss Süd", "sensor.kinderzimmer_lea_luftfeuchte",
                        "binary_sensor.fenster_lea_links", "SM-S928B", "Pixel von Lea"):
            assert private not in raw, private
        envelope = json.loads(raw)
        assert envelope["support_case_id"] == result["support_case_id"] == call["headers"]["Idempotency-Key"]
        assert envelope["user_message"] == "Das Fenster bei Lea wird nie geschlossen gemeldet."
        diagnostics = envelope["diagnostics"]
        assert diagnostics["transport_privacy"]["local_redaction_before_upload"] is True
        assert diagnostics["transport_privacy"]["client_context_included"] is client_context
        assert ("client_context" in diagnostics) is client_context
        if client_context:
            assert diagnostics["client_context"][0]["platform_family"] == "android"
        assert len(diagnostics["records"]) == 1 and diagnostics["records"][0]["rooms"][0]["humidity"] == 63.0
        assert hass.stored["support_last_case_id"] == result["support_case_id"]
        # The local export is not changed by the redaction.
        assert (await client.recorder.async_export())["records"][0]["rooms"][0]["name"] == "Kinderzimmer Lea"
        again = await client.async_submit_support_diagnostics("Noch einmal, bitte prüfen.")
        assert again["reason"] == "cooldown"
    asyncio.run(run())


# 0.26.7.3 (owner work order 2026-11-27): the hub's permanent daily time.

def _hub_schedule(at, schedule_id="sched-hub-000001"):
    return lambda: _schedule(at, schedule_id)


def test_daily_sends_wait_for_the_hubs_assignment_and_then_keep_its_minute(monkeypatch):
    async def run():
        assigned = START + timedelta(hours=11, minutes=37)
        session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True}, schedule=_hub_schedule(assigned))
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00"}
        client, clock, hass = _client(monkeypatch, START, session, stored=stored)
        client._started = True
        assert await client.async_maybe_upload() is False and client.status["state"] == "waiting"
        assert session.endpoints() == ["enroll", "schedule"] and client.recorder.export_calls == 0
        assert hass.stored["daily_schedule"] == {"schedule_id": "sched-hub-000001", "daily_minute_utc": 14 * 60 + 37,
                                                 "next_upload_at": assigned.isoformat()}
        await client._async_arm_slot_timer()
        assert TRACKED_POINTS[-1] == assigned and client.status["next_scheduled_upload"] == assigned.isoformat()
        assert client.status["daily_upload_time"] == "14:37"  # shown in Home Assistant's time (here UTC)
        clock.value = assigned - timedelta(seconds=1)
        assert await client.async_maybe_upload() is False and session.endpoints().count("slot") == 0
        clock.value = assigned
        assert await client.async_maybe_upload() is True
        slot_body = json.loads([c for c in session.calls if c["endpoint"].endswith("/slot")][-1]["data"].decode())
        assert slot_body["schedule_id"] == "sched-hub-000001"
        assert hass.stored["daily_schedule"]["next_upload_at"] == (assigned + timedelta(days=1)).isoformat()
        assert await client.async_maybe_upload() is False  # once per day
        # A restart keeps the assignment: the same minute on the next day, no new booking.
        restarted, clock, hass = _client(monkeypatch, assigned + timedelta(days=1), session, stored=dict(hass.stored))
        assert await restarted.async_maybe_upload() is True
        assert session.endpoints().count("schedule") == 1 and session.endpoints().count("enroll") == 1
        # Home Assistant was off over the next time: no send at the restart, the minute after that follows.
        later, clock, hass = _client(monkeypatch, assigned + timedelta(days=4, hours=3), session, stored=dict(hass.stored))
        later._started = True
        sent = session.endpoints().count("chunks")
        assert await later.async_maybe_upload() is False and session.endpoints().count("chunks") == sent
        assert hass.stored["daily_schedule"]["next_upload_at"] == (assigned + timedelta(days=5)).isoformat()
        await later._async_arm_slot_timer()
        assert TRACKED_POINTS[-1] == assigned + timedelta(days=5)
        clock.value = assigned + timedelta(days=5, minutes=2)
        assert await later.async_maybe_upload() is True
    asyncio.run(run())


def test_the_upgrade_moves_existing_0300_plans_to_the_hubs_assignment(monkeypatch):
    from zoneinfo import ZoneInfo

    async def run():
        berlin = ZoneInfo("Europe/Berlin")
        yesterday = datetime(2026, 11, 26, 3, 0, tzinfo=berlin)
        first_start = datetime(2026, 11, 27, 2, 50, tzinfo=berlin)
        old_slot = datetime(2026, 11, 27, 3, 0, tzinfo=berlin)
        plans = {
            # waiting for its old 03:00 slot – replaced by the assignment
            "waiting": {"upload_request_id": "auto-old-0300", "upload_slot": _slot_reply(old_slot, slot_id="slot-0300-a")},
            # nothing open yet – its old local daily time simply ends
            "idle": {},
            # a begun send: its package and retry counter go on
            "begun": {"upload_request_id": "auto-begun", "consecutive_failures": 1,
                      "next_retry_at": (first_start + timedelta(minutes=20)).isoformat(),
                      "open_batch": {"batch_id": "batch-begun", "chunk_ids": ["c-1"], "acked": 0}},
        }
        for name, extra in plans.items():
            TRACKED_POINTS.clear()
            session = _HubSession(slot=lambda: {**_slot_reply(old_slot), "immediate": True},
                                  schedule=_hub_schedule(datetime(2026, 11, 27, 9, 12, tzinfo=timezone.utc), f"sched-{name}-0001"),
                                  status={"installation": "authenticated", "batch": None})  # the begun batch never reached it
            session.down = True  # the hub cannot be reached at the first start after the update
            stored = {"diagnostics_first_seen_at": "2026-01-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                      "last_success_at": yesterday.isoformat(), "last_record_cursor": {"timestamp": "2026-11-26T02:00:00+00:00"}, **extra}
            options = {"diagnostics_include_client_context": False}
            client, clock, hass = _client(monkeypatch, first_start, session, stored=dict(stored), options=options)
            client._started = True
            assert await client.async_maybe_upload() is False
            if name != "begun":
                assert client.status["state"] == "schedule_pending"
                assert "upload_slot" not in hass.stored and "upload_request_id" not in hass.stored
                assert "daily_schedule" not in hass.stored
            await client._async_arm_slot_timer()
            assert all(point != old_slot for point in TRACKED_POINTS)  # the old daily timer is gone
            clock.value = old_slot
            assert await client.async_maybe_upload() is False
            assert [e for e in session.endpoints() if e in ("slot", "chunks")] == []  # nothing goes out at 03:00
            # The hub is back: without a restart the booking is asked again an hour after the failed one; the same
            # installation and token book once; the first send is no extra one.
            session.down = False
            clock.value = first_start + timedelta(minutes=59)
            if name != "begun":
                assert await client.async_maybe_upload() is False and session.endpoints().count("schedule") == 1  # the failed one
                assert TRACKED_POINTS[-1] == first_start + timedelta(hours=1)  # the timer for the next booking
            clock.value = first_start + timedelta(hours=1)
            result = await client.async_maybe_upload()
            if name == "begun":
                # the begun send went on as its second attempt (same request) and was delivered; then the booking
                assert result is True and "daily_schedule" not in hass.stored
                slot_bodies = [json.loads(c["data"].decode()) for c in session.calls if c["endpoint"].endswith("/slot")]
                assert slot_bodies[-1]["request_id"] == "auto-begun"
                clock.value = first_start + timedelta(hours=1, minutes=15)
                assert await client.async_maybe_upload() is False
            else:
                assert result is False
            schedule = hass.stored["daily_schedule"]
            assert schedule["schedule_id"] == f"sched-{name}-0001" and schedule["daily_minute_utc"] == 9 * 60 + 12
            assert session.endpoints().count("enroll") == 0 and hass.stored["client_token"] == "t" * 48
            # Today's 03:00 send is replaced by the hub's 09:12 UTC; the begun send was delivered at 03:50 today,
            # so its first send under the assignment is tomorrow (never two regular sends within 20 hours).
            first = datetime(2026, 11, 27 if name != "begun" else 28, 9, 12, tzinfo=timezone.utc)
            assert schedule["next_upload_at"] == first.isoformat()
            clock.value = first - timedelta(seconds=1)
            assert await client.async_maybe_upload() is False
            clock.value = first
            assert await client.async_maybe_upload() is True
            assert client.entry.options == {"diagnostics_consent": "granted", "diagnostics_reporting_mode": "daily", **options}
    asyncio.run(run())


def test_a_needed_registration_is_an_attempt_stored_before_it_goes_out(monkeypatch):
    async def run():
        session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True})
        session.down = True
        client, clock, hass = _client(monkeypatch, START, session)
        client._state["hub_enrolled"] = False
        seen = []
        post = session.post

        def watch(endpoint, **kwargs):
            seen.append((endpoint.rsplit("/", 1)[-1], dict((hass.stored or {}).get("upload_attempt") or {})))
            return post(endpoint, **kwargs)
        session.post = watch
        assert await client.async_maybe_upload() is False and client.status["consecutive_failures"] == 1
        assert seen[0][0] == "enroll" and seen[0][1]["number"] == 1  # stored before the registration went out
        clock.value = START + timedelta(hours=1)
        hass.save_raises = True  # without a stored attempt not even the registration goes out
        assert await client.async_maybe_upload() is False and len(seen) == 1
        hass.save_raises = False
        assert await client.async_maybe_upload() is False and client.status["consecutive_failures"] == 2
        # Home Assistant restarts during the third registration: it counts, nothing more is tried.
        clock.value = START + timedelta(hours=2)
        crashed = []

        def crash(endpoint, **kwargs):
            crashed.append(endpoint)
            raise asyncio.CancelledError()
        session.post = crash
        with pytest.raises(asyncio.CancelledError):
            await client.async_maybe_upload()
        assert hass.stored["upload_attempt"]["number"] == 3
        session.post = watch
        session.down = False
        restarted, clock, hass = _client(monkeypatch, START + timedelta(hours=2, minutes=5), session, stored=dict(hass.stored))
        assert await restarted.async_maybe_upload() is False
        assert "upload_request_id" not in hass.stored and hass.stored["upload_settled_at"]
        assert [name for name, _ in seen].count("enroll") == 2 and len(crashed) == 1  # three registrations in all
        assert "chunks" not in session.endpoints()
    asyncio.run(run())


class _LostReplyHub(_StatefulHub):
    """Takes every chunk, but the reply to the last one of a batch is lost."""
    def __init__(self):
        super().__init__()
        self.lose = True
    def post(self, endpoint, *, data=None, json=None, headers=None, timeout=None):
        reply = super().post(endpoint, data=data, json=json, headers=headers, timeout=timeout)
        if endpoint.endswith("/chunks") and self.lose and reply.response.body.get("complete"):
            raise telemetry.ClientError("reply lost")
        return reply


def test_an_unclear_last_attempt_asks_the_hub_for_the_exact_batch(monkeypatch):
    async def run():
        hub = _LostReplyHub()
        hub.status = lambda params: {"batch": {"batch_id": params["batch_id"], "status": "queued", "received_chunks": 2,
                                               "chunk_count": 2, "complete": params["batch_id"] in [b for b, _ in hub.analysed]}}
        client, clock, hass = _client(monkeypatch, START, hub, recorder=_TenRecords())
        client.max_chunk_bytes = 7500
        for hours in range(3):
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        # The hub had the complete batch: the cursor moves on, analysed exactly once, nothing is dropped.
        assert len(hub.analysed) == 1 and hass.stored["last_record_cursor"] and "dropped_record_cursor" not in hass.stored
        assert hass.stored["last_success_at"] == clock.value.isoformat() and "open_batch" not in hass.stored
        assert hass.batch_stored is None
        status_calls = [c for c in hub.calls if c["endpoint"].endswith("/v1/status")]
        assert status_calls[-1]["json"] == {"batch_id": hub.analysed[0][0]}
    asyncio.run(run())


def test_an_ended_package_is_neither_reported_as_sent_nor_given_up(monkeypatch):
    # 1.1.1: the third failed attempt ends the send; its records are delivered with the next regular send
    # (before, they were dropped and skipped for good).
    async def run():
        hub = _StatefulHub()
        hub.fail_from = 1  # the first chunk arrives, the rest fails; at the third attempt the hub is gone
        client, clock, hass = _client(monkeypatch, START, hub, recorder=_TenRecords())
        client.max_chunk_bytes = 7500
        for hours in range(3):
            clock.value = START + timedelta(hours=hours)
            hub.down = hours == 2
            assert await client.async_maybe_upload() is False
        hub.down = False
        assert "dropped_record_cursor" not in hass.stored and "upload_request_id" not in hass.stored
        assert hass.stored.get("last_record_cursor") is None and hass.stored.get("last_success_at") is None
        assert client.status["last_successful_upload"] is None and hub.analysed == []
        assert [c for c in hub.calls if c["endpoint"].endswith("/v1/status")]  # asked first, no clear answer
        kept = hass.stored["open_batch"]
        assert kept["acked"] == 1 and hass.batch_stored["batch_id"] == kept["batch_id"]
        assert hass.stored["transport_failed_cycles"] == 1 and client.status["consecutive_failures"] == 0
        # No fourth attempt within the same send.
        chunks = hub.endpoints().count("chunks")
        for hours in (3, 5, 20):
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        assert hub.endpoints().count("chunks") == chunks
        # The next regular send delivers every record of the ended one, once; nothing is reported twice.
        hub.fail_from = None
        clock.value = START + timedelta(days=1)
        assert await client.async_maybe_upload() is True
        assert len(hub.analysed) == 1 and hub.analysed[0][0] == kept["batch_id"]
        assert len(hub.analysed[0][1]) == 10 and len(set(hub.analysed[0][1])) == 10
        assert hass.stored["last_record_cursor"]["timestamp"] == "2026-11-26T09:00:00+00:00"
        assert "transport_failed_cycles" not in hass.stored and client.recorder.export_calls == 1
    asyncio.run(run())


def test_a_revoked_assignment_is_booked_again_without_counting_a_failure(monkeypatch):
    async def run():
        replies = iter([{"error": "schedule_revoked"}])

        def slot():
            reply = next(replies, None)
            return _Response(409, reply) if reply else {**_slot_reply(START), "immediate": True}
        booking = {"down": True}
        session = _HubSession(slot=slot, schedule=lambda: _Response(503) if booking["down"] else _schedule(START + timedelta(days=1), "sched-new-000001"))
        client, clock, hass = _client(monkeypatch, START, session)
        # the new assignment cannot be booked: the open send waits for one, sends nothing and counts no failure
        assert await client.async_maybe_upload() is False
        assert client.status["state"] == "schedule_pending" and client.status["consecutive_failures"] == 0
        assert "daily_schedule" not in hass.stored and hass.stored["upload_request_id"] and hass.stored["daily_schedule_revoked"] is True
        assert session.endpoints()[-2:] == ["slot", "schedule"] and "chunks" not in session.endpoints()
        booking["down"] = False
        assert await client.async_maybe_upload() is False  # asked again an hour after the failed booking
        clock.value = START + timedelta(hours=1)
        assert await client.async_maybe_upload() is True  # the open send goes on once a new assignment is stored
        assert hass.stored["daily_schedule"]["schedule_id"] == "sched-new-000001" and "daily_schedule_revoked" not in hass.stored
        slot_bodies = [json.loads(c["data"].decode()) for c in session.calls if c["endpoint"].endswith("/slot")]
        assert slot_bodies[-1]["schedule_id"] == "sched-new-000001"
        assert session.endpoints().index("schedule", session.endpoints().index("slot") + 2) < session.endpoints().index("chunks")
    asyncio.run(run())


def test_an_assignment_revoked_after_the_first_confirmed_chunk_is_booked_before_the_same_batch_goes_on(monkeypatch):
    async def run():
        hub = _StatefulHub()
        replies = iter([{**_slot_reply(START), "immediate": True}, _Response(409, {"error": "schedule_revoked"})])
        hub.slot = lambda: next(replies, None) or {**_slot_reply(START, slot_id="slot-runtime-0002"), "immediate": True}
        hub.schedule = lambda: _schedule(START + timedelta(days=1, minutes=7), "sched-new-000002")
        lost = iter([_Response(409, {"error": "slot_expired"})])
        real_post = hub.post

        def post(endpoint, **kwargs):
            if endpoint.endswith("/chunks") and len([c for c in hub.calls if c["endpoint"].endswith("/chunks")]) == 1:
                reply = next(lost, None)
                if reply is not None:
                    hub.calls.append({"endpoint": endpoint, "data": kwargs.get("data"), "json": None, "headers": kwargs.get("headers") or {}})
                    return _PostContext(reply)
            return real_post(endpoint, **kwargs)
        hub.post = post
        client, clock, hass = _client(monkeypatch, START, hub, recorder=_TenRecords())
        client.max_chunk_bytes = 7500
        assert await client.async_maybe_upload() is True
        order = hub.endpoints()
        revoked_at = [i for i, e in enumerate(order) if e == "slot"][1]
        assert order[revoked_at + 1] == "schedule" and order[revoked_at + 2] == "slot"  # booked first, then the slot
        assert "chunks" not in order[revoked_at:revoked_at + 3]
        slot_bodies = [json.loads(c["data"].decode()) for c in hub.calls if c["endpoint"].endswith("/slot")]
        assert slot_bodies[-1]["schedule_id"] == "sched-new-000002" and slot_bodies[-1]["batch_id"] == hub.analysed[0][0]
        assert len(hub.analysed) == 1 and len(hub.batches) == 1  # the same batch went on
        assert client.status["consecutive_failures"] == 0 and hass.stored["daily_schedule"]["schedule_id"] == "sched-new-000002"
    asyncio.run(run())


def test_the_onboarding_grace_gives_back_the_attempt_of_a_registration(monkeypatch):
    async def run():
        session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True})
        client, clock, hass = _client(monkeypatch, START, session, options={"diagnostics_reporting_mode": "weekly"},
                                      stored={"diagnostics_first_seen_at": (START - timedelta(minutes=10)).isoformat()})
        assert await client.async_maybe_upload() is False and client.status["state"] == "onboarding_grace"
        assert session.endpoints() == ["enroll"] and "upload_attempt" not in hass.stored
        assert client.status["consecutive_failures"] == 0
    asyncio.run(run())


def test_switching_off_ends_sends_and_retries_but_keeps_the_assignment(monkeypatch):
    async def run():
        session = _HubSession(slot=_slot_reply(START))
        session.down = True
        client, clock, hass = _client(monkeypatch, START, session)
        client._state.update({"hub_enrolled": True, "client_token": "t" * 48})
        assert await client.async_maybe_upload() is False and hass.stored["next_retry_at"]
        client.entry.options["diagnostics_reporting_mode"] = "off"
        clock.value = START + timedelta(hours=1)
        assert await client.async_maybe_upload() is False and client.status["state"] == "disabled"
        for key in ("upload_request_id", "next_retry_at", "upload_attempt"):
            assert key not in hass.stored
        assert hass.stored["daily_schedule"]["schedule_id"] == "sched-runtime-0001"
        assert client.status["daily_upload_time"] is None and client.status["next_scheduled_upload"] is None
    asyncio.run(run())


def test_a_failed_save_of_the_assignment_or_of_a_due_send_starts_nothing(monkeypatch):
    async def run():
        session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True}, schedule=_hub_schedule(START))
        client, clock, hass = _client(monkeypatch, START, session, stored={"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00",
                                                                           "client_token": "t" * 48, "hub_enrolled": True})
        hass.stored = None
        hass.save_raises = True
        assert await client.async_maybe_upload() is False and client.status["state"] == "store_failed"
        assert "daily_schedule" not in client._state and session.endpoints() == ["schedule"]
        hass.save_raises = False
        assert await client.async_maybe_upload() is True  # booked and stored: its time has come
        hass.save_raises = True
        tomorrow = START + timedelta(days=1)
        clock.value = tomorrow + timedelta(minutes=1)
        assert await client.async_maybe_upload() is False and client.status["state"] == "store_failed"
        assert "upload_request_id" not in client._state and client._state["daily_schedule"]["next_upload_at"] == tomorrow.isoformat()
        hass.save_raises = False
        assert await client.async_maybe_upload() is True
        # malformed or unreachable answers keep the daily send waiting
        for reply in ({"schedule_id": "x"}, _Response(500)):
            session.schedule = reply
            fresh, clock, hass = _client(monkeypatch, START, session, stored={"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00",
                                                                               "client_token": "t" * 48, "hub_enrolled": True})
            assert await fresh.async_maybe_upload() is False and fresh.status["state"] == "schedule_pending"
        session.schedule = _Response(401)
        fresh, clock, hass = _client(monkeypatch, START, session, stored={"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00",
                                                                           "client_token": "t" * 48, "hub_enrolled": True})
        assert await fresh.async_maybe_upload() is False and fresh._state["hub_enrolled"] is False
    asyncio.run(run())


def test_a_hub_without_the_daily_route_keeps_daily_sends_waiting_and_is_asked_again(monkeypatch):
    async def run():
        assigned = START + timedelta(hours=3, minutes=7)
        for status in (404, 405):
            TRACKED_POINTS.clear()
            session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True}, schedule=_Response(status))
            stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True}
            client, clock, hass = _client(monkeypatch, START, session, stored=stored)
            client._started = True
            assert await client.async_maybe_upload() is False and client.status["state"] == "schedule_pending"
            assert session.endpoints() == ["schedule"] and client.recorder.export_calls == 0
            assert "upload_request_id" not in client._state and client.status["daily_upload_time"] is None
            await client._async_arm_slot_timer()
            assert TRACKED_POINTS[-1] == START + timedelta(hours=1)  # no local daily time, the next booking
            clock.value = START + timedelta(minutes=59)
            assert await client.async_maybe_upload() is False and session.endpoints() == ["schedule"]
            # The route is back, without a restart of Home Assistant.
            session.schedule = _hub_schedule(assigned)
            clock.value = START + timedelta(hours=1)
            assert await client.async_maybe_upload() is False and session.endpoints() == ["schedule", "schedule"]
            assert client._state["daily_schedule"]["next_upload_at"] == assigned.isoformat()
            clock.value = assigned
            assert await client.async_maybe_upload() is True
            assert session.endpoints()[-2:] == ["slot", "chunks"]
    asyncio.run(run())


def test_a_daily_time_passed_before_a_restart_is_skipped_but_a_begun_send_goes_on(monkeypatch):
    async def run():
        slot_time = datetime(2026, 11, 26, 14, 35, tzinfo=timezone.utc)
        session = _HubSession(slot=lambda: {**_slot_reply(START), "immediate": True})
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                  "last_success_at": (slot_time - timedelta(days=1)).isoformat(), "daily_schedule": _schedule(slot_time)}
        # Home Assistant starts at 14:55, twenty minutes after today's time.
        client, clock, hass = _client(monkeypatch, slot_time + timedelta(minutes=20), session, stored=stored)
        client._started = True
        assert await client.async_maybe_upload() is False and client.status["state"] == "waiting"
        assert session.endpoints() == [] and "upload_request_id" not in hass.stored
        assert hass.stored["daily_schedule"]["next_upload_at"] == (slot_time + timedelta(days=1)).isoformat()
        await client._async_arm_slot_timer()
        assert TRACKED_POINTS[-1] == slot_time + timedelta(days=1)
        clock.value = slot_time + timedelta(days=1)
        assert await client.async_maybe_upload() is True  # the next regular send is the next day's
        # While Home Assistant runs, a check that comes a few minutes late still sends.
        clock.value = slot_time + timedelta(days=2, minutes=3)
        assert await client.async_maybe_upload() is True
        # A send begun before a restart goes on with its stored retry.
        session.down = True
        clock.value = slot_time + timedelta(days=3)
        assert await client.async_maybe_upload() is False and client.status["consecutive_failures"] == 1
        request_id, retry = hass.stored["upload_request_id"], datetime.fromisoformat(hass.stored["next_retry_at"])
        session.down = False
        restarted, clock, hass = _client(monkeypatch, slot_time + timedelta(days=3, minutes=20), session, stored=dict(hass.stored))
        assert await restarted.async_maybe_upload() is False and restarted.status["state"] == "backoff"
        clock.value = retry
        assert await restarted.async_maybe_upload() is True
        slot_bodies = [json.loads(c["data"].decode()) for c in session.calls if c["endpoint"].endswith("/slot")]
        assert slot_bodies[-1]["request_id"] == request_id
        assert hass.stored["daily_schedule"]["next_upload_at"] == (slot_time + timedelta(days=4)).isoformat()
    asyncio.run(run())


class _GrowingRecords(_Recorder):
    """Local records with their times; the list grows like the ventilation log."""
    def __init__(self, stamps):
        super().__init__(); self.stamps = list(stamps); self.fail = False
    async def async_export(self):
        base = await super().async_export()
        if self.fail:
            raise OSError("export broken")
        base["records"] = [{"timestamp": stamp.isoformat(), "rooms": [], "n": index} for index, stamp in enumerate(self.stamps)]
        return base


def test_three_failed_slot_requests_end_the_send_and_keep_every_record(monkeypatch):
    # 1.1.1: a send that never got a slot ends after its third attempt; no record boundary is kept apart,
    # all records - also those recorded before or during the failed send - reach the hub with the next one.
    async def run():
        recorder = _GrowingRecords([START - timedelta(hours=hours) for hours in (3, 2, 1)])
        hub = _StatefulHub()
        hub.slot = _Response(503)  # every slot request fails
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                  "last_success_at": (START - timedelta(days=1)).isoformat(), "daily_schedule": _schedule(START)}
        client, clock, hass = _client(monkeypatch, START, hub, stored=stored, recorder=recorder)
        for hours in range(3):
            clock.value = START + timedelta(hours=hours)
            if hours == 1:
                recorder.stamps.append(START + timedelta(minutes=30))  # recorded after the first attempt
            assert await client.async_maybe_upload() is False
        assert hub.endpoints().count("slot") == 3 and "chunks" not in hub.endpoints()
        assert recorder.export_calls == 0  # nothing is read for a send that never got a slot
        for key in ("dropped_record_cursor", "dropped_record_bound_at", "package_bound_at", "upload_request_id", "open_batch"):
            assert key not in hass.stored
        assert hass.stored.get("last_record_cursor") is None and hass.stored["last_success_at"] == (START - timedelta(days=1)).isoformat()
        assert hass.stored["transport_failed_cycles"] == 1 and len(recorder.stamps) == 4  # the local records stay
        # The next regular send has every record, the ones before the failed send included.
        hub.slot = lambda: {**_slot_reply(START), "immediate": True}
        clock.value = START + timedelta(days=1)
        assert await client.async_maybe_upload() is True
        assert len(hub.analysed) == 1 and len(hub.analysed[0][1]) == 4
        assert hass.stored["last_record_cursor"]["timestamp"] == (START + timedelta(minutes=30)).isoformat()
        # Another failed send; then the export fails: no chunk goes out and the cursor stays.
        hub.slot = _Response(503)
        bound = START + timedelta(days=2)
        for hours in range(3):
            clock.value = bound + timedelta(hours=hours)
            if hours == 1:
                recorder.stamps.append(bound - timedelta(minutes=10))  # recorded before the first attempt
            assert await client.async_maybe_upload() is False
        cursor = hass.stored["last_record_cursor"]
        recorder.stamps.append(bound + timedelta(hours=5))  # recorded after the ended send
        recorder.fail = True
        hub.slot = lambda: {**_slot_reply(START), "immediate": True}
        clock.value = START + timedelta(days=3)
        assert await client.async_maybe_upload() is False
        assert hub.endpoints().count("chunks") == 1 and hass.stored["last_record_cursor"] == cursor
        # The export works, but the new package cannot be stored with the state: nothing goes out.
        recorder.fail = False
        real_save = client._save_state

        async def refuse_package():
            return False if "open_batch" in client._state else await real_save()
        client._save_state = refuse_package
        clock.value = START + timedelta(days=3, hours=1)
        assert await client.async_maybe_upload() is False
        assert hub.endpoints().count("chunks") == 1 and "open_batch" not in hass.stored
        # After a restart both newer records reach the hub, once.
        restarted, clock, hass = _client(monkeypatch, START + timedelta(days=3, hours=2), hub, stored=dict(hass.stored), recorder=recorder)
        assert await restarted.async_maybe_upload() is True
        assert len(hub.analysed) == 2 and len(hub.analysed[1][1]) == 2
        sent = [__import__("json").loads(__import__("gzip").decompress(c["data"]).decode()) for c in hub.calls if c["endpoint"].endswith("/chunks")]
        stamps = [record["timestamp"] for chunk in sent[1:] for record in chunk["records"]]
        assert stamps == [(bound - timedelta(minutes=10)).isoformat(), (bound + timedelta(hours=5)).isoformat()]
        assert hass.stored["last_record_cursor"]["timestamp"] == (bound + timedelta(hours=5)).isoformat()
    asyncio.run(run())


def _keys(state, *names):
    return {name: state.get(name) for name in names}


def test_a_failed_read_of_the_store_never_overwrites_the_assignment_and_its_token(monkeypatch):
    async def run():
        slot_time = datetime(2026, 11, 26, 14, 35, tzinfo=timezone.utc)
        session = _HubSession(slot=lambda: {**_slot_reply(slot_time), "immediate": True}, schedule=_hub_schedule(slot_time, "sched-other-0001"))
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "k" * 48, "hub_enrolled": True,
                  "last_success_at": (slot_time - timedelta(days=1)).isoformat(), "last_activity_heartbeat_at": slot_time.isoformat(),
                  "daily_schedule": _schedule(slot_time, "sched-kept-0001")}
        client, clock, hass = _client(monkeypatch, slot_time - timedelta(minutes=30), session, stored=dict(stored))
        client._state = {}
        hass.load_raises = True  # the first read fails (I/O error), the store itself is intact
        await client.async_start()
        await asyncio.sleep(0); await asyncio.sleep(0)
        assert hass.stored == stored and session.calls == []
        assert client._state_unreadable is True
        with pytest.raises(RuntimeError, match="hub_credential_persistence_failed"):
            await client._async_client_token()  # no new credential and no registration from the incomplete state
        await client.async_stop()  # stopping (or a reload) writes nothing over the store
        reloaded = FreshAirIQDiagnosticsClient(hass, client.entry, client.recorder, endpoint="https://hub.example")
        await reloaded.async_start()
        await asyncio.sleep(0); await asyncio.sleep(0)
        await reloaded.async_stop()
        assert hass.stored == stored and session.calls == []
        # the read works again: the same time and token go on, nothing is booked or registered again
        hass.load_raises = False
        again = FreshAirIQDiagnosticsClient(hass, client.entry, client.recorder, endpoint="https://hub.example")
        hass.load_raises = True
        await again.async_start()
        await asyncio.sleep(0); await asyncio.sleep(0)
        hass.load_raises = False
        assert await again._async_periodic_check() is False  # the controlled retry reads the store
        assert again._state_unreadable is False and again._state["daily_schedule"] == stored["daily_schedule"]
        clock.value = slot_time
        assert await again.async_maybe_upload() is True
        assert "schedule" not in session.endpoints() and "enroll" not in session.endpoints()
        slot_call = next(c for c in session.calls if c["endpoint"].endswith("/slot"))
        assert json.loads(slot_call["data"].decode())["schedule_id"] == "sched-kept-0001"
        assert slot_call["headers"]["Authorization"] == "Bearer " + "k" * 48 and hass.stored["client_token"] == "k" * 48
        assert hass.stored["daily_schedule"]["next_upload_at"] == (slot_time + timedelta(days=1)).isoformat()
        await again.async_stop()
    asyncio.run(run())


def test_an_update_with_store_and_hub_database_keeps_the_assigned_minute(monkeypatch):
    async def run():
        slot_time = datetime(2026, 11, 26, 14, 35, tzinfo=timezone.utc)
        session = _HubSession(slot=lambda: {**_slot_reply(slot_time), "immediate": True}, schedule=_hub_schedule(slot_time + timedelta(hours=3), "sched-new-9999"))
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "u" * 48, "hub_enrolled": True,
                  "last_success_at": (slot_time - timedelta(days=1)).isoformat(), "last_activity_heartbeat_at": slot_time.isoformat(),
                  "daily_schedule": _schedule(slot_time, "sched-kept-0002")}
        # Home Assistant (with the updated FreshAirIQ) was off at 14:35 and starts at 15:10 with the existing store.
        client, clock, hass = _client(monkeypatch, slot_time + timedelta(minutes=35), session, stored=dict(stored))
        client._state = {}
        await client.async_start()
        await asyncio.sleep(0); await asyncio.sleep(0)
        assert session.endpoints() == [] and client._state["client_token"] == "u" * 48
        assert hass.stored["daily_schedule"]["schedule_id"] == "sched-kept-0002"
        assert hass.stored["daily_schedule"]["next_upload_at"] == (slot_time + timedelta(days=1)).isoformat()
        clock.value = slot_time + timedelta(days=1) - timedelta(seconds=1)
        assert await client.async_maybe_upload() is False and session.endpoints() == []  # nothing early
        clock.value = slot_time + timedelta(days=1)
        assert await client.async_maybe_upload() is True
        assert session.endpoints().count("schedule") == 0 and session.endpoints().count("enroll") == 0
        assert json.loads(next(c for c in session.calls if c["endpoint"].endswith("/slot"))["data"].decode())["schedule_id"] == "sched-kept-0002"
        await client.async_stop()
    asyncio.run(run())


@pytest.mark.parametrize("case", ["automatic_off", "no_assignment", "retry_waiting"])
def test_a_manual_support_send_goes_straight_to_the_support_route(monkeypatch, case):
    async def run():
        session = _HubSession()
        options = {"diagnostics_reporting_mode": "off"} if case == "automatic_off" else None
        state = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "s" * 48, "hub_enrolled": True}
        if case != "no_assignment":
            state["daily_schedule"] = _schedule(START + timedelta(hours=5))
        if case == "retry_waiting":
            state.update({"upload_request_id": "auto-open", "consecutive_failures": 1, "next_retry_at": (START + timedelta(minutes=40)).isoformat(),
                          "open_batch": {"batch_id": "batch-open", "chunk_ids": ["c-1"], "acked": 0}})
        client, clock, hass = _client(monkeypatch, START, session, options=options, stored=dict(state))
        names = ("daily_schedule", "upload_request_id", "consecutive_failures", "next_retry_at", "open_batch", "upload_slot")
        before = _keys(client._state, *names)
        result = await client.async_submit_support_diagnostics("Die Empfehlung passt seit gestern nicht.")
        assert result["accepted"] is True
        assert session.endpoints() == ["diagnostics"] and session.calls[0]["endpoint"] == "https://hub.example/v1/support/diagnostics"
        assert _keys(hass.stored, *names) == before
    asyncio.run(run())


def test_a_rebooking_that_cannot_be_stored_or_attempted_and_a_bound_without_records_wait(monkeypatch):
    async def run():
        session = _HubSession(slot=lambda: _Response(409, {"error": "schedule_revoked"}), schedule=_hub_schedule(START + timedelta(days=1)))
        client, clock, hass = _client(monkeypatch, START, session)
        client._state.update({"client_token": "r" * 48, "hub_enrolled": True, "upload_request_id": "auto-open"})
        timeout = telemetry.ClientTimeout(total=5)
        hass.save_raises = True  # the new assignment cannot be stored: no slot, the revocation stays
        assert await client._async_upload_slot(session, START, timeout) == (False, None)
        assert client._state["daily_schedule_revoked"] is True and "daily_schedule" not in client._state
        hass.save_raises = False

        async def no_attempt(_now):
            return False
        monkeypatch.setattr(client, "_async_begin_attempt", no_attempt)
        assert await client._async_upload_slot(session, START, timeout) == (False, None)
        assert session.endpoints().count("slot") == 2  # no further slot request without a stored attempt
    asyncio.run(run())
