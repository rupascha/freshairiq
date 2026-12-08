"""v0.26.6.1 (#21): surface RH from Home Assistant's Mold Indicator helper – pure logic."""
from __future__ import annotations

from dataclasses import replace

from custom_components.freshairiq.const import DEFAULT_OPTIONS
from custom_components.freshairiq.model import RoomInput, evaluate_room, surface_relative_humidity
from custom_components.freshairiq.surface_source import SOURCE_HELPER, SOURCE_INTERNAL, helper_reading, source_fields

OPTIONS = dict(DEFAULT_OPTIONS)


def _room(**extra) -> RoomInput:
    # 21 °C, 58.5 % inside, 5 °C / 80 % outside: the internal estimate is 75 %
    return replace(RoomInput("dach", "Dachzimmer", 21.0, 58.5, 5.0, 80.0, 30.0, False, 0.0), **extra)


def test_helper_reading_takes_only_a_finite_percentage_of_a_mold_indicator() -> None:
    assert helper_reading("95", "%", "mold_indicator") == (95.0, "ok")
    assert helper_reading("0", "%", "mold_indicator") == (0.0, "ok")
    assert helper_reading("100", "%", None) == (100.0, "ok")          # unregistered YAML helper: value and unit checked
    assert helper_reading("95", "%", "mqtt") == (None, "not_mold_indicator")   # a room humidity sensor is never taken
    assert helper_reading(None, None, "mold_indicator") == (None, "missing")
    for state in ("unknown", "unavailable", ""):
        assert helper_reading(state, "%", "mold_indicator") == (None, "unavailable")
    assert helper_reading("95", "g/m³", "mold_indicator") == (None, "wrong_unit")
    assert helper_reading("95", None, "mold_indicator") == (None, "wrong_unit")
    for state in ("nan", "inf", "-inf", "abc"):
        assert helper_reading(state, "%", "mold_indicator") == (None, "invalid"), state
    for state in ("-0.1", "100.5", "250"):
        assert helper_reading(state, "%", "mold_indicator") == (None, "out_of_range"), state
    assert source_fields("sensor.dach_mold", 95.0, "ok") == {"surface_rh_source": SOURCE_HELPER, "surface_rh_source_entity": "sensor.dach_mold"}
    assert source_fields("sensor.dach_mold", None, "unavailable") == {"surface_rh_source": SOURCE_INTERNAL, "surface_rh_source_entity": "sensor.dach_mold",
                                                                       "surface_rh_source_issue": "unavailable"}


def test_without_a_helper_the_result_is_exactly_as_before() -> None:
    base = _room()
    assert round(surface_relative_humidity(21.0, 58.5, 5.0, OPTIONS["surface_factor"])) == 75
    assert evaluate_room(base, OPTIONS, False) == evaluate_room(replace(base, surface_rh_helper=None), OPTIONS, False)
    assert evaluate_room(base, OPTIONS, False).surface_rh == 75


def test_a_valid_helper_value_replaces_the_estimate_before_every_decision() -> None:
    internal = evaluate_room(_room(), OPTIONS, False)
    helper = evaluate_room(_room(surface_rh_helper=95.0), OPTIONS, False)
    assert (internal.surface_rh, internal.mould_level) == (75, "Elevated")
    assert (helper.surface_rh, helper.mould_level) == (95, "Very high")
    # the ventilation threshold and all limits stay as they are: the same advice here (no threshold reached)
    assert helper.action == internal.action == "Wait"
    # room air, absolute humidity and the ventilation physics are untouched
    for field in ("temperature", "humidity", "absolute_humidity", "water_in_air_ml", "potential_ml", "delta_g_m3"):
        assert getattr(helper, field) == getattr(internal, field), field
    # 0 and 100 are taken as they are
    assert evaluate_room(_room(surface_rh_helper=0.0), OPTIONS, False).mould_level == "Low"
    assert (lambda r: (r.surface_rh, r.mould_level))(evaluate_room(_room(surface_rh_helper=100.0), OPTIONS, False)) == (100, "Very high")


def test_the_helper_value_counts_before_the_urgency_rules() -> None:
    # humid room, dry mild outside air – airing is wanted, but a strict pollen veto holds it back …
    pollen = {**OPTIONS, "pollen_enabled": True, "pollen_strict_veto": True, "pollen_max": 4.0}
    room = _room(humidity=70.0, reference_temperature=12.0, reference_humidity=60.0, pollen_index=8.0)
    internal = evaluate_room(room, pollen, False)
    assert internal.mould_level == "High" and internal.action != "Ventilate"
    # … unless the surface is critical: the helper's 95 % makes it urgent and lifts the veto, like a critical estimate
    helper = evaluate_room(replace(room, surface_rh_helper=95.0), pollen, False)
    assert (helper.mould_level, helper.action) == ("Very high", "Ventilate")


def test_a_critical_helper_value_does_not_bypass_the_protection_against_counterproductive_airing() -> None:
    # outside air wetter than inside: airing would bring water in – the mould warning stays, no airing advice
    wet_outside = _room(reference_temperature=22.0, reference_humidity=90.0, surface_rh_helper=95.0)
    internal = evaluate_room(replace(wet_outside, surface_rh_helper=None), OPTIONS, False)
    result = evaluate_room(wet_outside, OPTIONS, False)
    assert result.mould_level == "Very high" and result.delta_g_m3 < 0
    assert (result.action, internal.action) == ("Do not ventilate", "Do not ventilate")


# ---- 1.0.1 (#37) Mould Protection 2.0: three sources per room, the dynamic target, exposure, condensation, thermal bridge ----
from datetime import datetime, timedelta, timezone  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

import pytest  # noqa: E402

from custom_components.freshairiq import surface_source as S  # noqa: E402

T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def test_template_surface_sensors_are_taken_a_plain_sensor_of_another_integration_is_not() -> None:
    # Holger's template: device_class humidity, state_class measurement, unit % – any finite 0–100 % counts
    assert S.helper_reading("81.4", "%", "template", "humidity") == (81.4, "ok")
    assert S.helper_reading("81.4", "%", "template", None) == (None, "not_mold_indicator")
    assert S.helper_reading("nan", "%", "template", "humidity") == (None, "invalid")
    assert S.helper_reading("81", "g/m³", "template", "humidity") == (None, "wrong_unit")
    assert [S.external_kind(p) for p in ("mold_indicator", None, "template")] == [S.SOURCE_HELPER, S.SOURCE_HELPER, S.SOURCE_EXTERNAL]
    assert S.source_fields("sensor.wand", 81.4, "ok", S.SOURCE_EXTERNAL)["surface_rh_source"] == S.SOURCE_EXTERNAL
    assert S.source_fields("sensor.wand", None, "invalid", S.SOURCE_EXTERNAL)["surface_rh_source"] == S.SOURCE_INTERNAL


def test_wall_readings_never_become_zero_or_a_new_measurement() -> None:
    assert S.wall_reading(14.25) == (14.25, "ok")
    assert S.wall_reading(None) == (None, "missing")
    assert S.wall_reading(None, "unavailable") == (None, "unavailable")
    assert S.wall_reading("abc") == (None, "invalid")
    assert S.wall_reading(float("nan")) == (None, "invalid")
    assert S.wall_reading(80.0) == (None, "out_of_range")


