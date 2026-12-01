from datetime import datetime, timedelta, timezone

from custom_components.freshairiq.const import DEFAULT_OPTIONS
from custom_components.freshairiq.model import RoomInput, evaluate_room
from custom_components.freshairiq.moisture_source import update_moisture_source
from custom_components.freshairiq.recommendation import build_recommendation


def _update(mem, now, ah, ref=8.0, temp=23.0, open_=True, sources=None, volume=40.0):
    return update_moisture_source(
        mem,
        now=now,
        absolute_humidity_g_m3=ah,
        reference_ah_g_m3=ref,
        temperature_c=temp,
        volume_m3=volume,
        window_open=open_,
        learning_rate_per_min=0.03,
        airflow_factor=1.0,
        cross_ventilation=False,
        configured_sources=sources or [],
    )


def test_shower_is_detected_from_absolute_humidity_rise_even_while_window_open():
    mem = {}
    t0 = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc)
    _update(mem, t0, 11.0, open_=True, sources=["shower"])
    out = _update(mem, t0 + timedelta(minutes=5), 12.1, open_=True, sources=["shower"])
    assert out["active"] is True
    assert out["label"] == "Dusche"
    assert out["confidence"] >= 55
    assert out["source_rate_ml_min"] > 0
    # Because ventilation would have reduced moisture, inferred internal
    # generation must be larger than the measured room-water increase alone.
    assert out["generated_ml_window"] > out["observed_change_ml_window"]


def test_normal_sensor_noise_does_not_trigger_source():
    mem = {}
    t0 = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc)
    _update(mem, t0, 11.00, open_=False, sources=["shower", "sauna"])
    out = _update(mem, t0 + timedelta(minutes=5), 11.08, open_=False, sources=["shower", "sauna"])
    assert out["active"] is False
    assert out["confidence"] == 0


def test_active_moisture_source_blocks_premature_close_when_reference_air_is_drier():
    room = RoomInput(
        "wellness", "Wellnessraum", 23, 72, 10, 60, 40, True, 1800,
        session_active=True, session_elapsed_min=30, session_start_temp=24,
        session_start_ah=13.0, learning_rate=0.03, session_fresh_measurements=2,
        moisture_source_active=True, moisture_source_label="Dusche/Sauna",
        moisture_source_confidence=94, moisture_source_rate_ml_min=8.0,
    )
    result = evaluate_room(room, DEFAULT_OPTIONS, False)
    assert result.action == "Continue ventilating"
    assert not result.close_recommended
    assert result.moisture_source_active


def test_house_recommendation_explains_active_shower_instead_of_closing():
    rooms = {
        "wellness": {
            "key": "wellness", "name": "Wellnessraum", "calculation_enabled": True,
            "data_quality": "ok", "active": True, "action": "Continue ventilating",
            "close_recommended": False, "humidity": 72, "surface_rh": 75, "mould_level": "Elevated",
            "co2": 500, "delta_g_m3": 5.2, "potential_ml": 44, "realistic_potential_ml": 44,
            "airflow_factor": 1.0, "forecast_horizon_min": 15,
            "forecast_moisture_effect_ml": 63, "forecast_physical_moisture_effect_ml": 66,
            "forecast_temperature_change_c": 0.0, "forecast_cost": 0.0, "forecast_confidence": 95,
            "moisture_source_active": True, "moisture_source_label": "Dusche/Sauna",
            "moisture_source_confidence": 94, "moisture_source_rate_ml_min": 7.5,
        }
    }
    out = build_recommendation(
        rooms, DEFAULT_OPTIONS, threshold_ml=500, total_potential_ml=44,
        recommended_duration_min=15,
    )
    assert out["kind"] == "continue"
    assert out["status"] == "moisture_source_active"
    assert "Dusche/Sauna" in out["title"]
    assert any("Feuchteproduktion" in x for x in out["reasons"])




def test_four_person_like_slow_humidity_load_is_not_mislabelled_as_cooking():
    """Occupancy-like moisture must not become cooking just because cooking is configured."""
    mem = {}
    t0 = datetime(2026, 9, 29, 17, 0, tzinfo=timezone.utc)
    _update(mem, t0, 10.00, temp=22.0, open_=False, sources=["cooking"], volume=45.0)
    _update(mem, t0 + timedelta(minutes=3), 10.12, temp=22.05, open_=False, sources=["cooking"], volume=45.0)
    out = _update(mem, t0 + timedelta(minutes=6), 10.27, temp=22.10, open_=False, sources=["cooking"], volume=45.0)
    assert out["active"] is False
    assert out["identified_source"] is None
    assert out["label"] == "Kochen"  # configured context may be displayed while inactive


