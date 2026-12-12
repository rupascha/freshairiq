"""1.1.1: the automatic send keeps its local position in the daily files, and never sends a period without consent.

The records live in real daily files read by the recorder's storage code; the
hub stand-in has the receive and status contract of Diagnostics Hub 1.0.0 (the
end-to-end check with the unchanged hub code runs outside this suite).
"""
from __future__ import annotations

import asyncio
from collections import Counter
from datetime import timedelta
import json
from pathlib import Path

import pytest

from custom_components.freshairiq import diagnostics_storage as storage
from custom_components.freshairiq.diagnostic_backlog import first_day_to_read, line_digest, select_backlog
from custom_components.freshairiq.diagnostics_storage import DiagnosticsStorageMixin
from tests.test_diagnostics_client_runtime_025022 import (  # noqa: F401 - the fixture sets the Home Assistant fakes
    START,
    _Recorder,
    _client,
    _home_assistant,
    _schedule,
)
from tests.test_diagnostics_transport_backlog_111 import _Hub


class _Files(_Recorder, DiagnosticsStorageMixin):
    """The recorder's view of real daily files (the window statistics are those of the fake export)."""

    transport_limits: dict = {}

    def __init__(self, directory: Path):
        _Recorder.__init__(self)
        self.directory = directory
        self.migrations = 0

    def write(self, day, *records):
        self.directory.mkdir(parents=True, exist_ok=True)
        with (self.directory / f"{day}.jsonl").open("a", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, separators=(",", ":")) + "\n")

    async def async_transport_export(self, progress=None, *, ranges=None, skip=()):
        document = await self.async_export()
        document["exported_at"] = f"2026-12-01T00:{self.export_calls // 60 % 60:02d}:{self.export_calls % 60:02d}+00:00"
        errors: list[str] = []
        first_day = first_day_to_read({"timestamp": ranges[0]["from"]}) if ranges else None
        selection = select_backlog(self._transport_lines(progress, first_day, errors), compact=lambda record: record,
                                   ranges=ranges, skip=skip, **self.transport_limits)
        document["records"] = selection.pop("records")
        selection["progress"] = self._retained_progress(progress, selection["progress"])
        selection["read_errors"] += len(errors)
        selection["oldest_available_at"] = self._oldest_record_timestamp(skip)
        selection["removals"] = self._load_removals()
        document["transport_selection"] = selection
        return document

    async def async_transport_migration(self, cursor):
        self.migrations += 1
        return self._transport_migration_sync(cursor)


def _rec(moment, n, *, session=False):
    record = {"timestamp": moment.isoformat(), "reason": "session_completed" if session else "idle_sample", "rooms": [], "n": n}
    if session:
        record["completed_sessions"] = [{"event_id": f"bath:{n}", "key": "bath", "started_at": (moment - timedelta(minutes=20)).isoformat()}]
    return record


def _sent(hub):
    """``n`` of every record in the batches the hub analysed (each chunk once)."""
    done = {batch for batch, _ids in hub.analysed}
    chunks = {(body["batch_id"], body["chunk_id"]): body for body in hub.bodies() if body["batch_id"] in done}
    return Counter(record["n"] for body in chunks.values() for record in body["records"])


def _posted(hub):
    """``n`` of every record that left the client in any chunk."""
    return {record["n"] for body in hub.bodies() for record in body["records"]}


async def _drain(client, clock, *, limit=60):
    results = [await client.async_maybe_upload()]
    while client._state.get("upload_request_id") and len(results) < limit:
        clock.value += timedelta(minutes=15)
        results.append(await client.async_maybe_upload())
    return results


def _due(client, clock, moment=None):
    clock.value = moment or clock.value
    client._state["daily_schedule"] = _schedule(clock.value)


DAY = (START - timedelta(days=1)).date().isoformat()
TODAY = START.date().isoformat()


# ----------------------------------------------------------------------------- F01: record identity, not record time