def test_magnus_target_dew_point_and_surface_humidity_agree_with_the_model() -> None:
    # plausibility of the order: 21 °C room – about 70.5 % at a 20 °C wall, 62.3 % at 18 °C, 42.3 % at 12 °C
    assert [round(S.room_rh_target(21.0, t), 1) for t in (20.0, 18.0, 12.0)] == [70.5, 62.2, 42.3]
    assert S.room_rh_target(21.0, 30.0) == 100.0                       # capped
    assert round(S.surface_rh_at(21.0, 60.0, 15.0), 1) == 87.5 and S.surface_rh_at(21.0, 95.0, 10.0) == 100.0
    # the surface humidity at the target is exactly the protection target
    assert round(S.surface_rh_at(21.0, S.room_rh_target(21.0, 15.0), 15.0), 6) == S.PROTECTION_RH
    assert round(S.dew_point(21.0, 60.0), 1) == 12.9 and S.dew_point(21.0, 0.0) < -40
    est = S.estimated_surface_temperature(21.0, 5.0, OPTIONS["surface_factor"])
    assert round(S.surface_rh_at(21.0, 58.5, est), 6) == round(surface_relative_humidity(21.0, 58.5, 5.0, OPTIONS["surface_factor"]), 6)


def _resolve(walls=(), external=None, temp=21.0, rh=60.0, est=(17.0, 75.0)):
    return S.resolve(temp_c=temp, rh=rh, walls=list(walls), external=external, estimated_surface_c=est[0], estimated_rh=est[1])


def test_the_coldest_valid_wall_point_governs_the_next_takes_over_then_external_then_internal() -> None:
    walls = [("sensor.wand_nord", 15.0, "ok"), ("sensor.wand_ecke", 13.5, "ok")]
    info = _resolve(walls)
    assert (info["source"], info["data_quality"], info["governing_entity"], info["surface_temperature_kind"]) == (S.SOURCE_WALL, "measured", "sensor.wand_ecke", "measured")
    assert info["surface_rh"] == round(S.surface_rh_at(21.0, 60.0, 13.5), 1) and info["fallback"] is None
    assert (info["target_rh"], info["target_kind"]) == (round(S.room_rh_target(21.0, 13.5), 1), "measured")
    assert info["condensation"] is False and info["dew_point_c"] == 12.9
    # the coldest fails: the next valid point takes over, the failure is named (never a 0 °C wall)
    info = _resolve([("sensor.wand_nord", 15.0, "ok"), ("sensor.wand_ecke", None, "unavailable")])
    assert (info["governing_entity"], info["fallback"]) == ("sensor.wand_nord", {"reason": "wall_sensor_failed", "entity": "sensor.wand_ecke", "issue": "unavailable"})
    assert info["points"][1] == {"entity": "sensor.wand_ecke", "temperature_c": None, "surface_rh": None, "issue": "unavailable"}
    # all walls invalid: a valid external value, the target from the estimated wall temperature (marked as estimate)
    dead = [("sensor.wand_nord", None, "wrong_unit")]
    info = _resolve(dead, external=("sensor.holger", 82.0, "ok", S.SOURCE_EXTERNAL))
    assert (info["source"], info["surface_rh"], info["data_quality"], info["target_kind"], info["surface_temperature_kind"]) == (S.SOURCE_EXTERNAL, 82.0, "external", "estimated", "estimated")
    assert info["fallback"]["reason"] == "walls_unavailable" and info["condensation"] is False
    assert _resolve(external=("sensor.holger", 100.0, "ok", S.SOURCE_EXTERNAL))["condensation"] is True
    assert _resolve(external=("sensor.holger", 82.0, "ok", S.SOURCE_HELPER), est=(None, None))["target_rh"] is None   # no wall temperature: unknown
    # nothing valid: the internal estimate – an estimate is no reliable value for condensation
    info = _resolve(dead, external=("sensor.holger", None, "unavailable", S.SOURCE_EXTERNAL))
    assert (info["source"], info["surface_rh"], info["condensation"], info["fallback"]["reason"]) == (S.SOURCE_INTERNAL, 75.0, None, "walls_unavailable")
    info = _resolve(external=("sensor.holger", None, "unavailable", S.SOURCE_EXTERNAL))
    assert info["fallback"] == {"reason": "external_unavailable", "entity": "sensor.holger", "issue": "unavailable"}
    info = _resolve()
    assert (info["source"], info["fallback"], info["target_kind"]) == (S.SOURCE_INTERNAL, None, "estimated")
    assert _resolve(est=(None, None))["target_rh"] is None
    # condensation at a measured wall on or below the dew point
    assert _resolve([("sensor.wand_ecke", 12.5, "ok")])["condensation"] is True
    # an unknown room value: everything unknown, the wall readings kept without a surface value
    info = _resolve(walls, temp=None)
    assert (info["source"], info["surface_rh"], info["target_rh"], info["data_quality"]) == (None, None, None, "unknown")
    assert info["points"][0]["surface_rh"] is None and info["points"][0]["temperature_c"] == 15.0
    assert _resolve(walls, rh=float("nan"))["surface_rh"] is None


def test_the_coldest_wall_is_chosen_and_calculated_before_rounding() -> None:
    # 14.04 °C and 14.01 °C both read 14.0 °C – the colder sensor governs, its value unrounded
    info = _resolve([("sensor.wand_a", 14.04, "ok"), ("sensor.wand_b", 14.01, "ok")])
    assert info["governing_entity"] == "sensor.wand_b" and [p["temperature_c"] for p in info["points"]] == [14.0, 14.0]
    assert info["surface_rh"] == round(S.surface_rh_at(21.0, 60.0, 14.01), 1)
    info = _resolve([("sensor.wand_a", 14.01, "ok"), ("sensor.wand_b", 14.04, "ok")])
    assert info["governing_entity"] == "sensor.wand_a"
    # the dew point check uses the unrounded wall: 12.94 °C is below the dew point of 12.95 °C (both round to 12.9 / 13.0)
    dew = S.dew_point(21.0, 60.0)
    assert _resolve([("sensor.wand", dew - 0.01, "ok")])["condensation"] is True
    assert _resolve([("sensor.wand", dew + 0.01, "ok")])["condensation"] is False
    # above the protection target from the unrounded surface value (74.96 % is below 75 %)
    assert _resolve(external=("sensor.holger", 74.96, "ok", S.SOURCE_EXTERNAL))["above_target"] is False
    assert _resolve(external=("sensor.holger", 75.0, "ok", S.SOURCE_EXTERNAL))["above_target"] is True
    assert _resolve(temp=None)["above_target"] is None


