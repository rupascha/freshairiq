"""1.1.1: the automatic send delivers every unconfirmed record, in bounded batches, without giving any up.

Runs the real client against a hub stand-in with the receive, status and
refusal contract of Diagnostics Hub 1.0.0 (the end-to-end check with the
unchanged hub code runs outside this suite).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import gzip
import json

from custom_components.freshairiq.diagnostic_backlog import TRANSPORT_MAX_BATCHES_PER_CYCLE
from tests.test_diagnostics_client_runtime_025022 import (  # noqa: F401 - the fixture sets the Home Assistant fakes
    START,
    _GrowingRecords,
    _PostContext,
    _Recorder,
    _Response,
    _StatefulHub,
    _client,
    _home_assistant,
    _schedule,
    _slot_reply,
    telemetry,
)


class _Hub(_StatefulHub):
    """The stand-in with the hub's batch status (``/v1/status``) and refusals."""

    def __init__(self):
        super().__init__()
        self.refuse = None  # callable(body) -> _Response or None
        self.lose_reply_of = set()  # chunk indexes whose reply is lost after the hub stored them
        self.removed = set()
        self.slot_requests = []

    def get(self, endpoint, *, params=None, headers=None, timeout=None):
        self.calls.append({"endpoint": endpoint, "data": None, "json": params, "headers": headers or {}})
        if self.down:
            raise telemetry.ClientError("hub unreachable")
        batch_id = (params or {}).get("batch_id")
        chunks = self.batches.get(batch_id)
        if chunks is None or batch_id in self.removed:
            return _PostContext(_Response(200, {"installation": "authenticated", "batch": None}))
        count = next(iter(chunks.values()))["chunk_count"]
        complete = len(chunks) == count
        return _PostContext(_Response(200, {"batch": {"batch_id": batch_id, "status": "queued" if complete else "receiving",
                                                      "received_chunks": len(chunks), "chunk_count": count, "complete": complete}}))

    def post(self, endpoint, *, data=None, json=None, headers=None, timeout=None):
        if endpoint.endswith("/slot"):
            self.slot_requests.append(__import__("json").loads((data or b"{}").decode()))
        if endpoint.endswith("/chunks") and not self.down:
            body = __import__("json").loads(gzip.decompress(data).decode())
            if self.refuse and (reply := self.refuse(body)) is not None:
                self.calls.append({"endpoint": endpoint, "data": data, "json": None, "headers": headers or {}})
                return _PostContext(reply)
            if body["batch_id"] in self.removed:
                self.removed.discard(body["batch_id"]); self.batches.pop(body["batch_id"], None)
            context = super().post(endpoint, data=data, json=json, headers=headers, timeout=timeout)
            last = body["chunk_index"] + 1 == body["chunk_count"] and "last" in self.lose_reply_of
            if body["chunk_index"] in self.lose_reply_of or last:
                self.lose_reply_of.discard("last" if last else body["chunk_index"])
                raise telemetry.ClientError("reply lost")
            return context
        return super().post(endpoint, data=data, json=json, headers=headers, timeout=timeout)

    def bodies(self):
        return [__import__("json").loads(gzip.decompress(c["data"]).decode()) for c in self.calls if c["endpoint"].endswith("/chunks")]

    def delivered(self):
        return [record_id for _batch, ids in self.analysed for record_id in ids]


class _Days(_GrowingRecords):
    """Records every 15 minutes; some close a session."""

    def __init__(self, first, count, *, every=timedelta(minutes=15), sessions=4, blob=200):
        super().__init__([first + every * index for index in range(count)])
        self.sessions = sessions; self.blob = blob

    async def async_export(self):
        base = await _Recorder.async_export(self)
        if self.fail:
            raise OSError("export broken")
        base["exported_at"] = f"2026-12-01T00:00:{self.export_calls % 60:02d}+00:00"  # every export is a new document
        base["records"] = [{"timestamp": stamp.isoformat(), "rooms": [], "n": index, "blob": "x" * self.blob,
                            **({"completed_sessions": [{"event_id": f"bath:{stamp.isoformat()}", "key": "bath"}]}
                               if self.sessions and index % self.sessions == 0 else {})}
                           for index, stamp in enumerate(self.stamps)]
        return base


