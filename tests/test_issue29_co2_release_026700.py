"""#29 (0.26.7.0): configurable absolute CO2 release level.

Before, a started CO2 airing ended 50 ppm below the warning threshold (1450 ppm with ``co2_warn`` 1500) – a
band crossed within seconds. ``co2_release`` (ppm, 0 = automatic) sets the absolute level down to which the
airing keeps going; it applies everywhere ``co2_lead`` is used (held, CO2 airing, airing done, cooling lead).
The default keeps today's behaviour exactly.
"""
from __future__ import annotations

import pytest

from custom_components.freshairiq.const import DEFAULT_OPTIONS
from custom_components.freshairiq.localize import Translator
from custom_components.freshairiq.model import RoomInput, co2_lead, co2_release_ppm, evaluate_room
from custom_components.freshairiq.room_recommendation import _recommendation
from custom_components.freshairiq.settings_contract import NATIVE_OPTION_KEYS
from custom_components.freshairiq.validation import option_relationship_error, repair_option_relationships

BASE = {**DEFAULT_OPTIONS, "co2_warn": 1500, "co2_critical": 2000}


def _room(co2, *, latched=False, **extra) -> RoomInput:
    values = dict(key="sz", name="Schlafzimmer", temperature=21.0, humidity=50.0, reference_temperature=12.0,
                  reference_humidity=55.0, volume_m3=40.0, contact_open=False, contact_open_seconds=None,
                  learning_rate=0.03, co2=co2, co2_lead_latched=latched)
    values.update(extra)
    return RoomInput(**values)


def test_default_is_automatic_and_keeps_the_previous_50_ppm_band():
    assert DEFAULT_OPTIONS["co2_release"] == 0.0
    assert co2_release_ppm(BASE) == 1450.0
    assert co2_lead(1460, BASE, True) is True and co2_lead(1440, BASE, True) is False
    assert co2_release_ppm({"co2_warn": 1000}) == 950.0  # older setups without the key


@pytest.mark.parametrize(("co2", "latched", "lead"), [
    (1500, False, True), (1499, False, False),   # start unchanged: the warning threshold
    (1200, True, True), (751, True, True), (750, True, True), (749, True, False),
])
def test_configured_release_holds_a_started_airing_down_to_the_absolute_level(co2, latched, lead):
    options = {**BASE, "co2_release": 750}
    assert co2_lead(co2, options, latched) is lead


def test_release_never_sits_at_or_above_the_warning_threshold_at_runtime():
    assert co2_release_ppm({**BASE, "co2_release": 1600}) == 1499.0
    assert co2_release_ppm({**BASE, "co2_release": "bad"}) == 1450.0
    assert co2_release_ppm({**BASE, "co2_release": float("nan")}) == 1450.0


def test_co2_only_airing_is_not_closed_at_1450_ppm_any_more():
    options = {**BASE, "co2_release": 750}
    running = dict(session_active=True, session_co2_only=True)
    assert evaluate_room(_room(1127, latched=True, **running), options, False).co2_airing is True
    assert evaluate_room(_room(740, latched=True, **running), options, False).co2_airing is False
    # without the option the previous behaviour stays: done below 1450 ppm
    assert evaluate_room(_room(1127, latched=True, **running), BASE, False).co2_airing is False


def test_room_keeps_asking_for_air_inside_the_release_band_with_the_level_in_the_reason():
    options = {**BASE, "co2_release": 750}
    result = evaluate_room(_room(1127, latched=True), options, False)
    assert result.co2_airing is True
    action, _reason, reasons = _recommendation(result, options, pollen=0.0, co2=1127, airflow=1.0, wind_bearing=None,
                                               wind_speed=None, co2_latched=True)
    assert action == "Ventilate"
    assert reasons[0] == "CO₂ 1127 ppm liegt unter der Warnschwelle 1500 ppm; die Empfehlung endet erst unter 750 ppm"
    assert Translator().text(reasons[0]) == "CO₂ 1127 ppm is below the warning threshold of 1500 ppm; the recommendation only ends below 750 ppm"