@pytest.mark.parametrize("step_s", [3, 10, 30])
def test_fifteen_observed_minutes_count_as_fifteen_at_every_update_rate(step_s) -> None:
    state: dict = {}
    for i in range(15 * 60 // step_s + 1):
        S.exposure_step(state, T0 + timedelta(seconds=i * step_s), True)
    summary = S.exposure_summary(state, T0 + timedelta(minutes=15))
    assert (summary["observed_24h_min"], summary["above_24h_min"], summary["events_24h"]) == (15, 15, 1)
    assert abs(state["days"][T0.date().isoformat()][1] - 15.0) < 1e-6   # summed without rounding per update


def test_exposure_splits_intervals_at_hour_and_day_boundaries() -> None:
    late = datetime(2026, 12, 1, 23, 58, tzinfo=timezone.utc)
    state: dict = {}
    S.exposure_step(state, late, True)
    S.exposure_step(state, late + timedelta(minutes=4), True)        # 23:58 → 00:02: 2 min each side
    assert state["days"]["2026-12-01"][:2] == [2.0, 2.0] and state["days"]["2026-12-02"][:2] == [2.0, 2.0]
    assert state["hours"]["2026-12-01T23Z"][:2] == [2.0, 2.0] and state["hours"]["2026-12-02T00Z"][:2] == [2.0, 2.0]   # 1.1.0: UTC hours


def test_exposure_counts_only_valid_close_samples_and_never_a_gap() -> None:
    state: dict = {}
    S.exposure_step(state, T0, False)
    S.exposure_step(state, T0 + timedelta(minutes=4), True)                  # 4 min below; below → above: one exceedance
    S.exposure_step(state, T0 + timedelta(minutes=8), True)                  # 4 min above
    S.exposure_step(state, T0 + timedelta(minutes=10), None)                 # the value fails: no observed time
    S.exposure_step(state, T0 + timedelta(minutes=12), True)                 # back in time: the same exceedance, still no time
    S.exposure_step(state, T0 + timedelta(minutes=16), False)                # 4 min above, then below
    day = T0.date().isoformat()
    assert state["days"][day] == [8.0, 12.0, 1, 0] and state["since"] is None
    summary = S.exposure_summary(state, T0 + timedelta(minutes=16))
    assert (summary["above_24h_min"], summary["observed_24h_min"], summary["events_24h"], summary["gaps_14d"]) == (8, 12, 1, 0)
    # a restart of 3 hours: a gap, no observed time; the exceedance after it is a new one
    S.exposure_step(state, T0 + timedelta(minutes=20), True)
    S.exposure_step(state, T0 + timedelta(hours=4), True)
    assert state["days"][day] == [8.0, 16.0, 3, 1] and state["since"] == (T0 + timedelta(hours=4)).isoformat()
    S.exposure_step(state, T0 + timedelta(hours=4, minutes=5), True)
    assert state["days"][day][:3] == [13.0, 21.0, 3]                          # the run after the gap continues
    # no history at all: nothing observed (shown as missing history, not as 0 minutes above the target)
    assert S.exposure_summary({}, T0)["observed_24h_min"] == 0
    # an unreadable stored time is treated as no history; old days and hours and malformed rows are dropped
    state["last"], state["last_valid"] = "not a time", None
    state["days"]["2026-12-02"] = [1, 2]
    S.exposure_step(state, T0 + timedelta(days=20), True)
    assert list(state["days"]) == [(T0 + timedelta(days=20)).date().isoformat()] and len(state["hours"]) == 1
    assert S._rows(None, 4, "") == {}


def test_stored_rounded_history_is_still_read() -> None:
    day = T0.date().isoformat()
    state = {"days": {day: [12.3, 40.1, 2, 1]}, "hours": {T0.strftime("%Y-%m-%dT%H"): [12.3, 40.1, 2]}, "last": T0.isoformat(), "above": True,
             "last_valid": T0.isoformat(), "above_valid": True}
    S.exposure_step(state, T0 + timedelta(seconds=30), True)
    assert state["days"][day] == [12.8, 40.6, 2, 1]
    assert S.exposure_summary(state, T0 + timedelta(seconds=30))["observed_24h_min"] == 41


def test_the_trend_needs_a_day_of_observation_in_both_halves() -> None:
    def days(recent, older):
        rows = {}
        for i in range(14):
            share = recent if i < 7 else older
            rows[(T0 - timedelta(days=i)).date().isoformat()] = [1440 * share, 1440, 1, 0]
        return {"days": rows, "hours": {}}
    assert S.exposure_summary(days(0.5, 0.1), T0)["trend"] == "rising"
    assert S.exposure_summary(days(0.1, 0.5), T0)["trend"] == "falling"
    s = S.exposure_summary(days(0.3, 0.32), T0)
    assert (s["trend"], s["days_above_14d"], s["events_14d"], s["coverage_14d"]) == ("steady", 14, 14, 1.0)
    assert S.exposure_summary({"days": {T0.date().isoformat(): [60, 600, 1, 0]}}, T0)["trend"] == "insufficient_history"
    assert S.exposure_summary({}, T0)["above_since"] is None


def _cold_spell(state, start, minutes, value=10.0, step_s=30):
    point = lambda v: [{"entity": "sensor.ecke", "temperature_c": v}]
    found = []
    for i in range(minutes * 60 // step_s + 1):
        found = S.cold_points_step(state, start + timedelta(seconds=i * step_s), point(value), 21.0, 5.0)
    return found


def test_repeatedly_cold_points_hint_a_thermal_bridge_single_spikes_do_not() -> None:
    state: dict = {"sensor.alt": {"cold_since": None, "days": []}}
    found = [_cold_spell(state, T0 + timedelta(days=day), 31) for day in range(3)]   # fRsi 0.31 – 31 dense minutes on three days
    assert found == [[], [], ["sensor.ecke"]] and "sensor.alt" not in state
    pts = [{"entity": "sensor.ecke", "temperature_c": 10.0}]
    S.cold_points_step(state, T0 + timedelta(days=3), pts, 21.0, 5.0)
    assert pts[0]["temperature_factor"] == 0.31 and pts[0]["cold_days_14d"] == 3
    # 29 dense minutes are not enough on a day
    assert _cold_spell({}, T0, 29) == []


def test_isolated_or_interrupted_cold_readings_are_no_cold_spell() -> None:
    point = lambda v: [{"entity": "sensor.ecke", "temperature_c": v}]
    # four isolated cold readings on four days – no thermal bridge
    isolated: dict = {}
    found = [S.cold_points_step(isolated, T0 + timedelta(days=d, minutes=m), point(10.0), 21.0, 5.0) for d in range(4) for m in (0, 40)]
    assert found[-1] == [] and isolated["sensor.ecke"]["days"] == []
    # readings 31 min apart are not dense: no day
    sparse: dict = {}
    S.cold_points_step(sparse, T0, point(10.0), 21.0, 5.0)
    S.cold_points_step(sparse, T0 + timedelta(minutes=31), point(10.0), 21.0, 5.0)
    assert sparse["sensor.ecke"]["days"] == [] and sparse["sensor.ecke"]["cold_since"] == (T0 + timedelta(minutes=31)).isoformat()
    # an invalid reading in a spell ends it
    broken: dict = {}
    _cold_spell(broken, T0, 20)
    S.cold_points_step(broken, T0 + timedelta(minutes=20, seconds=30), point(None), 21.0, 5.0)
    assert _cold_spell(broken, T0 + timedelta(minutes=21), 15) == [] and broken["sensor.ecke"]["days"] == []
    # a spell across midnight counts only its minutes on the new day
    night: dict = {}
    _cold_spell(night, datetime(2026, 12, 1, 23, 45, tzinfo=timezone.utc), 40)
    assert night["sensor.ecke"]["days"] == []
    # a small indoor/outdoor difference or a warm reading ends the spell
    pts = point(10.0)
    S.cold_points_step(night, T0, pts, 21.0, 18.0)
    assert night["sensor.ecke"]["cold_since"] is None and pts[0]["temperature_factor"] is None
    S.cold_points_step(night, T0 + timedelta(seconds=30), point(19.0), 21.0, 5.0)   # fRsi 0.88: not cold
    assert night["sensor.ecke"]["cold_since"] is None


AT_RISK = {"surface_rh": 80.0, "target_rh": 55.0}


@pytest.mark.parametrize(("info", "kw", "expected"), [
    ({"surface_rh": None}, {}, ("unknown", None, [])),
    ({"surface_rh": 70.0, "target_rh": 66.0}, {}, ("ok", None, [])),
    # airing out only when the final action airs and the reference air is drier
    (AT_RISK, {"action": "ventilate", "reference_ah": 6.0}, ("air_out", None, [])),
    (AT_RISK, {"action": "continue_ventilating", "reference_ah": 6.0}, ("air_out", None, [])),
    (AT_RISK, {"action": "ventilate", "reference_ah": 9.8}, ("dehumidify", "no_benefit", [])),
    # close at the minimum temperature: the wall stays damp, dehumidify
    (AT_RISK, {"action": "close", "close_kind": "temperature_limit", "reference_ah": 6.0}, ("dehumidify", "temperature_limit", [])),
    (AT_RISK, {"action": "close", "close_kind": "goals_reached"}, ("dehumidify", "goals_reached", [])),
    (AT_RISK, {"action": "close", "close_kind": "goals_held"}, ("dehumidify", "goals_reached", [])),
    (AT_RISK, {"action": "close", "close_kind": "summer_warming"}, ("dehumidify", "summer_warming", [])),
    (AT_RISK, {"action": "close", "reason": S.ROOM_TOO_DRY_CLOSE_REASON}, ("dehumidify", "too_dry", [])),
    (AT_RISK, {"action": "close", "close_kind": "benefit_exhausted", "reason": "Reference air no longer removes moisture"}, ("dehumidify", "closing", [])),
    # do not air: the cause is the one the room's decision chose (hold_cause), never the (translated) reason text, a
    # humidity comparison or a limit that is merely exceeded
    (AT_RISK, {"action": "do_not_ventilate", "reason": "Outdoor fine dust 80 µg/m³ exceeds configured limit", "reference_ah": 6.0, "cause": "air_quality"}, ("dehumidify", "outdoor_blocked", [])),
    (AT_RISK, {"action": "do_not_ventilate", "reason": "Feinstaub über dem Grenzwert", "reference_ah": 10.6, "cause": "air_quality"}, ("dehumidify", "outdoor_blocked", [])),
    (AT_RISK, {"action": "do_not_ventilate", "reason": "Pollenbelastung 4.0 überschreitet den eingestellten Grenzwert", "reference_ah": 6.0, "cause": "air_quality"}, ("dehumidify", "outdoor_blocked", [])),
    (AT_RISK, {"action": "do_not_ventilate", "reason": "Referenzluft würde Feuchte eintragen", "reference_ah": 10.6, "cause": "reference_humid"}, ("dehumidify", "outdoor_humid", [])),
    (AT_RISK, {"action": "do_not_ventilate", "reason": "Outdoor fine dust 80 µg/m³ exceeds configured limit", "reference_ah": 6.0, "cause": "reference_humid"}, ("dehumidify", "outdoor_humid", [])),
    (AT_RISK, {"action": "do_not_ventilate", "reason": "Reference air would add moisture", "reference_ah": 10.6}, ("dehumidify", None, [])),
    (AT_RISK, {"action": "do_not_ventilate", "reason": "Reference air would add moisture", "reference_ah": 10.6, "cause": "something_else"}, ("dehumidify", None, [])),
    (AT_RISK, {"action": "wait"}, ("dehumidify", "wait", [])),
    (AT_RISK, {"action": "ventilate_later", "reference_ah": 6.0}, ("dehumidify", "house_wait", [])),
    (AT_RISK, {"action": "check_sensor"}, ("dehumidify", "check_sensor", [])),
    (AT_RISK, {"action": "okay"}, ("dehumidify", "no_demand", [])),
    # the remedy follows the cause: a very cold surface first temper, a possible thermal bridge first check the spot
    ({**AT_RISK, "surface_temperature_c": 11.0}, {"action": "close"}, ("warm", "closing", ["dehumidify"])),
    ({**AT_RISK, "points": [{"temperature_factor": 0.6}, {"temperature_factor": None}]}, {"action": "wait"}, ("warm", "wait", ["dehumidify"])),
    ({**AT_RISK, "thermal_bridge_entities": ["sensor.ecke"], "surface_temperature_c": 11.0}, {"action": "wait"}, ("check_cold_spot", "wait", ["warm", "dehumidify"])),
    ({**AT_RISK, "surface_temperature_c": 11.0}, {"action": "ventilate", "reference_ah": 6.0}, ("air_out", None, ["warm"])),
    ({"surface_rh": 72.0, "condensation": True}, {"action": "wait"}, ("dehumidify", "wait", [])),
])
def test_the_advice_follows_the_final_action_and_the_cause_and_never_acts(info, kw, expected) -> None:
    args = {"action": "okay", "reason": "", "room_ah": 10.0, "reference_ah": None, "dehumidifier": False} | kw
    out = S.advice(info, **args)
    assert (out["code"], out["hold"], out["extra"]) == expected and out["action"] == args["action"]
    if out["code"] not in ("ok", "unknown"):
        assert out["reason"] == ("condensation" if info.get("condensation") else "above_target")
        assert out["airing_blocked"] is (kw.get("reference_ah") == 6.0 and kw.get("action") not in S.AIRING_ACTIONS)


@pytest.mark.parametrize(("kw", "reference", "path"), [
    ({}, "reference", "window"),
    ({"reference": "outdoor"}, "outdoor", "window"),
    ({"reference": "neighbour", "path": "fan", "action": "ventilate_indirectly"}, "neighbour", "fan"),
    ({"reference": "Flur", "path": "connection", "action": "ventilate_indirectly"}, "reference", "connection"),
    ({"reference": "outdoor", "path": "door"}, "outdoor", "window"),
])
def test_the_advice_names_the_reference_air_and_the_airing_path_really_used(kw, reference, path) -> None:
    args = {"action": "ventilate", "reason": "", "room_ah": 10.0, "reference_ah": 6.0, "dehumidifier": False} | kw
    out = S.advice(AT_RISK, **args)
    assert out["code"] == "air_out" and (out["reference"], out["path"]) == (reference, path) and out["action"] == args["action"]


def test_diagnostics_carry_the_used_result_without_entity_ids() -> None:
    info = _resolve([("sensor.wand_nord", 15.0, "ok"), ("sensor.wand_ecke", None, "unavailable")])
    info |= {"mould_level": "High", "exposure": {"observed_24h_min": 15, "above_24h_min": 15}, "advice": {"code": "dehumidify"}, "thermal_bridge_hint": False}
    out = S.diagnostic_summary(info)
    assert (out["source"], out["surface_rh"], out["mould_level"], out["data_quality"]) == (S.SOURCE_WALL, info["surface_rh"], "High", "measured")
    assert (out["fallback"], out["fallback_issue"], out["wall_points"], out["valid_wall_points"], out["advice"]) == ("wall_sensor_failed", "unavailable", 2, 1, "dehumidify")
    assert "sensor." not in repr(out)
    unknown = S.diagnostic_summary(_resolve(temp=None))
    assert (unknown["source"], unknown["surface_rh"], unknown["data_quality"], unknown["fallback"]) == ("unknown", None, "unknown", None)
    assert S.diagnostic_summary(None) == {"source": "unknown", "surface_rh": None, "mould_level": None, "data_quality": "unknown"}


# ---- 1.1.0: findings of CLEAN(6) ----


def test_an_unregistered_template_is_no_mold_indicator_a_real_one_is_recognised() -> None:
    # 1.1.0: only the registry or Home Assistant's own mold_indicator platform proves the origin – attributes do not
    assert S.sensor_origin("template", False, True) == "template"
    assert S.sensor_origin(None, False, True) == S.UNREGISTERED                    # YAML template without unique_id, with or without dewpoint attributes
    assert S.sensor_origin(None, True, True) == S.MOLD_INDICATOR_PLATFORM          # YAML Mold Indicator held by its platform
    assert S.sensor_origin("mold_indicator", False, True) == "mold_indicator"
    assert S.sensor_origin(None, False, False) is None                             # neither registry entry nor state
    for origin, decision in ((S.sensor_origin(None, False, True), None), (S.sensor_origin(None, True, True), 97.0)):
        assert S.helper_reading("97", "%", origin)[0] == decision                 # only a real indicator feeds the decision
        assert S.helper_reading("97", "%", origin, "humidity")[0] == 97.0         # both are mould protection values
    assert S.external_kind(S.UNREGISTERED) == S.SOURCE_EXTERNAL and S.external_kind("mold_indicator") == S.SOURCE_HELPER


def test_the_last_24_hours_are_a_rolling_window_cut_at_its_real_start() -> None:
    yesterday = datetime(2026, 12, 1, 10, 10, tzinfo=timezone.utc)
    state: dict = {}
    for i in range(31):                                                            # 10:10–10:25 yesterday, every 30 s
        S.exposure_step(state, yesterday + timedelta(seconds=30 * i), True)
    now = yesterday + timedelta(days=1)                                            # 10:10 today: the window starts at 10:10
    assert S.exposure_summary(state, now)["observed_24h_min"] == 15
    assert S.exposure_summary(state, now)["events_24h"] == 1
    later = now + timedelta(minutes=5)                                             # 10:15: only the last 10 of them
    assert (S.exposure_summary(state, later)["observed_24h_min"], S.exposure_summary(state, later)["events_24h"]) == (10, 0)
    assert S.exposure_summary(state, now + timedelta(minutes=16))["observed_24h_min"] == 0
    # minutes right before now count as well
    today: dict = {}
    for i in range(31):
        S.exposure_step(today, now - timedelta(minutes=15) + timedelta(seconds=30 * i), True)
    assert S.exposure_summary(today, now)["observed_24h_min"] == 15


def test_hour_stretches_join_and_fall_back_to_totals_when_too_many() -> None:
    state: dict = {}
    for i in range(5):
        S.exposure_step(state, T0 + timedelta(minutes=i), True)
    assert state["hours"][T0.strftime("%Y-%m-%dT%HZ")][3] == [[0.0, 240.0, 1]]
    flap: dict = {}
    for i in range(2 * S.MAX_SEGMENTS + 4):
        S.exposure_step(flap, T0 + timedelta(seconds=10 * i), i % 2 == 0)
    row = flap["hours"][T0.strftime("%Y-%m-%dT%HZ")]
    # 1.1.0: a flapping hour keeps its time in minute bins (bounded) instead of only its totals
    assert isinstance(row[3], dict) and row[4] is None and len(row[3]["m"]) <= 60
    assert round(row[1], 6) == round(10 * (2 * S.MAX_SEGMENTS + 3) / 60, 6) == round(sum(x[1] for x in row[3]["m"]) / 60, 6)
    assert sum(x[3] for x in row[3]["m"]) == row[2]
    # a stored row without stretches (before 1.1.0) counts with its share of a cut hour
    legacy = {"hours": {"2026-12-01T09": [30.0, 60.0, 2]}}
    out = S.exposure_summary(legacy, datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc))
    assert (out["observed_24h_min"], out["above_24h_min"], out["events_24h"]) == (30, 15, 1)
    assert S.exposure_summary({"hours": {"bad-key": [1, 1, 0, [], []], "2026-12-02T09": "x"}}, T0)["observed_24h_min"] == 0
    assert S._hours(None, None, None) == {}


def _flapping_hour() -> dict:
    state: dict = {}
    start = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    for i in range(122):                                                           # 10:00:00–10:10:05, every 5 s, alternating
        S.exposure_step(state, start + timedelta(seconds=5 * i), i % 2 == 0)
    return state


def test_an_expired_part_of_a_compacted_hour_is_neither_exceedance_nor_observed_time() -> None:
    state = _flapping_hour()
    row = state["hours"]["2026-12-01T10Z"]
    assert isinstance(row[3], dict) and row[2] == 61 and sum(x[3] for x in row[3]["m"]) == 61
    out = S.exposure_summary(state, datetime(2026, 12, 2, 10, 30, tzinfo=timezone.utc))
    assert (out["events_24h"], out["observed_24h_min"], out["above_24h_min"]) == (0, 0, 0)
    # the part after the window's start still counts – minutes 5 to 10 of the flapping
    out = S.exposure_summary(state, datetime(2026, 12, 2, 10, 5, tzinfo=timezone.utc))
    assert (out["events_24h"], out["observed_24h_min"], out["above_24h_min"]) == (31, 5, 3)
    # stored compacted and read back (JSON), and a long flapping stays bounded
    import json
    assert S.exposure_summary(json.loads(json.dumps(state)), datetime(2026, 12, 2, 10, 30, tzinfo=timezone.utc))["events_24h"] == 0
    long: dict = {}
    for i in range(3000):
        S.exposure_step(long, datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc) + timedelta(seconds=i), i % 2 == 0)
    assert len(long["hours"]["2026-12-01T10Z"][3]["m"]) <= 60 and long["hours"]["2026-12-01T10Z"][4] is None


