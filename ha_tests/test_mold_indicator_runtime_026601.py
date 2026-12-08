"""v0.26.6.1 (#21), real Home Assistant runtime: a room's Mold Indicator helper as its surface-RH source.

HA state + entity registry -> coordinator (RoomInput) -> evaluate_room -> room payload / surface sensor / mould risk
-> diagnostics. Rooms without a helper are unchanged; each room uses its own source.
"""
from __future__ import annotations

import json

from homeassistant.helpers import entity_registry as er

from custom_components.freshairiq.diagnostics import async_get_config_entry_diagnostics
from ha_tests.test_cov_setup_and_platforms import _entry, _room, _set_sources, _setup, _unload

HELPER = "sensor.dach_schimmel"


async def _cycle(hass, entry):
    await hass.async_block_till_done()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    return entry.runtime_data.data["rooms"]


async def test_each_room_uses_its_own_source_and_falls_back_safely(hass) -> None:
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", "mold_indicator", "dach-1", suggested_object_id="dach_schimmel")
    registry.async_get_or_create("sensor", "demo", "flur-rh", suggested_object_id="flur_luftfeuchte")
    _set_sources(hass, "dach", "bad")
    hass.states.async_set(HELPER, "95", {"unit_of_measurement": "%", "device_class": "humidity"})
    rooms = [{**_room("dach", "Dachzimmer"), "mold_indicator": HELPER}, _room("bad", "Bad")]
    entry = await _setup(hass, _entry(rooms=rooms))
    data = await _cycle(hass, entry)
    dach, bad = data["dach"], data["bad"]
    assert (dach["surface_rh"], dach["mould_level"], dach["surface_rh_source"], dach["surface_rh_source_entity"]) == (95, "Very high", "ha_mold_indicator", HELPER)
    assert "surface_rh_source" not in bad and bad["surface_rh"] < 95                   # no helper: published exactly as before
    assert hass.states.get("sensor.dachzimmer_estimated_surface_humidity").state == "95"
    # unavailable, NaN, wrong unit, out of range: the internal estimate, with the reason
    for state, attrs, issue in (("unavailable", {"unit_of_measurement": "%"}, "unavailable"), ("nan", {"unit_of_measurement": "%"}, "invalid"),
                                ("95", {"unit_of_measurement": "g/m³"}, "wrong_unit"), ("101", {"unit_of_measurement": "%"}, "out_of_range")):
        hass.states.async_set(HELPER, state, attrs)
        dach = (await _cycle(hass, entry))["dach"]
        assert (dach["surface_rh_source"], dach["surface_rh_source_issue"]) == ("internal_estimate", issue), state
        assert dach["surface_rh"] == bad["surface_rh"]                                  # same climate in both rooms -> same estimate
    # available again: the helper again; 0 and 100 are taken as they are
    for value in ("0", "100", "95"):
        hass.states.async_set(HELPER, value, {"unit_of_measurement": "%"})
        dach = (await _cycle(hass, entry))["dach"]
        assert (dach["surface_rh"], dach["surface_rh_source"]) == (int(value), "ha_mold_indicator")
    # diagnostics show the source, never the helper's entity id
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert HELPER not in str(diagnostics)
    assert "ha_mold_indicator" in str(diagnostics) and "internal_estimate" in str(diagnostics)
    # helper removed (or renamed: the stored id no longer exists) -> internal estimate, reason "missing"
    registry.async_remove(HELPER)
    hass.states.async_remove(HELPER)
    dach = (await _cycle(hass, entry))["dach"]
    assert (dach["surface_rh_source"], dach["surface_rh_source_issue"]) == ("internal_estimate", "missing")
    assert dach["surface_rh"] == bad["surface_rh"] != 95
    await _unload(hass, entry)
    # a room humidity sensor of another integration is never taken as surface RH, even if configured by hand
    hass.states.async_set("sensor.flur_luftfeuchte", "97", {"unit_of_measurement": "%", "device_class": "humidity"})
    wrong = await _setup(hass, _entry(rooms=[{**_room("dach", "Dachzimmer"), "mold_indicator": "sensor.flur_luftfeuchte"}], entry_id="wrong"))
    dach = (await _cycle(hass, wrong))["dach"]
    assert (dach["surface_rh_source"], dach["surface_rh_source_issue"]) == ("internal_estimate", "not_mold_indicator") and dach["surface_rh"] != 97
    # 1.0.1 (#37): the mould protection takes such a humidity sensor as an external surface value, the decision does not
    assert (dach["mould_protection"]["source"], dach["mould_protection"]["surface_rh"]) == ("external_sensor", 97.0)
    await _unload(hass, wrong)
    # … and the room's own humidity sensor is not even a surface value for the mould protection
    hass.states.async_set("sensor.dach_humidity", "97", {"unit_of_measurement": "%", "device_class": "humidity"})
    wrong = await _setup(hass, _entry(rooms=[{**_room("dach", "Dachzimmer"), "mold_indicator": "sensor.dach_humidity"}], entry_id="wrong2"))
    protection = (await _cycle(hass, wrong))["dach"]["mould_protection"]
    assert (protection["source"], protection["fallback"]["issue"]) == ("internal_estimate", "room_humidity_sensor")
    await _unload(hass, wrong)