def test_default_reason_text_is_unchanged():
    result = evaluate_room(_room(1470, latched=True), BASE, False)
    _action, _reason, reasons = _recommendation(result, BASE, pollen=0.0, co2=1470, airflow=1.0, wind_bearing=None,
                                                wind_speed=None, co2_latched=True)
    assert reasons[0] == "CO₂ 1470 ppm liegt knapp unter der Warnschwelle 1500 ppm; die Empfehlung endet erst 50 ppm darunter"


@pytest.mark.parametrize(("release", "error"), [
    (0, None), (750, None), (400, None), (1450, None), (399, "invalid_co2_release"), (1500, "invalid_co2_release"),
    (1800, "invalid_co2_release"),
])
def test_new_writes_are_validated(release, error):
    assert option_relationship_error({"co2_warn": 1500, "co2_critical": 2000, "co2_release": release}) == error


def test_a_release_that_no_longer_fits_falls_back_to_automatic_on_repair():
    assert repair_option_relationships({"co2_warn": 900, "co2_critical": 1400, "co2_release": 950})["co2_release"] == 0.0
    assert repair_option_relationships({"co2_warn": 1500, "co2_critical": 2000, "co2_release": 750})["co2_release"] == 750


def test_option_is_a_native_setting():
    assert "co2_release" in NATIVE_OPTION_KEYS


# ------------------------------------------------------------------------------------- GitHub #31: CO2 plateau
# Release 600 ppm, warning 1000 ppm. Like the humidity benefit check: the first fresh CO2 report after opening is the
# base, every later real report judges the interval since the previous one from its real length, two consecutive
# intervals with little benefit release the CO2 hold after the minimum duration and close a CO2-only airing
# ("Weiteres Lüften senkt CO₂ kaum noch"). The curves are synthetic (issue text and order), not measurements.
from custom_components.freshairiq.consolidation import stabilise_recommendation  # noqa: E402
from custom_components.freshairiq.close_wording import close_cause  # noqa: E402
from custom_components.freshairiq.goals import co2_airing_exhausted  # noqa: E402
from custom_components.freshairiq.model import CO2_PLATEAU_CLOSE_KIND  # noqa: E402

PLATEAU = {**DEFAULT_OPTIONS, "co2_warn": 1000, "co2_critical": 1400, "co2_release": 600, "min_duration_min": 3.0,
           "room_close_on_goals": True, "target_rh": 55.0}


@pytest.mark.parametrize(("co2", "slope", "low"), [
    (688, -6.0, True),       # 690 -> 688 in 20 s: 88 ppm to go, about 15 min
    (686, -4.8, True),       # 688 -> 686 in 25 s
    (688, -1.0, True), (686, -0.29, True),   # 2 and 7 min between the reports
    (680, 0.0, True), (680, 8.0, True),      # the same value again, a slight rise
    (680, -25.0, False),     # clearly falling: keep airing
    (680, 12.0, False),      # rising clearly: keep airing
    (630, -16.0, False),     # target within 2 min
    (640, -16.0, True),      # 2.5 min
    (1000, 0.0, False), (599, 0.0, False), (600, 0.0, True),   # only release <= CO2 < warn
    (None, 0.0, False), (680, None, False),
])
def test_little_benefit_in_one_interval(co2, slope, low):
    assert co2_airing_exhausted(co2, slope, 600.0, 1000.0) is low


def test_the_automatic_release_is_50_ppm_below_the_warning_threshold():
    release = co2_release_ppm({**PLATEAU, "co2_release": 0})
    assert release == 950.0 and co2_airing_exhausted(960, 0.0, release, 1000.0) and not co2_airing_exhausted(945, 0.0, release, 1000.0)


def _airing(co2, **extra) -> RoomInput:
    values = dict(contact_open=True, contact_open_seconds=600, session_active=True, session_elapsed_min=10.0,
                  session_co2_only=True, session_fresh_measurements=4, session_start_temp=21.0, latched=True, co2_plateau=True)
    values.update(extra)
    return _room(co2, **values)


def _text(result, options, co2):
    return _recommendation(result, options, pollen=0.0, co2=co2, airflow=1.0, wind_bearing=None, wind_speed=None, co2_latched=False)