def _flapping(count: int, start: datetime = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc), state: dict | None = None) -> dict:
    state = {} if state is None else state
    for i in range(count):                                                         # every 5 s, alternating, above first
        S.exposure_step(state, start + timedelta(seconds=5 * i), i % 2 == 0)
    return state


def _window(state: dict, at: datetime) -> tuple[float, float, int]:
    """(above s, observed s, exceedances) of the rolling 24 hours ending at ``at``."""
    above, observed, events = S._last_24h(S._hours(state["hours"], None, timezone.utc), at)
    return above * 60.0, observed * 60.0, events


@pytest.mark.parametrize("roundtrip", [False, True], ids=["live", "json"])
def test_the_cut_minute_of_a_compacted_hour_counts_what_lies_after_the_window_start(roundtrip) -> None:
    import json
    state = _flapping(124)                                                         # 10:00:00–10:10:15, exceedances every 10 s
    state = json.loads(json.dumps(state)) if roundtrip else state
    row = state["hours"]["2026-12-01T10Z"]
    assert isinstance(row[3], dict) and row[2] == 62 and len(row[3]["e"]) == 62 and len(row[3]["s"]) == 1
    next_day = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    # 10:10:05: only the exceedance at 10:10:10 lies in the window; observed 10:10:05–10:10:15
    above, observed, events = _window(state, next_day + timedelta(minutes=10, seconds=5))
    assert (events, round(observed, 6)) == (1, 10.0) and 0 < above <= observed
    # the window starts exactly on an exceedance, on a minute and in the middle of a minute
    assert _window(state, next_day + timedelta(minutes=10, seconds=10))[1:] == (pytest.approx(5.0), 1)
    assert _window(state, next_day + timedelta(minutes=10))[1:] == (pytest.approx(15.0), 2)
    assert _window(state, next_day + timedelta(minutes=5, seconds=30))[1:] == (pytest.approx(285.0), 29)
    # the case fixed before stays: from 10:30 nothing of the hour is in the window
    assert _window(state, next_day + timedelta(minutes=30)) == (0.0, 0.0, 0)


