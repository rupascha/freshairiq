"""Adaptive internal moisture-source detection for FreshAirIQ.

The detector separates measured room-water change from the moisture change that
ventilation alone should have caused.  This prevents showers, baths and sauna
use from being misread as failed ventilation.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .const import (
    MOISTURE_SOURCE_BATH,
    MOISTURE_SOURCE_SAUNA,
    MOISTURE_SOURCE_SHOWER,
    MOISTURE_SOURCE_COOKING,
    MOISTURE_SOURCE_WASHING_MACHINE,
    MOISTURE_SOURCE_DRYER,
    MOISTURE_SOURCE_IRONING_STATION,
    MOISTURE_SOURCE_LAUNDRY_DRYING,
    MOISTURE_SOURCE_DISHWASHER,
)
from .dishwasher import AFTER_EVAPORATION, ATTRIBUTION_PHASES, DOOR_OPEN, RELEASE_PHASES, effective_phase
from .energy import exchanged_air_fraction

# Post-close rebound guard (0.26.4.7): minutes after closing in which a newly
# detected source needs a stronger signature, and that signature.
POST_CLOSE_REBOUND_GUARD_MIN = 20.0
POST_CLOSE_REBOUND_MIN_AH_RISE = 1.2
POST_CLOSE_REBOUND_MIN_GENERATED_ML = 40.0
POST_CLOSE_REBOUND_CONFIRM_MIN = 3.0
POST_CLOSE_REBOUND_CONFIRM_AH_RISE = 0.25

_LABELS = {
    MOISTURE_SOURCE_SHOWER: "Dusche",
    MOISTURE_SOURCE_BATH: "Bad",
    MOISTURE_SOURCE_SAUNA: "Sauna",
    MOISTURE_SOURCE_COOKING: "Kochen",
    MOISTURE_SOURCE_WASHING_MACHINE: "Waschmaschine",
    MOISTURE_SOURCE_DRYER: "Trockner",
    MOISTURE_SOURCE_IRONING_STATION: "Bügelstation",
    MOISTURE_SOURCE_LAUNDRY_DRYING: "Wäsche trocknen",
    MOISTURE_SOURCE_DISHWASHER: "Geschirrspüler",
}


def source_label(configured: list[str] | tuple[str, ...] | None) -> str:
    """Return a truthful label. Multiple configured sources are not asserted as one source."""
    values = [x for x in (configured or []) if x in _LABELS]
    if len(values) == 1:
        return _LABELS[values[0]]
    return "Feuchtequelle"


def _pattern_features(points: list[dict[str, Any]], *, now: datetime) -> dict[str, float]:
    """Summarise the recent shape without pretending one sample identifies an activity."""
    rows: list[tuple[datetime, float, float]] = []
    for point in points:
        at = _dt(point.get("at"))
        if at is None or not 0 <= (now - at).total_seconds() <= 12 * 60:
            continue
        try:
            rows.append((at, float(point.get("ah")), float(point.get("temp"))))
        except (TypeError, ValueError):
            continue
    rows.sort(key=lambda row: row[0])
    if len(rows) < 2:
        return {"samples": float(len(rows)), "ah_monotonic": 0.0, "temp_monotonic": 0.0, "peak_ah_rate": 0.0}
    ah_positive = temp_positive = intervals = 0
    peak_ah_rate = 0.0
    for left, right in zip(rows, rows[1:]):
        dt_min = max((right[0] - left[0]).total_seconds() / 60.0, 1 / 60)
        ah_delta = right[1] - left[1]
        temp_delta = right[2] - left[2]
        intervals += 1
        ah_positive += ah_delta >= -0.015
        temp_positive += temp_delta >= -0.08
        peak_ah_rate = max(peak_ah_rate, ah_delta / dt_min)
    return {
        "samples": float(len(rows)),
        "ah_monotonic": ah_positive / max(intervals, 1),
        "temp_monotonic": temp_positive / max(intervals, 1),
        "peak_ah_rate": peak_ah_rate,
    }


def _source_signatures(
    configured: set[str], *, ah_rise: float, temp_rise: float, source_rate: float,
    generated_ml: float, pattern: dict[str, float],
) -> list[str]:
    """Return only source types whose physical/time signature is sufficiently specific.

    Configuration is context, never proof. Thresholds are deliberately conservative:
    ordinary occupancy can raise indoor humidity and must not be labelled as cooking,
    showering or sauna use merely because that is the only configured source.
    """
    samples = int(pattern.get("samples", 0))
    monotonic = pattern.get("ah_monotonic", 0.0) >= 0.66 if samples >= 3 else True
    strong_monotonic = pattern.get("ah_monotonic", 0.0) >= 0.80 if samples >= 3 else True
    matches: list[str] = []
    if MOISTURE_SOURCE_SHOWER in configured and monotonic and ah_rise >= 0.45 and source_rate >= 6.0 and generated_ml >= 30.0:
        matches.append(MOISTURE_SOURCE_SHOWER)
    if MOISTURE_SOURCE_BATH in configured and monotonic and ah_rise >= 0.32 and source_rate >= 4.5 and generated_ml >= 25.0 and temp_rise >= -0.15:
        matches.append(MOISTURE_SOURCE_BATH)
    if MOISTURE_SOURCE_SAUNA in configured and monotonic and temp_rise >= 0.80 and ah_rise >= 0.10 and source_rate >= 2.2 and generated_ml >= 12.0:
        matches.append(MOISTURE_SOURCE_SAUNA)
    if MOISTURE_SOURCE_COOKING in configured and strong_monotonic and temp_rise >= 0.40 and ah_rise >= 0.22 and source_rate >= 4.5 and generated_ml >= 24.0:
        matches.append(MOISTURE_SOURCE_COOKING)
    # A dryer has a useful combined heat+moisture signature. A washing machine
    # alone is intentionally not named from room climate: that is not reliably
    # distinguishable from people or another weak source without appliance data.
    if MOISTURE_SOURCE_DRYER in configured and monotonic and temp_rise >= 0.50 and ah_rise >= 0.12 and source_rate >= 2.8 and generated_ml >= 16.0:
        matches.append(MOISTURE_SOURCE_DRYER)
    # Washing machines usually produce a weaker, pulsed room-climate signature than
    # dryers. Only classify it when the rise is sustained but clearly below the
    # strong heat signatures of cooking/dryer/sauna.
    if MOISTURE_SOURCE_WASHING_MACHINE in configured and samples >= 3 and monotonic and 0.08 <= temp_rise < 0.50 and 0.12 <= ah_rise < 0.45 and 1.8 <= source_rate < 4.5 and generated_ml >= 14.0:
        matches.append(MOISTURE_SOURCE_WASHING_MACHINE)
    # Hung laundry is deliberately recognised only as a slow, sustained humidity
    # source without a meaningful heat rise; this prevents showers/cooking from
    # being mislabeled as drying laundry.
    if MOISTURE_SOURCE_LAUNDRY_DRYING in configured and samples >= 4 and strong_monotonic and -0.20 <= temp_rise <= 0.25 and 0.18 <= ah_rise < 0.55 and 1.2 <= source_rate <= 4.0 and generated_ml >= 18.0:
        matches.append(MOISTURE_SOURCE_LAUNDRY_DRYING)
    if MOISTURE_SOURCE_IRONING_STATION in configured and monotonic and temp_rise >= 0.15 and ah_rise >= 0.30 and source_rate >= 4.0 and generated_ml >= 22.0:
        matches.append(MOISTURE_SOURCE_IRONING_STATION)
    # 0.26.7.0 (#18): a dishwasher drying with the door ajar / opened after the end – a short warm vapour burst,
    # clearly less heat than cooking (>= 0.40 °C) and less water than a shower (>= 6 ml/min); people alone stay
    # below 2.5 ml/min. The device signal, where set up, names it without this guess.
    if MOISTURE_SOURCE_DISHWASHER in configured and samples >= 3 and monotonic and 0.05 <= temp_rise < 0.40 and 0.15 <= ah_rise < 0.60 and 2.5 <= source_rate < 6.0 and generated_ml >= 12.0:
        matches.append(MOISTURE_SOURCE_DISHWASHER)
    return matches


# 0.26.7.0 (F09): source-independent moisture balance while the room is aired. The water in the room rises although
# clearly drier air is coming in – that is only possible with an internal load, whatever it is (and whether or not
# it was configured or its own signature matched). Noise, held (stale) values and implausible jumps are filtered.
BALANCE_MIN_REFERENCE_GAP_G_M3 = 0.5   # reference air at least this much drier than the room
BALANCE_MIN_AH_RISE_G_M3 = 0.25        # rise against the baseline: above sensor quantisation (~0.1 g/m³)
BALANCE_MAX_AH_RISE_G_M3 = 3.0         # more within minutes is a sensor jump, not a room load
BALANCE_MAX_PEAK_RATE_G_M3_MIN = 1.5   # one step faster than this is a jump (e.g. a sensor swap / reset)
BALANCE_MIN_RATE_ML_MIN = 0.8          # people alone in a ventilated room stay below this net generation
BALANCE_MIN_SAMPLES = 3                # at least three distinct, new readings (a held value adds none)


def ventilated_moisture_balance(
    *, ventilated: bool, room_ah: float, reference_ah: float, ah_rise: float, interval_min: float,
    generated_ml: float, source_rate: float, volume_m3: float, pattern: dict[str, float],
) -> bool:
    """True when the moisture balance of an aired room proves an internal load (F09, source-independent)."""
    if not ventilated or interval_min <= 0:
        return False
    return bool(
        reference_ah <= room_ah - BALANCE_MIN_REFERENCE_GAP_G_M3
        and int(pattern.get("samples", 0)) >= BALANCE_MIN_SAMPLES
        and pattern.get("ah_monotonic", 0.0) >= 0.66
        and BALANCE_MIN_AH_RISE_G_M3 <= ah_rise <= BALANCE_MAX_AH_RISE_G_M3
        and pattern.get("peak_ah_rate", 0.0) <= BALANCE_MAX_PEAK_RATE_G_M3_MIN
        and generated_ml >= max(4.0, 0.3 * max(float(volume_m3), 0.0))
        and source_rate >= BALANCE_MIN_RATE_ML_MIN
    )


# Slowly drying laundry (configured source "laundry_drying"): a separate, longer trend of the real humidity reports
# (``humidity_reported_at``), next to the fast 3–8 minute baseline. Battery sensors report every few minutes or less
# often; there is no short reporting deadline – only distinct reports count, at most TREND_MAX_POINTS of the last
# TREND_WINDOW_MIN, only while every outside opening is closed (an airing starts a new trend).
TREND_WINDOW_MIN = 120.0
TREND_MAX_POINTS = 40
TREND_MIN_REPORTS = 4
TREND_MIN_SPAN_MIN = 20.0
TREND_MIN_SPAN_AFTER_AIRING_MIN = 15.0   # a renewed, sustained rise after an airing is an additional clue
TREND_MIN_AH_RISE_G_M3 = 0.30            # above quantisation and noise (~0.1 g/m³)
TREND_MIN_RATE_ML_MIN = 1.0              # net water into the closed room
TREND_MAX_STEP_G_M3 = 0.5                # one larger step is a jump, not drying laundry
TREND_MAX_STEP_SHARE = 0.5               # no single step carries half of the rise
TREND_MIN_MONOTONIC = 0.75
TREND_MAX_TEMP_RISE_C = 0.6              # no meaningful heat source
TREND_RECENT_SHARE = 0.6                 # the latest reports still rise at least this share of the whole trend
TREND_MAX_REPORT_AGE_MIN = 60.0          # a sensor that stopped reporting ends the trend (no short deadline)
TREND_MESSAGE = "Wäsche trocknen erkannt. Die absolute Feuchte steigt über längere Zeit gleichmäßig ohne deutliche Wärmequelle; FreshAirIQ berücksichtigt die zusätzliche Feuchtelast."


def _record_trend(memory: dict[str, Any], *, now: datetime, reported_at: Any, ah: float, temp: float, window_open: bool) -> list[dict[str, Any]]:
    """Keep the real humidity reports of the closed room (bounded; older stored states have none)."""
    raw = memory.get("moisture_source_trend")
    points = [x for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []
    if window_open:
        points = []
        memory["moisture_source_trend_from"] = "open"
    else:
        # a new trend starts with the confirmed close: a value reported before it (still the airing) is never taken
        if memory.get("moisture_source_trend_from") == "open":
            memory["moisture_source_trend_from"] = now.isoformat()
        start, at = _dt(memory.get("moisture_source_trend_from")), _dt(reported_at)
        if at is not None and at <= now and (start is None or at >= start) and (not points or (_dt(points[-1].get("at")) or now) < at):
            points.append({"at": at.isoformat(), "ah": round(float(ah), 4), "temp": round(float(temp), 3)})
    cutoff = now - timedelta(minutes=TREND_WINDOW_MIN)
    points = [x for x in points if (_dt(x.get("at")) or cutoff) > cutoff][-TREND_MAX_POINTS:]
    memory["moisture_source_trend"] = points
    return points


def _slope(rows: list[tuple[float, float]]) -> float:
    """Least-squares slope (per minute) of (minute, value) rows."""
    mean_t = sum(t for t, _ in rows) / len(rows)
    mean_v = sum(v for _, v in rows) / len(rows)
    den = sum((t - mean_t) ** 2 for t, _ in rows)
    return sum((t - mean_t) * (v - mean_v) for t, v in rows) / den if den else 0.0


def laundry_trend(points: list[dict[str, Any]], *, now: datetime, volume_m3: float, after_airing: bool) -> dict[str, float] | None:
    """A sustained, slow rise of the absolute humidity over the real reports – or None.

    A single jump, noise and a rebound that flattens out again (walls releasing moisture after an airing) do not
    qualify: every step stays small, the rise is spread over the reports, and the latest reports still rise.
    """
    rows: list[tuple[datetime, float, float]] = []
    for point in points:
        at = _dt(point.get("at"))
        if at is None:
            continue
        try:
            rows.append((at, float(point.get("ah")), float(point.get("temp"))))
        except (TypeError, ValueError):
            continue
    if len(rows) < TREND_MIN_REPORTS or (now - rows[-1][0]).total_seconds() / 60.0 > TREND_MAX_REPORT_AGE_MIN:
        return None
    start = rows[0][0]
    span = (rows[-1][0] - start).total_seconds() / 60.0
    if span < (TREND_MIN_SPAN_AFTER_AIRING_MIN if after_airing else TREND_MIN_SPAN_MIN):
        return None
    steps = [b[1] - a[1] for a, b in zip(rows, rows[1:])]
    rise = rows[-1][1] - min(r[1] for r in rows)
    series = [((r[0] - start).total_seconds() / 60.0, r[1]) for r in rows]
    slope = _slope(series)
    recent = _slope(series[-3:])
    rate = slope * max(float(volume_m3), 0.0)
    if (
        rise < TREND_MIN_AH_RISE_G_M3 or rate < TREND_MIN_RATE_ML_MIN
        or max(steps) > TREND_MAX_STEP_G_M3 or max(steps) > TREND_MAX_STEP_SHARE * rise
        or sum(step >= -0.02 for step in steps) / len(steps) < TREND_MIN_MONOTONIC
        or rows[-1][2] - rows[0][2] > TREND_MAX_TEMP_RISE_C
        or recent < TREND_RECENT_SHARE * slope or steps[-1] < -0.02
    ):
        return None
    return {"rate_ml_min": rate, "rise_g_m3": rise, "span_min": span}


def _laundry_path(memory: dict[str, Any], *, now: datetime, configured_sources: Any, reported_at: Any, ah: float, temp: float,
                  volume_m3: float, window_open: bool, active_before: bool, found: tuple[Any, Any, Any, Any, Any]) -> tuple[Any, Any, Any, Any, Any]:
    """The longer trend of drying laundry, next to the fast path (identified source, label, message, confidence, rate)."""
    if MOISTURE_SOURCE_LAUNDRY_DRYING not in (configured_sources or []):
        for key in ("moisture_source_trend", "moisture_source_trend_from"):
            memory.pop(key, None)  # only a room with drying laundry keeps the longer history
        return found
    points = _record_trend(memory, now=now, reported_at=reported_at, ah=ah, temp=temp, window_open=window_open)
    last_open, first = _dt(memory.get("moisture_source_last_open_at")), _dt(points[0].get("at")) if points else None
    after_airing = bool(last_open and first and 0 <= (first - last_open).total_seconds() / 60.0 <= TREND_WINDOW_MIN)
    trend = laundry_trend(points, now=now, volume_m3=volume_m3, after_airing=after_airing)
    if trend is None or memory.get("moisture_source_last_positive_at") == now.isoformat():
        return found
    # the slow path keeps the source on while the latest reports still rise; when the rise stops it ends through the
    # same hysteresis as the fast path (six quiet minutes)
    memory["moisture_source_detection"] = "signature"
    memory["moisture_source_last_positive_at"] = now.isoformat()
    if not active_before:
        memory["moisture_source_started_at"] = now.isoformat()
    memory["moisture_source_active"] = True
    memory["moisture_source_last_ended_at"] = None
    confidence = int(_bounded(60 + trend["rise_g_m3"] * 10 + (6 if after_airing else 0), 60, 85))
    return (MOISTURE_SOURCE_LAUNDRY_DRYING, _LABELS[MOISTURE_SOURCE_LAUNDRY_DRYING], TREND_MESSAGE, confidence,
            max(float(found[4]), trend["rate_ml_min"]))


def _identify_source(matches: list[str]) -> tuple[str, str | None, str]:
    """Name an activity only when exactly one source-specific signature matches."""
    if len(matches) != 1:
        return "Feuchtequelle", None, "Zusätzliche interne Feuchtigkeit erkannt. Die genaue Quelle ist nicht eindeutig; FreshAirIQ berücksichtigt nur die gemessene Feuchtelast."
    key = matches[0]
    label = _LABELS[key]
    text = {
        MOISTURE_SOURCE_COOKING: "Kochen erkannt. Das Wärme- und Feuchtemuster passt zur konfigurierten Quelle; FreshAirIQ berücksichtigt die zusätzliche Feuchtelast.",
        MOISTURE_SOURCE_SHOWER: "Dusche erkannt. Der schnelle Feuchteanstieg passt zur konfigurierten Quelle; FreshAirIQ plant die Nachlüftung entsprechend.",
        MOISTURE_SOURCE_BATH: "Bad erkannt. Das Feuchtemuster passt zur konfigurierten Quelle; FreshAirIQ berücksichtigt die zusätzliche Feuchtelast.",
        MOISTURE_SOURCE_SAUNA: "Sauna erkannt. Der kombinierte Wärme- und Feuchteanstieg passt zur konfigurierten Quelle.",
        MOISTURE_SOURCE_DRYER: "Trockner erkannt. Der kombinierte Wärme- und Feuchteanstieg passt zur konfigurierten Quelle.",
        MOISTURE_SOURCE_WASHING_MACHINE: "Waschmaschine erkannt. Das moderate, anhaltende Feuchte- und Wärmemuster passt zur konfigurierten Quelle.",
        MOISTURE_SOURCE_IRONING_STATION: "Bügelstation erkannt. Das Wärme- und Feuchtemuster passt zur konfigurierten Quelle.",
        MOISTURE_SOURCE_LAUNDRY_DRYING: "Wäsche aufhängen erkannt. Der langsame, anhaltende Feuchteanstieg ohne deutliche Wärmequelle passt zur konfigurierten Quelle.",
        MOISTURE_SOURCE_DISHWASHER: "Geschirrspüler erkannt. Der kurze, warme Feuchteanstieg passt zur konfigurierten Quelle; FreshAirIQ berücksichtigt die zusätzliche Feuchtelast.",
    }.get(key, "Zusätzliche interne Feuchtigkeit erkannt.")
    return label, key, text


def _dt(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _bounded(value: float, low: float, high: float) -> float:
    return min(max(float(value), low), high)


def update_moisture_source(
    memory: dict[str, Any],
    *,
    now: datetime,
    absolute_humidity_g_m3: float,
    reference_ah_g_m3: float,
    temperature_c: float,
    volume_m3: float,
    window_open: bool,
    learning_rate_per_min: float,
    airflow_factor: float,
    cross_ventilation: bool,
    configured_sources: list[str] | tuple[str, ...] | None,
    device_phase: str | None = None,
    humidity_reported_at: Any = None,
) -> dict[str, Any]:
    """Update and return moisture-source state for one room.

    Positive ``source_rate_ml_min`` means water is being generated inside the
    room after subtracting the modelled ventilation effect.  Detection uses a
    short rolling history plus hysteresis; one noisy humidity sample cannot
    switch the state on or off.
    """
    points = list(memory.get("moisture_source_points") or [])
    current = {
        "at": now.isoformat(),
        "ah": round(float(absolute_humidity_g_m3), 4),
        "ref_ah": round(float(reference_ah_g_m3), 4),
        "temp": round(float(temperature_c), 3),
        "open": bool(window_open),
    }

    # Do not fill persistent storage with coordinator refresh duplicates. A new
    # climate value or one minute of elapsed time is enough to add a point.
    add = True
    if points:
        last = points[-1]
        last_at = _dt(last.get("at"))
        age_s = (now - last_at).total_seconds() if last_at else 999.0
        add = (
            age_s >= 60.0
            or abs(float(last.get("ah", 0.0)) - current["ah"]) >= 0.015
            or abs(float(last.get("temp", 0.0)) - current["temp"]) >= 0.08
        )
    if add:
        points.append(current)
    if window_open:
        memory["moisture_source_last_open_at"] = now.isoformat()

    cutoff = now - timedelta(minutes=20)
    points = [x for x in points if (_dt(x.get("at")) or now) >= cutoff][-36:]
    memory["moisture_source_points"] = points

    # Prefer a 3–8 minute baseline. This is fast enough for shower detection but
    # long enough to suppress normal sensor quantisation. If sensor reporting is
    # slower, accept any baseline between 1.5 and 12 minutes.
    candidates: list[tuple[float, dict[str, Any]]] = []
    for point in points[:-1]:
        at = _dt(point.get("at"))
        if at is None:
            continue
        age_min = (now - at).total_seconds() / 60.0
        if 1.5 <= age_min <= 12.0:
            candidates.append((age_min, point))
    preferred = [x for x in candidates if 3.0 <= x[0] <= 8.0]
    baseline_row = min(preferred or candidates, key=lambda x: abs(x[0] - 5.0)) if (preferred or candidates) else None

    active_before = bool(memory.get("moisture_source_active", False))
    previous_confidence = int(memory.get("moisture_source_confidence", 0) or 0)
    previous_rate = float(memory.get("moisture_source_rate_ml_min", 0.0) or 0.0)
    previous_generated = float(memory.get("moisture_source_generated_ml", 0.0) or 0.0)
    previous_label = str(memory.get("moisture_source_label", "Feuchtequelle"))
    previous_ended = memory.get("moisture_source_last_ended_at")
    label = source_label(configured_sources)
    identified_source = None
    source_message = ""
    detected = False
    confidence = previous_confidence
    source_rate = previous_rate
    generated_ml = previous_generated
    observed_change_ml = 0.0
    ventilation_change_ml = 0.0
    ah_rise = 0.0
    temp_rise = 0.0
    interval_min = 0.0

    (
        ah_rise, confidence, generated_ml, identified_source, interval_min, label, observed_change_ml,
        source_message, source_rate, temp_rise, ventilation_change_ml,
    ) = _source_from_baseline(
        absolute_humidity_g_m3=absolute_humidity_g_m3, active_before=active_before, ah_rise=ah_rise,
        airflow_factor=airflow_factor, baseline_row=baseline_row, confidence=confidence,
        configured_sources=configured_sources, cross_ventilation=cross_ventilation, generated_ml=generated_ml,
        identified_source=identified_source, interval_min=interval_min, label=label,
        learning_rate_per_min=learning_rate_per_min, memory=memory, now=now,
        observed_change_ml=observed_change_ml, points=points, reference_ah_g_m3=reference_ah_g_m3,
        source_message=source_message, source_rate=source_rate, temp_rise=temp_rise,
        temperature_c=temperature_c, ventilation_change_ml=ventilation_change_ml, volume_m3=volume_m3,
        window_open=window_open,
    )

    identified_source, label, source_message, confidence, source_rate = _laundry_path(memory, now=now, configured_sources=configured_sources, reported_at=humidity_reported_at, ah=absolute_humidity_g_m3, temp=temperature_c, volume_m3=volume_m3, window_open=window_open, active_before=active_before, found=(identified_source, label, source_message, confidence, source_rate))
    identified_source, label, source_message, confidence = _device_signal(
        memory, now=now, phase=device_phase, active_before=active_before, identified_source=identified_source,
        label=label, source_message=source_message, confidence=confidence)
    active = bool(memory.get("moisture_source_active", False))
    if active and not identified_source:
        identified_source = memory.get("moisture_source_identified_source")
        source_message = str(memory.get("moisture_source_message") or source_message)
        label = str(memory.get("moisture_source_label") or label)
    memory["moisture_source_identified_source"] = identified_source
    memory["moisture_source_message"] = source_message
    memory["moisture_source_confidence"] = int(confidence if active else 0)
    memory["moisture_source_rate_ml_min"] = round(max(source_rate, 0.0), 2)
    memory["moisture_source_generated_ml"] = round(max(generated_ml, 0.0), 1)
    memory["moisture_source_label"] = label
    memory["moisture_source_last_evaluated_at"] = now.isoformat()

    ended_at = _dt(memory.get("moisture_source_last_ended_at"))
    recovery = bool(ended_at and 0 <= (now - ended_at).total_seconds() / 60.0 <= 15.0)
    return {
        "active": active,
        "recovery": recovery,
        "label": label,
        "identified_source": identified_source,
        "message": source_message,
        "ambiguous": bool(active and configured_sources and len([x for x in configured_sources if x in _LABELS]) > 1 and not identified_source),
        "configured_sources": list(configured_sources or []),
        "confidence": int(memory.get("moisture_source_confidence", 0) or 0),
        "source_rate_ml_min": round(max(source_rate, 0.0), 2),
        "generated_ml_window": round(max(generated_ml, 0.0), 1),
        "observed_change_ml_window": round(observed_change_ml, 1),
        "ventilation_change_ml_window": round(ventilation_change_ml, 1),
        "absolute_humidity_rise_g_m3": round(ah_rise, 3),
        "temperature_rise_c": round(temp_rise, 2),
        "window_min": round(interval_min, 1),
        "detection": memory.get("moisture_source_detection") if active else None,
        "device_phase": memory.get("dishwasher_phase"),
        "started_at": memory.get("moisture_source_started_at"),
        "last_ended_at": memory.get("moisture_source_last_ended_at"),
        "changed": bool(
            add
            or active_before != active
            or previous_confidence != int(memory.get("moisture_source_confidence", 0) or 0)
            or abs(previous_rate - float(memory.get("moisture_source_rate_ml_min", 0.0) or 0.0)) >= 0.25
            or abs(previous_generated - float(memory.get("moisture_source_generated_ml", 0.0) or 0.0)) >= 2.0
            or previous_label != str(memory.get("moisture_source_label", "Feuchtequelle"))
            or previous_ended != memory.get("moisture_source_last_ended_at")
        ),
    }


def _source_from_baseline(
    *,
    absolute_humidity_g_m3: Any, active_before: Any, ah_rise: Any, airflow_factor: Any, baseline_row: Any,
    confidence: Any, configured_sources: Any, cross_ventilation: Any, generated_ml: Any,
    identified_source: Any, interval_min: Any, label: Any, learning_rate_per_min: Any, memory: Any, now: Any,
    observed_change_ml: Any, points: Any, reference_ah_g_m3: Any, source_message: Any, source_rate: Any,
    temp_rise: Any, temperature_c: Any, ventilation_change_ml: Any, volume_m3: Any, window_open: Any,
) -> Any:
    """Compare the room trend with its baseline and classify a likely moisture source."""
    if baseline_row is not None:
        interval_min, base = baseline_row
        old_ah = float(base.get("ah", absolute_humidity_g_m3))
        old_ref = float(base.get("ref_ah", reference_ah_g_m3))
        old_temp = float(base.get("temp", temperature_c))
        ah_rise = float(absolute_humidity_g_m3) - old_ah
        temp_rise = float(temperature_c) - old_temp
        observed_change_ml = ah_rise * max(float(volume_m3), 0.0)

        # Signed room-water change caused by ventilation alone. Negative means
        # ventilation removes moisture. Only model the interval as ventilated if
        # the opening was already open at the baseline and remains open now.
        if bool(base.get("open")) and window_open:
            avg_room_ah = (old_ah + float(absolute_humidity_g_m3)) / 2.0
            avg_ref_ah = (old_ref + float(reference_ah_g_m3)) / 2.0
            fraction = exchanged_air_fraction(
                max(float(learning_rate_per_min), 0.001),
                interval_min,
                (1.25 if cross_ventilation else 1.0) * _bounded(airflow_factor, 0.5, 1.5),
            )
            ventilation_change_ml = (avg_ref_ah - avg_room_ah) * max(float(volume_m3), 0.0) * fraction

        generated_ml = observed_change_ml - ventilation_change_ml
        source_rate = generated_ml / max(interval_min, 1.0)

        configured = {x for x in (configured_sources or []) if x in _LABELS}
        pattern = _pattern_features(points, now=now)
        matches = _source_signatures(
            configured,
            ah_rise=ah_rise,
            temp_rise=temp_rise,
            source_rate=source_rate,
            generated_ml=generated_ml,
            pattern=pattern,
        )

        # Strong unconfigured loads may still be recognised as an unspecified
        # internal moisture load. Configured activities, however, are activated
        # only by their own signature: configuration is never evidence by itself.
        # 0.26.7.0 (F09): also beside configured sources – a strong load whose own signature did not match is still
        # a load (named generally, never as the configured activity).
        generic_strong = (
            source_rate >= 7.0
            and generated_ml >= 40.0
            and ah_rise >= 0.45
            and (pattern.get("ah_monotonic", 0.0) >= 0.66 or pattern.get("samples", 0.0) < 3)
        )
        balance = ventilated_moisture_balance(
            ventilated=bool(base.get("open")) and bool(window_open),
            room_ah=(old_ah + float(absolute_humidity_g_m3)) / 2.0, reference_ah=(old_ref + float(reference_ah_g_m3)) / 2.0,
            ah_rise=ah_rise, interval_min=interval_min, generated_ml=generated_ml, source_rate=source_rate,
            volume_m3=volume_m3, pattern=pattern)
        detected = bool(matches) or generic_strong or balance
        if detected:  # diagnostics: which evidence recognised the load (F09/F10 traceability)
            memory["moisture_source_detection"] = "signature" if matches else "generic" if generic_strong else "balance"

        # 0.26.4.7 (support case "Lüften empfohlen 5 min nach dem Lüften"):
        # after a long airing, walls, towels and furniture release moisture again
        # for several minutes once the window is closed. That rebound looks like a
        # weak bath/shower start (+0.3…0.9 g/m³). Right after closing, a new source
        # therefore needs either a clearly stronger signature or confirmation: the
        # humidity must keep rising for a few more minutes. A rebound flattens out,
        # a running shower keeps climbing and is still recognised.
        last_open = _dt(memory.get("moisture_source_last_open_at"))
        minutes_since_open = (now - last_open).total_seconds() / 60.0 if last_open else None
        in_rebound_window = (
            not active_before
            and not window_open
            and minutes_since_open is not None
            and 0 <= minutes_since_open <= POST_CLOSE_REBOUND_GUARD_MIN
        )
        candidate = memory.get("moisture_source_rebound_candidate")
        candidate = candidate if isinstance(candidate, dict) else None
        if detected and in_rebound_window and not (
            ah_rise >= POST_CLOSE_REBOUND_MIN_AH_RISE and generated_ml >= POST_CLOSE_REBOUND_MIN_GENERATED_ML
        ):
            candidate_at = _dt(candidate.get("at")) if candidate else None
            try:
                candidate_ah = float(candidate.get("ah")) if candidate else None
            except (TypeError, ValueError):
                candidate_ah = None
            confirmed = bool(
                candidate_at is not None
                and candidate_ah is not None
                and (now - candidate_at).total_seconds() / 60.0 >= POST_CLOSE_REBOUND_CONFIRM_MIN
                and float(absolute_humidity_g_m3) - candidate_ah >= POST_CLOSE_REBOUND_CONFIRM_AH_RISE
            )
            if not confirmed:
                detected = False
                if candidate_at is None:
                    memory["moisture_source_rebound_candidate"] = {"at": now.isoformat(), "ah": round(float(absolute_humidity_g_m3), 4)}
            else:
                memory["moisture_source_rebound_candidate"] = None
        elif candidate is not None:
            memory["moisture_source_rebound_candidate"] = None

        if detected:
            label, identified_source, source_message = _identify_source(matches)
            reference_change = abs(float(reference_ah_g_m3) - old_ref)
            # Confidence describes evidence for an internal load. Naming an
            # activity additionally requires exactly one source signature above.
            min_rate = 4.0 if matches else 7.0
            min_ah_rise = 0.10 if matches == [MOISTURE_SOURCE_SAUNA] else (0.22 if matches else 0.45)
            confidence = 52
            confidence += min(int(max(source_rate - min_rate, 0.0) * 3.0), 20)
            confidence += min(int(max(ah_rise - min_ah_rise, 0.0) * 16.0), 14)
            confidence += 8 if len(matches) == 1 else 0
            confidence += 4 if pattern.get("ah_monotonic", 0.0) >= 0.66 else 0
            confidence += 5 if reference_change <= max(0.15, abs(ah_rise) * 0.35) else 0
            confidence = int(_bounded(confidence, 55, 98))
            memory["moisture_source_last_positive_at"] = now.isoformat()
            if not active_before:
                memory["moisture_source_started_at"] = now.isoformat()
            memory["moisture_source_active"] = True
            memory["moisture_source_last_ended_at"] = None
        elif active_before:
            last_positive = _dt(memory.get("moisture_source_last_positive_at"))
            # Six quiet minutes prevents a brief pause in a shower or sauna
            # infusion from constantly toggling the recommendation.
            quiet_min = (now - last_positive).total_seconds() / 60.0 if last_positive else 999.0
            if quiet_min >= 6.0 and source_rate < 1.5:
                memory["moisture_source_active"] = False
                memory["moisture_source_last_ended_at"] = now.isoformat()
            else:
                memory["moisture_source_active"] = True
                confidence = max(int(memory.get("moisture_source_confidence", 0) or 0) - 3, 55)
    return (
        ah_rise, confidence, generated_ml, identified_source, interval_min, label, observed_change_ml,
        source_message, source_rate, temp_rise, ventilation_change_ml,
    )


DEVICE_DRYING_MESSAGE = "Geschirrspüler trocknet (Gerätesignal). FreshAirIQ rechnet mit zusätzlicher Feuchte, bevor sie gemessen wird."
DEVICE_FINISHED_MESSAGE = "Geschirrspüler fertig (Gerätesignal). Der Feuchteanstieg passt dazu; FreshAirIQ berücksichtigt die zusätzliche Feuchtelast."
DEVICE_DOOR_MESSAGE = "Geschirrspüler-Tür geöffnet (Gerätesignal). Warmer Dampf entweicht jetzt; FreshAirIQ rechnet mit zusätzlicher Feuchte."
DEVICE_AFTER_MESSAGE = "Geschirrspüler: Nachverdunstung nach Trocknung oder Türöffnung. Der Feuchteanstieg passt dazu; FreshAirIQ berücksichtigt die zusätzliche Feuchtelast."


def _device_signal(memory: dict[str, Any], *, now: datetime, phase: str | None, active_before: bool, identified_source: Any,
                   label: Any, source_message: Any, confidence: Any) -> tuple[Any, Any, Any, Any]:
    """0.26.7.0 (#18): the dishwasher's own signal. Drying counts as a source at once (announced by the device, not
    guessed from the climate); after the end a humidity rise is named "dishwasher". Washing, idle or no signal change
    nothing – the climate decides as before, and the source ends by the same hysteresis (six quiet minutes).
    F10: a door opening releases vapour like drying; after either, the after-evaporation names a measured rise."""
    phase = effective_phase(memory, phase, now) if phase is not None or memory.get("dishwasher_release_at") else None
    if phase is None:
        memory.pop("dishwasher_phase", None)  # no device signal: nothing persisted
    else:
        memory["dishwasher_phase"] = phase
    if phase in RELEASE_PHASES:
        memory["moisture_source_detection"] = "device"
        memory["moisture_source_last_positive_at"] = now.isoformat()
        if not active_before:
            memory["moisture_source_started_at"] = now.isoformat()
        memory["moisture_source_active"] = True
        memory["moisture_source_last_ended_at"] = None
        message = DEVICE_DOOR_MESSAGE if phase == DOOR_OPEN else DEVICE_DRYING_MESSAGE
        return MOISTURE_SOURCE_DISHWASHER, _LABELS[MOISTURE_SOURCE_DISHWASHER], message, max(int(confidence or 0), 80)
    if phase in ATTRIBUTION_PHASES and memory.get("moisture_source_active") and not identified_source:
        message = DEVICE_AFTER_MESSAGE if phase == AFTER_EVAPORATION else DEVICE_FINISHED_MESSAGE
        return MOISTURE_SOURCE_DISHWASHER, _LABELS[MOISTURE_SOURCE_DISHWASHER], message, confidence
    return identified_source, label, source_message, confidence