def _ids(hub):
    return hub.delivered()


def _next_weekly(after, last):
    """The first moment from ``after`` on at which this installation's weekly send is due."""
    from custom_components.freshairiq.diagnostic_transport import upload_due
    moment = after
    while not upload_due("weekly", moment, "faiq-install-runtime", last_success_at=last):
        moment += timedelta(minutes=15)
    return moment


def test_daily_sends_over_seven_days_carry_only_new_unconfirmed_records(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(days=1), 96)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        for day in range(8):
            clock.value = START + timedelta(days=day)
            client._state["daily_schedule"] = _schedule(clock.value)
            assert await client.async_maybe_upload() is True
            if day < 7:
                recorder.stamps += [clock.value + timedelta(minutes=15 * i) for i in range(1, 97)]
        delivered = _ids(hub)
        assert len(hub.analysed) == 8 and len(delivered) == len(set(delivered)) == 96 * 8
        assert hass.stored["last_record_cursor"]["timestamp"] == recorder.stamps[-1].isoformat()
        assert all(len(ids) == 96 for _batch, ids in hub.analysed)
        meta = hub.bodies()[-1]["metadata"]["transport"]
        assert meta["completeness"]["backlog_complete_in_batch"] is True and meta["full_retained_history"] is True
        assert client.status["transport_completeness"]["unconfirmed_records"] == 96
    asyncio.run(run())


def test_a_backlog_larger_than_one_batch_follows_in_batches_of_the_same_send_each_with_its_own_slot(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(days=14), 14 * 96)
        recorder.transport_limits = {"max_records": 100}  # stands for the 24 MiB / 120000-record batch budget
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        assert await client.async_maybe_upload() is True
        assert len(hub.analysed) == 1 and hass.stored["upload_continuation"] == 1 and hass.stored["upload_request_id"]
        first = hub.bodies()[0]["metadata"]["transport"]
        assert first["full_retained_history"] is False and first["completeness"]["remaining_after_batch"] == 14 * 96 - 100
        assert first["completeness"]["oldest_unconfirmed_at"] == recorder.stamps[0].isoformat()
        sent = 1
        while hass.stored.get("upload_request_id"):
            clock.value += timedelta(minutes=15)
            assert await client.async_maybe_upload() is True
            sent += 1
        assert sent == TRANSPORT_MAX_BATCHES_PER_CYCLE  # the send stops after its batches; the rest follows next time
        assert len({request["request_id"] for request in hub.slot_requests}) == sent  # one slot per batch
        clock.value = START + timedelta(days=1)
        client._state["daily_schedule"] = _schedule(clock.value)
        while await client.async_maybe_upload():
            clock.value += timedelta(minutes=15)
            if not hass.stored.get("upload_request_id"):
                break
        delivered = _ids(hub)
        assert len(delivered) == len(set(delivered)) == 14 * 96  # oldest first, nothing lost, nothing twice
        assert hass.stored["last_record_cursor"]["timestamp"] == recorder.stamps[-1].isoformat()
        assert all(batch[1] for batch in hub.analysed)
    asyncio.run(run())


