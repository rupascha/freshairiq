"""1.1.1: diagnostics backlog after the local position, removal evidence, D7 retention, session evidence and sensor diagnosis."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from custom_components.freshairiq import diagnostic_backlog as backlog
from custom_components.freshairiq import diagnostics_storage as storage
from custom_components.freshairiq.diagnostic_chunks import build_upload_chunks
from custom_components.freshairiq.diagnostic_transport import _record_transport_id
from custom_components.freshairiq.retention_evidence import advance_retention, note_retention_stop, retention_contract
from custom_components.freshairiq.session_evidence import (
    GATE_STORED_COUNTERS,
    GATE_VALUE_CHANGES,
    learning_exclusion_reasons,
    session_measurement_contract,
    with_session_evidence,
)
from custom_components.freshairiq.support_incident import build_support_incident, classify_support_code, sensor_diagnosis

UTC = timezone.utc
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def _line(record):
    return json.dumps(record, separators=(",", ":")) + "\n"


def _offsets(texts, name="2026-12-01.jsonl", start=0):
    rows, end = [], start
    for text in texts:
        end += len(text.encode("utf-8"))
        rows.append((name, text, end))
    return rows


def _lines(records, name="2026-12-01.jsonl", start=0):
    return _offsets([_line(record) for record in records], name, start)


def _rec(hour, sessions=0, **extra):
    stamp = (datetime(2026, 12, 1, tzinfo=UTC) + timedelta(hours=hour)).isoformat()
    record = {"schema_version": 15, "freshairiq_version": "1.1.1", "timestamp": stamp, "reason": "idle_sample", "rooms": []}
    if sessions:
        record["completed_sessions"] = [{"event_id": f"bath:{stamp}:{i}", "key": "bath"} for i in range(sessions)]
    record.update(extra)
    return record


# ----------------------------------------------------------------------------- selection


def test_selection_is_oldest_first_after_the_position_and_counts_the_rest_cheaply():
    records = [_rec(h, sessions=1 if h in (3, 8) else 0) for h in range(10)]
    lines = _lines(records)
    lines += _offsets(["\n", "{broken\n", "[1]\n"], start=lines[-1][2])
    budget = sum(len(_line(record).encode()) for record in records[3:6])
    # the reader starts after the confirmed position (the end of the line of records[2])
    out = backlog.select_backlog(lines[3:], compact=lambda r: {**r, "c": 1}, max_bytes=budget)
    assert [r["timestamp"] for r in out["records"]] == [r["timestamp"] for r in records[3:6]]
    assert all(r["c"] == 1 for r in out["records"]) and out["selected_sessions"] == 1 and out["selected_records"] == 3
    # the position after the batch: the last selected line, anchored by its digest
    assert out["progress"] == {"2026-12-01.jsonl": {"bytes": lines[5][2], "tail": backlog.line_digest(lines[5][1]),
                                                    "tail_len": len(lines[5][1].encode())}}
    # behind the budget lines are only counted, also the two broken ones (they are not read)
    assert out["remaining_records"] == 6 and out["remaining_sessions"] == 1
    assert out["remaining_bytes"] == sum(len(_line(record).encode()) for record in records[6:]) + len("{broken\n") + len("[1]\n")
    assert out["first_remaining_at"] == records[6]["timestamp"] and out["read_errors"] == 0  # unparsed behind the budget
    assert out["first_selected_at"] == records[3]["timestamp"] and out["last_selected_at"] == records[5]["timestamp"]
    full = backlog.select_backlog(lines, compact=lambda r: r)
    assert len(full["records"]) == 10 and full["read_errors"] == 2 and not full["remaining_records"]
    assert full["progress"]["2026-12-01.jsonl"]["bytes"] == lines[-1][2]  # broken lines are passed over for good
    assert backlog.progress_entry("x\n", 2) == {"bytes": 2, "tail": backlog.line_digest("x"), "tail_len": 2}


def test_records_sharing_a_time_or_written_late_are_never_passed_over():
    same = [_rec(5, sessions=1, n=index) for index in range(7)]  # more records with one time than a batch holds
    late = [_rec(1, sessions=1, n="late")]  # written after them with an older time
    lines = _lines(same + late)
    sent, position, rounds = [], 0, 0
    while True:
        out = backlog.select_backlog(lines[position:], compact=lambda r: r, max_records=3)
        sent += out["records"]
        rounds += 1
        if not out["remaining_records"]:
            break
        position = next(i for i, row in enumerate(lines) if row[2] == out["progress"]["2026-12-01.jsonl"]["bytes"]) + 1
    assert [r["n"] for r in sent] == [0, 1, 2, 3, 4, 5, 6, "late"] and rounds == 3


def test_selection_respects_the_record_budget_ranges_and_periods_without_consent():
    records = [_rec(h, sessions=1) for h in range(6)]
    out = backlog.select_backlog(_lines(records), compact=lambda r: r, max_records=2)
    assert len(out["records"]) == 2 and out["remaining_records"] == 4 and out["remaining_sessions"] == 4
    ranges = [{"from": records[1]["timestamp"], "until": records[3]["timestamp"]}]
    recovery = backlog.select_backlog(_lines(records), compact=lambda r: r, ranges=ranges)
    assert [r["timestamp"] for r in recovery["records"]] == [records[i]["timestamp"] for i in (1, 2, 3)]  # inclusive
    assert recovery["progress"]["2026-12-01.jsonl"]["bytes"] == _lines(records)[-1][2]  # the rest is passed over
    skipped = backlog.select_backlog(_lines(records), compact=lambda r: r, skip=ranges)
    assert [r["timestamp"] for r in skipped["records"]] == [records[i]["timestamp"] for i in (0, 3, 4, 5)]
    assert "skipped_records" not in skipped and "skipped_sessions" not in skipped  # nothing of the period is counted
    # behind the budget: periods without consent, recovery ranges and broken session lines
    behind = _lines(records) + [("x", '{"timestamp":"2026-12-01T04:30:00+00:00","completed_sessions":[{broken\n', 1)]
    late = backlog.select_backlog(behind, compact=lambda r: r, skip=ranges, max_records=1)
    assert late["remaining_records"] == 3 and late["read_errors"] == 1
    bounded = backlog.select_backlog(_lines(records), compact=lambda r: r, ranges=[{"from": records[0]["timestamp"], "until": records[4]["timestamp"]}],
                                     skip=ranges, max_records=1)
    assert bounded["remaining_records"] == 2
    # unknown times are kept, never lost; a period without consent never holds them, a recovery range does not either
    assert backlog.select_backlog([("x", '{"rooms":[]}\n', 13)], compact=lambda r: r, skip=ranges)["records"] == [{"rooms": []}]
    assert backlog.select_backlog([("x", '{"rooms":[]}\n', 13)], compact=lambda r: r, ranges=ranges)["records"] == []
    assert backlog.first_day_to_read(None) is None and backlog.first_day_to_read({"timestamp": "bad"}) is None
    assert backlog.first_day_to_read({"timestamp": "2026-12-03T00:30:00+01:00"}) == "2026-12-02"


def test_migration_from_the_timestamp_cursor_selects_its_time_again_and_recovers_what_it_passed_over():
    first = [_rec(h) for h in range(3)]
    second = [_rec(25), _rec(25, n="sibling"), _rec(24.5, n="late", completed_sessions=[{"started_at": "2026-12-02T00:00:00+00:00"},
                                                                                         {"started_at": "bad"}, "x"]),
              _rec(26), _rec(27, n="cursor"), _rec(27, n="after"), _rec(20, n="older"), _rec(28)]
    old = _lines(first, "2026-11-29.jsonl")
    lines = old + _lines([{"rooms": []}], "2026-11-30.jsonl") + [("2026-11-30.jsonl", "\n", 20)] + _lines(second, "2026-12-02.jsonl")
    cursor = {"timestamp": second[4]["timestamp"], "record_id": "c"}
    migrated = backlog.migrated_progress(lines, cursor)
    progress = migrated["progress"]
    # files before the cursor day (less one) count as confirmed; from there up to the first record at or after the cursor time
    assert progress["2026-11-29.jsonl"]["bytes"] == old[-1][2]
    position = _lines(second, "2026-12-02.jsonl")
    assert progress["2026-12-02.jsonl"]["bytes"] == position[3][2]
    # the sibling of a shared time and the late session (back to its start, less ten minutes) are recovered
    assert migrated["ranges"] == [{"from": "2026-12-01T23:50:00+00:00", "until": second[1]["timestamp"]}]
    assert backlog.migrated_progress(lines, None) == {"progress": {}, "ranges": []}
    broken = [("2026-12-02.jsonl", _line(_rec(25)), 10), ("2026-12-02.jsonl", '{"timestamp":"2026-12-02T01:00:00+00:00","completed_sessions":[{x\n', 20)]
    assert backlog.migrated_progress(broken, cursor)["ranges"] == [{"from": "2026-12-02T01:00:00+00:00", "until": "2026-12-02T01:00:00+00:00"}]
    # a line without a time went out with every selection of the timestamp cursor
    assert backlog.migrated_progress([("2026-12-02.jsonl", '{"rooms":[]}\n', 13)], cursor)["progress"]["2026-12-02.jsonl"]["bytes"] == 13


def test_ranges_are_merged_bounded_and_periods_without_consent_only_widen():
    assert backlog.merge_ranges([{"from": "2026-12-01T02:00:00+00:00", "until": "2026-12-01T03:00:00+00:00"},
                                 {"from": "2026-12-01T00:00:00+00:00", "until": "2026-12-01T01:00:00+00:00"},
                                 {"from": "2026-12-01T01:20:00+00:00", "until": "2026-12-01T01:25:00+00:00"},
                                 {"from": "2026-12-01T00:10:00+00:00", "until": "2026-12-01T00:20:00+00:00"},
                                 {"from": "bad", "until": "x"}, "x"]) == [
        {"from": "2026-12-01T00:00:00+00:00", "until": "2026-12-01T01:25:00+00:00"},
        {"from": "2026-12-01T02:00:00+00:00", "until": "2026-12-01T03:00:00+00:00"}]
    many = [{"from": f"2026-12-{day:02d}T00:00:00+00:00", "until": f"2026-12-{day:02d}T01:00:00+00:00"} for day in range(1, 31)]
    bounded = backlog.merge_ranges(many)
    assert len(bounded) == backlog.TRANSPORT_MAX_GAPS and bounded[0]["from"] == many[0]["from"] and bounded[-1]["until"] == many[-1]["until"]
    assert backlog.recovery_ranges(None) == [] and backlog.recovery_ranges({"cursor": {}}) == []
    assert backlog.recovery_ranges({"from": many[0]["from"], "until": many[0]["until"], "cursor": {}}) == [many[0]]
    assert backlog.recovery_ranges({"ranges": many[:2]}) == many[:2]
    gaps = []
    for day in range(1, 31):
        for hour in (0, 2, 4):
            gaps = backlog.add_consent_gap(gaps, {"from": f"2026-12-{day:02d}T{hour:02d}:00:00+00:00", "until": f"2026-12-{day:02d}T{hour:02d}:30:00+00:00"})
    # never more than the bound, never less excluded: every period is still covered
    assert len(gaps) == backlog.CONSENT_MAX_GAPS
    for day in range(1, 31):
        for hour in (0, 2, 4):
            assert backlog._in_ranges(f"2026-12-{day:02d}T{hour:02d}:15:00+00:00", gaps)
    # periods older than every retained file fold into the leading period from the floor
    folded = backlog.add_consent_gap(gaps, {"from": "2026-12-31T00:00:00+00:00", "until": "2026-12-31T01:00:00+00:00"},
                                     horizon="2026-12-10T00:00:00+00:00")
    assert folded[0]["from"] == backlog.CONSENT_FLOOR and backlog._in_ranges("2026-11-01T00:00:00+00:00", folded)
    assert backlog._in_ranges("2026-12-20T00:15:00+00:00", folded) and not backlog._in_ranges("2026-12-31T02:00:00+00:00", folded)
    assert backlog.add_consent_gap(None, {"from": "2026-12-01T00:00:00+00:00", "until": "2026-12-01T00:00:00+00:00"}) == [
        {"from": "2026-12-01T00:00:00+00:00", "until": "2026-12-01T00:00:00+00:00"}]


def test_sampling_gaps_inside_the_selection_name_their_likely_cause():
    records = [_rec(0), _rec(2, record_type="event", reason="state_change"), _rec(5), _rec(5.5), {"timestamp": "bad"}, _rec(9)]
    out = backlog.select_backlog(_lines(records), compact=lambda r: r)
    assert out["sampling_gaps"] == [
        {"cause": "not_running", "from": records[0]["timestamp"], "until": records[1]["timestamp"]},
        {"cause": "recording_interrupted", "from": records[1]["timestamp"], "until": records[2]["timestamp"]}]
    many = [_rec(hour * 2) for hour in range(30)]
    assert len(backlog.select_backlog(_lines(many), compact=lambda r: r)["sampling_gaps"]) == backlog.TRANSPORT_MAX_GAPS
    # no gap across a period passed over without consent: the records were there, they are just not sent
    paused = backlog.select_backlog(_lines(many[:4]), compact=lambda r: r, skip=[{"from": many[1]["timestamp"], "until": many[3]["timestamp"]}])
    assert "sampling_gaps" not in paused and len(paused["records"]) == 2


def test_rejections_gaps_recovery_and_completeness():
    assert backlog.rejection_kind(422, {"error": "privacy_guard_rejected"}) == "content"
    assert backlog.rejection_kind(413, {}) == "content" and backlog.rejection_kind(400, None) == "content"
    assert backlog.rejection_kind(409, {"detail": "batch_metadata_conflict"}) == "conflict"
    for reply in ({"error": "slot_expired"}, {"error": "schedule_revoked"}, {"error": "batch_foreign"}, {}):
        assert backlog.rejection_kind(409, reply) is None
    assert backlog.rejection_kind(503, {}) is None
    gaps = backlog.add_gap(None, {"cause": "unknown_cause"})
    assert gaps == []
    gaps = backlog.add_gap(gaps, {"cause": "no_consent", "from": "a", "until": "b", "records": None})
    gaps = backlog.add_gap(gaps, {"cause": "no_consent", "from": "a", "until": "b", "records": 3})
    assert gaps == [{"cause": "no_consent", "from": "a", "until": "b", "records": 3}]
    for index in range(30):
        gaps = backlog.add_gap(gaps, {"cause": "storage_limit", "day": str(index)})
    assert len(gaps) == backlog.TRANSPORT_MAX_GAPS and gaps[-1]["day"] == "29"
    cursor = backlog.recovery_cursor("2026-12-01T00:00:00+00:00")
    assert cursor["record_id"] == backlog.RECOVERY_CURSOR_ID
    selection = {"selected_records": 1, "selected_sessions": 1, "selected_bytes": 10,
                 "remaining_records": 2, "remaining_bytes": 20, "remaining_sessions": 1, "read_errors": 1,
                 "first_selected_at": "2026-12-11T12:00:00+00:00"}
    contract = backlog.completeness(selection, cursor={"timestamp": "2026-12-11T11:00:00+00:00", "record_id": "r"}, gaps=gaps,
                                    now=NOW, oldest_available="2026-11-13T00:00:00+00:00", failed_cycles=2)
    assert contract["unconfirmed_records"] == 3 and contract["unconfirmed_sessions"] == 2 and contract["unconfirmed_bytes"] == 30
    assert contract["backlog_complete_in_batch"] is False and contract["backlog_age_seconds"] == 86400
    assert contract["confirmed_until"] == "2026-12-11T11:00:00+00:00" and "not_consented_records" not in contract
    assert contract["failed_cycles"] == 2 and len(contract["known_gaps"]) == backlog.TRANSPORT_MAX_GAPS
    empty = backlog.completeness({"first_remaining_at": "bad"}, cursor=cursor, gaps=None, now=NOW)
    assert "confirmed_until" not in empty and "backlog_age_seconds" not in empty and empty["known_gaps"] == []
    assert empty["backlog_complete_in_batch"] is True and "oldest_available_at" not in empty


def test_migration_of_dropped_boundaries_and_mixed_histories():
    dropped = {"dropped_record_cursor": {"timestamp": "2026-12-01T00:00:00+00:00"}, "package_bound_at": "x", "open_batch": {"batch_id": "b"}}
    evidence = backlog.migrate_transport_state(dropped, weekly=False, now=NOW)
    assert "open_batch" not in dropped and "dropped_record_cursor" not in dropped and "package_bound_at" not in dropped
    assert evidence == [{"cause": "historical_cursor_gap", "status": "resent", "until": "2026-12-01T00:00:00+00:00"}]
    bound = {"dropped_record_bound_at": "2026-12-02T00:00:00+00:00"}
    assert backlog.migrate_transport_state(bound, weekly=False, now=NOW)[0]["until"] == "2026-12-02T00:00:00+00:00"
    mixed = {"upload_settled_at": "2026-12-05T10:00:00+00:00", "last_success_at": "2026-12-06T10:00:00+00:00",
             "last_record_cursor": {"timestamp": "2026-12-06T09:00:00+00:00", "record_id": "r"}}
    gap = backlog.migrate_transport_state(mixed, weekly=False, now=NOW)
    assert mixed["transport_recovery"] == {"from": "2026-12-04T07:00:00+00:00", "until": "2026-12-05T10:00:00+00:00"}
    assert gap[0]["status"] == "recovering" and mixed["transport_contract_version"] == backlog.TRANSPORT_CONTRACT_VERSION
    weekly = dict(mixed, transport_recovery=None)
    backlog.migrate_transport_state(weekly, weekly=True, now=NOW)
    assert weekly["transport_recovery"]["from"] == "2026-11-28T07:00:00+00:00"
    # a settled send without a later delivery, or without a cursor, leaves nothing to recover
    for state in ({"upload_settled_at": "2026-12-05T10:00:00+00:00", "last_success_at": "2026-12-04T10:00:00+00:00"},
                  {"upload_settled_at": "2026-12-05T10:00:00+00:00", "last_success_at": "2026-12-06T10:00:00+00:00"},
                  {"last_success_at": "2026-12-06T10:00:00+00:00"}):
        assert backlog.migrate_transport_state(state, weekly=False, now=NOW) == [] and "transport_recovery" not in state


def test_rotation_and_removal_gaps():
    cursor = {"timestamp": "2026-11-01T00:00:00+00:00"}
    assert backlog.rotation_gap(cursor, "2026-11-13T00:00:00+00:00", NOW, 30)["cause"] == "retention_rotation"
    assert backlog.rotation_gap({"timestamp": "2026-12-01T00:00:00+00:00"}, "2026-12-05T00:00:00+00:00", NOW, 30)["cause"] == "storage_limit"
    assert backlog.rotation_gap(cursor, "2026-11-02T00:00:00+00:00", NOW, 30) is None
    assert backlog.rotation_gap(None, "2026-11-13T00:00:00+00:00", NOW, 30) is None
    assert backlog.rotation_gap(cursor, None, NOW, 30) is None
    rows = [{"cause": "storage_limit", "day": "2026-12-01", "unconfirmed_records": 3, "unconfirmed_sessions": 1, "records": 9},
            {"cause": "retention_rotation", "day": "2026-11-01", "unconfirmed_records": 0},
            {"cause": "storage_limit", "day": "2026-12-02"}, {"cause": "other"}, "x"]
    assert backlog.removal_gaps(rows) == [{"cause": "storage_limit", "day": "2026-12-01", "unconfirmed_records": 3, "unconfirmed_sessions": 1}]
    assert backlog.removal_gaps(None) == []


# ----------------------------------------------------------------------------- chunks


def _export(records):
    return {"schema_version": 15, "freshairiq_version": "1.1.1", "exported_at": "2026-12-12T12:00:00+00:00",
            "field_test": {"anonymous_installation_id": "faiq-install-backlog"}, "records": records}


def test_chunks_leave_out_refused_and_oversized_records_and_carry_the_completeness_contract():
    records = [_rec(h, blob="x" * 600) for h in range(6)]
    records[2]["blob"] = "y" * 20000  # alone larger than a chunk
    ids = [_record_transport_id(record) for record in records]
    omitted: list = []
    contract = {"contract_version": 1, "backlog_complete_in_batch": False, "known_gaps": [{"cause": "no_consent", "from": "bath"}]}
    chunks = build_upload_chunks(_export(records), exclude_ids=[ids[0]], omitted=omitted, completeness=contract, max_chunk_bytes=9000)
    sent = [record_id for chunk in chunks for record_id in chunk["record_ids"]]
    assert sent == [ids[1], ids[3], ids[4], ids[5]] and omitted == [{"record_id": ids[2], "timestamp": records[2]["timestamp"],
                                                                     "bytes": omitted[0]["bytes"]}]
    transport = chunks[0]["metadata"]["transport"]
    assert transport["full_retained_history"] is False and transport["completeness"]["contract_version"] == 1
    assert chunks[-1]["cursor_after"]["record_id"] == ids[5]
    only_big = build_upload_chunks(_export([records[2]]), omitted=[], max_chunk_bytes=9000)
    assert len(only_big) == 1 and only_big[0]["records"] == []
    with pytest.raises(ValueError):
        build_upload_chunks(_export([records[2]]), max_chunk_bytes=9000)  # without an omitted list: unchanged
    complete = build_upload_chunks(_export(records[:1]), completeness={"backlog_complete_in_batch": True})
    assert complete[0]["metadata"]["transport"]["full_retained_history"] is True


# ----------------------------------------------------------------------------- local storage


class _Store(storage.DiagnosticsStorageMixin):
    def __init__(self, directory: Path):
        self.directory = directory

    def _append_line(self, path, line):
        self.directory.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)


def _day_file(directory: Path, day: str, records):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{day}.jsonl"
    path.write_text("".join("\n" if record == {} else _line(record) for record in records), encoding="utf-8")
    return path


def _position(path: Path, lines: int):
    texts = path.read_text(encoding="utf-8").splitlines(keepends=True)[:lines]
    return backlog.progress_entry(texts[-1], len("".join(texts).encode("utf-8")))


def test_storage_limit_removes_confirmed_days_first_then_routine_rows_then_unconfirmed_days(tmp_path, monkeypatch):
    directory = tmp_path / "diag"
    now = datetime(2026, 12, 12, 9, tzinfo=UTC)
    rows = lambda day, sessions: [  # noqa: E731
        {"timestamp": f"{day}T0{h}:00:00+00:00", "reason": "idle_sample", "blob": "x" * 300} for h in range(4)] + [
        {"timestamp": f"{day}T08:00:00+00:00", "reason": "session_completed", "completed_sessions": [{"event_id": day}] * sessions}] + [{}]
    days = {day: _day_file(directory, day, rows(day, 1)) for day in ("2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11")}
    today = _day_file(directory, "2026-12-12", rows("2026-12-12", 0))
    sizes = {day: path.stat().st_size for day, path in days.items()}
    store = _Store(directory)
    store.transport_active = True
    # the hub confirmed 12-08 completely (the empty last line counts as confirmed) and 12-09 up to its fourth idle row
    store.transport_progress = {"2026-12-08.jsonl": _position(days["2026-12-08"], 5), "2026-12-09.jsonl": _position(days["2026-12-09"], 4)}
    # 1. only the confirmed day goes
    monkeypatch.setattr(storage, "DIAGNOSTICS_MAX_TOTAL_BYTES", sum(sizes.values()) + today.stat().st_size - 1)
    store._apply_storage_limit(now)
    assert not days["2026-12-08"].exists() and days["2026-12-09"].exists()
    removal = store._load_removals()[-1]
    assert removal["cause"] == "storage_limit" and removal["day"] == "2026-12-08" and "unconfirmed_records" not in removal
    # 2. then the routine idle rows of unconfirmed days (sessions stay)
    monkeypatch.setattr(storage, "DIAGNOSTICS_MAX_TOTAL_BYTES", sizes["2026-12-09"] + sizes["2026-12-10"] + sizes["2026-12-11"] + today.stat().st_size - 1)
    store._apply_storage_limit(now)
    compacted = store._load_removals()[-1]
    # its idle rows lie before the confirmed position: nothing unconfirmed was removed; the last confirmed one stays as the anchor
    assert compacted["compacted"] is True and compacted["records"] == 3 and "unconfirmed_records" not in compacted
    assert compacted["day"] == "2026-12-09"
    text = days["2026-12-09"].read_text()
    assert "session_completed" in text and text.count("idle_sample") == 1
    # the send finds its position in the rewritten file again: right after the anchor, before the session
    assert store._confirmed_offset(days["2026-12-09"]) == len(text.splitlines(keepends=True)[0].encode())
    # 3. at last unconfirmed days, with the lost sessions counted; today's file always stays
    monkeypatch.setattr(storage, "DIAGNOSTICS_MAX_TOTAL_BYTES", 1)
    store._apply_storage_limit(now)
    assert today.exists() and not any(path.exists() for path in days.values())
    rows = store._load_removals()
    assert [row["unconfirmed_records"] for row in rows if row.get("compacted") and row["day"] in ("2026-12-10", "2026-12-11")] == [4, 4]
    lost = [row for row in rows if not row.get("compacted") and row["day"] in ("2026-12-09", "2026-12-10", "2026-12-11")]
    assert sum(row.get("unconfirmed_sessions", 0) for row in lost) == 3  # the session of 12-08 was confirmed
    assert backlog.removal_gaps(store._load_removals())  # the loss shows up as a known gap


def test_storage_without_automatic_send_keeps_the_old_order_and_handles_io_errors(tmp_path, monkeypatch):
    directory = tmp_path / "diag"
    now = datetime(2026, 12, 12, 9, tzinfo=UTC)
    store = _Store(directory)
    assert list(store._record_lines()) == [] and store._oldest_record_timestamp() is None
    old = _day_file(directory, "2026-11-01", [_rec(1)])
    unreadable = _day_file(directory, "2026-10-30", [_rec(0)])
    newer = _day_file(directory, "2026-12-10", [{"reason": "idle_sample"}, _rec(2)])
    _day_file(directory, "2026-12-12", [_rec(3)])
    (directory / "notes.jsonl").write_text("{}\n", encoding="utf-8")
    real_stat = Path.stat
    with monkeypatch.context() as patch:  # a rotated day whose size cannot be read is still removed
        patch.setattr(Path, "stat", lambda self, *a, **k: (_ for _ in ()).throw(OSError("stat")) if self == unreadable else real_stat(self, *a, **k))
        store._rotate_files(now)
    assert not old.exists() and not unreadable.exists() and store._load_removals()[0]["cause"] == "retention_rotation"
    monkeypatch.setattr(storage, "DIAGNOSTICS_MAX_TOTAL_BYTES", 10**9)
    store._apply_storage_limit(now)
    assert newer.exists()
    monkeypatch.setattr(storage, "DIAGNOSTICS_MAX_TOTAL_BYTES", 1)
    notes = directory / "notes.jsonl"
    with monkeypatch.context() as patch:  # a size that cannot be read is not counted (and that day stays)
        patch.setattr(Path, "stat", lambda self, *a, **k: (_ for _ in ()).throw(OSError("stat")) if self == notes else real_stat(self, *a, **k))
        store._apply_storage_limit(now)
    assert not newer.exists() and notes.exists()
    store._apply_storage_limit(now)
    assert not notes.exists()
    # unreadable files: a failed size keeps the day, a failed summary still removes it, a failed evidence write is ignored
    broken = _day_file(directory, "2026-12-11", [_rec(4)])
    monkeypatch.setattr(Path, "stat", lambda self, *a, **k: (_ for _ in ()).throw(OSError("stat")) if self == broken else real_stat(self, *a, **k))
    assert store._remove_day_file(broken, "storage_limit", now) == 0
    assert store._compact_routine(broken, now) == 0
    monkeypatch.setattr(Path, "stat", real_stat)
    assert broken.exists()
    with monkeypatch.context() as patch:
        patch.setattr(store, "_file_summary", lambda path, keep=None: (_ for _ in ()).throw(UnicodeDecodeError("utf-8", b"", 0, 1, "x")))
        assert store._remove_day_file(broken, "retention_rotation", now) > 0 and not broken.exists()
    nothing = _day_file(directory, "2026-12-09", [_rec(5, reason="session_completed")])
    assert store._compact_routine(nothing, now) == 0
    real_replace = Path.replace
    monkeypatch.setattr(Path, "replace", lambda self, target: (_ for _ in ()).throw(OSError("full")))
    routine = _day_file(directory, "2026-12-08", [_rec(6)])
    assert store._compact_routine(routine, now) == 0 and not routine.with_suffix(".jsonl.tmp").exists()
    store._note_removal(routine, "storage_limit", now, {"records": 1})  # evidence write fails silently
    monkeypatch.setattr(Path, "replace", real_replace)
    (directory / "record_removals.json").write_text("{bad", encoding="utf-8")
    assert store._load_removals() == []


def test_streamed_lines_skip_confirmed_days_and_report_unreadable_files(tmp_path, monkeypatch):
    directory = tmp_path / "diag"
    store = _Store(directory)
    _day_file(directory, "2026-12-01", [_rec(1)])
    _day_file(directory, "2026-12-02", [{"rooms": []}, _rec(25)])
    (directory / "zz-other.jsonl").write_text(_line(_rec(30)), encoding="utf-8")
    assert [name for name, _ in store._record_lines("2026-12-02")] == ["2026-12-02.jsonl", "2026-12-02.jsonl", "zz-other.jsonl"]
    assert store._oldest_record_timestamp() == _rec(1)["timestamp"]
    errors: list = []
    real_open = Path.open
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: (_ for _ in ()).throw(OSError("gone")) if self.name.startswith("2026-12-01") else real_open(self, *a, **k))
    assert len(list(store._record_lines(None, errors))) == 3 and errors == ["2026-12-01.jsonl"]
    assert len(list(store._record_lines())) == 3


def test_d7_evidence_is_written_at_most_twice_and_kept_apart_from_the_jsonl_history(tmp_path, monkeypatch):
    directory = tmp_path / "diag"
    store = _Store(directory)
    start = datetime(2026, 12, 1, 10, tzinfo=UTC)
    day = directory / "2026-12-01.jsonl"
    store._append_activity(day, _line(_rec(1)), start)  # no identity and no history: a new installation
    evidence = json.loads((directory / "retention_7d.json").read_text())
    assert evidence["cohort_kind"] == "new_installation" and evidence["cohort_started_at"] == start.isoformat()
    writes = []
    real = storage._write_json
    monkeypatch.setattr(storage, "_write_json", lambda path, value: (writes.append(path), real(path, value)))
    for hours in (1, 100, 167):
        store._append_activity(day, _line(_rec(2)), start + timedelta(hours=hours))
    assert writes == []
    store._append_activity(day, _line(_rec(3)), start + timedelta(hours=170))
    assert len(writes) == 1 and store._retention_7d(start + timedelta(hours=171))["status"] == "retained"
    store._append_activity(day, _line(_rec(4)), start + timedelta(hours=180))
    assert len(writes) == 1  # once retained, nothing is written again
    # an existing installation (identity older than a day) starts its cohort now; a failed write is tried again
    other = _Store(tmp_path / "other")
    other.directory.mkdir()
    (other.directory / "field_test_identity.json").write_text(json.dumps({"created_at": "2026-01-01T00:00:00+00:00"}))
    monkeypatch.setattr(storage, "_write_json", lambda path, value: (_ for _ in ()).throw(OSError("full")))
    other._note_retention_activity(start)
    assert other._retention_evidence == {}
    monkeypatch.setattr(storage, "_write_json", real)
    other._note_retention_activity(start)
    assert other._retention_evidence["cohort_kind"] == "existing_installation"
    fresh = _Store(tmp_path / "fresh")
    assert fresh._retention_7d(start)["status"] == "not_measured"
    # an unload is kept only before an undecided window; a failed write keeps nothing (the window stays unknown)
    fresh._note_retention_unload(start)
    assert fresh._retention_evidence == {} and not (fresh.directory / "retention_7d.json").exists()
    unloaded = _Store(tmp_path / "unloaded")
    unloaded._append_activity(unloaded.directory / "2026-12-01.jsonl", _line(_rec(1)), start)
    monkeypatch.setattr(storage, "_write_json", lambda path, value: (_ for _ in ()).throw(OSError("full")))
    unloaded._note_retention_unload(start + timedelta(hours=1))
    assert "stopped_at" not in unloaded._retention_evidence
    monkeypatch.setattr(storage, "_write_json", real)
    unloaded._retention_evidence = None  # read again from the file
    unloaded._note_retention_unload(start + timedelta(hours=1))
    assert json.loads((unloaded.directory / "retention_7d.json").read_text())["stopped_at"] == (start + timedelta(hours=1)).isoformat()
    # running again only after the window: shown absence, nothing is written again
    unloaded._append_activity(unloaded.directory / "2026-12-09.jsonl", _line(_rec(2)), start + timedelta(hours=200))
    assert unloaded._retention_7d(start + timedelta(hours=201))["status"] == "not_retained"
    # running in the window while the evidence cannot be written: the unload no longer shows anything in this run
    blocked = _Store(tmp_path / "blocked")
    blocked._retention_evidence = {"contract_version": 2, "cohort_kind": "new_installation", "cohort_started_at": start.isoformat(),
                                   "stopped_at": (start + timedelta(hours=1)).isoformat()}
    monkeypatch.setattr(storage, "_write_json", lambda path, value: (_ for _ in ()).throw(OSError("full")))
    blocked._append_activity(blocked.directory / "2026-12-08.jsonl", _line(_rec(5)), start + timedelta(hours=170))
    monkeypatch.setattr(storage, "_write_json", real)
    blocked._append_activity(blocked.directory / "2026-12-09.jsonl", _line(_rec(6)), start + timedelta(hours=200))
    assert blocked._retention_7d(start + timedelta(hours=201))["status"] == "insufficient_observation"
    writes.clear()
    monkeypatch.setattr(storage, "_write_json", lambda path, value: (writes.append(path), real(path, value)))
    unloaded._append_activity(unloaded.directory / "2026-12-09.jsonl", _line(_rec(3)), start + timedelta(hours=201))
    assert writes == []


def test_d7_contract_distinguishes_unmeasured_pending_retained_shown_absence_and_unknown():
    start = datetime(2026, 12, 1, tzinfo=UTC)
    assert advance_retention(None, now=start.replace(tzinfo=None))["cohort_started_at"] == start.isoformat()
    created = (start - timedelta(hours=5)).isoformat()
    new = advance_retention({}, now=start, identity_created_at=created)
    assert new == {"contract_version": 2, "cohort_kind": "new_installation", "cohort_started_at": created}
    assert advance_retention({}, now=start, identity_created_at="2026-01-01T00:00:00+00:00")["cohort_kind"] == "existing_installation"
    assert advance_retention({}, now=start, identity_created_at="naive-or-broken")["cohort_kind"] == "existing_installation"
    assert advance_retention({}, now=start, identity_created_at="2026-11-30T23:00:00")["cohort_started_at"] == start.isoformat()
    # evidence of contract 1 (before this hotfix) is read unchanged
    cohort = {"contract_version": 1, "cohort_kind": "new_installation", "cohort_started_at": start.isoformat()}
    assert advance_retention(cohort, now=start + timedelta(hours=10)) is None
    assert advance_retention(cohort, now=start + timedelta(hours=192)) is None
    assert advance_retention(cohort, now=start - timedelta(hours=1)) is None
    retained = advance_retention(cohort, now=start + timedelta(hours=168))
    assert retained["d7_activity_at"] == (start + timedelta(hours=168)).isoformat()
    just_before_end = advance_retention(cohort, now=start + timedelta(hours=192) - timedelta(seconds=1))
    assert just_before_end["d7_activity_at"] == (start + timedelta(hours=192) - timedelta(seconds=1)).isoformat()
    assert retention_contract(None, now=start)["status"] == "not_measured"
    assert retention_contract(cohort, now=start + timedelta(hours=10))["status"] == "not_measurable_yet"
    pending = retention_contract(cohort, now=start + timedelta(hours=170))
    assert pending["status"] == "in_window" and "retained" not in pending and pending["observation_complete"] is False
    # no activity seen until the window ended is no proof of absence (outage, restart, missing evidence): unknown
    expired = retention_contract(cohort, now=start + timedelta(hours=192))
    assert expired["status"] == "insufficient_observation" and expired["reason"] == "no_observation_basis"
    assert expired["observed"] is False and expired["observation_complete"] is False and "retained" not in expired
    done = retention_contract(retained, now=start + timedelta(hours=400))
    assert done["retained"] is True and done["observed"] is True and done["observation_complete"] is True and done["status"] == "retained"
    assert retention_contract({**cohort, "cohort_kind": "odd"}, now=start)["cohort_kind"] == "existing_installation"
    assert retention_contract({**cohort, "d7_activity_at": start.isoformat()}, now=start + timedelta(hours=200))["status"] == "insufficient_observation"


def test_d7_absence_is_shown_only_by_an_unload_before_the_window_and_the_next_activity_after_it():
    start = datetime(2026, 12, 1, tzinfo=UTC)
    cohort = {"contract_version": 2, "cohort_kind": "new_installation", "cohort_started_at": start.isoformat()}
    stopped = note_retention_stop(cohort, now=start + timedelta(hours=100))
    assert stopped["stopped_at"] == (start + timedelta(hours=100)).isoformat()
    assert note_retention_stop(cohort, now=start + timedelta(hours=168)) is None  # an unload in the window shows nothing
    assert note_retention_stop(None, now=start) is None
    assert note_retention_stop({**cohort, "d7_activity_at": "x"}, now=start) is None
    # running again before the window: the unload no longer covers it
    assert advance_retention(stopped, now=start + timedelta(hours=101)) == cohort
    # running again only after the window: FreshAirIQ did not run in it
    absent = advance_retention(stopped, now=start + timedelta(hours=195))
    assert absent["d7_absence"] == {"stopped_at": stopped["stopped_at"], "resumed_at": (start + timedelta(hours=195)).isoformat()}
    assert advance_retention(absent, now=start + timedelta(hours=196)) is None and note_retention_stop(absent, now=start) is None
    lost = retention_contract(absent, now=start + timedelta(hours=196))
    assert lost["status"] == "not_retained" and lost["retained"] is False and lost["observed"] is True
    assert lost["observation_complete"] is True and lost["observation_basis"] == "unloaded_through_window"
    # running again in the window: retained
    assert advance_retention(stopped, now=start + timedelta(hours=170))["d7_activity_at"] == (start + timedelta(hours=170)).isoformat()
    # an unload whose time cannot be read proves nothing
    assert advance_retention({**cohort, "stopped_at": "bad"}, now=start + timedelta(hours=195)) is None
    # periods without consent: what lies in them is not used
    pause = [{"from": (start + timedelta(hours=160)).isoformat(), "until": (start + timedelta(hours=175)).isoformat()}, "x", {"from": "bad"}]
    in_pause = retention_contract({**cohort, "d7_activity_at": (start + timedelta(hours=170)).isoformat()}, now=start + timedelta(hours=200), excluded=pause)
    assert in_pause["status"] == "insufficient_observation" and in_pause["reason"] == "no_consent" and "retained" not in in_pause
    after_pause = retention_contract({**cohort, "d7_activity_at": (start + timedelta(hours=180)).isoformat()}, now=start + timedelta(hours=200), excluded=pause)
    assert after_pause["status"] == "retained"
    assert retention_contract(absent, now=start + timedelta(hours=200), excluded=pause)["reason"] == "no_consent"
    assert retention_contract(cohort, now=start + timedelta(hours=170), excluded=pause)["status"] == "insufficient_observation"


# ----------------------------------------------------------------------------- session evidence


def _quality(passed=True, changes=3, temperature=2, humidity=1):
    return {"timestamp_gate_passed": passed, "fresh_reports": changes, "temperature_reports": temperature, "humidity_reports": humidity}


def test_measurement_contract_names_the_gate_sensor_and_unchanged_reports():
    room = {"session_active": True, "session_close_temperature_feedback": True,
            "session_climate_report_state": {
                "0": {"available": True, "changes": {"temperature": 1, "humidity": 1}},
                "1": {"available": False, "changes": {"temperature": 9}},
                "2": {"available": True, "changes": {"temperature": "x"}},
                "3": {"reports": {}}},
            "session_climate_report_counts": {"0": 5, "1": 9, "2": 1}}
    contract = session_measurement_contract(room, _quality(), final_measurement=True)
    evidence = contract["measurement_evidence"]
    assert contract["measurement_contract_version"] == 1 and contract["measurement_gate_kind"] == GATE_VALUE_CHANGES
    assert evidence["gate_sensor_reports"] == 5 and evidence["unchanged_reports"] == 3 and evidence["sensor_reports"] == 15
    assert evidence["logical_climate_sensors"] == 4 and evidence["available_climate_sensors"] == 3
    assert evidence["temperature_changes"] == 2 and evidence["final_temperature_feedback"] is True
    restored = session_measurement_contract({"session_active": False}, {"fresh_reports": "x"}, final_measurement=False)
    assert restored["measurement_gate_kind"] == GATE_STORED_COUNTERS and "temperature_changes" not in restored["measurement_evidence"]
    assert session_measurement_contract(None, {}, final_measurement=False)["measurement_evidence"]["gate_relevant_changes"] == 0


def test_exclusion_reasons_list_every_applying_reason_per_use():
    event = {"session_timestamp_activity_gate_passed": True, "learning_valid": True, "outcome_feedback_learned": True,
             "prediction_comparable": True, "moisture_measurement_valid": True, "final_measurement_available": True}
    clean = learning_exclusion_reasons(event, {})
    assert all(value == [] for key, value in clean.items() if key != "contract_version")
    blocked = {**event, "learning_valid": False, "cover_learning_blocked": True, "moisture_source_contaminated": True,
               "reference_moisture_reversal": True, "opening_learning_quarantined": True, "outcome_feedback_learned": False}
    reasons = learning_exclusion_reasons(blocked, {"session_dehumidifier_seen": True, "session_learning_reset_at": "x"})
    assert reasons["physical_learning"] == ["cover_protection", "moisture_source_active", "reference_conditions_unsuitable",
                                            "dehumidifier_active", "learning_reset_during_session"]
    assert reasons["opening_learning"] == ["opening_mode_quarantined"] and reasons["forecast_calibration"] == ["outcome_not_learned"]
    rejected = learning_exclusion_reasons({**event, "learning_valid": False}, {})
    assert rejected["physical_learning"] == ["learning_model_rejected"]
    unmeasured = with_session_evidence(
        {"session_timestamp_activity_gate_passed": False, "final_measurement_available": False, "learning_valid": False,
         "moisture_measurement_valid": False, "prediction_comparable": False, "predicted_removed_ml": None},
        {"session_active": False}, {"fresh_reports": 1}, final_measurement=False)
    reasons = unmeasured["learning_exclusion_reasons"]
    assert reasons["physical_learning"] == ["measurement_too_few_changes", "historical_evidence_incomplete", "final_measurement_missing"]
    assert reasons["forecast_calibration"] == ["final_measurement_missing"]
    assert reasons["forecast_validation"][-1] == "no_forecast" and reasons["moisture_measurement"][0] == "measurement_too_few_changes"
    none = learning_exclusion_reasons({"session_timestamp_activity_gate_passed": False, "measurement_evidence": {"gate_relevant_changes": 0},
                                       "learning_valid": True, "outcome_feedback_learned": False, "prediction_comparable": False,
                                       "predicted_removed_ml": 10}, {})
    assert none["physical_learning"] == [] and none["forecast_calibration"] == ["prediction_not_comparable"]
    assert none["forecast_validation"] == ["measurement_no_changes"] and none["moisture_measurement"] == ["measurement_no_changes"]
    odd = learning_exclusion_reasons({"session_timestamp_activity_gate_passed": True, "prediction_comparable": False,
                                      "predicted_removed_ml": 5, "learning_valid": True, "outcome_feedback_learned": True}, None)
    assert odd["forecast_validation"] == ["prediction_not_comparable"] and odd["moisture_measurement"] == ["measurement_invalid"]


# ----------------------------------------------------------------------------- sensor diagnosis (FAIQ-SENSOR-DATA-001)

_TRACE = {"final": {"kind": "sensor", "status": "sensor_error", "scope": "rooms"}, "invariants": {}}
# the 1.1.0 field incident: every room "error" right after a start, outdoor values valid, recovery grace running
_FIELD = {"rooms_total": 6, "rooms_ok": 0, "rooms_with_issues": 6, "issue_quality_counts": {"error": 6},
          "sensor_recovery_active": True, "sensor_recovery_unavailable_sources": 15, "outdoor_data_quality": "ok"}


def test_a_sensor_state_within_the_recovery_grace_is_no_incident_but_a_lasting_one_keeps_code_and_fingerprint():
    recovering = build_support_incident(_TRACE, _FIELD)
    assert recovering["support_code"] is None and recovering["incident"] is False
    assert recovering["sensor_diagnosis"]["state"] == "sensor_recovery" and recovering["replay_snapshot"] is None
    lasting = build_support_incident(_TRACE, {**_FIELD, "sensor_recovery_active": False})
    # unchanged support code and fingerprint of the hub cluster
    assert lasting["support_code"] == "FAIQ-SENSOR-DATA-001" and lasting["fingerprint"] == "faiq-08e15f83c91cd4970976f322"
    assert lasting["sensor_diagnosis"] == {"schema_version": 1, "state": "persistent", "issue_kinds": ["missing_or_implausible_values"],
                                           "sensor_recovery_active": False, "required_sources_unavailable": 15, "outdoor_data_quality": "ok"}
    assert lasting["replay_snapshot"]["issue_quality_counts"] == {"unknown": 6}
    # invariant failures and configuration issues stay incidents during the grace
    assert classify_support_code({**_TRACE, "invariants": {"x": False}}, _FIELD) == "FAIQ-DECISION-INVARIANT-001"
    assert classify_support_code(_TRACE, _FIELD, runtime_config_issues=["x"]) == "FAIQ-CONFIG-RUNTIME-001"
    startup = {"rooms_ok": 0, "issue_quality_counts": {"unknown": 2}, "outdoor_data_quality": "missing_or_invalid"}
    assert sensor_diagnosis(startup)["state"] == "startup_initialization"
    kinds = sensor_diagnosis({"issue_quality_counts": {"stale": 1, "unavailable": 1, "not_configured": 1, "odd": 1, "missing": 1, "invalid": 1},
                              "sensor_recovery_unavailable_sources": "x"})
    assert kinds["issue_kinds"] == ["configuration", "invalid", "missing", "stale", "unavailable", "unknown"]
    assert kinds["required_sources_unavailable"] == 0 and kinds["outdoor_data_quality"] is None
    assert sensor_diagnosis({"rooms_ok": 2}) is None and sensor_diagnosis(None) is None
    assert sensor_diagnosis({"stale_rooms": 1})["issue_kinds"] == []