async def test_the_helper_survives_reload_and_a_room_edit_can_remove_it(hass) -> None:
    er.async_get(hass).async_get_or_create("sensor", "mold_indicator", "dach-1", suggested_object_id="dach_schimmel")
    _set_sources(hass, "dach")
    hass.states.async_set(HELPER, "88", {"unit_of_measurement": "%"})
    entry = await _setup(hass, _entry(rooms=[{**_room("dach", "Dachzimmer"), "mold_indicator": HELPER}]))
    assert (await _cycle(hass, entry))["dach"]["surface_rh"] == 88
    assert await hass.config_entries.async_reload(entry.entry_id)                       # like a restart of Home Assistant
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert entry.data["rooms"][0]["mold_indicator"] == HELPER
    assert (await _cycle(hass, entry))["dach"]["surface_rh_source"] == "ha_mold_indicator"
    # the helper changes its value: the room follows on the next cycle (listener on the helper state)
    hass.states.async_set(HELPER, "91", {"unit_of_measurement": "%"})
    assert (await _cycle(hass, entry))["dach"]["surface_rh"] == 91
    # removed from the room's setup: back to the internal estimate, no source fields
    rooms = [{k: v for k, v in entry.data["rooms"][0].items() if k != "mold_indicator"}]
    hass.config_entries.async_update_entry(entry, data={**entry.data, "rooms": rooms})
    assert await hass.config_entries.async_reload(entry.entry_id)
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    room = (await _cycle(hass, entry))["dach"]
    assert "surface_rh_source" not in room and room["surface_rh"] != 91
    await _unload(hass, entry)


# ---- 1.0.1 (#37) Mould Protection 2.0, real runtime: standard, helper, Holger's template, two wall sensors with outage and
# return, condensation, dynamic target and the exposure history over a restart – from the room setup to the room payload ----
from datetime import datetime, timedelta, timezone  # noqa: E402

from custom_components.freshairiq.surface_source import room_rh_target, surface_rh_at  # noqa: E402

HOLGER = "sensor.dach_wand_oberflaeche"
WALLS = ["sensor.dach_wand_ecke", "sensor.dach_wand_fenster"]