def test_a_weekly_send_with_a_failed_cycle_catches_up_fourteen_days(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(days=7), 7 * 96)
        recorder.transport_limits = {"max_records": 300}
        options = {"diagnostics_reporting_mode": "weekly"}
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                  "last_success_at": (START - timedelta(days=7)).isoformat()}
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder, options=options, stored=stored)
        due = _next_weekly(START, stored["last_success_at"])
        hub.down = True
        for hours in range(3):
            clock.value = due + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        assert hass.stored["transport_failed_cycles"] == 1 and "upload_request_id" not in hass.stored
        hub.down = False
        recorder.stamps += [recorder.stamps[-1] + timedelta(minutes=15 * i) for i in range(1, 7 * 96 + 1)]
        clock.value = _next_weekly(due + timedelta(hours=3), due.isoformat())
        assert clock.value - due >= timedelta(days=6)  # the user's weekly cadence stays
        assert client.status["configured_reporting_mode"] == "weekly"
        assert await client.async_maybe_upload() is True
        while hass.stored.get("upload_request_id"):
            clock.value += timedelta(minutes=15)
            assert await client.async_maybe_upload() is True
        delivered = _ids(hub)
        assert len(delivered) == len(set(delivered)) == 14 * 96 and "transport_failed_cycles" not in hass.stored
    asyncio.run(run())


def test_a_kept_batch_is_checked_with_the_hub_before_the_next_send(monkeypatch):
    async def run():
        hub = _Hub(); hub.fail_from = 1
        recorder = _Days(START - timedelta(hours=10), 40, blob=1200)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        client.max_chunk_bytes = 9000
        for hours in range(3):
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        kept = hass.stored["open_batch"]
        assert kept["acked"] == 1 and kept["cycle"] is not None
        # the hub removed the incomplete batch (abandoned upload retention): every chunk goes out again
        hub.fail_from = None; hub.removed.add(kept["batch_id"])
        clock.value = START + timedelta(days=1)
        client._state["daily_schedule"] = _schedule(clock.value)
        posted = len(hub.bodies())
        assert await client.async_maybe_upload() is True
        indexes = [body["chunk_index"] for body in hub.bodies()[posted:]]
        assert indexes[0] == 0 and len(hub.analysed) == 1 and len(hub.analysed[0][1]) == 40
        assert recorder.export_calls == 1  # the kept package, not a new one
    asyncio.run(run())


def test_a_kept_batch_the_hub_completed_counts_as_delivered_without_sending_again(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(hours=10), 40, blob=1200)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        client.max_chunk_bytes = 9000
        hub.lose_reply_of = {0, 1, 2, 3, 4, 5, 6, 7, 8}
        assert await client.async_maybe_upload() is False  # every reply lost: no confirmation
        hub.down = True
        for hours in (1, 2):
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        hub.down = False
        hub.lose_reply_of = set()
        # the first chunk arrived although its reply was lost; complete it at the hub (another send's retry)
        for body in hub.bodies():
            hub.batches.setdefault(body["batch_id"], {})
        kept = hass.stored["open_batch"]
        stored = hub.batches[kept["batch_id"]]
        total = len(kept["chunk_ids"])
        stored.update({f"c{i}": {"chunk_count": total} for i in range(total - len(stored))})
        clock.value = START + timedelta(days=1)
        client._state["daily_schedule"] = _schedule(clock.value)
        posted = len(hub.bodies())
        assert await client.async_maybe_upload() is True
        assert len(hub.bodies()) == posted  # complete at the hub: nothing is sent again
        assert hass.stored["last_record_cursor"] == kept["cursor_after"] and "open_batch" not in hass.stored
    asyncio.run(run())


def test_lost_reply_of_the_last_chunk_stores_the_batch_once(monkeypatch):
    async def run():
        hub = _Hub()
        client, clock, hass = _client(monkeypatch, START, hub, recorder=_Days(START - timedelta(hours=10), 40, blob=1200))
        client.max_chunk_bytes = 9000
        hub.lose_reply_of = {"last"}  # the hub stored every chunk, the reply of the last one is lost
        assert await client.async_maybe_upload() is False
        assert len(hub.analysed) == 1 and hass.stored.get("last_record_cursor") is None
        clock.value = START + timedelta(hours=1)
        assert await client.async_maybe_upload() is True  # the stored batch is completed, not stored again
        assert len(hub.analysed) == 1 and len(hub.delivered()) == len(set(hub.delivered())) == 40
        assert hass.stored["last_record_cursor"] and client.recorder.export_calls == 1
    asyncio.run(run())


