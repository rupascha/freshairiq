"""R01 (0.26.7.2): an explicit temperature limit released by the room model survives the source/presentation layers.

Real coordinator, real model, real house decision and every overlay up to the published room payload and house
recommendation. Only the moisture-source detector is forced (monkeypatch) so a shower is "running" – the order's case:
bath cooled below the configured limit while the shower source is active.
"""
from __future__ import annotations

from datetime import datetime

import pytest

import custom_components.freshairiq.coordinator_room_model as crm
from custom_components.freshairiq.room_close_strategy import CONF_ROOM_AIRING_MIN_TEMP
from ha_tests.test_cov_coordinator_b import CO2, HUM, OPTIONS, TEMP, _cleanup_coordinators, _data, _make, _rooms, _with  # noqa: F401
from ha_tests.test_cov_coordinator_b import BERLIN, WINDOW, _forecast, _room  # noqa: E402


def _force_source(monkeypatch, active: bool):
    real = crm.update_moisture_source

    def forced(*args, **kwargs):
        out = dict(real(*args, **kwargs))
        if active:
            out.update({"active": True, "label": "Dusche", "confidence": 90, "source_rate_ml_min": 12.0})
        return out
    monkeypatch.setattr(crm, "update_moisture_source", forced)


async def _cold_bath(hass, freezer, monkeypatch, *, source: bool, options: dict, room_extra: dict | None = None, co2=None):
    _force_source(monkeypatch, source)
    rooms = _with(_rooms(), "bad", **(room_extra or {}))
    d = await _make(hass, freezer, data=_data(rooms), options={**OPTIONS, "target_rh": 58.0, "min_duration_min": 5, **options})
    await d.step(60)
    await d.step(60, binary_sensor__bad_fenster="on")
    # the bath cools down while the reference air stays clearly drier (moisture still leaves the room)
    for t in (20.0, 18.0, 16.5, 15.5, 14.9, 14.9):
        states = {"sensor__bad_t": (t, TEMP), "sensor__bad_h": (70.0, HUM)}
        if co2 is not None:
            states["sensor__kueche_co2"] = (co2, CO2)
        await d.step(60, **states)
    for _ in range(3):
        await d.step(60, sensor__bad_t=(14.9, TEMP), sensor__bad_h=(70.0, HUM))
    return d


def _final(d):
    room = d.room("bad")
    rec = d.data.get("intelligent_recommendation") or {}
    return room, rec


async def test_active_shower_does_not_hide_the_released_temperature_close(hass, freezer, monkeypatch) -> None:
    d = await _cold_bath(hass, freezer, monkeypatch, source=True, options={"airing_min_room_temp_c": 16.0})
    room, rec = _final(d)
    assert room["moisture_source_active"] is True and room["delta_g_m3"] > 0.4      # the shower runs, the air still dries
    assert room["close_recommended"] is True and room["close_kind"] == "temperature_limit"
    assert room["action"] == "Close", (room["action"], room.get("reason"))
    assert room.get("house_aligned_action") == "close"
    assert "16.0 °C" in " ".join(room.get("recommendation_reasons") or []) or "16.0 °C" in str(room.get("reason"))
    assert "bad" not in (rec.get("moisture_source_kept_open") or [])
    assert rec.get("kind") == "close" and "bad" in (rec.get("room_keys") or []), (rec.get("kind"), rec.get("room_keys"))   # R09
    assert d.data.get("close_reason_kind") == "temperature_limit"                                                         # R07
    assert not (rec.get("kind") == "continue" and "bad" in (rec.get("room_keys") or []) and rec.get("status") == "moisture_source_active")


async def test_room_own_temperature_limit_behaves_like_the_global_one(hass, freezer, monkeypatch) -> None:
    d = await _cold_bath(hass, freezer, monkeypatch, source=True, options={}, room_extra={CONF_ROOM_AIRING_MIN_TEMP: 16.0})
    room, _rec = _final(d)
    assert room["close_kind"] == "temperature_limit" and room["action"] == "Close"


async def test_no_source_with_limit_still_closes(hass, freezer, monkeypatch) -> None:
    d = await _cold_bath(hass, freezer, monkeypatch, source=False, options={"airing_min_room_temp_c": 16.0})
    room, _rec = _final(d)
    assert room["close_kind"] == "temperature_limit" and room["action"] == "Close"


