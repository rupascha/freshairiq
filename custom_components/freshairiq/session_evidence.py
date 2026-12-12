"""Versioned measurement contract and structured learning exclusion reasons of a completed session.

Purely observational: the values describe the in-session gate the production
code applied (``measurement_frame.session_measurement_quality``: at least two
real value changes of temperature and/or humidity of the strongest logical
climate sensor between the physical opening and the detected close, never
combined across sensors, with a separate end measurement) and the decisions it
took. Nothing here takes part in a decision; the free-text reasons stay.
"""
from __future__ import annotations

from typing import Any, Mapping

from .measurement_frame import SESSION_ACTIVITY_REQUIRED_REPORTS

MEASUREMENT_CONTRACT_VERSION = 1
EXCLUSION_CONTRACT_VERSION = 1
GATE_VALUE_CHANGES = "value_changes_strongest_logical_sensor"
# a session restored from a store without per-sensor value tracking keeps its stored counters
GATE_STORED_COUNTERS = "stored_session_counters"


def _count(value: Any) -> int:
    try:
        return min(max(int(value), 0), 99)
    except (TypeError, ValueError, OverflowError):
        return 0


def session_measurement_contract(room: Any, quality: Mapping[str, Any], *, final_measurement: bool) -> dict[str, Any]:
    """Contract version, gate kind and evidence of the measurement gate this session was judged by."""
    room = room if isinstance(room, dict) else {}
    state = room.get("session_climate_report_state") if room.get("session_active") else None
    state = state if isinstance(state, dict) else None
    rows = {str(k): v for k, v in (state or {}).items() if isinstance(v, dict) and isinstance(v.get("changes"), dict)}
    counts = room.get("session_climate_report_counts") if isinstance(room.get("session_climate_report_counts"), dict) else {}
    evidence: dict[str, Any] = {
        "required_value_changes": SESSION_ACTIVITY_REQUIRED_REPORTS,
        "gate_relevant_changes": _count(quality.get("fresh_reports")),
        "gate_passed": bool(quality.get("timestamp_gate_passed")),
        "final_measurement": bool(final_measurement),
        "final_temperature_feedback": bool(room.get("session_close_temperature_feedback")),
        "final_humidity_feedback": bool(room.get("session_close_humidity_feedback")),
    }
    for key, name in (("temperature_reports", "temperature_changes"), ("humidity_reports", "humidity_changes")):
        if quality.get(key) is not None:
            evidence[name] = _count(quality.get(key))
    if state is not None:
        evidence["logical_climate_sensors"] = len(state)
        evidence["available_climate_sensors"] = sum(1 for row in state.values() if isinstance(row, dict) and row.get("available", True))
    if counts:
        evidence["sensor_reports"] = sum(_count(value) for value in counts.values())
    best_key, best_changes = None, -1
    for key, row in rows.items():
        changes = _count(row["changes"].get("temperature", 0)) + _count(row["changes"].get("humidity", 0))
        if row.get("available", True) and changes > best_changes:
            best_key, best_changes = key, changes
    if best_key in counts:
        reports = _count(counts[best_key])
        evidence["gate_sensor_reports"] = reports
        evidence["unchanged_reports"] = max(reports - best_changes, 0)
    return {
        "measurement_contract_version": MEASUREMENT_CONTRACT_VERSION,
        "measurement_gate_kind": GATE_VALUE_CHANGES if rows else GATE_STORED_COUNTERS,
        "measurement_evidence": evidence,
    }


def learning_exclusion_reasons(event: Mapping[str, Any], room: Any) -> dict[str, Any]:
    """Machine-readable reasons why a session did not enter each use (only reasons the production code applied)."""
    room = room if isinstance(room, dict) else {}
    evidence = event.get("measurement_evidence") if isinstance(event.get("measurement_evidence"), Mapping) else {}
    gate = event.get("session_timestamp_activity_gate_passed") is True
    measurement: list[str] = []
    if not gate:
        measurement.append("measurement_no_changes" if not _count(evidence.get("gate_relevant_changes")) else "measurement_too_few_changes")
        if event.get("measurement_gate_kind") == GATE_STORED_COUNTERS:
            measurement.append("historical_evidence_incomplete")
    if event.get("final_measurement_available") is False:
        measurement.append("final_measurement_missing")
    physical: list[str] = []
    if event.get("learning_valid") is not True:
        for flag, code in ((event.get("cover_learning_blocked"), "cover_protection"),
                           (event.get("moisture_source_contaminated"), "moisture_source_active"),
                           (event.get("reference_moisture_reversal"), "reference_conditions_unsuitable"),
                           (room.get("session_dehumidifier_seen"), "dehumidifier_active")):
            if flag:
                physical.append(code)
        physical += measurement
        if room.get("session_learning_reset_at"):
            physical.append("learning_reset_during_session")
        if not physical:
            physical.append("learning_model_rejected")
    calibration: list[str] = []
    if event.get("outcome_feedback_learned") is not True:
        calibration = [code for code in measurement if code == "final_measurement_missing"] or (
            ["prediction_not_comparable"] if event.get("prediction_comparable") is not True else ["outcome_not_learned"])
    validation: list[str] = []
    if event.get("prediction_comparable") is not True:
        validation = measurement + (["no_forecast"] if event.get("predicted_removed_ml") is None else []) or ["prediction_not_comparable"]
    return {
        "contract_version": EXCLUSION_CONTRACT_VERSION,
        "physical_learning": physical,
        "opening_learning": ["opening_mode_quarantined"] if event.get("opening_learning_quarantined") else [],
        "forecast_calibration": calibration,
        "forecast_validation": validation,
        "moisture_measurement": [] if event.get("moisture_measurement_valid") is True else (measurement or ["measurement_invalid"]),
    }


def with_session_evidence(event: dict[str, Any], room: Any, quality: Mapping[str, Any], *, final_measurement: bool) -> dict[str, Any]:
    """The completed-session event with its measurement contract and exclusion reasons added."""
    event.update(session_measurement_contract(room, quality, final_measurement=final_measurement))
    event["learning_exclusion_reasons"] = learning_exclusion_reasons(event, room)
    return event