async def test_mould_protection_sources_from_setup_to_payload(hass, freezer) -> None:
    freezer.move_to(datetime(2026, 12, 6, 8, 0, tzinfo=timezone.utc))
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", "template", "holger-wand", suggested_object_id="dach_wand_oberflaeche")
    registry.async_get_or_create("sensor", "mold_indicator", "bad-1", suggested_object_id="bad_schimmel")
    _set_sources(hass, "dach", "bad", "flur")
    hass.states.async_set(HOLGER, "82.5", {"unit_of_measurement": "%", "device_class": "humidity", "state_class": "measurement"})
    hass.states.async_set("sensor.bad_schimmel", "66", {"unit_of_measurement": "%", "device_class": "humidity"})
    hass.states.async_set(WALLS[0], "14.0", {"unit_of_measurement": "°C", "device_class": "temperature"})
    hass.states.async_set(WALLS[1], "59.0", {"unit_of_measurement": "°F", "device_class": "temperature"})   # 15 °C, converted by HA
    rooms = [{**_room("dach", "Dachzimmer"), "mold_indicator": HOLGER, "wall_temperature_sensors": WALLS},
             {**_room("bad", "Bad"), "mold_indicator": "sensor.bad_schimmel"}, _room("flur", "Flur")]
    entry = await _setup(hass, _entry(rooms=rooms))
    coordinator = entry.runtime_data
    # wall and template sensors are listened to – a change starts a new calculation
    assert set(WALLS) | {HOLGER} <= coordinator._source_entities()[0]
    data = await _cycle(hass, entry)
    dach, bad, flur = data["dach"]["mould_protection"], data["bad"]["mould_protection"], data["flur"]["mould_protection"]
    # standard: the internal estimate without extra sensors, its target marked as an estimate; the helper keeps its source
    assert (flur["source"], flur["data_quality"], flur["target_kind"], flur["surface_temperature_kind"]) == ("internal_estimate", "estimated", "estimated", "estimated")
    assert "surface_rh_source" not in data["flur"] and flur["surface_rh"] is not None
    assert (bad["source"], data["bad"]["surface_rh_source"], data["bad"]["surface_rh"]) == ("ha_mold_indicator", "ha_mold_indicator", 66)
    # precision: the coldest valid wall point governs (21 °C, 60 % in the room)
    expected = round(surface_rh_at(21.0, 60.0, 14.0), 1)
    assert (dach["source"], dach["governing_entity"], dach["surface_temperature_c"], dach["surface_temperature_kind"]) == ("wall_sensor", WALLS[0], 14.0, "measured")
    assert dach["surface_rh"] == expected and dach["mould_level"] == "Very high"
    # the ventilation decision stays with its own source (#21) – a wall sensor never feeds it
    assert (data["dach"]["surface_rh"], data["dach"]["mould_level"], data["dach"]["action"]) == (data["flur"]["surface_rh"], data["flur"]["mould_level"], data["flur"]["action"])
    assert (data["dach"]["surface_rh_source"], data["dach"]["surface_rh_source_issue"]) == ("internal_estimate", "not_mold_indicator")
    assert dach["target_rh"] == round(room_rh_target(21.0, 14.0), 1) and dach["target_kind"] == "measured"
    assert [p["temperature_c"] for p in dach["points"]] == [14.0, 15.0] and dach["fallback"] is None
    assert dach["advice"]["action"] == data["dach"]["house_aligned_action"] and dach["exposure"]["events_24h"] == 1
    assert dach["advice"]["code"] != "air_out" or data["dach"]["house_aligned_action"] in ("ventilate", "continue_ventilating")
    # diagnostics report the result really used: native HA diagnostics and the support record, without entity ids
    native = next(r for r in (await async_get_config_entry_diagnostics(hass, entry))["rooms"] if r["name"] == "Dachzimmer")
    record = next(r for r in coordinator.diagnostics._build_record(coordinator.data, coordinator.store.data, datetime.now(timezone.utc), "test", [])["rooms"] if r.get("key") == "dach")
    for diag in (native["mould_protection"], record["mould_protection"]):
        assert (diag["source"], diag["surface_rh"], diag["mould_level"], diag["data_quality"], diag["fallback"]) == ("wall_sensor", expected, "Very high", "measured", None)
    assert (native["surface_rh_source"], record["surface_rh_source"]) == ("internal_estimate", "internal_estimate")
    assert not any(e in str(native) + str(record) for e in (*WALLS, HOLGER))
    # the coldest point fails: the next one takes over, the reason is shown – never a 0 °C wall
    hass.states.async_set(WALLS[0], "unavailable", {"unit_of_measurement": "°C"})
    freezer.tick(timedelta(minutes=1))
    dach = (await _cycle(hass, entry))["dach"]["mould_protection"]
    assert (dach["governing_entity"], dach["surface_temperature_c"], dach["fallback"]["reason"], dach["fallback"]["issue"]) == (WALLS[1], 15.0, "wall_sensor_failed", "unavailable")
    assert dach["points"][0]["temperature_c"] is None
    # both walls unusable (no value, wrong unit): Holger's template value, the target from the estimated wall temperature
    hass.states.async_set(WALLS[1], "15", {"unit_of_measurement": "%"})
    freezer.tick(timedelta(minutes=1))
    room = (await _cycle(hass, entry))["dach"]
    dach = room["mould_protection"]
    assert (dach["source"], dach["surface_rh"], dach["target_kind"], dach["fallback"]["reason"]) == ("external_sensor", 82.5, "estimated", "walls_unavailable")
    assert (room["surface_rh_source"], room["surface_rh_source_entity"], dach["mould_level"]) == ("internal_estimate", HOLGER, "High")
    native = next(r for r in (await async_get_config_entry_diagnostics(hass, entry))["rooms"] if r["name"] == "Dachzimmer")
    assert (native["mould_protection"]["source"], native["mould_protection"]["fallback"], native["mould_protection"]["fallback_issue"]) == ("external_sensor", "walls_unavailable", "unavailable")
    # a value that is no number and a removed sensor: named as such, never 0 °C
    hass.states.async_set(WALLS[1], "abc", {"unit_of_measurement": "°C"})
    hass.states.async_remove(WALLS[0])
    freezer.tick(timedelta(minutes=1))
    points = (await _cycle(hass, entry))["dach"]["mould_protection"]["points"]
    assert [(p["temperature_c"], p["issue"]) for p in points] == [(None, "missing"), (None, "invalid")]
    # the template too: the internal estimate
    hass.states.async_set(HOLGER, "nan", {"unit_of_measurement": "%", "device_class": "humidity"})
    freezer.tick(timedelta(minutes=1))
    dach = (await _cycle(hass, entry))["dach"]["mould_protection"]
    assert (dach["source"], dach["fallback"]["reason"]) == ("internal_estimate", "walls_unavailable")
    # the cold wall returns – below the dew point (12.9 °C): acute condensation, mould level very high
    hass.states.async_set(WALLS[0], "12.0", {"unit_of_measurement": "°C", "device_class": "temperature"})
    freezer.tick(timedelta(minutes=1))
    room = (await _cycle(hass, entry))["dach"]
    assert (room["mould_protection"]["source"], room["mould_protection"]["condensation"], room["mould_protection"]["mould_level"]) == ("wall_sensor", True, "Very high")
    assert room["surface_rh"] == data["flur"]["surface_rh"]   # the decision still uses the estimate
    assert room["mould_protection"]["advice"]["reason"] == "condensation"
    await _unload(hass, entry)