def test_refused_records_are_held_back_once_and_reported_as_a_gap(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(hours=10), 40, blob=1200)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        client.max_chunk_bytes = 9000
        refused = {}

        def privacy(body):
            if body["chunk_index"] == 1 and not refused:
                refused.update(ids=set(body["record_ids"]))
            if refused and set(body["record_ids"]) & refused["ids"]:
                return _Response(422, {"error": "privacy_guard_rejected", "detail": "on-device redaction failed"})
            return None
        hub.refuse = privacy
        assert await client.async_maybe_upload() is False
        held = hass.stored["transport_suspects"]
        assert set(held["ids"]) == refused["ids"] and held["code"] == "privacy_guard_rejected" and "open_batch" not in hass.stored
        clock.value = START + timedelta(hours=1)
        assert await client.async_maybe_upload() is True  # built again without them; the later sessions arrive
        delivered = set(hub.delivered())
        assert not delivered & refused["ids"] and len(delivered) == 40 - len(refused["ids"])
        gap = [row for row in hass.stored["transport_gaps"] if row["cause"] == "server_rejected"][0]
        assert gap["records"] == len(refused["ids"]) and gap["code"] == "privacy_guard_rejected"
        assert "transport_suspects" not in hass.stored
        # the evidence goes with the next batch's completeness contract
        recorder.stamps.append(START + timedelta(hours=2))
        clock.value = START + timedelta(days=1)
        client._state["daily_schedule"] = _schedule(clock.value)
        assert await client.async_maybe_upload() is True
        gaps = hub.bodies()[-1]["metadata"]["transport"]["completeness"]["known_gaps"]
        assert any(row["cause"] == "server_rejected" for row in gaps)
    asyncio.run(run())


def test_a_refusal_that_is_no_record_problem_keeps_the_data(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(hours=10), 20, blob=1200)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        client.max_chunk_bytes = 9000
        hub.refuse = lambda body: _Response(422, {"error": "privacy_guard_rejected"})  # every chunk, also without the held records
        for hours in range(3):
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        assert hass.stored["transport_rejection_systemic"] is True and "transport_suspects" not in hass.stored
        assert "last_record_cursor" not in hass.stored  # nothing is given up
        hub.refuse = None
        clock.value = START + timedelta(days=1)
        client._state["daily_schedule"] = _schedule(clock.value)
        assert await client.async_maybe_upload() is True
        assert len(set(hub.delivered())) == 20 and "transport_rejection_systemic" not in hass.stored
        # an empty package refused: no record is held back
        hub.refuse = lambda body: _Response(413, {"error": "payload_too_large"})
        clock.value = START + timedelta(days=2)
        client._state["daily_schedule"] = _schedule(clock.value)
        assert await client.async_maybe_upload() is False
        assert hass.stored["transport_rejection_systemic"] is True
        # a batch conflict builds the batch again
        hub.refuse = lambda body: _Response(409, {"detail": "batch_metadata_conflict"}) if not hass.stored.get("conflicted") else None
        hass.stored["conflicted"] = False
        client._state.pop("transport_rejection_systemic")
        clock.value += timedelta(hours=1)
        assert await client.async_maybe_upload() is False and "open_batch" not in client._state
        assert "transport_suspects" not in client._state
    asyncio.run(run())