def test_a_confirmed_plateau_closes_a_co2_only_airing_with_its_own_reason():
    result = evaluate_room(_airing(683), PLATEAU, False)
    assert result.close_recommended and result.close_kind == CO2_PLATEAU_CLOSE_KIND and result.action == "Close"
    action, _reason, reasons = _text(result, PLATEAU, 683)
    assert action == "Close"
    assert reasons[-1] == "Weiteres Lüften senkt CO₂ kaum noch – Schließen, obwohl das CO₂-Ziel von 600 ppm noch nicht erreicht ist"
    assert Translator().text(reasons[-1]) == "Further airing hardly lowers CO₂ any more – close although the CO₂ target of 600 ppm is not reached yet"
    # without the confirmed plateau the hold keeps the airing open
    held = evaluate_room(_airing(683, co2_plateau=False), PLATEAU, False)
    assert held.action == "Continue ventilating" and not held.close_recommended


@pytest.mark.parametrize("extra", [
    {"humidity": 62.0},                                   # the humidity goal is still served by the drier air
    {"co2_plateau": True, "surface_rh_helper": 85.0},     # mould protection
    {"temperature": 26.0, "comfort_target_c": 22.0},      # cooling still useful
    {"mechanical_only": True, "contact_open": False},     # a fan: only the hold is released
])
def test_another_effective_goal_or_protection_keeps_the_airing_open(extra):
    result = evaluate_room(_airing(683, **extra), PLATEAU, False)
    assert result.close_kind != CO2_PLATEAU_CLOSE_KIND


def test_the_warning_threshold_and_the_keep_drying_strategy_win():
    assert evaluate_room(_airing(1000), PLATEAU, False).close_kind != CO2_PLATEAU_CLOSE_KIND
    keep = {**PLATEAU, "room_close_on_goals": False}
    result = evaluate_room(_airing(683), keep, False)
    assert result.action == "Continue ventilating" and not result.close_recommended
    # the drier air no longer helps: the physical reason has priority over the CO2 reason
    still = evaluate_room(_airing(683, reference_temperature=21.0, reference_humidity=50.0), PLATEAU, False)
    assert still.close_recommended and still.close_kind == "air_no_longer_helps"


def test_floor_and_house_keep_the_room_close_and_name_its_cause():
    base = dict(data_quality="ok", active=True, open=True, session_elapsed_min=10.0, delta_g_m3=1.9, volume_m3=40.0,
                forecast_5_min_moisture_effect_ml=60, forecast_5_min_temperature_change_c=-0.1, efficiency_ml_per_01c=50.0,
                close_decision_ready=True)
    rooms = {"sz": dict(base, key="sz", name="Schlafzimmer", action="Close", close_recommended=True, close_kind=CO2_PLATEAU_CLOSE_KIND),
             "wz": dict(base, key="wz", name="Wohnzimmer", action="Close", close_recommended=True, close_kind=CO2_PLATEAU_CLOSE_KIND)}
    options = {"min_return_next_5_min_ml": 25.0, "close_delta": 0.4, "min_duration_min": 3.0}
    assert stabilise_recommendation({"kind": "close", "room_keys": list(rooms)}, rooms, options)["kind"] == "close"
    assert close_cause(list(rooms.values())) == (CO2_PLATEAU_CLOSE_KIND, "Weiteres Lüften senkt CO₂ kaum noch – das CO₂-Ziel ist noch nicht erreicht")
    assert Translator().text(close_cause(list(rooms.values()))[1]) == "Further airing hardly lowers CO₂ any more – the CO₂ target is not reached yet"
    physical = {k: dict(r, close_kind="air_no_longer_helps") for k, r in rooms.items()}
    assert stabilise_recommendation({"kind": "close", "room_keys": list(physical)}, physical, options)["kind"] == "continue"


# ------------------------------------------------------------------------- the real coordinator (golden harness)
CO2_ATTR = {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}


# ------------------------------------------------------------------------- the real coordinator (golden harness)
CO2_ATTR = {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}
COORD = {"co2_warn": 1000.0, "co2_critical": 1400.0, "co2_release": 600.0, "min_duration_min": 3.0, "target_rh": 55.0}
# the first five minutes after opening: the CO2 falls fast (no interval with little benefit), the minimum duration passes
FAST = [(60, 980), (60, 850), (60, 760), (60, 720), (60, 690)]


