"""1.1.1 (real Home Assistant): the recorder's transport export after the local position, truncation causes and D7 evidence."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path

import pytest
from homeassistant.util import dt as dt_util

from custom_components.freshairiq import diagnostics_export as diag_export
from custom_components.freshairiq.diagnostics import FreshAirIQDiagnosticsRecorder


@pytest.fixture
async def cfg(hass, tmp_path) -> Path:
    hass.config.config_dir = str(tmp_path)
    await hass.config.async_set_time_zone("Europe/Berlin")
    return tmp_path


def _write(recorder: FreshAirIQDiagnosticsRecorder, day: str, records: list) -> None:
    recorder.directory.mkdir(parents=True, exist_ok=True)
    (recorder.directory / f"{day}.jsonl").write_text("".join(
        (json.dumps(record, separators=(",", ":")) if not isinstance(record, str) else record) + "\n" for record in records), encoding="utf-8")


def _record(day: str, hour: int, **extra) -> dict:
    return {"schema_version": 15, "freshairiq_version": "1.1.1", "timestamp": f"{day}T{hour:02d}:00:00+01:00",
            "reason": "idle_sample", "record_type": "trend", "rooms": [], **extra}


async def test_transport_export_reads_after_the_cursor_with_window_statistics(hass, cfg, monkeypatch) -> None:
    recorder = FreshAirIQDiagnosticsRecorder(hass, "entry1", "1.1.1")
    days = [(dt_util.now().date() - timedelta(days=offset)).isoformat() for offset in (3, 2, 1)]
    for day in days:
        _write(recorder, day, [_record(day, hour, **({"completed_sessions": [
            {"event_id": f"bath:{day}", "measurement_contract_version": 1, "session_timestamp_activity_gate_passed": True},
            {"event_id": f"kitchen:{day}", "session_timestamp_activity_gate_passed": False}, "junk"]}
            if hour == 23 else {})) for hour in range(24)])
    _write(recorder, days[0], [_record(days[0], h) for h in range(24)] + ["{broken"])
    # the manual export (window statistics) stops at its byte budget; the transport does not
    monkeypatch.setattr(diag_export, "DIAGNOSTICS_MAX_EXPORT_BYTES", 30 * 250)
    exported = await recorder.async_export()
    assert exported["truncated"] is True and "export_byte_limit" in exported["field_test"]["observation"]["truncation_causes"]
    # an earlier store knows only the hub's cursor: its local position is derived once
    cursor = {"schema_version": 1, "timestamp": f"{days[1]}T05:00:00+01:00", "record_id": "confirmed"}
    migrated = await recorder.async_transport_migration(cursor)
    assert migrated["ranges"] == [] and migrated["read_errors"] == 0 and set(migrated["progress"]) == {f"{days[0]}.jsonl", f"{days[1]}.jsonl"}
    document = await recorder.async_transport_export(migrated["progress"])
    stamps = [record["timestamp"] for record in document["records"]]
    assert stamps[0] == f"{days[1]}T05:00:00+01:00" and stamps[-1] == f"{days[2]}T23:00:00+01:00" and len(stamps) == 43
    selection = document["transport_selection"]
    assert selection["remaining_records"] == 0 and selection["oldest_available_at"] == f"{days[0]}T00:00:00+01:00"
    assert selection["progress"][f"{days[2]}.jsonl"]["bytes"] == (recorder.directory / f"{days[2]}.jsonl").stat().st_size
    assert selection["removals"] == [] and document["record_count"] < 72  # the metadata keeps the window statistics
    contracts = document["test_dossier"]["measurement_contracts"]
    assert contracts["by_contract"] == {"1": 2, "unknown": 2} and contracts["gate_passed"] == 2 and contracts["gate_failed"] == 2
    assert (await recorder.async_transport_export(selection["progress"]))["records"] == []  # nothing twice
    everything = await recorder.async_transport_export(None)
    assert len(everything["records"]) == 72 and everything["transport_selection"]["read_errors"] == 1
    pause = [{"from": f"{days[1]}T01:00:00+01:00", "until": f"{days[1]}T02:00:00+01:00"}]
    recovery = await recorder.async_transport_export({}, ranges=[{"from": f"{days[1]}T00:00:00+01:00", "until": f"{days[1]}T02:00:00+01:00"}],
                                                     skip=pause)
    assert [record["timestamp"] for record in recovery["records"]] == [f"{days[1]}T00:00:00+01:00", f"{days[1]}T02:00:00+01:00"]
    assert "skipped_records" not in recovery["transport_selection"]
    # an unreadable day file counts as read error of the selection
    # an unreadable day file counts as read error of the selection
    real_open = Path.open
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: (_ for _ in ()).throw(OSError("gone")) if self.name == f"{days[2]}.jsonl" else real_open(self, *a, **k))
    broken = await recorder.async_transport_export(None)
    assert broken["transport_selection"]["read_errors"] == 2


async def test_the_transport_metadata_leaves_out_a_period_without_consent(hass, cfg) -> None:
    recorder = FreshAirIQDiagnosticsRecorder(hass, "entry1", "1.1.1")
    day = (dt_util.now().date() - timedelta(days=1)).isoformat()
    session = {"event_id": "bath:x", "session_timestamp_activity_gate_passed": True}
    _write(recorder, day, [_record(day, hour, **({"completed_sessions": [session], "reason": "session_completed"} if hour in (2, 12) else {}))
                           for hour in range(16)])
    pause = [{"from": f"{day}T10:00:00+01:00", "until": f"{day}T14:00:00+01:00"}]
    recorder._notification_delivery_snapshot = [
        {"timestamp": f"{day}T03:00:00+01:00", "status": "sent"}, {"timestamp": f"{day}T11:00:00+01:00", "status": "sent"},
        {"timestamp": f"{day}T09:00:00+01:00", "last_seen_at": f"{day}T10:30:00+01:00", "status": "suppressed"}, "x"]
    full = await recorder.async_transport_export(None)
    paused = await recorder.async_transport_export(None, skip=pause)
    assert full["test_dossier"]["completed_session_count"] == 2 and paused["test_dossier"]["completed_session_count"] == 1
    assert full["record_count"] == 16 and paused["record_count"] == 12
    assert paused["test_dossier"]["period_end"] == f"{day}T15:00:00+01:00" and len(paused["records"]) == 12
    assert [row["timestamp"] for row in paused["notification_delivery"]["recent_attempts"] if isinstance(row, dict)] == [f"{day}T03:00:00+01:00"]
    assert paused["test_dossier"]["retention_7d"]["status"] == "not_measured"
    # the oldest available time is one with consent
    first = await recorder.async_transport_export(None, skip=[{"from": f"{day}T00:00:00+01:00", "until": f"{day}T01:00:00+01:00"}])
    assert first["transport_selection"]["oldest_available_at"] == f"{day}T01:00:00+01:00"


async def test_truncation_causes_d7_contract_and_activity_evidence(hass, cfg, monkeypatch) -> None:
    recorder = FreshAirIQDiagnosticsRecorder(hass, "entry1", "1.1.1")
    now = dt_util.now()
    today = now.date().isoformat()
    _write(recorder, today, [_record(today, 1)])
    monkeypatch.setattr(diag_export, "DIAGNOSTICS_MAX_EXPORT_RECORDS", 1)
    recorder._note_removal(recorder.directory / "2026-01-01.jsonl", "retention_rotation", now, {"records": 3})
    recorder._note_removal(recorder.directory / "2025-01-01.jsonl", "storage_limit", now - timedelta(days=60), {"records": 3})
    exported = await recorder.async_export()
    assert exported["field_test"]["observation"]["truncation_causes"] == ["export_record_limit", "retention_rotation"]
    assert exported["test_dossier"]["retention_7d"]["status"] == "not_measured"
    assert exported["test_dossier"]["beta_funnel"]["retained_7d_signal"] is False  # the early signal stays as it was
    # a recorded analysis cycle is activity: the cohort starts, written once
    data = {"rooms": {}, "status": "ok", "intelligent_recommendation": {}}
    assert await recorder.async_record(data, {}, now) is True
    evidence = json.loads((recorder.directory / "retention_7d.json").read_text(encoding="utf-8"))
    assert evidence["cohort_kind"] in ("new_installation", "existing_installation")
    assert (await recorder.async_export())["test_dossier"]["retention_7d"]["status"] == "not_measurable_yet"
    assert recorder.status["max_storage_mb"] == 200
    # an unload is D7 evidence only before the window; a cohort that just began keeps it
    await recorder.async_note_unload()
    assert json.loads((recorder.directory / "retention_7d.json").read_text(encoding="utf-8"))["stopped_at"]