def test_dropped_boundaries_of_earlier_releases_are_delivered_after_the_update(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(hours=20), 80)
        records = (await recorder.async_export())["records"]
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                  "daily_schedule": _schedule(START),
                  "last_record_cursor": {"schema_version": 1, "timestamp": records[19]["timestamp"], "record_id": "confirmed"},
                  "dropped_record_cursor": {"schema_version": 1, "timestamp": records[49]["timestamp"], "record_id": "dropped"},
                  "upload_settled_at": (START - timedelta(hours=2)).isoformat(), "last_success_at": (START - timedelta(days=1)).isoformat()}
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder, stored=stored)
        client._migrate_transport_state()
        assert "dropped_record_cursor" not in client._state and client._state["transport_contract_version"] == 1
        assert await client.async_maybe_upload() is True
        stamps = [r["timestamp"] for body in hub.bodies() for r in body["records"]]
        # the records skipped before (20..49) are delivered; the cursor record itself is resent once at most
        assert stamps[0] <= records[20]["timestamp"] and records[49]["timestamp"] in stamps and stamps[-1] == records[-1]["timestamp"]
        gaps = hass.stored["transport_gaps"]
        assert gaps[0]["cause"] == "historical_cursor_gap" and gaps[0]["status"] == "resent"
    asyncio.run(run())


def test_a_mixed_history_gets_one_bounded_recovery_batch_before_the_regular_backlog(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(days=3), 3 * 96)
        records = (await recorder.async_export())["records"]
        settled = START - timedelta(days=2)
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                  "daily_schedule": _schedule(START), "upload_settled_at": settled.isoformat(),
                  "last_success_at": (START - timedelta(days=1)).isoformat(),
                  "last_record_cursor": {"schema_version": 1, "timestamp": records[2 * 96]["timestamp"], "record_id": "x"}}
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder, stored=dict(stored))
        client._migrate_transport_state()
        recovery = client._state["transport_recovery"]
        assert recovery["until"] == settled.isoformat()
        assert await client.async_maybe_upload() is True
        first = hub.bodies()[0]
        assert first["cursor_before"]["record_id"] == "recovery" and first["records"][-1]["timestamp"] <= settled.isoformat()
        assert hass.stored["last_record_cursor"]["record_id"] == "x"  # the recovery never moves the transport cursor
        assert "transport_recovery" not in hass.stored and hass.stored["upload_request_id"]  # the regular backlog follows
        clock.value += timedelta(minutes=15)
        assert await client.async_maybe_upload() is True
        assert hass.stored["last_record_cursor"]["timestamp"] == records[-1]["timestamp"]
        gaps = [row for row in hass.stored["transport_gaps"] if row["cause"] == "historical_cursor_gap"]
        assert gaps[-1]["status"] == "recovered_bounded"
    asyncio.run(run())


def test_a_recovery_larger_than_one_batch_goes_on_in_the_next(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(days=3), 3 * 96)
        recorder.transport_limits = {"max_records": 50}
        records = (await recorder.async_export())["records"]
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                  "daily_schedule": _schedule(START), "transport_recovery": {"from": records[0]["timestamp"], "until": records[80]["timestamp"]},
                  "last_record_cursor": {"schema_version": 1, "timestamp": records[-1]["timestamp"], "record_id": "x"},
                  "transport_contract_version": 1}
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder, stored=stored)
        assert await client.async_maybe_upload() is True
        assert hass.stored["transport_recovery"]["cursor"]["timestamp"] == records[49]["timestamp"]
        clock.value += timedelta(minutes=15)
        assert await client.async_maybe_upload() is True
        assert "transport_recovery" not in hass.stored and len(set(hub.delivered())) == 81
    asyncio.run(run())