def _replay(steps, *, options=None, humidity=50.0, start_co2=1150):
    """One coordinator cycle per step ``(seconds, co2 report or None for no report, extra states)``."""
    import asyncio
    import copy
    import sys
    from datetime import datetime
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    if str(root / "tools") not in sys.path:
        sys.path.insert(0, str(root / "tools"))
    import coordinator_golden as golden

    hum = {"device_class": "humidity", "unit_of_measurement": "%"}
    room = golden._room("schlaf", "Schlafzimmer", "upper_floor", temp=["sensor.schlaf_t"], hum=["sensor.schlaf_h"],
                        contacts=["binary_sensor.schlaf_fenster"], volume=40, co2="sensor.schlaf_co2", orientation="east")
    plan = [{"advance": 60, "set": {"binary_sensor.schlaf_fenster": "on", "sensor.schlaf_co2": (start_co2, CO2_ATTR)}}]
    for i, step in enumerate(steps):
        advance, value, extra = (*step, {})[:3]
        states = {"sensor.schlaf_h": (round(humidity - 0.05 * (i % 2), 2), hum), "sensor.schlaf_t": 21.0 - 0.01 * (i % 2), **extra}
        if value is not None:
            states["sensor.schlaf_co2"] = (value, CO2_ATTR)
        plan.append({"advance": advance, "set": states})
    seen = []
    original = golden.coord_mod.FreshAirIQCoordinator._async_update_data

    async def capture(self):
        result = await original(self)
        seen.append(copy.deepcopy(result))
        return result

    golden.coord_mod.FreshAirIQCoordinator._async_update_data = capture
    scenario = {"start": datetime(2026, 11, 25, 9, 0, tzinfo=golden.TZ),
                "initial": {"sensor.schlaf_t": 21.0, "sensor.schlaf_h": (humidity, hum), "sensor.schlaf_co2": (start_co2, CO2_ATTR),
                            "sensor.aussen_t": 9.0, "sensor.aussen_h": 82.0},
                "steps": plan, "options": {**golden.BASE_OPTIONS, **COORD, **(options or {})},
                "data": {"outdoor_temperature": "sensor.aussen_t", "outdoor_humidity": "sensor.aussen_h", "rooms": [room],
                         "levels": ["upper_floor"]}}
    try:
        asyncio.run(golden._run_scenario("issue31", scenario, None))
    finally:
        golden.coord_mod.FreshAirIQCoordinator._async_update_data = original
    return [c["rooms"]["schlaf"] for c in seen[2:]], seen[2:]           # one entry per step


def _kinds(rooms):
    return [r.get("close_kind") == CO2_PLATEAU_CLOSE_KIND and r["action"] == "Close" for r in rooms]


@pytest.mark.parametrize("spacing", [(20, 25), (120, 420)])
def test_690_688_keeps_airing_686_closes_whatever_the_real_spacing(spacing):
    rooms, cycles = _replay(FAST + [(spacing[0], 688), (spacing[1], 686)])
    assert cycles[0]["rooms"]["schlaf"]["action"] == "Continue ventilating"
    assert _kinds(rooms) == [False] * 6 + [True]                       # 690 -> 688: one confirmation, 686: the second
    assert rooms[5]["action"] == "Continue ventilating"
    assert "Weiteres Lüften senkt CO₂ kaum noch" in rooms[-1]["reason"]
    goal = next(g for g in rooms[-1]["goal_state"]["goals"] if g["id"] == "co2")
    assert goal["reached"] is False and goal["target"] == 600.0         # the missed target stays visible
    assert cycles[-1]["intelligent_recommendation"]["kind"] == "close"


def test_silence_and_refreshes_add_no_confirmation_and_a_long_gap_resets_nothing():
    quiet = [(30, None)] * 6                                            # refreshes without a new report
    rooms, _ = _replay(FAST + [(20, 688)] + quiet + [(25, 686)])
    assert _kinds(rooms) == [False] * (6 + len(quiet)) + [True]


def test_three_real_reports_of_the_same_value_confirm_a_plateau():
    rooms, _ = _replay(FAST + [(60, 650), (60, 650), (60, 650)])   # 690 -> 650 falls clearly; then twice unchanged
    assert _kinds(rooms) == [False] * 7 + [True]