async def test_the_exposure_history_survives_a_restart_and_a_gap_is_no_exposure(hass, freezer) -> None:
    start = datetime(2026, 12, 6, 8, 0, tzinfo=timezone.utc)
    freezer.move_to(start)
    _set_sources(hass, "dach")
    hass.states.async_set("sensor.dach_humidity", "72", {"unit_of_measurement": "%"})
    hass.states.async_set(WALLS[0], "15.0", {"unit_of_measurement": "°C", "device_class": "temperature"})   # 21 °C / 72 % → ~90 % at the wall
    entry = await _setup(hass, _entry(rooms=[{**_room("dach", "Dachzimmer"), "wall_temperature_sensors": [WALLS[0]]}]))
    for _ in range(4):
        await _cycle(hass, entry)
        freezer.tick(timedelta(minutes=5))
    exposure = (await _cycle(hass, entry))["dach"]["mould_protection"]["exposure"]
    assert (exposure["events_24h"], exposure["above_24h_min"], exposure["gaps_14d"]) == (1, 20, 0)
    day = (await _cycle(hass, entry))["dach"]["history_14d"][-1]
    assert (day["mould_events"], day["mould_above_min"] >= 20) == (1, True)
    # a restart two hours later: the stored aggregates come back, the pause is a gap, not exposure
    assert await hass.config_entries.async_reload(entry.entry_id)
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    freezer.tick(timedelta(hours=2))
    exposure = (await _cycle(hass, entry))["dach"]["mould_protection"]["exposure"]
    assert exposure["gaps_14d"] == 1 and exposure["above_24h_min"] < 60 and exposure["events_24h"] == 2
    points = (await _cycle(hass, entry))["dach"].get("surface_rh_history_14d")
    assert points and all(p["surface_rh"] > 75 for p in points)
    # the room history path serves the hourly surface values on demand
    from custom_components.freshairiq.dashboard_transport import room_history_payload
    assert room_history_payload(entry.runtime_data.data["rooms"], "dach")["rooms"]["dach"]["surface_rh_history_14d"] == points
    await _unload(hass, entry)


# ---- 1.1.0: the real origin of a surface sensor (CLEAN(6) finding) – a YAML template without unique_id is no Mold Indicator ----
import pytest  # noqa: E402

from ha_tests.test_cov_coordinator_b import HUM, OPTIONS, TEMP, _cleanup_coordinators, _data, _make, _rooms, _with  # noqa: E402,F401

SURFACE = "sensor.bad_oberflaeche"
PM25 = {"sensor.aussen_pm25": ("80", {"device_class": "pm25", "unit_of_measurement": "µg/m³"})}