def test_opting_out_stops_the_backlog_and_its_time_is_never_sent(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(days=2), 2 * 96)
        recorder.transport_limits = {"max_records": 50}
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        assert await client.async_maybe_upload() is True and hass.stored["upload_request_id"]
        seen_on = clock.value
        client.entry.options["diagnostics_reporting_mode"] = "off"
        clock.value += timedelta(minutes=15)
        assert await client.async_maybe_upload() is False
        paused = hass.stored["reporting_paused_at"]
        # switched off unnoticed by an option change: the pause starts when reporting was last seen on, never later
        assert "upload_request_id" not in hass.stored and "open_batch" not in hass.stored and paused == seen_on.isoformat()
        assert client.recorder.transport_active is False
        posted = len(hub.bodies())
        recorder.stamps += [clock.value + timedelta(minutes=15 * i) for i in range(1, 9)]  # recorded without consent
        clock.value += timedelta(hours=3)
        assert await client.async_maybe_upload() is False and len(hub.bodies()) == posted
        client.entry.options["diagnostics_reporting_mode"] = "daily"
        client._state["daily_schedule"] = _schedule(clock.value)
        assert await client.async_maybe_upload() is True
        assert hass.stored["consent_gaps"] == [{"from": paused, "until": clock.value.isoformat()}]
        while hass.stored.get("upload_request_id"):
            clock.value += timedelta(minutes=15)
            assert await client.async_maybe_upload() is True
        stamps = {r["timestamp"] for body in hub.bodies() for r in body["records"]}
        assert not stamps & {stamp.isoformat() for stamp in recorder.stamps[-8:]}  # the paused time stays local
        assert stamps >= {stamp.isoformat() for stamp in recorder.stamps[:-8]}  # what was consented arrives
        assert any(row["cause"] == "no_consent" for row in hass.stored["transport_gaps"])
        assert client.recorder.transport_active is True and client.recorder.transport_progress
        assert client.recorder.transport_excluded == hass.stored["consent_gaps"]
    asyncio.run(run())


def test_an_oversized_record_does_not_block_later_sessions(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(hours=5), 10, blob=300)
        big = recorder.stamps[3].isoformat()

        class Big(_Days):
            async def async_export(self):
                base = await super().async_export()
                for record in base["records"]:
                    if record["timestamp"] == big:
                        record["blob"] = "z" * 30000
                return base
        recorder.__class__ = Big
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        client.max_chunk_bytes = 9000
        assert await client.async_maybe_upload() is True
        stamps = [r["timestamp"] for body in hub.bodies() for r in body["records"]]
        assert big not in stamps and len(stamps) == 9 and stamps[-1] == recorder.stamps[-1].isoformat()
        gap = [row for row in hass.stored["transport_gaps"] if row["cause"] == "oversized_record"][0]
        assert gap["records"] == 1 and gap["from"] == big
    asyncio.run(run())


def test_a_restart_during_a_multi_batch_send_goes_on_with_the_same_state(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(days=1), 96)
        recorder.transport_limits = {"max_records": 40}
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        assert await client.async_maybe_upload() is True
        restarted, clock, hass2 = _client(monkeypatch, START + timedelta(minutes=20), hub, stored=dict(hass.stored), recorder=recorder)
        assert await restarted.async_maybe_upload() is True
        clock.value += timedelta(minutes=15)
        assert await restarted.async_maybe_upload() is True
        assert len(set(hub.delivered())) == 96 and "upload_request_id" not in hass2.stored
        assert "upload_continuation" not in hass2.stored
    asyncio.run(run())


def test_the_confirmed_state_and_a_failed_save_are_handled(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(hours=2), 8)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        real_save = client._save_state

        async def refuse_success():
            return False if client._state.get("last_record_cursor") else await real_save()
        client._save_state = refuse_success
        assert await client.async_maybe_upload() is False and client.status["state"] == "store_failed"
        # a recorder without the transport attributes is left alone
        client.recorder = object.__new__(type("Bare", (), {"__slots__": ()}))
        client._share_transport_state()
    asyncio.run(run())