def test_f01_a_b_records_sharing_a_time_across_batch_boundaries_all_arrive(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        recorder.transport_limits = {"max_records": 3}
        moment = START - timedelta(hours=5)
        # A: the boundary of the first batch lies inside a group sharing one time;
        # B: then more records with one time than a batch holds
        recorder.write(DAY, _rec(moment - timedelta(minutes=30), 0), _rec(moment, 1), _rec(moment, 2, session=True), _rec(moment, 3))
        recorder.write(DAY, *[_rec(moment + timedelta(hours=1), 10 + i, session=True) for i in range(7)])
        recorder.write(DAY, _rec(moment + timedelta(hours=2), 20))
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        results = await _drain(client, clock)
        assert all(results) and _sent(hub) == Counter([0, 1, 2, 3, *range(10, 17), 20])  # each exactly once
        assert len(hub.analysed) == 4  # every batch moved the position on: no batch repeated
        position = hass.stored["transport_progress"][f"{DAY}.jsonl"]
        assert position["bytes"] == (tmp_path / f"{DAY}.jsonl").stat().st_size
        # the hub's cursor stays the wire contract: the last record of the last batch
        assert hass.stored["last_record_cursor"]["timestamp"] == (moment + timedelta(hours=2)).isoformat()
        _due(client, clock, START + timedelta(days=1))
        assert await client.async_maybe_upload() is True and sum(_sent(hub).values()) == 12  # nothing again
    asyncio.run(run())


def test_f01_c_d_late_written_records_with_older_times_arrive_also_in_a_partly_confirmed_day(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        moment = START - timedelta(hours=3)
        recorder.write(TODAY, _rec(moment, 0), _rec(moment + timedelta(hours=1), 1, session=True))
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        assert await client.async_maybe_upload() is True and _sent(hub) == Counter([0, 1])
        # written after the confirmed ones, with times before them (an older session, a corrected clock)
        recorder.write(TODAY, _rec(moment - timedelta(hours=2), 2, session=True), _rec(moment + timedelta(minutes=5), 3))
        recorder.transport_active, recorder.transport_progress = True, hass.stored["transport_progress"]
        path = tmp_path / f"{TODAY}.jsonl"
        summary = recorder._file_summary(path)
        assert summary["unconfirmed_records"] == 2 and summary["unconfirmed_sessions"] == 1 and not recorder._fully_confirmed(path)
        _due(client, clock, START + timedelta(days=1))
        assert await client.async_maybe_upload() is True
        assert _sent(hub) == Counter([0, 1, 2, 3])
    asyncio.run(run())


def test_f01_e_storage_limit_and_rotation_during_a_backlog_lose_no_unconfirmed_session(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        recorder.transport_limits = {"max_records": 4}
        days = [(START - timedelta(days=d)).date().isoformat() for d in (3, 2, 1)]
        n = 0
        for index, day in enumerate(days):
            base = START - timedelta(days=3 - index, hours=-1)
            for step in range(6):
                recorder.write(day, {**_rec(base + timedelta(hours=step), n, session=step == 4), "blob": "x" * 400})
                n += 1
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        client._state["upload_continuation"] = 0
        assert await client.async_maybe_upload() is True and hass.stored.get("upload_request_id")  # one batch, more to come
        recorder.transport_active, recorder.transport_progress = True, hass.stored["transport_progress"]
        # the storage limit compacts the day holding the position while the backlog is pending
        sizes = sum(path.stat().st_size for path in tmp_path.glob("*.jsonl"))
        monkeypatch.setattr(storage, "DIAGNOSTICS_MAX_TOTAL_BYTES", sizes - 1)
        recorder._apply_storage_limit(START)
        removals = recorder._load_removals()
        assert removals and removals[-1]["compacted"] is True and removals[-1].get("unconfirmed_sessions", 0) == 0
        while hass.stored.get("upload_request_id"):
            clock.value += timedelta(minutes=15)
            assert await client.async_maybe_upload() is True
        sent = _sent(hub)
        sessions = {4, 10, 16}
        assert sessions <= set(sent) and max(sent.values()) <= 2  # compaction may send an idle row again, never lose one
        # a day the hub confirmed completely goes first; its position is dropped with the file
        recorder.transport_progress = hass.stored["transport_progress"]
        monkeypatch.setattr(storage, "DIAGNOSTICS_MAX_TOTAL_BYTES", 1)
        noted = len(recorder._load_removals())
        recorder._apply_storage_limit(START + timedelta(days=1))
        assert not (tmp_path / f"{days[0]}.jsonl").exists()
        assert not any(row.get("unconfirmed_records") for row in recorder._load_removals()[noted:])
        assert set(recorder._retained_progress(hass.stored["transport_progress"], {})) == {f"{day}.jsonl" for day in days if (tmp_path / f"{day}.jsonl").exists()}
    asyncio.run(run())


def test_f01_f_a_restart_between_the_hub_confirmation_and_the_stored_position_sends_nothing_twice(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        moment = START - timedelta(hours=4)
        recorder.write(TODAY, *[_rec(moment, i, session=i % 2 == 0) for i in range(5)])
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        hub.lose_reply_of = {"last"}  # the hub stores the batch; its confirmation never reaches the client
        assert await client.async_maybe_upload() is False
        opened = hass.stored["open_batch"]
        assert len(hub.analysed) == 1 and "transport_progress" not in hass.stored and opened["progress_after"]
        # restart: the stored open batch is settled with the hub first, then its position is stored
        restarted, clock, hass2 = _client(monkeypatch, START + timedelta(hours=1), hub, stored=dict(hass.stored),
                                          batch=dict(hass.batch_stored), recorder=recorder)
        assert await restarted.async_maybe_upload() is True
        assert hass2.stored["transport_progress"] == opened["progress_after"] and len(hub.analysed) == 1
        _due(restarted, clock, START + timedelta(days=1))
        recorder.write(TODAY, _rec(moment, 9))
        assert await restarted.async_maybe_upload() is True
        assert _sent(hub) == Counter([0, 1, 2, 3, 4, 9])
    asyncio.run(run())


def _old_store(cursor_record, **extra):
    return {"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "client_token": "t" * 48, "hub_enrolled": True,
            "daily_schedule": _schedule(START), "transport_contract_version": 1, "automatic_reporting_since": "2026-09-01T00:00:00+00:00",
            "last_record_cursor": {"schema_version": 1, "timestamp": cursor_record["timestamp"], "record_id": "c"}, **extra}


def test_f01_g_h_a_cursor_of_the_earlier_store_and_its_open_batch_migrate_and_recover_what_was_passed_over(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        moment = START - timedelta(hours=10)
        sent_before = [_rec(moment, 0), _rec(moment + timedelta(hours=1), 1), _rec(moment + timedelta(hours=1), 2, session=True)]
        # 2 shares the time of 1 (the cursor of an earlier batch): the timestamp cursor passed it over
        late = _rec(moment + timedelta(minutes=30), 3, session=True)  # written after 2 with an older time: passed over as well
        cursor = _rec(moment + timedelta(hours=2), 4)
        after = [_rec(moment + timedelta(hours=2), 5, session=True), _rec(moment + timedelta(hours=1, minutes=30), 6), _rec(moment + timedelta(hours=3), 7)]
        recorder.write(TODAY, *sent_before, late, cursor, *after)
        # the earlier store: the cursor, and an open batch (no position) the hub already has completely
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder, stored=_old_store(cursor))
        hub.batches["batch-old"] = {"chunk-old": {"chunk_count": 1, "record_ids": []}}
        hub.analysed.append(("batch-old", []))
        client._state["open_batch"] = {"batch_id": "batch-old", "chunk_ids": ["chunk-old"], "acked": 1, "kind": "regular",
                                       "cursor_after": {"schema_version": 1, "timestamp": cursor["timestamp"], "record_id": "c"}, "more": False,
                                       "cycle": "auto-earlier"}
        assert all(await _drain(client, clock)) and recorder.migrations == 0  # the open batch is settled with the hub first
        assert "transport_progress" not in hass.stored and hass.stored["last_record_cursor"]["record_id"] == "c"
        _due(client, clock, START + timedelta(days=1))
        assert all(await _drain(client, clock)) and recorder.migrations == 1
        sent = _sent(hub)
        # the cursor's own time and everything written after it again; the passed-over sessions in a recovery
        # (reaching back to their start, so records the hub already has are sent again: it keeps them once)
        assert set(sent) == set(range(8)) and max(sent.values()) == 1
        gaps = {row["status"]: row for row in hass.stored["transport_gaps"] if row["cause"] == "historical_cursor_gap"}
        assert "recovered_bounded" in gaps and "transport_recovery" not in hass.stored
        assert hass.stored["transport_progress"][f"{TODAY}.jsonl"]["bytes"] == (tmp_path / f"{TODAY}.jsonl").stat().st_size
        # once migrated: the next send neither migrates again nor resends anything
        _due(client, clock, START + timedelta(days=2))
        before = sum(sent.values())
        recorder.write(TODAY, _rec(moment + timedelta(hours=4), 8))
        assert await client.async_maybe_upload() is True and recorder.migrations == 1
        assert sum(_sent(hub).values()) == before + 1
    asyncio.run(run())


def test_f01_g_a_migration_that_cannot_be_stored_sends_nothing(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        records = [_rec(START - timedelta(hours=2), 0), _rec(START - timedelta(hours=1), 1)]
        recorder.write(TODAY, *records)
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder, stored=_old_store(records[0]))
        original = client._save_state

        async def save():
            return False if "transport_progress" in client._state and "transport_progress" not in (hass.stored or {}) else await original()
        client._save_state = save
        assert await client.async_maybe_upload() is False and _posted(hub) == set()
        client._save_state = original
        clock.value += timedelta(hours=1)  # the failed attempt's retry
        assert await client.async_maybe_upload() is True and set(_sent(hub)) == {0, 1}
    asyncio.run(run())


def test_f01_g_an_open_recovery_batch_of_the_earlier_store_is_read_again_from_its_start(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        recorder.transport_limits = {"max_records": 2}
        moment = START - timedelta(hours=6)
        records = [_rec(moment + timedelta(minutes=10 * i), i, session=i == 3) for i in range(6)]
        recorder.write(TODAY, *records)
        stored = _old_store(records[-1], transport_progress={}, transport_recovery={"from": records[0]["timestamp"], "until": records[4]["timestamp"],
                                                                                    "cursor": {"timestamp": records[1]["timestamp"], "record_id": "r"}})
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder, stored=stored)
        assert all(await _drain(client, clock))
        assert {0, 1, 2, 3, 4} <= set(_sent(hub)) and "transport_recovery" not in hass.stored
    asyncio.run(run())


def test_f01_i_fourteen_days_larger_than_one_batch_arrive_completely_over_several_cycles(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        n = 0
        for day in range(14):
            moment = START - timedelta(days=14 - day)
            # two records per hour sharing their time, one of them a session every six hours
            recorder.write(moment.date().isoformat(), *[_rec(moment + timedelta(hours=h), (n := n + 1), session=h % 6 == 0)
                                                        for h in range(24) for _twice in range(2)])
        total = n
        # a batch budget far below the 14 days (like 24 MiB against a large history), 8 batches per regular send
        size = sum(path.stat().st_size for path in tmp_path.glob("*.jsonl"))
        recorder.transport_limits = {"max_bytes": size // 20}
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        cycles = 0
        while cycles < 6 and sum(_sent(hub).values()) < total:
            _due(client, clock, START + timedelta(days=cycles))
            await _drain(client, clock)
            cycles += 1
        sent = _sent(hub)
        assert set(sent) == set(range(1, total + 1)) and max(sent.values()) == 1 and cycles == 3
        assert hass.stored["transport_completeness"]["backlog_complete_in_batch"] is True
    asyncio.run(run())


def test_f01_the_position_survives_a_rewritten_file_and_a_damaged_entry(tmp_path):
    recorder = _Files(tmp_path)
    moment = START - timedelta(hours=1)
    recorder.write(TODAY, _rec(moment, 0), _rec(moment, 1), _rec(moment, 2))
    path = tmp_path / f"{TODAY}.jsonl"
    lines = path.read_text().splitlines(keepends=True)
    entry = {"bytes": len("".join(lines[:2]).encode()), "tail": line_digest(lines[1]), "tail_len": len(lines[1].encode())}
    assert [n for _name, line, _end in recorder._transport_lines({path.name: entry}) for n in [json.loads(line)["n"]]] == [2]
    path.write_text(lines[1] + lines[2])  # rewritten: the anchor is found again
    assert [json.loads(line)["n"] for _name, line, _end in recorder._transport_lines({path.name: entry})] == [2]
    path.write_text(lines[2])  # the anchor is gone: everything is read again (the hub keeps what it has)
    assert [json.loads(line)["n"] for _name, line, _end in recorder._transport_lines({path.name: entry})] == [2]
    for broken in ({"bytes": "x"}, {}, None, {"bytes": 5, "tail_len": 0, "tail": "x"}):
        assert len(list(recorder._transport_lines({path.name: broken}))) == 1
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"timestamp":"' + moment.isoformat() + '"')  # still being written
    assert len(list(recorder._transport_lines(None))) == 1
    (tmp_path / "2026-01-01.jsonl").write_bytes(b'{"n":1}\n\xff\xfe\n')
    errors: list = []
    assert len(list(recorder._transport_lines({}, None, errors))) == 2 and errors == ["2026-01-01.jsonl"]
    assert list(recorder._transport_lines({}, "2026-12-31")) == []
    assert list(_Files(tmp_path / "none")._transport_lines({})) == []
    assert _Files(tmp_path / "none")._retained_progress(None, {"a": 1}) == {"a": 1}
    recorder.transport_active, recorder.transport_progress = True, {path.name: entry}
    assert not recorder._fully_confirmed(tmp_path / "missing.jsonl")


# ----------------------------------------------------------------------------- F02: no automatic send of a period without consent


def _pause_records(recorder, moment, count=8, first=100):
    records = [_rec(moment + timedelta(minutes=10 * (i + 1)), first + i, session=True) for i in range(count)]
    recorder.write(moment.date().isoformat(), *records)
    return {record["n"] for record in records}


def _quiet(client):
    """A started client whose option changes are noted without a parallel check (the test runs every check itself)."""
    client._started = True
    client._schedule_check = lambda _now: None
    return client


def _off(client):
    client.entry.options["diagnostics_reporting_mode"] = "off"
    _quiet(client).request_check()


def _on(client, clock):
    client.entry.options["diagnostics_reporting_mode"] = "daily"
    _quiet(client).request_check()
    client._state["daily_schedule"] = _schedule(clock.value)


def _no_pause_metadata(hub, paused):
    """Neither the records nor the batch metadata of any chunk mention the period without consent."""
    for body in hub.bodies():
        completeness = body["metadata"]["transport"]["completeness"]
        assert "not_consented_records" not in completeness
        assert not paused & {record["n"] for record in body["records"]}


def test_f02_a_a_failed_first_send_then_opt_out_and_renewed_consent_send_nothing_of_the_pause(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        recorder.write(TODAY, _rec(START - timedelta(hours=2), 1, session=True))
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        _quiet(client)
        hub.down = True
        for hours in range(3):  # the first send fails three times: no confirmation, no cursor
            clock.value = START + timedelta(hours=hours)
            assert await client.async_maybe_upload() is False
        assert "last_record_cursor" not in hass.stored and "last_success_at" not in hass.stored
        hub.down = False
        clock.value += timedelta(minutes=5)
        _off(client)
        assert client._state["reporting_paused_at"] == clock.value.isoformat()  # the switch-off itself, not the next check
        assert await client.async_maybe_upload() is False and hass.stored["reporting_paused_at"] == clock.value.isoformat()
        paused = _pause_records(recorder, clock.value)
        clock.value += timedelta(hours=3)
        assert await client.async_maybe_upload() is False
        _on(client, clock)
        assert all(await _drain(client, clock))
        assert set(_sent(hub)) == {1} and not paused & _posted(hub)
        _no_pause_metadata(hub, paused)
        assert hass.stored["consent_gaps"][0]["until"] == clock.value.isoformat()
    asyncio.run(run())


def test_f02_b_opting_out_before_the_first_attempt_after_consent_keeps_the_pause(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        recorder.write(TODAY, _rec(START - timedelta(hours=2), 1, session=True))
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        _quiet(client).request_check()  # consent given; nothing was sent yet
        assert client._state["automatic_reporting_since"] == START.isoformat()
        clock.value += timedelta(minutes=1)
        _off(client)
        await client.async_maybe_upload()
        paused = _pause_records(recorder, clock.value)
        clock.value += timedelta(hours=2)
        _on(client, clock)
        assert all(await _drain(client, clock))
        assert set(_sent(hub)) == {1} and not paused & _posted(hub)
        # a first consent sends the history recorded before it (no earlier participation, no pause)
        fresh_hub = _Hub()
        fresh = _Files(tmp_path / "fresh")
        fresh.write(TODAY, _rec(START - timedelta(days=1), 7))
        first, clock2, hass2 = _client(monkeypatch, START, fresh_hub, recorder=fresh, options={"diagnostics_reporting_mode": "off"})
        assert await first.async_maybe_upload() is False and "reporting_paused_at" not in (hass2.stored or {})
        assert "reporting_paused_at" not in first._state
        first.entry.options["diagnostics_reporting_mode"] = "daily"
        assert await first.async_maybe_upload() is True and set(_sent(fresh_hub)) == {7}
    asyncio.run(run())


def test_f02_c_switching_off_during_a_partial_batch_sends_no_further_chunk_and_never_the_pause(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        recorder.write(TODAY, *[{**_rec(START - timedelta(hours=3, minutes=-i), i, session=i % 3 == 0), "blob": "x" * 3000} for i in range(12)])
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        _quiet(client)
        client.max_chunk_bytes = 9000
        original = hub.post
        posts = []

        def post(endpoint, **kwargs):
            if endpoint.endswith("/chunks"):
                posts.append(endpoint)
                if len(posts) == 2:
                    _off(client)  # switched off while the batch is being sent
            return original(endpoint, **kwargs)
        hub.post = post
        assert await client.async_maybe_upload() is False
        assert len(posts) == 2 and "open_batch" not in hass.stored and hass.stored["reporting_paused_at"]
        hub.post = original
        paused = _pause_records(recorder, clock.value)
        clock.value += timedelta(hours=2)
        _on(client, clock)
        assert all(await _drain(client, clock))
        assert set(range(12)) <= set(_sent(hub)) and not paused & _posted(hub)
    asyncio.run(run())


def test_f02_d_g_a_restart_while_switched_off_and_a_lost_pause_keep_the_period_excluded(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        recorder.write(TODAY, _rec(START - timedelta(hours=2), 1, session=True))
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        _quiet(client)
        assert await client.async_maybe_upload() is True
        seen_on = hass.stored["reporting_on_at"]
        # G: the pause cannot be stored (a full disk) ...
        hass.save_raises = True
        clock.value += timedelta(minutes=30)
        _off(client)
        await client.async_maybe_upload()
        assert client._state_dirty and "reporting_paused_at" not in (hass.stored or {})
        paused = _pause_records(recorder, clock.value)
        # D: ... and Home Assistant restarts while reporting is off: the pause starts when reporting was last known on
        hass.save_raises = False
        restarted, clock, hass2 = _client(monkeypatch, clock.value + timedelta(hours=2), hub, stored=dict(hass.stored),
                                          recorder=recorder, options={"diagnostics_reporting_mode": "off"})
        _quiet(restarted)
        assert await restarted.async_maybe_upload() is False
        assert hass2.stored["reporting_paused_at"] == seen_on
        restarted2, clock, hass3 = _client(monkeypatch, clock.value + timedelta(hours=2), hub, stored=dict(hass2.stored),
                                           recorder=recorder, options={"diagnostics_reporting_mode": "off"})
        _quiet(restarted2)
        assert await restarted2.async_maybe_upload() is False and hass3.stored["reporting_paused_at"] == seen_on
        _on(restarted2, clock)
        assert all(await _drain(restarted2, clock))
        assert not paused & _posted(hub) and set(_sent(hub)) == {1}
    asyncio.run(run())


def test_f02_e_toggling_more_than_twenty_times_excludes_every_pause(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        client, clock, hass = _client(monkeypatch, START - timedelta(days=2), hub, recorder=recorder)
        _quiet(client).request_check()
        paused: set = set()
        consented: set = set()
        for round_ in range(30):
            moment = clock.value
            recorder.write(moment.date().isoformat(), _rec(moment + timedelta(minutes=1), 1000 + round_, session=True))
            consented.add(1000 + round_)
            clock.value = moment + timedelta(minutes=10)
            _off(client)
            await client.async_maybe_upload()
            paused |= _pause_records(recorder, clock.value, count=2, first=round_ * 10)
            clock.value += timedelta(minutes=30)
            client.entry.options["diagnostics_reporting_mode"] = "daily"
            client.request_check()
            await client._async_resume_reporting(clock.value)
        assert len(hass.stored["consent_gaps"]) == 30
        _on(client, clock)
        assert all(await _drain(client, clock))
        assert not paused & _posted(hub) and consented <= set(_sent(hub))
    asyncio.run(run())


def test_f02_f_a_recovery_range_over_a_period_without_consent_leaves_it_out(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        moment = START - timedelta(hours=6)
        records = [_rec(moment + timedelta(minutes=20 * i), i, session=True) for i in range(9)]
        recorder.write(TODAY, *records)
        gap = {"from": records[3]["timestamp"], "until": records[6]["timestamp"]}
        stored = _old_store(records[-1], transport_progress={}, consent_gaps=[gap],
                            transport_recovery={"ranges": [{"from": records[0]["timestamp"], "until": records[8]["timestamp"]}]})
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder, stored=stored)
        assert all(await _drain(client, clock))
        assert {3, 4, 5}.isdisjoint(_posted(hub)) and {0, 1, 2, 6, 7, 8} <= set(_sent(hub))
    asyncio.run(run())


def test_f02_h_an_authorized_manual_send_while_switched_off_is_kept_and_rebuilt_without_the_pause(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        recorder.write(TODAY, _rec(START - timedelta(hours=2), 1, session=True))
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        _quiet(client)
        assert await client.async_maybe_upload() is True
        clock.value += timedelta(minutes=10)
        _off(client)
        await client.async_maybe_upload()
        paused = _pause_records(recorder, clock.value, count=3)
        # the user sends a diagnosis explicitly: allowed, also while automatic reporting is off
        assert await client.async_maybe_upload(force=True, manual=True) is True and paused <= set(_sent(hub))
        # a second one stays open: the hub refuses all but its first chunk for now
        more = _pause_records(recorder, clock.value + timedelta(minutes=40), count=3, first=150)
        client.max_chunk_bytes = 4096
        hub.fail_from = 1
        clock.value += timedelta(minutes=50)
        assert await client.async_maybe_upload(force=True, manual=True) is False and hass.stored["open_batch"]["acked"] == 1
        hub.fail_from = None
        paused |= more
        # renewed consent: the open manual package is not continued automatically
        clock.value += timedelta(hours=4)
        posted = len(hub.bodies())
        _on(client, clock)
        later = _pause_records(recorder, clock.value, count=1, first=200)  # recorded after the renewed consent
        assert all(await _drain(client, clock))
        assert "open_batch" not in hass.stored
        assert later <= set(_sent(hub)) and not paused & {r["n"] for body in hub.bodies()[posted:] for r in body["records"]}
    asyncio.run(run())


def test_f02_i_a_participating_installation_then_a_pause_and_the_recorder_sharing(monkeypatch, tmp_path):
    async def run():
        hub = _Hub()
        recorder = _Files(tmp_path)
        recorder.write(TODAY, _rec(START - timedelta(hours=2), 1, session=True))
        client, clock, hass = _client(monkeypatch, START, hub, recorder=recorder)
        _quiet(client)
        for day in range(3):
            _due(client, clock, START + timedelta(days=day))
            recorder.write(clock.value.date().isoformat(), _rec(clock.value - timedelta(minutes=5), 10 + day))
            assert await client.async_maybe_upload() is True
        _off(client)
        assert recorder.transport_active is True  # until the check notices it
        await client.async_maybe_upload()
        assert recorder.transport_active is False
        pause_day = clock.value.date().isoformat()
        paused = _pause_records(recorder, clock.value, count=4)
        clock.value += timedelta(days=1)
        _on(client, clock)
        assert all(await _drain(client, clock))
        assert recorder.transport_excluded == hass.stored["consent_gaps"] and not paused & _posted(hub)
        assert {1, 10, 11, 12} <= set(_sent(hub))
        # the storage limit does not count records of the pause as unconfirmed
        recorder.transport_active, recorder.transport_progress = True, {}
        summary = recorder._file_summary(tmp_path / f"{pause_day}.jsonl")
        assert summary["records"] == 5 and summary["unconfirmed_records"] == 1 and summary["unconfirmed_sessions"] == 0
    asyncio.run(run())


def test_f02_a_stopped_send_saves_a_pending_pause_and_unknown_evidence_falls_back_to_the_floor(monkeypatch, tmp_path):
    async def run():
        client, clock, hass = _client(monkeypatch, START, _Hub(), recorder=_Files(tmp_path), options={"diagnostics_reporting_mode": "off"},
                                      stored={"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "automatic_reporting_since": "bad"})
        assert await client.async_maybe_upload() is False
        assert hass.stored["reporting_paused_at"] == "1970-01-01T00:00:00+00:00"
        client._state_unreadable = True
        assert client._note_reporting_mode(START) is False
        # a store that never took part (no evidence) gets no consent timeline
        never, clock, hass2 = _client(monkeypatch, START, _Hub(), recorder=_Files(tmp_path), options={"diagnostics_reporting_mode": "off"},
                                      stored={"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00"})
        never._migrate_transport_state()
        assert "automatic_reporting_since" not in never._state
        on, clock, hass3 = _client(monkeypatch, START, _Hub(), recorder=_Files(tmp_path),
                                   stored={"diagnostics_first_seen_at": "2026-09-01T00:00:00+00:00", "last_attempt_at": START.isoformat()})
        on._migrate_transport_state()
        assert on._state["automatic_reporting_since"] and "reporting_paused_at" not in on._state
    asyncio.run(run())


@pytest.mark.parametrize("shared", [True, False])
def test_f02_the_recorder_without_transport_attributes_is_tolerated(monkeypatch, tmp_path, shared):
    async def run():
        class Plain:
            __slots__ = ()
        client, clock, hass = _client(monkeypatch, START, _Hub(), recorder=_Files(tmp_path) if shared else Plain())
        client._share_transport_state()
    asyncio.run(run())