@pytest.mark.parametrize(("platform", "attrs", "action", "source"), [
    (None, {}, "Do not ventilate", "external_sensor"),                                            # YAML template, no unique_id
    ("template", {}, "Do not ventilate", "external_sensor"),                                      # template with unique_id
    # 1.1.0: the attributes of a Mold Indicator prove nothing – a template may carry them, with or without unique_id
    (None, {"dewpoint": 12.4, "estimated_critical_temp": 14.6}, "Do not ventilate", "external_sensor"),
    ("template", {"dewpoint": 12.4, "estimated_critical_temp": 14.6}, "Do not ventilate", "external_sensor"),
    ("mold_indicator", {}, "Ventilate", "ha_mold_indicator"),                                     # registered Mold Indicator
    ("mold_indicator", {"dewpoint": 12.4, "estimated_critical_temp": 14.6}, "Ventilate", "ha_mold_indicator"),
])
async def test_a_97_percent_surface_sensor_feeds_the_decision_only_as_a_real_mold_indicator(hass, freezer, platform, attrs, action, source) -> None:
    if platform is not None:
        er.async_get(hass).async_get_or_create("sensor", platform, "bad-surface", suggested_object_id="bad_oberflaeche")
    rooms = _with(_rooms(), "bad", mold_indicator=SURFACE)
    d = await _make(hass, freezer, data={**_data(rooms), "outdoor_pm25_entity": "sensor.aussen_pm25"},
                    options={**OPTIONS, "outdoor_pm25_enabled": True, "outdoor_pm25_max": 35, "mould_critical_surface_rh": 95.0},
                    initial={**PM25, SURFACE: ("97", {"unit_of_measurement": "%", "device_class": "humidity", "state_class": "measurement", **attrs})})
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(75.0, HUM))
    room = d.room("bad")
    # a recognised Mold Indicator keeps its effect (critical surface lifts the fine dust block, as before); a template is
    # mould protection only and leaves the block in place
    assert room["action"] == action, room.get("reason")
    assert (room["mould_protection"]["source"], room["mould_protection"]["surface_rh"], room["mould_protection"]["mould_level"]) == (source, 97.0, "Very high")
    assert (room["surface_rh"] == 97) is (source == "ha_mold_indicator")


async def test_the_compact_history_and_the_support_package_carry_the_used_mould_result(hass, freezer) -> None:
    hass.states.async_set("sensor.bad_wand", "12.0", TEMP)
    rooms = _with(_rooms(), "bad", wall_temperature_sensors=["sensor.bad_wand"])
    d = await _make(hass, freezer, data=_data(rooms))
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(70.0, HUM))
    used = d.room("bad")["mould_protection"]
    trend = d.coordinator.diagnostics._build_trend_record(d.data, datetime.now(timezone.utc), "idle_sample")
    bad = next(r for r in trend["rooms"] if r["key"] == "bad")
    assert bad["mould"] == {"source": "wall_sensor", "surface_rh": used["surface_rh"], "mould_level": used["mould_level"], "fallback": None}
    assert "sensor.bad_wand" not in json.dumps(trend)
    # an older full record compacted on export keeps it too
    full = d.coordinator.diagnostics._build_record(d.data, d.store.data, datetime.now(timezone.utc), "test", [])
    compacted = d.coordinator.diagnostics._compact_legacy_record({**full, "record_type": "", "reason": "periodic"})
    assert next(r for r in compacted["rooms"] if r.get("key") == "bad")["mould"]["source"] == "wall_sensor"


async def test_a_yaml_mold_indicator_without_unique_id_is_recognised_by_its_platform(hass, freezer) -> None:
    from homeassistant.setup import async_setup_component
    rooms = _with(_rooms(), "bad", mold_indicator="sensor.bad_schimmel_yaml")
    d = await _make(hass, freezer, data={**_data(rooms), "outdoor_pm25_entity": "sensor.aussen_pm25"},
                    options={**OPTIONS, "outdoor_pm25_enabled": True, "outdoor_pm25_max": 35},
                    initial={**PM25, "sensor.mi_innen_t": ("21", {"unit_of_measurement": "°C"}), "sensor.mi_innen_h": ("75", {"unit_of_measurement": "%"}),
                             "sensor.mi_aussen_t": ("-5", {"unit_of_measurement": "°C"})})
    assert await async_setup_component(hass, "sensor", {"sensor": [{"platform": "mold_indicator", "name": "Bad Schimmel YAML",
        "indoor_temp_sensor": "sensor.mi_innen_t", "indoor_humidity_sensor": "sensor.mi_innen_h", "outdoor_temp_sensor": "sensor.mi_aussen_t",
        "calibration_factor": 1.5}]})
    await hass.async_block_till_done()
    helper = hass.states.get("sensor.bad_schimmel_yaml")
    assert helper is not None and er.async_get(hass).async_get("sensor.bad_schimmel_yaml") is None   # YAML, no registry entry
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(75.0, HUM))
    room = d.room("bad")
    assert room["mould_protection"]["source"] == "ha_mold_indicator" and room["surface_rh"] == round(float(helper.state))