def test_an_end_of_send_with_the_batch_complete_at_the_hub_moves_the_cursor(monkeypatch):
    async def run():
        hub = _Hub()
        recorder = _Days(START - timedelta(hours=10), 40, blob=1200)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        client.max_chunk_bytes = 9000
        hub.lose_reply_of = {"last"}  # the last chunk arrives, its reply is lost
        assert await client.async_maybe_upload() is False
        assert len(hub.analysed) == 1 and "last_record_cursor" not in hass.stored
        hub.slot = _Response(503)  # the retries get no slot
        for hours in (1, 2):
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        # the end of the send asks the hub: the batch is complete there, the cursor moves on, nothing is sent twice
        assert hass.stored["last_record_cursor"] and hass.stored["last_success_at"] == clock.value.isoformat()
        assert hass.stored["upload_settled_at"] == clock.value.isoformat() and "open_batch" not in hass.stored
        assert len(hub.analysed) == 1 and len(hub.bodies()) == hub.bodies()[0]["chunk_count"] and "upload_request_id" not in hass.stored
    asyncio.run(run())


def test_a_refused_kept_batch_is_built_again(monkeypatch):
    async def run():
        hub = _Hub(); hub.fail_from = 1
        recorder = _Days(START - timedelta(hours=10), 40, blob=1200)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        client.max_chunk_bytes = 9000
        statuses = iter(["error", "error"])
        original = hub.get

        def get(endpoint, **kwargs):
            batch_id = kwargs.get("params", {}).get("batch_id")
            status = next(statuses, None)
            if status is None:
                return original(endpoint, **kwargs)
            hub.calls.append({"endpoint": endpoint, "data": None, "json": kwargs.get("params"), "headers": {}})
            return _PostContext(_Response(200, {"batch": {"batch_id": batch_id, "status": status, "complete": False}}))
        hub.get = get
        for hours in range(3):
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        assert "open_batch" not in hass.stored  # refused at the hub: built again with the next send
        hub.fail_from = None
        clock.value = START + timedelta(days=1)
        client._state["daily_schedule"] = _schedule(clock.value)
        assert await client.async_maybe_upload() is True and len(set(hub.delivered())) == 40
        # a kept batch the hub refused is built again as well
        hub.fail_from = 1
        recorder.stamps += [clock.value + timedelta(minutes=i) for i in range(1, 30)]
        for hours in range(3):
            clock.value = START + timedelta(days=2, hours=hours)
            client._state.setdefault("daily_schedule", _schedule(clock.value))
            await client.async_maybe_upload()
        statuses = iter(["error"])
        hub.fail_from = None
        clock.value = START + timedelta(days=3)
        client._state["daily_schedule"] = _schedule(clock.value)
        assert await client.async_maybe_upload() is True
    asyncio.run(run())


def test_rotated_and_damaged_records_show_up_as_known_gaps(monkeypatch):
    async def run():
        hub = _Hub()

        class Damaged(_Days):
            async def async_transport_export(self, progress=None, *, ranges=None, skip=()):
                document = await super().async_transport_export(progress, ranges=ranges, skip=skip)
                document["transport_selection"]["read_errors"] = 2
                document["transport_selection"]["sampling_gaps"] = [{"cause": "not_running", "from": "a", "until": "b"}]
                document["transport_selection"]["oldest_available_at"] = self.stamps[0].isoformat()
                document["transport_selection"]["removals"] = [{"cause": "storage_limit", "day": "2026-11-20", "unconfirmed_records": 3,
                                                                "unconfirmed_sessions": 1, "removed_at": "2026-11-21T00:00:00+00:00"}]
                return document
        recorder = Damaged(START - timedelta(days=2), 20)
        # the confirmed cursor lies days before the oldest record still stored locally
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
                  "daily_schedule": _schedule(START), "transport_contract_version": 1,
                  "last_record_cursor": {"schema_version": 1, "timestamp": (START - timedelta(days=40)).isoformat(), "record_id": "old"}}
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder, stored=stored)
        assert await client.async_maybe_upload() is True
        gaps = {row["cause"]: row for row in hub.bodies()[0]["metadata"]["transport"]["completeness"]["known_gaps"]}
        assert gaps["retention_rotation"]["until"] == recorder.stamps[0].isoformat() and gaps["corrupted_records"]["records"] == 2
        assert gaps["storage_limit"]["unconfirmed_sessions"] == 1  # lost locally before the hub confirmed them
        assert gaps["not_running"]["from"] == "a" and "not_running" not in {row["cause"] for row in hass.stored.get("transport_gaps") or []}
    asyncio.run(run())


