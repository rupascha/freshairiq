"""Privacy-safe support incident contracts for FreshAirIQ.

This module is deliberately pure and observational. It classifies already-produced
runtime/decision diagnostics for support and fleet-wide clustering; it never
changes ventilation decisions and never consumes Home Assistant entity IDs.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from .support_replay import build_sensor_replay_snapshot

SUPPORT_SCHEMA_VERSION = 1


def _text(value: Any, limit: int = 64) -> str:
    return str(value or "").strip()[:limit]


def _bool_failures(trace: Mapping[str, Any]) -> list[str]:
    invariants = trace.get("invariants") if isinstance(trace.get("invariants"), Mapping) else {}
    return sorted(str(key) for key, ok in invariants.items() if ok is False)


def _sensor_issue(sensor_quality: Mapping[str, Any] | None) -> bool:
    quality = sensor_quality if isinstance(sensor_quality, Mapping) else {}
    for key in ("invalid_rooms", "stale_rooms", "unusable_rooms", "error_rooms", "missing_rooms"):
        value = quality.get(key)
        if isinstance(value, (list, tuple, set)) and value:
            return True
        if isinstance(value, (int, float)) and value > 0:
            return True
    return False


def _transient_startup_sensor_state(sensor_quality: Mapping[str, Any] | None) -> bool:
    """Recognise the narrow HA-startup state before climate entities settle.

    This must stay deliberately strict: only zero valid rooms, exclusively
    ``unknown`` room quality and missing/invalid outdoor data qualify. Real
    missing/stale/invalid/unavailable sensor faults remain incidents.
    """
    quality = sensor_quality if isinstance(sensor_quality, Mapping) else {}
    try:
        rooms_ok = int(quality.get("rooms_ok", 0))
    except (TypeError, ValueError, OverflowError):
        return False
    counts = quality.get("issue_quality_counts")
    if rooms_ok != 0 or not isinstance(counts, Mapping) or not counts:
        return False
    normalized = {str(key or "unknown").strip().lower(): value for key, value in counts.items()}
    if set(normalized) != {"unknown"}:
        return False
    try:
        unknown_count = int(normalized.get("unknown", 0))
    except (TypeError, ValueError, OverflowError):
        return False
    if unknown_count <= 0:
        return False
    return str(quality.get("outdoor_data_quality") or "").strip().lower() == "missing_or_invalid"


def _sensor_recovery_active(sensor_quality: Mapping[str, Any] | None) -> bool:
    """The coordinator's sensor-recovery grace: required sources are briefly gone (HA start, integration restart).

    The coordinator keeps such a phase apart from a persistent sensor failure;
    after its grace period a lasting outage is no longer in recovery and is an
    incident again.
    """
    quality = sensor_quality if isinstance(sensor_quality, Mapping) else {}
    return quality.get("sensor_recovery_active") is True


_ISSUE_KINDS = {"error": "missing_or_implausible_values", "unavailable": "unavailable", "missing": "missing", "stale": "stale",
                "invalid": "invalid", "not_configured": "configuration"}


def sensor_diagnosis(sensor_quality: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Which kind of sensor state a sensor incident (or its recovery) is, without identities (1.1.1)."""
    quality = sensor_quality if isinstance(sensor_quality, Mapping) else {}
    counts = quality.get("issue_quality_counts") if isinstance(quality.get("issue_quality_counts"), Mapping) else {}
    if not counts and not _sensor_issue(quality):
        return None
    state = ("startup_initialization" if _transient_startup_sensor_state(quality)
             else "sensor_recovery" if _sensor_recovery_active(quality) else "persistent")
    try:
        unavailable = max(int(quality.get("sensor_recovery_unavailable_sources") or 0), 0)
    except (TypeError, ValueError, OverflowError):
        unavailable = 0
    return {
        "schema_version": 1,
        "state": state,
        "issue_kinds": sorted({_ISSUE_KINDS.get(str(key or "").strip().lower(), "unknown") for key in counts}),
        "sensor_recovery_active": _sensor_recovery_active(quality),
        "required_sources_unavailable": unavailable,
        "outdoor_data_quality": _text(quality.get("outdoor_data_quality"), 32) or None,
    }


def classify_support_code(
    decision_trace: Mapping[str, Any] | None,
    sensor_quality: Mapping[str, Any] | None = None,
    *,
    diagnostics_error_type: str | None = None,
    runtime_config_issues: list[str] | None = None,
) -> str | None:
    """Return a stable, documented support code or ``None`` for healthy state."""
    trace = decision_trace if isinstance(decision_trace, Mapping) else {}
    final = trace.get("final") if isinstance(trace.get("final"), Mapping) else {}
    failures = _bool_failures(trace)
    if diagnostics_error_type:
        return "FAIQ-DIAG-IO-001"
    if runtime_config_issues:
        return "FAIQ-CONFIG-RUNTIME-001"
    if failures:
        return "FAIQ-DECISION-INVARIANT-001"
    if _transient_startup_sensor_state(sensor_quality):
        return None
    sensor = _text(final.get("kind")) == "sensor" or _sensor_issue(sensor_quality)
    # 1.1.1: within the sensor-recovery grace a sensor state is no incident yet (field data of 1.1.0: every
    # room "error" with valid outdoor values right after a start); a lasting outage still is one.
    if sensor and _sensor_recovery_active(sensor_quality):
        return None
    if sensor:
        return "FAIQ-SENSOR-DATA-001"
    return None


def build_support_incident(
    decision_trace: Mapping[str, Any] | None,
    sensor_quality: Mapping[str, Any] | None = None,
    *,
    diagnostics_error_type: str | None = None,
    runtime_config_issues: list[str] | None = None,
) -> dict[str, Any]:
    """Build deterministic, privacy-safe support metadata for one diagnostic event."""
    trace = decision_trace if isinstance(decision_trace, Mapping) else {}
    final = trace.get("final") if isinstance(trace.get("final"), Mapping) else {}
    failures = _bool_failures(trace)
    issues = sorted({_text(item, 80) for item in (runtime_config_issues or []) if _text(item, 80)})[:20]
    error_type = _text(diagnostics_error_type, 80) or None
    code = classify_support_code(
        trace, sensor_quality, diagnostics_error_type=error_type, runtime_config_issues=issues
    )
    cluster = {
        "support_code": code or "HEALTHY",
        "decision_kind": _text(final.get("kind")),
        "decision_status": _text(final.get("status")),
        "decision_scope": _text(final.get("scope")),
        "failed_invariants": failures,
        "diagnostics_error_type": error_type,
        "runtime_config_issue_types": issues,
        "sensor_issue": _sensor_issue(sensor_quality),
    }
    raw = json.dumps(cluster, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    trace_raw = json.dumps(trace, sort_keys=True, ensure_ascii=True, separators=(",", ":"), default=str)
    replay_snapshot = build_sensor_replay_snapshot(sensor_quality) if code == "FAIQ-SENSOR-DATA-001" else None
    return {
        "schema_version": SUPPORT_SCHEMA_VERSION,
        "support_code": code,
        "incident": code is not None,
        "fingerprint": f"faiq-{fingerprint}",
        "decision_trace_id": f"trace-{hashlib.sha256(trace_raw.encode('utf-8')).hexdigest()[:24]}",
        "classification": cluster,
        "replay_snapshot": replay_snapshot,
        "sensor_diagnosis": sensor_diagnosis(sensor_quality),
        "privacy": {
            "contains_entity_ids": False,
            "contains_room_names": False,
            "contains_free_text": False,
        },
    }