async def test_source_without_limit_keeps_the_shower_open(hass, freezer, monkeypatch) -> None:
    d = await _cold_bath(hass, freezer, monkeypatch, source=True, options={"airing_min_room_temp_c": 0.0})
    room, rec = _final(d)
    assert room["action"] == "Continue ventilating" and room["close_recommended"] is False
    assert room.get("close_kind") is None
    assert room.get("house_aligned_action") in {"continue_ventilating", None}


async def test_r02_held_goal_close_keeps_its_true_reason_up_to_the_payload(hass, freezer, monkeypatch) -> None:
    """R02: goals reached (57 %, target 58) → close; humidity back at 60 % stays inside the 2 % hysteresis → still close,
    explained as held goal close, never as "reference air no longer removes moisture" (the air is clearly drier)."""
    from custom_components.freshairiq.room_close_strategy import CONF_ROOM_CLOSE_STRATEGY, STRATEGY_GOALS
    _force_source(monkeypatch, False)
    rooms = _with(_rooms(), "bad", **{CONF_ROOM_CLOSE_STRATEGY: STRATEGY_GOALS})
    d = await _make(hass, freezer, data=_data(rooms), options={**OPTIONS, "target_rh": 58.0, "min_duration_min": 5, "airing_min_room_temp_c": 0.0})
    await d.step(60)
    await d.step(60, binary_sensor__bad_fenster="on")
    for rh in (66.0, 63.0, 60.0, 58.0, 57.0, 57.0, 57.0):
        await d.step(60, sensor__bad_t=(20.0, TEMP), sensor__bad_h=(rh, HUM))
    reached = d.room("bad")
    assert reached["action"] == "Close" and reached["close_kind"] == "goals_reached", (reached["action"], reached.get("close_kind"))
    for _ in range(3):
        await d.step(60, sensor__bad_t=(20.0, TEMP), sensor__bad_h=(60.0, HUM))
    room = d.room("bad")
    text = " ".join(room.get("recommendation_reasons") or [])
    assert room["delta_g_m3"] > 0.4
    assert room["action"] == "Close" and room["close_kind"] == "goals_held", (room["action"], room.get("close_kind"), text)
    # the test instance runs in English (DE wording: tests/test_r01_r02_close_kind_026702.py)
    assert "until humidity rises above 60 % (now 60 %, target 58 %)" in text
    assert "hardly drier" not in text and "no longer removes moisture" not in text
    await d.step(60, sensor__bad_t=(20.0, TEMP), sensor__bad_h=(61.0, HUM))   # above target + hysteresis → released
    assert d.room("bad")["close_kind"] != "goals_held"


async def test_b3_stored_temperature_close_is_never_held_as_reached_goals(hass, freezer, monkeypatch) -> None:
    """B3 (0.26.7.1): goals mode + limit 16 °C; the bath cools below the limit (close: temperature_limit), the humidity
    goal 58 % is never reached; after warming up again the close is not presented as "goals reached"."""
    from custom_components.freshairiq.room_close_strategy import CONF_ROOM_CLOSE_STRATEGY, STRATEGY_GOALS
    _force_source(monkeypatch, False)
    rooms = _with(_rooms(), "bad", **{CONF_ROOM_CLOSE_STRATEGY: STRATEGY_GOALS})
    d = await _make(hass, freezer, data=_data(rooms), options={**OPTIONS, "target_rh": 58.0, "min_duration_min": 5, "airing_min_room_temp_c": 16.0})
    await d.step(60)
    await d.step(60, binary_sensor__bad_fenster="on")
    for t, rh in ((20.0, 65.0), (19.0, 63.0), (17.0, 61.0), (15.0, 59.0), (14.9, 59.0), (14.9, 59.0)):
        await d.step(60, sensor__bad_t=(t, TEMP), sensor__bad_h=(rh, HUM))
    cold = d.room("bad")
    assert cold["close_kind"] == "temperature_limit" and cold["action"] == "Close"
    assert d.coordinator.store.room("bad").get("close_notified_kind") == "temperature_limit"
    for _ in range(3):
        await d.step(60, sensor__bad_t=(17.0, TEMP), sensor__bad_h=(59.0, HUM))
    warm = d.room("bad")
    text = " ".join(warm.get("recommendation_reasons") or [])
    assert warm.get("close_kind") != "goals_held", (warm["action"], warm.get("close_kind"), text)
    assert "goals of this room were reached" not in text