async def test_resetting_the_learning_keeps_the_measured_mould_history(hass) -> None:
    from custom_components.freshairiq.storage import LearningStore
    from ha_tests.test_cov_options_flow import _open, _submit
    _set_sources(hass, "dach")
    entry = await _setup(hass, _entry(rooms=[_room("dach", "Dachzimmer")]))
    store = entry.runtime_data.store
    mem = store.room("dach")
    exposure = {"days": {"2026-12-06": [120.0, 600.0, 2, 0]}, "hours": {"2026-12-06T09Z": [60.0, 60.0, 1, [[0.0, 3600.0, 1]], [0.0]]}, "points": {}}
    mem["mould_exposure"], mem["surface_points"] = exposure, [{"time": "2026-12-06T09", "surface_rh": 85.0}]
    mem["learning_rate"], mem["learning_samples"] = 0.123, 9
    await store.async_save()
    await _submit(hass, await _open(hass, entry, "maintenance", "reset_learning"), {"confirm": True})
    await hass.async_block_till_done()
    fresh = LearningStore(hass, entry.entry_id)
    await fresh.async_load()
    kept = fresh.room("dach")
    assert kept["mould_exposure"]["days"]["2026-12-06"][0] == 120.0 and kept["surface_points"] == [{"time": "2026-12-06T09", "surface_rh": 85.0}]
    assert (kept["learning_rate"], kept["learning_samples"]) == (0.03, 0)                     # the learned state itself is reset
    await _unload(hass, entry)


# ---- 1.1.0: both 02:00 hours of the autumn clock change keep their own surface value – after saving, reloading and
# through the on-demand history API; hours stored before without an offset stay readable ----
async def test_both_hours_of_the_autumn_clock_change_keep_their_surface_value(hass, freezer) -> None:
    from custom_components.freshairiq.dashboard_transport import room_history_payload

    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(datetime(2026, 10, 25, 0, 15, tzinfo=timezone.utc))                          # 02:15 summer time
    er.async_get(hass).async_get_or_create("sensor", "template", "holger-wand", suggested_object_id="dach_wand_oberflaeche")
    _set_sources(hass, "dach")
    hass.states.async_set(HOLGER, "82", {"unit_of_measurement": "%", "device_class": "humidity"})
    entry = await _setup(hass, _entry(rooms=[{**_room("dach", "Dachzimmer"), "mold_indicator": HOLGER}]))
    entry.runtime_data.store.room("dach")["surface_points"] = [{"time": "2026-10-24T23:00", "surface_rh": 70.0},   # before 1.1.0
                                                              {"time": "kaputt", "surface_rh": 1.0}]
    await _cycle(hass, entry)
    freezer.move_to(datetime(2026, 10, 25, 0, 50, tzinfo=timezone.utc))
    hass.states.async_set(HOLGER, "83", {"unit_of_measurement": "%", "device_class": "humidity"})   # same real hour: latest value
    await _cycle(hass, entry)
    freezer.move_to(datetime(2026, 10, 25, 1, 15, tzinfo=timezone.utc))                          # 02:15 winter time
    hass.states.async_set(HOLGER, "100", {"unit_of_measurement": "%", "device_class": "humidity"})
    rows = (await _cycle(hass, entry))["dach"]["surface_rh_history_14d"]
    expected = [{"time": "2026-10-24T23:00", "surface_rh": 70.0}, {"time": "2026-10-25T02:00+02:00", "surface_rh": 83.0},
                {"time": "2026-10-25T02:00+01:00", "surface_rh": 100.0}]
    assert rows == expected
    assert await hass.config_entries.async_reload(entry.entry_id)
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    rows = (await _cycle(hass, entry))["dach"]["surface_rh_history_14d"]
    assert rows == expected
    assert room_history_payload(entry.runtime_data.data["rooms"], "dach")["rooms"]["dach"]["surface_rh_history_14d"] == expected
    # the local day statistics stay with the local calendar day
    assert entry.runtime_data.data["rooms"]["dach"]["history_14d"][-1]["date"] == "2026-10-25"
    await _unload(hass, entry)