def test_cooking_requires_combined_heat_and_moisture_pattern():
    mem = {}
    t0 = datetime(2026, 9, 29, 18, 0, tzinfo=timezone.utc)
    _update(mem, t0, 10.0, temp=21.8, open_=False, sources=["cooking"], volume=45.0)
    _update(mem, t0 + timedelta(minutes=3), 10.35, temp=22.1, open_=False, sources=["cooking"], volume=45.0)
    out = _update(mem, t0 + timedelta(minutes=6), 10.72, temp=22.35, open_=False, sources=["cooking"], volume=45.0)
    assert out["active"] is True
    assert out["identified_source"] == "cooking"
    assert out["label"] == "Kochen"


def test_sauna_requires_heat_plus_real_water_not_heat_alone():
    mem = {}
    t0 = datetime(2026, 9, 29, 19, 0, tzinfo=timezone.utc)
    _update(mem, t0, 10.0, temp=22.0, open_=False, sources=["sauna"], volume=40.0)
    out = _update(mem, t0 + timedelta(minutes=5), 10.06, temp=24.0, open_=False, sources=["sauna"], volume=40.0)
    assert out["active"] is False
    assert out["identified_source"] is None


def test_ambiguous_shower_and_bath_pattern_does_not_claim_exact_activity():
    mem = {}
    t0 = datetime(2026, 9, 29, 20, 0, tzinfo=timezone.utc)
    sources = ["shower", "bath"]
    _update(mem, t0, 10.0, temp=22.0, open_=False, sources=sources, volume=40.0)
    _update(mem, t0 + timedelta(minutes=3), 10.5, temp=22.15, open_=False, sources=sources, volume=40.0)
    out = _update(mem, t0 + timedelta(minutes=6), 11.0, temp=22.3, open_=False, sources=sources, volume=40.0)
    assert out["active"] is True
    assert out["identified_source"] is None
    assert out["label"] == "Feuchtequelle"
    assert out["ambiguous"] is True


def test_washing_machine_context_alone_never_proves_washing_machine_from_climate():
    mem = {}
    t0 = datetime(2026, 9, 29, 21, 0, tzinfo=timezone.utc)
    _update(mem, t0, 10.0, temp=22.0, open_=False, sources=["washing_machine"], volume=30.0)
    out = _update(mem, t0 + timedelta(minutes=5), 10.5, temp=22.2, open_=False, sources=["washing_machine"], volume=30.0)
    assert out["active"] is False
    assert out["identified_source"] is None


def test_pattern_features_defensively_ignore_old_broken_and_non_numeric_rows():
    from custom_components.freshairiq import moisture_source as ms
    now = datetime(2026, 9, 29, 22, 0, tzinfo=timezone.utc)
    assert ms._pattern_features([], now=now)["samples"] == 0
    points = [
        {"at": "broken", "ah": 10, "temp": 22},
        {"at": (now - timedelta(minutes=20)).isoformat(), "ah": 9, "temp": 21},
        {"at": (now - timedelta(minutes=5)).isoformat(), "ah": "bad", "temp": 22},
        {"at": (now - timedelta(minutes=4)).isoformat(), "ah": 10.0, "temp": 22.0},
        {"at": (now - timedelta(minutes=2)).isoformat(), "ah": 10.2, "temp": 22.1},
    ]
    out = ms._pattern_features(points, now=now)
    assert out["samples"] == 2
    assert out["ah_monotonic"] == 1.0
    assert out["peak_ah_rate"] > 0


def test_source_signature_matrix_covers_sauna_dryer_and_ironing_without_guessing_washer():
    from custom_components.freshairiq import moisture_source as ms
    from custom_components.freshairiq.const import (
        MOISTURE_SOURCE_DRYER, MOISTURE_SOURCE_IRONING_STATION,
        MOISTURE_SOURCE_SAUNA, MOISTURE_SOURCE_WASHING_MACHINE,
    )
    pattern = {"samples": 3.0, "ah_monotonic": 1.0, "temp_monotonic": 1.0, "peak_ah_rate": 0.2}
    sauna = ms._source_signatures({MOISTURE_SOURCE_SAUNA}, ah_rise=.2, temp_rise=1.0, source_rate=3.0, generated_ml=18, pattern=pattern)
    dryer = ms._source_signatures({MOISTURE_SOURCE_DRYER}, ah_rise=.2, temp_rise=.7, source_rate=3.2, generated_ml=18, pattern=pattern)
    ironing = ms._source_signatures({MOISTURE_SOURCE_IRONING_STATION}, ah_rise=.4, temp_rise=.3, source_rate=4.5, generated_ml=25, pattern=pattern)
    washer = ms._source_signatures({MOISTURE_SOURCE_WASHING_MACHINE}, ah_rise=.8, temp_rise=.8, source_rate=8, generated_ml=50, pattern=pattern)
    assert sauna == [MOISTURE_SOURCE_SAUNA]
    assert dryer == [MOISTURE_SOURCE_DRYER]
    assert ironing == [MOISTURE_SOURCE_IRONING_STATION]
    assert washer == []