async def test_an_active_source_lifts_the_repeat_cooldown_only_while_it_runs(hass, freezer, monkeypatch) -> None:
    """Heinzel (slow laundry): within the repeat cooldown an active source of this room lifts it; afterwards the rest counts."""
    state = {"on": False}
    real = crm.update_moisture_source

    def forced(*args, **kwargs):
        out = dict(real(*args, **kwargs))
        if state["on"]:
            out.update({"active": True, "label": "Wäsche trocknen", "confidence": 70, "source_rate_ml_min": 2.0})
        return out
    monkeypatch.setattr(crm, "update_moisture_source", forced)
    d = await _make(hass, freezer, options={**OPTIONS, "repeat_recommendation_cooldown_min": 120})
    await d.step(60)
    await d.step(60, binary_sensor__bad_fenster="on")
    for i in range(8):
        await d.step(60, sensor__bad_h=(round(75.0 - 1.5 * (i + 1), 1), HUM))
    await d.step(60, binary_sensor__bad_fenster="off")
    for _ in range(5):
        await d.step(60, sensor__bad_h=(63.0, HUM))
    room = d.room("bad")
    assert room["recently_ventilated"] is True and room["repeat_cooldown_override"] is False
    ended = d.mem("bad")["last_ventilation_ended_at"]
    state["on"] = True
    await d.step(60, sensor__bad_h=(63.0, HUM))
    room = d.room("bad")
    assert room["moisture_source_active"] is True and room["repeat_cooldown_override"] is True and room["recently_ventilated"] is False
    for other in ("flur", "kueche", "schlaf", "buero"):                     # this room only
        assert d.room(other)["repeat_cooldown_override"] is False or d.room(other)["moisture_source_active"]
    state["on"] = False
    await d.step(60, sensor__bad_h=(63.0, HUM))
    room = d.room("bad")
    assert room["moisture_source_active"] is False and room["recently_ventilated"] is True
    assert d.mem("bad")["last_ventilation_ended_at"] == ended                 # the real end of the last airing is kept
    assert d.entry.options["repeat_recommendation_cooldown_min"] == 120      # the configured duration as well


# Support diagnosis 01.12.: a CO2 warning asked to open a closed living room already at its own temperature limit while the
# reference air would cool it further; opened, the room was told to close again at once. The hold has to reach the final
# room, floor and house recommendation and every push; a second room with its own need stays selectable.
CO2_START = datetime(2026, 11, 30, 18, 0, tzinfo=BERLIN)
CO2_NOTIFY = {**OPTIONS, "co2_warn": 1000.0, "co2_critical": 1400.0, "min_duration_min": 5, "max_duration_min": 30,
              "notification_cooldown_min": 90, "notify_close": True, "notify_ventilate": True, "notify_cooling": True,
              "notification_scope": "room", "notifications_enabled": True}
CO2_LIMIT_TEXT = {"de": "Deine Temperaturgrenze beim Lüften ({0} °C) ist erreicht und die Referenzluft würde den Raum weiter abkühlen",
                  "en": "Your temperature limit while airing ({0} °C) is reached and the reference air would cool the room further"}
OPENING = {"ventilate", "house_ventilate"}


def _co2_rooms(limit=20.0, other="need"):
    living = _room("wohnzimmer", "Wohnzimmer", "ground_floor", temp=["sensor.wz_t"], hum=["sensor.wz_h"], contacts=["binary_sensor.wz_fenster"],
                   volume=60, co2="sensor.wz_co2", sort=0, extra={} if limit is None else {CONF_ROOM_AIRING_MIN_TEMP: limit})
    bath = _room("bad", "Badezimmer", "upper_floor", temp=["sensor.bad_t"], hum=["sensor.bad_h"], contacts=["binary_sensor.bad_fenster"],
                 dims=(3.0, 2.5, 2.5), sort=1)
    calm = _room("schlaf", "Schlafzimmer", "upper_floor", temp=["sensor.schlaf_t"], hum=["sensor.schlaf_h"], contacts=["binary_sensor.schlaf_fenster"],
                 volume=40, sort=2)
    return [living] + ([bath] if other == "need" else [calm] if other == "calm" else [])