def test_little_benefit_then_an_effective_fall_starts_the_count_again():
    rooms, _ = _replay(FAST + [(60, 688), (60, 650), (60, 649), (60, 648)])
    assert _kinds(rooms) == [False] * 8 + [True]


@pytest.mark.parametrize("break_in", [
    [(30, "unavailable")],                                              # a sensor failure discards the open series
    [(30, 1010)],                                                       # the warning threshold reached
])
def test_a_failure_or_the_warning_threshold_never_carries_an_open_series(break_in):
    rooms, _ = _replay(FAST + [(20, 688)] + break_in + [(30, 687), (25, 686), (25, 685)])
    assert _kinds(rooms) == [False] * 9 + [True]                       # two new intervals after the break


def test_another_airing_starts_its_own_series():
    rooms, _ = _replay(FAST + [(20, 688), (5, None, {"binary_sensor.schlaf_fenster": "off"}), (30, None),
                               (30, 687, {"binary_sensor.schlaf_fenster": "on"}), (25, 686)])
    assert not any(_kinds(rooms))


def test_an_effective_humidity_goal_keeps_airing():
    rooms, _ = _replay(FAST + [(20, 688), (25, 686), (25, 685)], humidity=62.0)
    assert not any(_kinds(rooms)) and rooms[-1]["action"] == "Continue ventilating"


def test_after_the_plateau_co2_asks_for_air_again_only_from_the_warning_threshold():
    rooms, cycles = _replay(FAST + [(20, 688), (25, 686), (5, None, {"binary_sensor.schlaf_fenster": "off"}), (60, None), (60, 686)])
    assert rooms[-1]["active"] is False and rooms[-1]["action"] != "Ventilate"
    goal = next(g for g in rooms[-1]["goal_state"]["goals"] if g["id"] == "co2")
    assert goal["reached"] is False and goal["target"] == 600.0


def test_a_steady_fall_to_the_target_never_uses_the_plateau_reason():
    rooms, _ = _replay(FAST + [(60, 650), (60, 610), (60, 590), (60, 570)])
    assert not any(_kinds(rooms))


def test_a_manual_airing_without_co2_need_never_misses_a_co2_target():
    # constant 690 ppm, warning 1000 ppm: CO2 never asked for this airing – no CO2 series, no CO2 close, no missed target
    rooms, _ = _replay([(60, 690)] * 8, start_co2=690)
    assert not any(_kinds(rooms))
    goal = next(g for g in rooms[-1]["goal_state"]["goals"] if g["id"] == "co2")
    assert goal["reached"] is True and goal["target"] == 1000.0


def test_older_naive_times_suspend_the_co2_check_and_the_update_goes_on():
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    import sys
    from pathlib import Path
    if str(Path(__file__).resolve().parents[1] / "tools") not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import coordinator_golden  # noqa: F401 – installs the Home Assistant stub
    from custom_components.freshairiq.coordinator_room import _track_co2_plateau

    now = datetime(2026, 11, 25, 9, 10, tzinfo=timezone.utc)
    options = {**PLATEAU}
    report = SimpleNamespace(last_reported=now, last_updated=now)
    for naive in ({"session_physical_started": (now - timedelta(minutes=8)).replace(tzinfo=None).isoformat()},
                  {"session_started": "2026-11-25T09:00:00"}):
        mem = {"session_active": True, "session_started": "2026-11-25T09:00:00+00:00", "co2_lead_latched": True, **naive}
        for minute in range(3):
            _track_co2_plateau(mem, SimpleNamespace(last_reported=now + timedelta(minutes=minute)), "sensor.co2", 686.0, options, now + timedelta(minutes=minute))
        assert "co2_reports" not in mem and "co2_goal_missed" not in mem
    # an older series written with a naive report time is not compared with a new report either
    mem = {"session_active": True, "session_started": "2026-11-25T09:00:00+00:00", "co2_lead_latched": True,
           "co2_reports": {"session": "2026-11-25T09:00:00+00:00", "entity": "sensor.co2", "last": ["2026-11-25T09:05:00", 690.0], "low": 1, "released": False}}
    assert _track_co2_plateau(mem, report, "sensor.co2", 686.0, options, now)
    assert mem["co2_reports"]["last"] == [now.isoformat(), 686.0] and mem["co2_reports"]["low"] == 0