# --- slowly drying laundry: the longer trend path (real reports, irregular battery sensors) --------------------------
from custom_components.freshairiq.moisture_source import TREND_MAX_POINTS, laundry_trend  # noqa: E402

LAUNDRY = ["laundry_drying"]
T_LAUNDRY = datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc)


def _replay(reports, *, minutes, mem=None, sources=LAUNDRY, volume=40.0, temp=21.0, open_until=None):
    """One evaluation per minute; the sensor value is held between its (irregular) reports."""
    mem = {} if mem is None else mem
    outs = []
    reports = sorted(reports)
    for minute in range(minutes + 1):
        now = T_LAUNDRY + timedelta(minutes=minute)
        last = [r for r in reports if r[0] <= minute][-1]
        outs.append(update_moisture_source(
            mem, now=now, absolute_humidity_g_m3=last[1], reference_ah_g_m3=5.0, temperature_c=temp, volume_m3=volume,
            window_open=open_until is not None and minute < open_until, learning_rate_per_min=0.03, airflow_factor=1.0,
            cross_ventilation=False, configured_sources=sources, humidity_reported_at=(T_LAUNDRY + timedelta(minutes=last[0])).isoformat(),
        ))
    return mem, outs


SLOW = [(0, 8.00), (6, 8.24), (13, 8.47), (17, 8.66), (26, 8.97), (31, 9.17), (40, 9.49), (47, 9.74), (55, 10.03)]   # ≈ 1.4 ml/min in 40 m³


def test_slowly_drying_laundry_is_found_by_the_long_trend_with_irregular_reports():
    mem, outs = _replay(SLOW, minutes=55)
    # the fast 3–8 minute path alone never sees it (too slow per window) ...
    _fast_mem, fast = _replay(SLOW, minutes=55, sources=["shower"])
    assert not any(o["active"] for o in fast)
    # ... the long trend does, from enough real reports over at least 20 minutes, named as the configured source
    first = next(i for i, o in enumerate(outs) if o["active"])
    assert 20 <= first <= 31
    assert outs[-1]["active"] and outs[-1]["label"] == "Wäsche trocknen" and outs[-1]["identified_source"] == "laundry_drying"
    assert outs[-1]["detection"] == "signature" and 60 <= outs[-1]["confidence"] <= 85
    assert outs[-1]["source_rate_ml_min"] >= 1.0
    assert len(mem["moisture_source_trend"]) == len(SLOW)   # one point per real report, not per evaluation


def test_the_trend_ends_through_the_active_state_when_the_rise_stops():
    flat = SLOW + [(62, 10.04), (70, 10.03), (79, 10.04), (88, 10.03)]
    _mem, outs = _replay(flat, minutes=100)
    assert outs[55]["active"]
    end = next(i for i in range(56, 101) if not outs[i]["active"])
    assert end <= 85 and outs[end]["last_ended_at"]
    assert not any(o["active"] for o in outs[end:])