def _co2_states(ref_t=1.66, co2=1024, t=17.9, rh=46.0):
    return {
        "weather.home": ("cloudy", {"temperature": ref_t, "humidity": 85.0, "wind_speed": 8.0, "wind_bearing": 250,
                                    "forecast": _forecast(CO2_START, temp=ref_t, hum=85.0)}),
        "sensor.aussen_t": (ref_t, TEMP), "sensor.aussen_h": (85.0, HUM),
        "sensor.wz_t": (t, TEMP), "sensor.wz_h": (rh, HUM), "sensor.wz_co2": (co2, CO2),
        "sensor.bad_t": (21.0, TEMP), "sensor.bad_h": (79.0, HUM), "sensor.schlaf_t": (20.5, TEMP), "sensor.schlaf_h": (45.0, HUM),
        "binary_sensor.wz_fenster": ("off", WINDOW), "binary_sensor.bad_fenster": ("off", WINDOW), "binary_sensor.schlaf_fenster": ("off", WINDOW),
    }


async def _co2_house(hass, freezer, *, language="en", limit=20.0, other=None, options=None, initial=None, cycles=3):
    hass.config.language = language
    events: list = []
    hass.bus.async_listen("freshairiq_notification", lambda event: events.append(dict(event.data)))
    d = await _make(hass, freezer, start=CO2_START, data=_data(_co2_rooms(limit, other)), options={**CO2_NOTIFY, **(options or {})},
                    initial={**_co2_states(), **(initial or {})})
    for _ in range(cycles):
        await d.step(60)
    return d, events


def _opening_pushes(events, key="wohnzimmer"):
    return [e for e in events if e.get("type") in OPENING and (e.get("room_key") == key or key in (e.get("room_keys") or []))]


def _co2_goal(room):
    return next(g for g in (room.get("goal_state") or {}).get("goals", []) if g.get("id") == "co2")


@pytest.mark.parametrize("other", [None, "calm", "need"])
@pytest.mark.parametrize("language", ["de", "en"])
async def test_co2_warning_waits_in_a_closed_room_at_its_temperature_limit(hass, freezer, language, other) -> None:
    """17.9 °C, 46 %, 1024 ppm (warning 1000, critical 1400), reference air 1.66 °C, room limit 20 °C, window confirmed closed:
    "wait" with the temperature reason up to the final room, floor and house recommendation and no opening push for the
    room – alone, next to a calm room and next to a room with its own need (that one stays selectable)."""
    d, events = await _co2_house(hass, freezer, language=language, other=other)
    room, rec = d.room("wohnzimmer"), d.data.get("intelligent_recommendation") or {}
    reasons = room.get("recommendation_reasons") or []
    assert room["action"] == "Wait" and room.get("house_aligned_action") == "wait", (room["action"], room.get("reason"))
    assert room["ventilation_candidate"] is False and room["co2_airing"] is True
    assert CO2_LIMIT_TEXT[language].format("20.0") in reasons[-1] and CO2_LIMIT_TEXT[language].format("20.0") in str(room.get("reason"))
    assert "1024 ppm" in reasons[0] and len(reasons) == 2
    goal = _co2_goal(room)                                    # value, warning and goal stay visible – just not now
    assert room["co2"] == 1024 and goal["active"] and not goal["reached"] and goal["achievable_now"] is False
    assert d.mem("wohnzimmer")["co2_airing_last"] is True and d.mem("wohnzimmer")["session_active"] is False
    assert "wohnzimmer" not in (rec.get("room_keys") or []) and rec.get("recommendation_floor") != "ground_floor"
    assert d.data.get("floor_ventilation_floor") != "ground_floor"
    assert not _opening_pushes(events), events
    if other == "need":
        assert d.room("bad")["action"] == "Ventilate" and rec.get("kind") == "ventilate" and rec.get("room_keys") == ["bad"]
        assert rec.get("recommendation_floor") == "upper_floor" and _opening_pushes(events, "bad")
    else:
        # the main recommendation names the real reason: the temperature limit, not a humidity difference
        reasons = rec.get("reasons") or []
        assert rec.get("kind") == "wait" and rec.get("status") == "wait" and not rec.get("room_keys")
        assert any(CO2_LIMIT_TEXT[language].format("20.0") in reason for reason in reasons), reasons
        assert not any(("Feuchteunterschied" if language == "de" else "humidity difference") in reason for reason in reasons), reasons
        assert CO2_LIMIT_TEXT[language].format("20.0") in _co2_goal(room)["temperature_hold_reason"]


