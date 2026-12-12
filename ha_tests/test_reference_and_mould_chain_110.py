"""1.1.0, real Home Assistant runtime: the same measurements with a cold wall sensor (8 °C), a failed one and none – room and
house action, reasons, push, HA events and diagnostics; the 1.0.1 counter cases; the reference air and airing path really
used in the mould protection, the close reasons and the messages; the house text next to a room that cools.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_capture_events, async_fire_time_changed, async_mock_service

from custom_components.freshairiq.const import DOMAIN
from custom_components.freshairiq.surface_source import used_mould
from ha_tests.test_cov_coordinator_b import HUM, OPTIONS, TEMP, _cleanup_coordinators, _data, _make, _rooms, _with  # noqa: F401
from ha_tests.test_cov_setup_and_platforms import _entry, _set_sources, _setup, _unload
from ha_tests.test_r01_source_vs_temperature_limit_026702 import _force_source
from ha_tests.test_support_e119_026504 import _INIT as E119_INIT, _OPTIONS as E119_OPTIONS, _STEADY as E119_STEADY, _data as e119_data

WALL = "sensor.bad_wand"
NOTIFY = {"notifications_enabled": True, "notification_targets": ["notify.phone"], "notification_scope": "both",
          "notify_ventilate": True, "notify_close": True, "notify_mould": True, "notify_cooling": True}
LEVELS_DE = {"Low": "niedrig", "Slightly elevated": "leicht erhöht", "Elevated": "erhöht", "High": "hoch", "Very high": "sehr hoch"}


def _fire_events(d) -> None:
    d.coordinator.automation_events.process(d.data)


async def _chain(hass, freezer, monkeypatch, wall: str | None) -> dict:
    """Closed bath 21 °C / 75 %: air out; window open: keep airing; the bath cools to 15.8 °C with a 16 °C minimum: close.
    The wall sensor variant starts at 19 °C and drops to 8 °C – no value of the decision changes with it."""
    _force_source(monkeypatch, False)
    hass.config.language = "de"
    rooms = _rooms()
    if wall is not None:
        hass.states.async_set(WALL, "19.0" if wall == "8.0" else wall, TEMP)
        rooms = _with(rooms, "bad", wall_temperature_sensors=[WALL])
    calls = async_mock_service(hass, "notify", "phone")
    notes = async_capture_events(hass, "freshairiq_notification")
    mould_events = async_capture_events(hass, "freshairiq_mould_risk")
    d = await _make(hass, freezer, data=_data(rooms), options={**OPTIONS, **NOTIFY, "target_rh": 58.0, "min_duration_min": 5,
                                                               "airing_min_room_temp_c": 16.0},
                    initial={"sensor.bad_t": (21.0, TEMP), "sensor.bad_h": (75.0, HUM)})
    _fire_events(d)
    warned_with = dict(d.room("bad")["mould_protection"])
    steps = []
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(75.0, HUM), **({"sensor__bad_wand": ("8.0", TEMP)} if wall == "8.0" else {}))
    _fire_events(d)
    room = d.room("bad")
    mould = dict(room["mould_protection"])
    steps.append((room["action"], room["house_aligned_action"], room.get("close_kind"), tuple(room.get("recommendation_reasons") or [])))
    await d.step(60, binary_sensor__bad_fenster="on", sensor__bad_t=(21.0, TEMP), sensor__bad_h=(73.0, HUM))
    _fire_events(d)
    room = d.room("bad")
    steps.append((room["action"], room["house_aligned_action"], room.get("close_kind"), tuple(room.get("recommendation_reasons") or [])))
    for t in (20.0, 18.0, 16.5, 15.8, 15.8, 15.8, 15.8):
        await d.step(60, sensor__bad_t=(t, TEMP), sensor__bad_h=(70.0, HUM))
        _fire_events(d)
    room = d.room("bad")
    steps.append((room["action"], room["house_aligned_action"], room.get("close_kind"), tuple(room.get("recommendation_reasons") or [])))
    record = d.coordinator.diagnostics._build_record(d.data, d.store.data, datetime.now(timezone.utc), "test", [])
    diag = next(r for r in record["rooms"] if r.get("key") == "bad")["mould_protection"]
    return {"steps": steps, "mould": mould, "warned_with": warned_with, "pushes": [c.data for c in calls], "notes": [e.data for e in notes],
            "mould_events": [e.data for e in mould_events], "diag": diag, "house": d.data["intelligent_recommendation"].get("kind"),
            "room": room}


async def test_a_wall_sensor_8_c_a_failed_one_and_none_give_the_same_decisions_and_their_own_mould_result(hass, freezer, monkeypatch) -> None:
    runs = {}
    for wall in (None, "8.0", "unavailable"):
        runs[wall] = await _chain(hass, freezer, monkeypatch, wall)
    reference = runs[None]
    # 1.0.1 counter cases: closed "air out", open "keep airing", 15.8 °C room air at a 16 °C minimum "close" (temperature limit)
    assert [s[:3] for s in reference["steps"]] == [("Ventilate", "ventilate", None), ("Continue ventilating", "continue_ventilating", None),
                                                    ("Close", "close", "temperature_limit")], reference["steps"]
    assert any("16.0 °C" in reason for reason in reference["steps"][2][3])
    for wall, run in runs.items():
        # wall sensor, mould level, protection target and mould hint form no ventilation or close trigger
        assert run["steps"] == reference["steps"], wall
        assert run["house"] == reference["house"] == "close"
        assert [p["title"] for p in run["pushes"] if "Schimmel" not in p["message"]] == [p["title"] for p in reference["pushes"] if "Schimmel" not in p["message"]]
        assert [n["type"] for n in run["notes"] if n["type"] != "mould"] == [n["type"] for n in reference["notes"] if n["type"] != "mould"]
    # each variant names its own mould result: the source, value and level shown in the room are the ones warned about
    wall8, failed = runs["8.0"], runs["unavailable"]
    assert (wall8["mould"]["source"], wall8["mould"]["mould_level"]) == ("wall_sensor", "Very high")
    assert (failed["mould"]["source"], failed["mould"]["fallback"]["reason"]) == ("internal_estimate", "walls_unavailable")
    assert reference["mould"]["source"] == failed["mould"]["source"] == "internal_estimate"
    for wall, run in runs.items():
        level, value, source = used_mould({"mould_protection": run["warned_with"]})
        warned = [n for n in run["notes"] if n["type"] == "mould"]
        if level in ("High", "Very high"):
            (note,) = warned
            assert f"Schimmelrisiko {LEVELS_DE[level]}" in note["message"] and f"{round(value)} %" in note["message"], (wall, note)
            assert ("(Wandfühler)" in note["message"]) is (source == "wall_sensor")
            assert any(note["message"] in p["message"] for p in run["pushes"])
            assert "Schimmelrisiko high" not in note["message"] and "Schimmelrisiko very" not in note["message"]
        else:
            assert warned == [], (wall, level)
        assert run["diag"]["source"] == run["room"]["mould_protection"]["source"]
        assert "sensor.bad_wand" not in str(run["diag"])
    # the HA mould event follows the protection result as well: from 60 % to 75 % room humidity the 8 °C wall rises
    (event,) = [e for e in wall8["mould_events"] if e["room_key"] == "bad"][:1]
    assert (event["surface_rh_source"], event["mould_level"]) == ("wall_sensor", "very_high") and "(Wandfühler)" in event["message"]
    assert event["surface_rh"] is not None and event["surface_rh"] > 90


async def test_do_not_air_names_humid_reference_air_not_fine_dust_and_fine_dust_when_it_blocks(hass, freezer, monkeypatch) -> None:
    _force_source(monkeypatch, False)
    hass.states.async_set(WALL, "11.0", TEMP)
    rooms = _with(_rooms(), "bad", wall_temperature_sensors=[WALL])
    d = await _make(hass, freezer, data=_data(rooms), options={**OPTIONS, "target_rh": 58.0})
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(72.0, HUM), sensor__aussen_t=(25.0, TEMP), sensor__aussen_h=(95.0, HUM),
                 weather__home=("cloudy", {"temperature": 25.0, "humidity": 95.0}))
    room = d.room("bad")
    assert room["house_aligned_action"] == "do_not_ventilate" and room["delta_g_m3"] < -0.4, (room["action"], room.get("reason"))
    advice = room["mould_protection"]["advice"]
    assert (advice["hold"], advice["reference"]) == ("outdoor_humid", "outdoor") and not room["outdoor_pm25_blocked"]
    assert room["hold_cause"] == "reference_humid"


async def test_fine_dust_above_its_limit_is_named_as_the_cause(hass, freezer, monkeypatch) -> None:
    _force_source(monkeypatch, False)
    hass.states.async_set(WALL, "11.0", TEMP)
    rooms = _with(_rooms(), "bad", wall_temperature_sensors=[WALL])
    d = await _make(hass, freezer, data={**_data(rooms), "outdoor_pm25_entity": "sensor.aussen_pm25"},
                    options={**OPTIONS, "outdoor_pm25_enabled": True, "outdoor_pm25_max": 35, "mould_critical_surface_rh": 95.0},
                    initial={"sensor.aussen_pm25": ("80", {"device_class": "pm25", "unit_of_measurement": "µg/m³"})})
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(75.0, HUM))
    room = d.room("bad")
    assert room["house_aligned_action"] == "do_not_ventilate" and room["outdoor_pm25_blocked"] is True
    assert (room["hold_cause"], room["mould_protection"]["advice"]["hold"]) == ("air_quality", "outdoor_blocked")


SUMMER = {"sensor.schlaf_t": (28.0, TEMP), "sensor.schlaf_h": (40.0, HUM), "sensor.aussen_t": (20.0, TEMP), "sensor.aussen_h": (65.0, HUM),
          "sensor.bad_t": (22.0, TEMP), "sensor.bad_h": (50.0, HUM), "sensor.kueche_h": (50.0, HUM), "sensor.flur_h": (50.0, HUM),
          "sensor.buero_h": (50.0, HUM), "sensor.kueche_co2": (600, {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"})}


@pytest.mark.parametrize("language", ["de", "en"])
@pytest.mark.parametrize("pm25", ["80", "10"], ids=["pm25_block", "no_block"])
async def test_cooling_air_slightly_more_humid_with_a_fine_dust_block_names_the_fine_dust(hass, freezer, monkeypatch, pm25, language) -> None:
    """Summer, bedroom 28 °C / 40 %, outdoor 20 °C / 65 % (about 0.35 g/m³ more humid), wall 10 °C, PM2.5 80 at limit 35."""
    _force_source(monkeypatch, False)
    hass.config.language = language
    hass.states.async_set(WALL, "10.0", TEMP)
    rooms = _with(_rooms(), "schlaf", wall_temperature_sensors=[WALL])
    d = await _make(hass, freezer, data={**_data(rooms), "outdoor_pm25_entity": "sensor.aussen_pm25"},
                    options={**OPTIONS, "operating_profile": "summer_cooling", "outdoor_pm25_enabled": True, "outdoor_pm25_max": 35},
                    initial={**SUMMER, "sensor.aussen_pm25": (pm25, {"device_class": "pm25", "unit_of_measurement": "µg/m³"})})
    for _ in range(2):
        await d.step(60, sensor__schlaf_t=(28.0, TEMP), sensor__schlaf_h=(40.0, HUM), weather__home=("sunny", {"temperature": 20.0, "humidity": 65.0}))
    room = d.room("schlaf")
    assert -0.5 < room["delta_g_m3"] < 0 and room["mould_protection"]["source"] == "wall_sensor"
    advice, reasons = room["mould_protection"]["advice"], " ".join(room.get("recommendation_reasons") or [])
    if pm25 == "80":
        assert (room["house_aligned_action"], room["hold_cause"], advice["hold"]) == ("do_not_ventilate", "air_quality", "outdoor_blocked")
        assert ("Feinstaub" if language == "de" else "fine dust") in reasons
    else:   # the same values without the block: the room cools, nothing holds the airing
        assert (room["house_aligned_action"], room["hold_cause"]) == ("ventilate_for_cooling", None)
        assert advice["hold"] in (None, "no_benefit") and advice["hold"] != "outdoor_humid"


@pytest.mark.parametrize("language", ["de", "en"])
async def test_an_effective_pollen_block_is_named_as_the_cause(hass, freezer, monkeypatch, language) -> None:
    _force_source(monkeypatch, False)
    hass.config.language = language
    hass.states.async_set(WALL, "11.0", TEMP)
    rooms = _with(_rooms(), "bad", wall_temperature_sensors=[WALL])
    d = await _make(hass, freezer, data={**_data(rooms), "pollen_entity": "sensor.pollen"},
                    options={**OPTIONS, "pollen_enabled": True, "pollen_max": 4.0, "mould_critical_surface_rh": 95.0},
                    initial={"sensor.pollen": ("6", {}), "sensor.bad_t": (21.0, TEMP), "sensor.bad_h": (75.0, HUM)})
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(75.0, HUM))
    room = d.room("bad")
    assert (room["house_aligned_action"], room["hold_cause"]) == ("do_not_ventilate", "air_quality"), (room["action"], room.get("reason"))
    assert room["mould_protection"]["advice"]["hold"] == "outdoor_blocked"
    assert ("Pollenindex" if language == "de" else "Pollen index") in " ".join(room.get("recommendation_reasons") or [])


def _flur_reference(rooms):
    return _with(rooms, "bad", reference_temperature="sensor.flur_ref_t", reference_humidity="sensor.flur_ref_h",
                 wall_temperature_sensors=[WALL])


@pytest.mark.parametrize("language", ["de", "en"])
async def test_the_close_names_the_reference_air_really_used(hass, freezer, monkeypatch, language) -> None:
    _force_source(monkeypatch, False)
    hass.config.language = language
    hass.states.async_set(WALL, "11.0", TEMP)
    calls = async_mock_service(hass, "notify", "phone")
    notes = async_capture_events(hass, "freshairiq_notification")
    d = await _make(hass, freezer, data=_data(_flur_reference(_rooms())), options={**OPTIONS, **NOTIFY, "target_rh": 50.0, "min_duration_min": 3},
                    initial={"sensor.flur_ref_t": (19.0, TEMP), "sensor.flur_ref_h": (35.0, HUM),
                             "sensor.aussen_t": (5.0, TEMP), "sensor.aussen_h": (45.0, HUM)})
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(72.0, HUM))
    await d.step(60, binary_sensor__bad_fenster="on", sensor__bad_t=(21.0, TEMP), sensor__bad_h=(71.0, HUM))
    for _ in range(2):
        await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(70.0, HUM))
    room = d.room("bad")
    assert room["action"] == "Continue ventilating" and room["reference_kind"] == "reference"
    advice = room["mould_protection"]["advice"]
    assert (advice["code"], advice["reference"], advice["path"]) == ("air_out", "reference", "window")
    # the hallway turns humid (outdoor stays dry): close because the reference air no longer helps
    for _ in range(4):
        await d.step(60, sensor__flur_ref_t=(25.0, TEMP), sensor__flur_ref_h=(95.0, HUM), sensor__bad_t=(21.0, TEMP), sensor__bad_h=(70.0, HUM))
    room = d.room("bad")
    assert (room["action"], room["close_kind"]) == ("Close", "air_no_longer_helps"), (room["action"], room.get("reason"))
    assert room["delta_g_m3"] < -8.0
    closing = [e.data for e in notes if e.data["type"] == "close"]
    pushed = [c.data["message"] for c in calls if c.data["title"] in {n["title"] for n in closing}]
    assert closing and pushed
    texts = " ".join([*(room.get("recommendation_reasons") or []), *(n["message"] + " " + n["speech"] for n in closing), *pushed])
    if language == "de":
        assert "Die Referenzluft ist jetzt feuchter als die Raumluft" in texts and "Die Referenzluft trocknet den Raum nicht mehr" in texts
        assert "Außenluft" not in texts
    else:
        assert "The reference air is now more humid than the room air" in texts and "The reference air no longer dries the room" in texts
        assert "outdoor air" not in texts.lower()


async def test_humid_outdoor_air_as_the_real_reference_is_named_outdoor_air(hass, freezer, monkeypatch) -> None:
    _force_source(monkeypatch, False)
    hass.config.language = "de"
    calls = async_mock_service(hass, "notify", "phone")
    d = await _make(hass, freezer, options={**OPTIONS, **NOTIFY, "target_rh": 50.0, "min_duration_min": 3},
                    initial={"sensor.aussen_t": (5.0, TEMP), "sensor.aussen_h": (45.0, HUM)})
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(72.0, HUM))
    await d.step(60, binary_sensor__bad_fenster="on", sensor__bad_t=(21.0, TEMP), sensor__bad_h=(71.0, HUM))
    for _ in range(2):
        await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(70.0, HUM))
    for _ in range(4):
        await d.step(60, sensor__aussen_t=(25.0, TEMP), sensor__aussen_h=(95.0, HUM), sensor__bad_t=(21.0, TEMP), sensor__bad_h=(70.0, HUM),
                     weather__home=("cloudy", {"temperature": 25.0, "humidity": 95.0}))
    room = d.room("bad")
    assert (room["action"], room["close_kind"], room["reference_kind"]) == ("Close", "air_no_longer_helps", "outdoor")
    assert "Die Außenluft ist jetzt feuchter als die Raumluft" in " ".join(room.get("recommendation_reasons") or [])
    assert any("Die Außenluft trocknet den Raum nicht mehr" in c.data["message"] for c in calls)


async def test_the_house_keeps_to_drying_while_the_bedroom_cools(hass, freezer, monkeypatch) -> None:
    _force_source(monkeypatch, False)
    hass.config.language = "de"
    d = await _make(hass, freezer, options={**OPTIONS, "operating_profile": "summer_cooling"},
                    initial={"sensor.schlaf_t": (28.0, TEMP), "sensor.schlaf_h": (48.0, HUM), "sensor.aussen_t": (18.0, TEMP), "sensor.aussen_h": (55.0, HUM), "sensor.bad_t": (22.0, TEMP), "sensor.bad_h": (50.0, HUM),
                             "sensor.kueche_h": (50.0, HUM), "sensor.kueche_co2": (600, {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
                             "sensor.flur_h": (50.0, HUM), "sensor.buero_h": (50.0, HUM)})
    for _ in range(2):
        await d.step(60, sensor__schlaf_t=(28.0, TEMP), sensor__schlaf_h=(48.0, HUM),
                     weather__home=("sunny", {"temperature": 18.0, "humidity": 55.0}))
    room, iq = d.room("schlaf"), d.data["intelligent_recommendation"]
    assert room["house_aligned_action"] == "ventilate_for_cooling", (room["action"], room.get("reason"), iq.get("kind"))
    assert iq["kind"] == "okay" and iq["local_cooling_room_keys"] == ["schlaf"] and "schlaf" not in (iq.get("room_keys") or [])
    for text in (iq["instruction"], iq["decision_brain"]["action_line"], d.data["status_text"]):
        assert "Fenster geschlossen lassen" not in text and "Schlafzimmer: Lüften zum Kühlen möglich" in text


async def test_an_exhaust_fan_room_without_a_window_is_not_told_to_air_out_briefly(hass, freezer) -> None:
    hass.states.async_set(WALL, "11.0", TEMP)
    data = e119_data()
    data["rooms"][0]["wall_temperature_sensors"] = [WALL]
    d = await _make(hass, freezer, data=data, options=E119_OPTIONS, initial=E119_INIT)
    for _ in range(50):
        await d.step(30, **E119_STEADY)
    room = d.room("waschkuche")
    assert (room["action"], room["house_aligned_action"]) == ("Ventilate indirectly", "ventilate_indirectly"), room.get("reason")
    advice = room["mould_protection"]["advice"]
    assert advice["path"] == "fan" and advice["action"] == "ventilate_indirectly"


# 1.1.1 (F02, Tarag/Heinzel): a humidity rise that reaches Home Assistant as ordinary state events is recognised as an
# internal moisture source in the coordinator and in the room entity – no direct refresh, real listener and clock.
async def test_a_moisture_source_is_recognised_from_real_state_events(hass, freezer) -> None:
    async def minute() -> None:
        for _ in range(2):
            freezer.tick(timedelta(seconds=30))
            async_fire_time_changed(hass, dt_util.utcnow())
            await hass.async_block_till_done()

    _set_sources(hass, "wohnzimmer")
    entry = await _setup(hass, _entry())
    coordinator = entry.runtime_data
    action_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_wohnzimmer_action")
    for _ in range(6):
        await minute()
    assert coordinator.data["rooms"]["wohnzimmer"]["moisture_source_active"] is False
    humidity, seen = 60.0, []
    for _ in range(4):
        humidity += 1.5
        hass.states.async_set("sensor.wohnzimmer_humidity", str(humidity), {"unit_of_measurement": "%"})
        await hass.async_block_till_done()
        await minute()
        room = coordinator.data["rooms"]["wohnzimmer"]
        seen.append((room["moisture_source_active"], room["moisture_source_rate_ml_min"]))
    assert seen[0][0] is False and seen[-1][0] is True            # recognised on the rise, not before it
    assert [rate for _, rate in seen] == sorted(rate for _, rate in seen)
    payload = hass.states.get(action_id).attributes["freshairiq_room_payload"]
    assert payload["moisture_source_active"] is True
    assert payload["moisture_source_rate_ml_min"] == coordinator.data["rooms"]["wohnzimmer"]["moisture_source_rate_ml_min"]
    await _unload(hass, entry)