def test_a_rebound_that_flattens_a_single_jump_and_noise_are_no_laundry():
    rebound = [(0, 8.00), (3, 8.28), (6, 8.45), (10, 8.55), (15, 8.59), (21, 8.61), (28, 8.62), (36, 8.62)]
    _m, outs = _replay(rebound, minutes=36, open_until=0)
    assert not any(o["active"] for o in outs)
    jump = [(0, 8.00), (8, 8.02), (15, 8.55), (22, 8.57), (30, 8.60), (38, 8.62)]
    _m, outs = _replay(jump, minutes=38)
    assert not any(o["active"] for o in outs)
    noise = [(m, 8.0 + (0.06 if (m // 5) % 2 else -0.04)) for m in range(0, 61, 5)]
    _m, outs = _replay(noise, minutes=60)
    assert not any(o["active"] for o in outs)
    warm = [(m, 8.0 + 0.035 * m) for m in range(0, 41, 6)]   # the same rise with clear heat: not hung laundry
    mem = {}
    for minute in range(41):
        last = [r for r in warm if r[0] <= minute][-1]
        out = update_moisture_source(mem, now=T_LAUNDRY + timedelta(minutes=minute), absolute_humidity_g_m3=last[1], reference_ah_g_m3=5.0,
                                     temperature_c=21.0 + 0.04 * last[0], volume_m3=40.0, window_open=False, learning_rate_per_min=0.03,
                                     airflow_factor=1.0, cross_ventilation=False, configured_sources=LAUNDRY,
                                     humidity_reported_at=(T_LAUNDRY + timedelta(minutes=last[0])).isoformat())
    assert out["active"] is False


def test_a_renewed_sustained_rise_after_airing_counts_sooner():
    # aired until minute 5, then the laundry keeps drying: the rise after the airing is an additional clue
    after = [(0, 8.6), (5, 8.0), (9, 8.17), (14, 8.38), (17, 8.50), (21, 8.66)]
    _m, outs = _replay(after, minutes=21, open_until=5)
    assert outs[-1]["active"] is True
    _m, plain = _replay([(m - 5, v) for m, v in after[1:]], minutes=16)   # the same reports without an airing before
    assert plain[-1]["active"] is False


def test_trend_history_is_bounded_reset_by_an_airing_and_kept_only_for_laundry_rooms():
    reports = [(m, 8.0 + 0.001 * m) for m in range(0, 300, 2)]
    mem, _outs = _replay(reports, minutes=298)
    assert len(mem["moisture_source_trend"]) <= TREND_MAX_POINTS
    oldest = datetime.fromisoformat(mem["moisture_source_trend"][0]["at"])
    assert T_LAUNDRY + timedelta(minutes=298) - oldest <= timedelta(minutes=120)
    _replay([(0, 9.0)], minutes=0, mem=mem, open_until=1)
    assert mem["moisture_source_trend"] == []                     # an airing starts a new trend
    _replay([(0, 9.0)], minutes=1, mem=mem, sources=["shower"])
    assert "moisture_source_trend" not in mem                      # no laundry configured: no longer history
    # older stored states (no trend key, a damaged one) keep working
    for old in ({}, {"moisture_source_trend": "kaputt"}, {"moisture_source_trend": [None, {"at": "x"}]}):
        _replay(SLOW[:2], minutes=6, mem=dict(old))
    # a sensor that stopped reporting ends the trend
    assert laundry_trend([{"at": (T_LAUNDRY + timedelta(minutes=m)).isoformat(), "ah": v, "temp": 21.0} for m, v in SLOW],
                         now=T_LAUNDRY + timedelta(minutes=55 + 61), volume_m3=40.0, after_airing=False) is None
    assert laundry_trend([{"at": "x", "ah": 1, "temp": 1}, {"at": T_LAUNDRY.isoformat(), "ah": "nan?", "temp": 1}], now=T_LAUNDRY,
                         volume_m3=40.0, after_airing=False) is None


def test_the_fast_detection_is_unchanged_for_laundry_rooms():
    mem = {}
    t0 = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc)
    for minute in range(6):
        out = update_moisture_source(mem, now=t0 + timedelta(minutes=minute), absolute_humidity_g_m3=8.0 + 0.06 * minute, reference_ah_g_m3=5.0,
                                     temperature_c=21.0, volume_m3=60.0, window_open=False, learning_rate_per_min=0.03,
                                     airflow_factor=1.0, cross_ventilation=False, configured_sources=LAUNDRY)
    assert out["active"] is True and out["identified_source"] == "laundry_drying"   # the existing short signature


def test_a_value_reported_before_the_close_never_enters_the_new_trend():
    """Repro: aired until minute 10; the sensor reported 9.0 g/m³ at minute 8 (still airing). Only reports since the
    confirmed close count – the steady rise afterwards is found by minute 40."""
    reports = [(0, 9.4), (8, 9.0), (14, 8.10), (19, 8.28), (25, 8.50), (30, 8.68), (36, 8.91), (40, 9.06)]
    mem, outs = _replay(reports, minutes=40, open_until=10)
    assert [p["ah"] for p in mem["moisture_source_trend"]] == [8.10, 8.28, 8.50, 8.68, 8.91, 9.06]
    assert outs[40]["active"] is True and outs[40]["identified_source"] == "laundry_drying"
    assert not any(o["active"] for o in outs[:14])
    # until a fresh report arrives after the close, nothing is recorded (the held value from minute 8 is not taken)
    mem, _outs = _replay(reports[:2], minutes=13, open_until=10)
    assert mem["moisture_source_trend"] == [] and mem["moisture_source_trend_from"].startswith("2026-11-30T20:10")
    # a room without drying laundry keeps neither the trend nor its start
    _replay(reports[:3], minutes=14, mem=mem, sources=["shower"])
    assert "moisture_source_trend" not in mem and "moisture_source_trend_from" not in mem