def test_a_kept_batch_partly_at_the_hub_resumes_and_a_refused_one_is_built_again(monkeypatch):
    async def run():
        hub = _Hub(); hub.fail_from = 2
        recorder = _Days(START - timedelta(hours=10), 40, blob=1200)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        client.max_chunk_bytes = 9000
        for hours in range(3):
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        kept = hass.stored["open_batch"]
        assert kept["acked"] == 2
        hub.batches[kept["batch_id"]].pop(next(iter(hub.batches[kept["batch_id"]])))  # the hub holds one chunk only
        hub.fail_from = None
        clock.value = START + timedelta(days=1)
        client._state["daily_schedule"] = _schedule(clock.value)
        posted = len(hub.bodies())
        assert await client.async_maybe_upload() is True
        assert hub.bodies()[posted]["chunk_index"] == 1  # resumed after what the hub reported, then completed
        assert len(set(hub.delivered())) == 40
        # a kept batch refused at the hub after receipt
        hub.fail_from = 1
        recorder.stamps += [clock.value + timedelta(minutes=i) for i in range(1, 30)]
        for hours in range(3):
            clock.value = START + timedelta(days=2, hours=hours)
            client._state["daily_schedule"] = _schedule(START + timedelta(days=2))
            assert await client.async_maybe_upload() is False
        refused = hass.stored["open_batch"]["batch_id"]
        original = hub.get

        def get(endpoint, **kwargs):
            if kwargs.get("params", {}).get("batch_id") == refused:
                hub.calls.append({"endpoint": endpoint, "data": None, "json": kwargs.get("params"), "headers": {}})
                return _PostContext(_Response(200, {"batch": {"batch_id": refused, "status": "error", "complete": False}}))
            return original(endpoint, **kwargs)
        hub.get = get
        hub.fail_from = None
        clock.value = START + timedelta(days=3)
        client._state["daily_schedule"] = _schedule(clock.value)
        assert await client.async_maybe_upload() is True
        assert refused not in [batch for batch, _ids in hub.analysed] and len(set(hub.delivered())) == 69
    asyncio.run(run())


def test_switching_off_after_a_participation_notes_the_pause_also_without_an_open_send(monkeypatch):
    async def run():
        hub = _Hub()
        on_at = START - timedelta(hours=1)
        stored = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "last_success_at": (START - timedelta(days=1)).isoformat(),
                  "automatic_reporting_since": "2026-09-02T00:00:00+00:00", "reporting_on_at": on_at.isoformat()}
        client, clock, hass = _client(monkeypatch, START, hub, stored=stored, options={"diagnostics_reporting_mode": "off"})
        assert await client.async_maybe_upload() is False
        # switched off before this run: the pause starts when reporting was last known to be on
        assert hass.stored["reporting_paused_at"] == on_at.isoformat() and hub.calls == []
        clock.value += timedelta(hours=1)
        assert await client.async_maybe_upload() is False
        assert hass.stored["reporting_paused_at"] == on_at.isoformat()  # the start of the pause stays
        # a store of 1.1.1 before this hotfix (no consent timeline): paused since its first record time
        old = {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "last_success_at": (START - timedelta(days=1)).isoformat()}
        client, clock, hass = _client(monkeypatch, START, _Hub(), stored=old, options={"diagnostics_reporting_mode": "off"})
        client._migrate_transport_state()  # as when the store is loaded
        assert await client.async_maybe_upload() is False
        assert hass.stored["reporting_paused_at"] == "2026-09-01T00:00:00+00:00" and hass.stored["automatic_reporting_since"]
    asyncio.run(run())