async def test_co2_hold_opened_by_hand_keeps_the_co2_session_and_the_temperature_close(hass, freezer) -> None:
    d, events = await _co2_house(hass, freezer)
    await d.step(60, binary_sensor__wz_fenster="on")
    assert d.mem("wohnzimmer")["session_active"] is True and d.mem("wohnzimmer")["session_co2_only"] is True
    assert d.room("wohnzimmer")["action"] == "Continue ventilating"
    for i in range(3):
        await d.step(60, sensor__wz_t=(round(17.6 - 0.3 * i, 2), TEMP), sensor__wz_co2=(964 - 60 * i, CO2), sensor__wz_h=(round(45.5 - 0.5 * i, 1), HUM))
        assert d.room("wohnzimmer")["action"] == "Close" and d.room("wohnzimmer")["close_kind"] == "temperature_limit"
        assert "temperature_hold_reason" not in _co2_goal(d.room("wohnzimmer"))
    assert [e for e in events if e.get("type") == "close" and e.get("room_key") == "wohnzimmer"]
    assert not _opening_pushes(events)


@pytest.mark.parametrize("lost", ["unavailable", "unknown"])
async def test_co2_hold_needs_a_known_closed_contact_and_returns_with_it(hass, freezer, lost) -> None:
    d, events = await _co2_house(hass, freezer)
    assert d.room("wohnzimmer")["action"] == "Wait"
    await d.step(60, binary_sensor__wz_fenster=lost)          # not confirmed closed: no hold, the CO2 advice as before
    room = d.room("wohnzimmer")
    assert room["action"] == "Ventilate" and room["ventilation_candidate"] is True and _co2_goal(room)["achievable_now"] is True
    assert "temperature_hold_reason" not in _co2_goal(room)
    await d.step(60, binary_sensor__wz_fenster="off")
    await d.step(60)
    room = d.room("wohnzimmer")
    assert room["action"] == "Wait" and room["ventilation_candidate"] is False and _co2_goal(room)["achievable_now"] is False


@pytest.mark.parametrize(("initial", "options"), [
    ({"sensor.wz_co2": (1450, CO2)}, {}),                                                               # critical CO2
    ({"sensor.wz_h": (70.0, HUM)}, {"mould_warn_surface_rh": 60.0, "mould_critical_surface_rh": 65.0}),  # critical surface humidity
    ({"sensor.wz_h": (72.0, HUM)}, {}),                                                                 # humidity airing
    ({"sensor.aussen_t": (18.0, TEMP), "sensor.aussen_h": (55.0, HUM), "sensor.wz_t": (26.0, TEMP), "sensor.wz_h": (50.0, HUM)},
     {"operating_profile": "summer_cooling"}),                                                          # cooling
    ({"sensor.aussen_t": (19.0, TEMP)}, {}),                                                            # warmer reference air
], ids=["critical_co2", "critical_surface", "humidity", "cooling", "warmer_reference"])
async def test_co2_hold_leaves_every_other_reason_to_open_as_it_was(hass, freezer, initial, options) -> None:
    d, events = await _co2_house(hass, freezer, initial=initial, options=options)
    room = d.room("wohnzimmer")
    assert room["action"] == "Ventilate", (room["action"], room.get("reason"))
    assert "temperature_hold_reason" not in _co2_goal(room)
    assert "wohnzimmer" in ((d.data.get("intelligent_recommendation") or {}).get("room_keys") or [])
    assert _opening_pushes(events)


@pytest.mark.parametrize(("limit", "house", "temperature", "held"), [
    (None, 18.0, 17.9, "18.0"),   # room field empty: the home default applies
    (0.0, 18.0, 17.9, None),      # 0 in the room: no limit for this room
    (None, None, 17.9, None),     # no home default stored: 0 = none
    (20.0, 18.0, 19.0, "20.0"),   # a room value overrides the home default for this room only
], ids=["empty_takes_home", "zero_disables", "no_home_default", "room_overrides"])
async def test_co2_hold_follows_the_effective_limit(hass, freezer, limit, house, temperature, held) -> None:
    options = {} if house is None else {"airing_min_room_temp_c": house}
    d, events = await _co2_house(hass, freezer, limit=limit, options=options, initial={"sensor.wz_t": (temperature, TEMP)})
    room = d.room("wohnzimmer")
    if held:
        assert room["action"] == "Wait" and CO2_LIMIT_TEXT["en"].format(held) in str(room.get("reason")) and not _opening_pushes(events)
    else:
        assert room["action"] == "Ventilate" and room["ventilation_candidate"] is True and _opening_pushes(events)