@pytest.mark.parametrize("roundtrip", [False, True], ids=["live", "json"])
def test_the_time_above_in_the_cut_minute_follows_its_real_stretches(roundtrip) -> None:
    import json
    state = _flapping(124)                                                         # 10:00:00–10:10:15, above 10:10:00–05 and 10:10:10–15
    S.exposure_step(state, datetime(2026, 12, 1, 10, 11, 0, tzinfo=timezone.utc), True)     # below until 10:11:00
    S.exposure_step(state, datetime(2026, 12, 1, 10, 11, 25, tzinfo=timezone.utc), False)   # above 10:11:00–10:11:25
    state = json.loads(json.dumps(state)) if roundtrip else state
    at = datetime(2026, 12, 2, 10, 10, 20, tzinfo=timezone.utc)
    above, observed, _events = _window(state, at)
    # the time above of minute 10 lies before the window: only the 25 s of minute 11 count
    assert above == pytest.approx(25.0) and observed == pytest.approx(65.0)
    assert S.exposure_summary(state, at)["above_24h_min"] == 0
    hour = state["hours"]["2026-12-01T10Z"][3]
    assert len(hour["a"]) <= S.MAX_SEGMENTS and sum(x[2] for x in hour["a"]) == pytest.approx(sum(x[2] for x in hour["m"]))
    # a cut inside the stretch above counts its part after the cut, a cut before it all of it
    assert _window(state, at.replace(second=15))[0] == pytest.approx(25.0)
    assert _window(state, at + timedelta(seconds=50))[0] == pytest.approx(15.0)
    assert _window(state, at.replace(minute=10, second=2))[0] == pytest.approx(3.0 + 5.0 + 25.0)
    # spans above stored before (none): only the time above that cannot lie before the cut
    del hour["a"]
    assert _window(state, at)[0] == pytest.approx(25.0)
    assert _window(state, at.replace(second=2))[0] == pytest.approx(25.0 + 8.0)


def test_joined_spans_above_never_move_expired_time_into_the_window() -> None:
    state: dict = {}
    start = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    for i in range(1800):                                                          # every 2 s for an hour, alternating
        S.exposure_step(state, start + timedelta(seconds=2 * i), i % 2 == 0)
    hour = state["hours"]["2026-12-01T10Z"][3]
    assert len(hour["a"]) == S.MAX_SEGMENTS and sum(x[2] for x in hour["a"]) == pytest.approx(sum(x[2] for x in hour["m"]))
    for second in range(0, 3600, 7):
        at = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc) + timedelta(seconds=second)
        above, observed, _events = _window(state, at)
        truth = sum(2.0 for i in range(0, 1799, 2) if 2 * i >= second) + (1.0 if second % 4 == 1 else 0.0)
        assert above <= truth + 1e-6 and above <= observed + 1e-6


@pytest.mark.parametrize("roundtrip", [False, True], ids=["live", "json"])
def test_a_measuring_gap_inside_a_compacted_hour_is_no_observed_time(roundtrip) -> None:
    import json
    state = _flapping(124)                                                         # until 10:10:15
    state = _flapping(30, datetime(2026, 12, 1, 10, 30, 0, tzinfo=timezone.utc), state)   # gap, then 10:30:00–10:32:25
    state = json.loads(json.dumps(state)) if roundtrip else state
    row = state["hours"]["2026-12-01T10Z"]
    assert [round(x, 6) for x in row[3]["s"][-1]] == [1800.0, 1945.0, 145.0] and len(row[3]["e"]) == row[2] == 77
    next_day = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    # a window starting in the gap: only the time measured after it, its 15 exceedances
    assert _window(state, next_day + timedelta(minutes=20))[1:] == (pytest.approx(145.0), 15)
    # a window starting in the cut minute before the gap: 10 s before it plus the part after it
    assert _window(state, next_day + timedelta(minutes=10, seconds=5))[1:] == (pytest.approx(155.0), 16)


def test_bins_stored_without_spans_only_count_whole_minutes_and_long_flapping_stays_bounded() -> None:
    # minute bins as stored by the previous build: the cut minute is not passed off as measured
    stored = {"hours": {"2026-12-01T10Z": [5.0, 10.25, 62, {"m": [[m, 60.0, 30.0, 6] for m in range(10)] + [[10, 15.0, 10.0, 2]]}, None]}}
    next_day = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    assert _window(stored, next_day + timedelta(minutes=10, seconds=5)) == (0.0, 0.0, 0)
    assert _window(stored, next_day + timedelta(minutes=9, seconds=30))[1:] == (15.0, 2)
    # a value flapping every second for 50 minutes: spans, bins and exact times stay bounded
    long: dict = {}
    for i in range(3000):
        S.exposure_step(long, datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc) + timedelta(seconds=i), i % 2 == 0)
    hour = long["hours"]["2026-12-01T10Z"][3]
    assert len(hour["m"]) <= 60 and len(hour["s"]) <= S.MAX_SEGMENTS and len(hour["e"]) == S.MAX_EVENTS
    # more exceedances than kept: whole minutes only, never an invented exact count
    assert _window(long, next_day + timedelta(minutes=10, seconds=5))[2] == sum(x[3] for x in hour["m"] if x[0] >= 11)


def test_older_compacted_hours_keep_their_exact_exceedance_times_and_half_hour_zones_their_cut() -> None:
    # stored by 1.1.0 before: no stretches, the exceedance times complete – they still filter exactly
    old = {"hours": {"2026-12-01T10Z": [6.0, 10.1, 61, None, [10.0 * i for i in range(61)]]}}
    out = S.exposure_summary(old, datetime(2026, 12, 2, 10, 30, tzinfo=timezone.utc))
    assert out["events_24h"] == 0 and (out["observed_24h_min"], out["above_24h_min"]) == (5, 3)   # no time info: its share
    # an hour from before 1.1.0 in a half-hour time zone (10:00 local = 04:30 UTC) reaching into the window is taken over
    kolkata = ZoneInfo("Asia/Kolkata")
    legacy = {"hours": {"2026-12-01T10": [40.0, 60.0, 2]}}
    out = S.exposure_summary(legacy, datetime(2026, 12, 2, 10, 15, tzinfo=kolkata))                 # window from 04:45 UTC
    assert (out["observed_24h_min"], out["above_24h_min"], out["events_24h"]) == (45, 30, 2)
    assert S._hours(legacy["hours"], datetime(2026, 12, 1, 4, 45, tzinfo=timezone.utc), kolkata) != {}


def test_a_thermal_bridge_needs_real_reports_not_the_same_state_read_again() -> None:
    point = lambda: [{"entity": "sensor.ecke", "temperature_c": 10.0}]
    # one report read every 30 s for an hour: one sample, no cold spell
    same: dict = {}
    stamp = T0.isoformat()
    for i in range(121):
        S.cold_points_step(same, T0 + timedelta(seconds=30 * i), point(), 21.0, 5.0, {"sensor.ecke": stamp})
    assert same["sensor.ecke"]["days"] == [] and same["sensor.ecke"]["cold_since"] == stamp
    # an identical value newly reported every minute: fresh samples at their own time – a cold spell on three days
    found = []
    fresh: dict = {}
    for day in range(3):
        for i in range(32):
            at = T0 + timedelta(days=day, minutes=i)
            found = S.cold_points_step(fresh, at + timedelta(seconds=7), point(), 21.0, 5.0, {"sensor.ecke": at.isoformat()})
    assert found == ["sensor.ecke"] and len(fresh["sensor.ecke"]["days"]) == 3
    # reports 6 minutes apart are no continuous spell
    sparse: dict = {}
    for i in range(10):
        at = T0 + timedelta(minutes=6 * i)
        S.cold_points_step(sparse, at, point(), 21.0, 5.0, {"sensor.ecke": at.isoformat()})
    assert sparse["sensor.ecke"]["days"] == []


def test_7496_percent_is_below_the_target_for_history_and_advice_alike() -> None:
    info = _resolve(external=("sensor.holger", 74.96, "ok", S.SOURCE_EXTERNAL))
    assert (info["surface_rh"], info["above_target"]) == (75.0, False)            # shown rounded, judged unrounded
    out = S.advice(info, action="okay", reason="", room_ah=10.0, reference_ah=12.0, dehumidifier=False)
    assert (out["code"], out["reason"]) == ("ok", "below_target")
    state: dict = {}
    S.exposure_step(state, T0, info["above_target"])
    S.exposure_step(state, T0 + timedelta(minutes=2), info["above_target"])
    assert state["days"][T0.date().isoformat()][:3] == [0.0, 2.0, 0]
    hot = _resolve(external=("sensor.holger", 75.0, "ok", S.SOURCE_EXTERNAL))
    assert S.advice(hot, action="okay", reason="", room_ah=10.0, reference_ah=12.0, dehumidifier=False)["code"] == "dehumidify"


def test_the_compact_history_keeps_source_value_and_level() -> None:
    info = _resolve([("sensor.wand", None, "unavailable")], external=("sensor.holger", 82.0, "ok", S.SOURCE_EXTERNAL)) | {"mould_level": "High"}
    assert S.compact_summary(info) == {"source": S.SOURCE_EXTERNAL, "surface_rh": 82.0, "mould_level": "High", "fallback": "walls_unavailable"}
    assert S.compact_summary(S.diagnostic_summary(info)) == {"source": S.SOURCE_EXTERNAL, "surface_rh": 82.0, "mould_level": "High", "fallback": "walls_unavailable"}
    assert S.compact_summary(None) is None
    assert "sensor." not in repr(S.compact_summary(info))


# 1.1.0: hour keys that cannot be read or lie before the window never count
def test_unreadable_and_expired_hours_are_skipped_in_the_last_24_hours() -> None:
    now = datetime(2026, 12, 6, 10, 10)
    hour = (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H")
    expired = (now - timedelta(hours=26)).strftime("%Y-%m-%dT%H")
    hours = {"garbage": [60, 60, 0, None, []], expired: [60, 60, 3, None, []], hour: [10, 10, 0, [[0, 10, True]], []]}
    clean = {hour: hours[hour]}
    assert S._last_24h(hours, now) == S._last_24h(clean, now)


# ---- 1.1.0: the rolling 24 hours count elapsed time – clock changes neither drop nor double an hour ----
BERLIN = ZoneInfo("Europe/Berlin")


def _observe(start: datetime, hours: float, above=lambda i: True, step_s: int = 60) -> dict:
    state: dict = {}
    utc = start.astimezone(timezone.utc)
    for i in range(int(hours * 3600 / step_s) + 1):
        S.exposure_step(state, (utc + timedelta(seconds=step_s * i)).astimezone(BERLIN), above(i))
    return state


def test_both_clock_changes_and_a_normal_day_give_exactly_1440_observed_minutes() -> None:
    for start in (datetime(2026, 3, 28, 12, 0, tzinfo=BERLIN), datetime(2026, 10, 24, 12, 0, tzinfo=BERLIN), datetime(2026, 12, 1, 12, 0, tzinfo=BERLIN)):
        state = _observe(start, 26)
        now = (start.astimezone(timezone.utc) + timedelta(hours=26)).astimezone(BERLIN)
        out = S.exposure_summary(state, now)
        assert (out["observed_24h_min"], out["above_24h_min"]) == (1440, 1440), start
        assert all(row[1] <= 60.0 + 1e-9 for row in state["hours"].values())          # the doubled autumn hour stays two hours
        assert len(state["hours"]) == 25 and all(key.endswith("Z") for key in state["hours"])
    # the local days keep their calendar: 26 real hours from noon end at 13:00 (autumn) / 15:00 (spring) the next day
    autumn, spring = _observe(datetime(2026, 10, 24, 12, 0, tzinfo=BERLIN), 26), _observe(datetime(2026, 3, 28, 12, 0, tzinfo=BERLIN), 26)
    assert (round(autumn["days"]["2026-10-24"][1]), round(autumn["days"]["2026-10-25"][1])) == (720, 840)
    assert (round(spring["days"]["2026-03-28"][1]), round(spring["days"]["2026-03-29"][1])) == (720, 840)


def test_old_local_hours_are_read_on_without_double_counting_and_gaps_stay_gaps() -> None:
    now = datetime(2026, 12, 6, 10, 30, tzinfo=BERLIN)
    legacy = {"hours": {"2026-12-06T10": [30.0, 30.0, 1, [[0.0, 1800.0, 1]], [0.0]], "2026-12-05T10": [60.0, 60.0, 0]},
              "last": now.isoformat(), "above": True, "last_valid": now.isoformat(), "above_valid": True}
    out = S.exposure_summary(legacy, now)
    assert (out["observed_24h_min"], out["above_24h_min"]) == (60, 60)                  # 30 min today + the cut half of yesterday's hour
    S.exposure_step(legacy, now + timedelta(minutes=2), True)                               # continues in a UTC bucket of the same hour
    assert legacy["hours"]["2026-12-06T09Z"][1] == 2.0 and legacy["hours"]["2026-12-06T10"][1] == 30.0
    assert S.exposure_summary(legacy, now + timedelta(minutes=2))["observed_24h_min"] == 60   # 28 of the cut old hour + 32
    restart = now + timedelta(minutes=40)                                                    # a restart: no invented time
    S.exposure_step(legacy, restart, True)
    assert S.exposure_summary(legacy, restart)["observed_24h_min"] == 32 and legacy["days"]["2026-12-06"][3] == 1


# ---- 1.1.0: hours stored by 1.0.1 (local hour keys) stay until their real interval has left the 24 hours ----
def test_old_hours_in_a_half_hour_time_zone_survive_the_first_new_sample_and_expire_on_time() -> None:
    for zone, minutes in (("Asia/Kolkata", 15), ("Europe/Berlin", 15)):
        tz = ZoneInfo(zone)
        old = {"hours": {"2026-12-06T10": [60.0, 60.0, 1, [[0.0, 3600.0, 1]], [0.0]]}}   # 10:00–11:00 local of the day before
        now = datetime(2026, 12, 7, 10, 45, tzinfo=tz)
        assert S.exposure_summary(old, now)["observed_24h_min"] == minutes, zone
        S.exposure_step(old, now, True)                                                   # the first new sample after the update
        assert "2026-12-06T10" in old["hours"] and S.exposure_summary(old, now)["observed_24h_min"] == minutes, zone
        for minute in range(1, 11):
            S.exposure_step(old, now + timedelta(minutes=minute), True)
        later = now + timedelta(minutes=10)                                               # 10 min new, 5 min of the old hour left
        assert S.exposure_summary(old, later)["observed_24h_min"] == 15, zone
        for minute in range(11, 21):
            S.exposure_step(old, now + timedelta(minutes=minute), True)
        gone = now + timedelta(minutes=20)                                                # the old hour has left: pruned, no double count
        assert "2026-12-06T10" not in old["hours"] and S.exposure_summary(old, gone)["observed_24h_min"] == 20, zone
        restart = gone + timedelta(hours=2)                                               # a restart/gap: no invented time
        S.exposure_step(old, restart, True)
        assert S.exposure_summary(old, restart)["observed_24h_min"] == 20, zone


def test_old_rows_without_stretches_keep_their_share_in_a_half_hour_time_zone() -> None:
    tz = ZoneInfo("Asia/Kolkata")
    old = {"hours": {"2026-12-06T10": [60.0, 60.0, 0]}}
    now = datetime(2026, 12, 7, 10, 45, tzinfo=tz)
    S.exposure_step(old, now, False)
    assert S.exposure_summary(old, now)["observed_24h_min"] == 15


# 1.1.0: the HA mould event follows the mould protection result – value, level and source; old payloads keep their figures
from custom_components.freshairiq.automation_events import EVENT_MOULD_RISK, AutomationEventEmitter  # noqa: E402


def _mould_events(rooms_per_cycle, language="de"):
    fired: list[tuple[str, dict]] = []
    emitter = AutomationEventEmitter(lambda t, p: fired.append((t, p)), "entry", clock=lambda: 0.0)
    for rooms in rooms_per_cycle:
        emitter.process({"rooms": {r["key"]: r for r in rooms}, "intelligent_recommendation": {}, "output_language": language})
    return [p for t, p in fired if t == EVENT_MOULD_RISK]


def _office(protection=None, **extra):
    room = {"key": "buero", "name": "Büro", "action": "Okay", "house_aligned_action": "okay", "mould_level": "Elevated",
            "surface_rh": 72.0, "humidity": 60.0, "temperature": 21.0, **extra}
    return {**room, **({"mould_protection": protection} if protection is not None else {})}


@pytest.mark.parametrize(("language", "text"), [
    ("de", "Büro: Schimmelrisiko sehr hoch · Oberflächenfeuchte 100 % (Wandfühler)."),
    ("en", "Büro: mould risk very high · surface humidity 100 % (wall sensor)."),
])
def test_the_mould_event_carries_the_protection_result(language, text) -> None:
    low = {"surface_rh": 60.0, "mould_level": "Low", "source": "wall_sensor"}
    wall = {"surface_rh": 100.0, "mould_level": "Very high", "source": "wall_sensor"}
    (event,) = _mould_events([[_office(low)], [_office(wall)]], language)
    assert (event["mould_level"], event["surface_rh"], event["surface_rh_source"], event["rising"]) == ("very_high", 100.0, "wall_sensor", True)
    assert event["message"] == text


def test_the_mould_event_ignores_the_estimate_of_the_decision_and_keeps_old_payloads() -> None:
    elevated = {"surface_rh": 70.0, "mould_level": "Elevated", "source": "wall_sensor"}
    # the decision's own estimate rises to high – the protection stays elevated: no event
    assert _mould_events([[_office(elevated)], [_office(elevated, mould_level="High", surface_rh=84.0)]]) == []
    # a room without the block: the room's own figures, as before
    (event,) = _mould_events([[_office()], [_office(mould_level="High", surface_rh=84.0)]])
    assert (event["mould_level"], event["surface_rh"], event["message"]) == ("high", 84.0, "Büro: Schimmelrisiko hoch · Oberflächenfeuchte 84 %.")
    # a missing value is no 0 %
    (event,) = _mould_events([[_office(elevated)], [_office({"surface_rh": None, "mould_level": "High", "source": "external_sensor"})]])
    assert event["surface_rh"] is None and event["message"] == "Büro: Schimmelrisiko hoch." and "0 %" not in event["message"]


def test_the_used_mould_result_never_turns_a_missing_or_broken_value_into_a_number() -> None:
    assert S.used_mould(None) == (None, None, "unknown")
    for value in ("abc", True, float("nan"), None, [1]):
        assert S.used_mould({"mould_protection": {"surface_rh": value, "mould_level": "High", "source": "wall_sensor"}}) == ("High", None, "wall_sensor")
    assert S.used_mould({"mould_protection": {}}) == (None, None, "unknown")
    assert S.used_mould({"mould_level": "High", "surface_rh": "88"}) == ("High", 88.0, "internal_estimate")


# 1.1.0: the decision itself names why it chose "Do not ventilate"; a limit that is merely exceeded proves no block
def _summer_bedroom(options: dict, **extra):
    from custom_components.freshairiq.model import RoomInput, evaluate_room
    room = RoomInput(**{"key": "schlaf", "name": "Schlafzimmer", "temperature": 28.0, "humidity": 40.0, "reference_temperature": 20.0,
                        "reference_humidity": 65.0, "volume_m3": 30.0, "contact_open": False, "contact_open_seconds": 0, **extra})
    return evaluate_room(room, options, False)


@pytest.mark.parametrize(("pm25", "humidity", "expected"), [
    (80.0, 40.0, ("Do not ventilate", "air_quality")),        # cooling allowed, slightly more humid outdoor air, PM2.5 block
    (None, 40.0, ("Ventilate for cooling", None)),            # the same values without the block
    (80.0, 30.0, ("Do not ventilate", "reference_humid")),     # no candidate at all: the humid outdoor air decides
    (None, 30.0, ("Do not ventilate", "reference_humid")),
])
def test_the_decision_names_the_cause_it_applied(pm25, humidity, expected) -> None:
    from custom_components.freshairiq.const import DEFAULT_OPTIONS
    from custom_components.freshairiq.room_recommendation import recommendation_with_cause
    options = {**DEFAULT_OPTIONS, "operating_profile": "summer_cooling", "outdoor_pm25_enabled": True, "outdoor_pm25_max": 35}
    result = _summer_bedroom(options, humidity=humidity, outdoor_pm25=pm25, temperature=28.0 if humidity == 40.0 else 21.0)
    assert -0.5 < result.delta_g_m3 < 0 or humidity == 30.0
    action, _text, _reasons, cause = recommendation_with_cause(result, options, pollen=0.0, co2=None, airflow=1.0, wind_bearing=None,
                                                               wind_speed=None, outdoor_pm25=pm25)
    assert (action, cause) == expected


def test_hours_stored_before_go_on_counting_without_inventing_details() -> None:
    start = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    # minute bins of the previous build and a row without stretches, both still running: their totals grow, nothing more
    for row in ([1.0, 2.0, 1, {"m": [[0, 60.0, 30.0, 1], [1, 60.0, 30.0, 0]]}, None], [1.0, 2.0, 1]):
        state = {"hours": {"2026-12-01T10Z": row}, "last": (start + timedelta(minutes=2)).isoformat(),
                 "last_valid": (start + timedelta(minutes=2)).isoformat(), "above": True, "above_valid": True}
        S.exposure_step(state, start + timedelta(minutes=4), True)
        hour = state["hours"]["2026-12-01T10Z"]
        assert hour[1] == pytest.approx(4.0) and hour[0] == pytest.approx(3.0)
        if isinstance(hour[3], dict):
            assert "s" not in hour[3] and "e" not in hour[3] and [x[0] for x in hour[3]["m"]] == [0, 1, 2, 3]
        else:
            assert hour[3] is None


def test_many_measuring_gaps_keep_the_spans_bounded_and_the_observed_time_exact() -> None:
    state: dict = {}
    start = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    for i in range(600):                                                           # every 5 s, every third value invalid
        S.exposure_step(state, start + timedelta(seconds=5 * i), None if i % 3 == 2 else i % 2 == 0)
    hour = state["hours"]["2026-12-01T10Z"]
    spans = hour[3]["s"]
    assert len(spans) <= S.MAX_SEGMENTS and sum(x[2] for x in spans) == pytest.approx(hour[1] * 60.0)
    # a steady stretch over several minutes after the compaction fills every minute it crosses
    for i in range(36):
        S.exposure_step(state, start + timedelta(seconds=3000 + 10 * i), True)
    assert {50, 51, 52, 53, 54, 55} <= {x[0] for x in state["hours"]["2026-12-01T10Z"][3]["m"]}
    above, observed, _events = _window(state, datetime(2026, 12, 2, 10, 50, 30, tzinfo=timezone.utc))
    assert observed == pytest.approx(320.0) and above == pytest.approx(320.0)
