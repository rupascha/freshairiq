"""K02 (0.26.7.1): the real coordinator applies a room's chosen close strategy; other rooms are unchanged.

Bath 23.4 °C, outdoor 9 °C / 82 % (clearly drier). With "close once the goals are reached" the bath is asked to close
once its humidity is at or below ``target_rh`` on fresh readings – since IQ2 (0.26.7.1) that is the default; a room
that chose "keep_drying" keeps airing while the air dries.
"""
from __future__ import annotations

import pytest

from custom_components.freshairiq.room_close_strategy import CONF_ROOM_CLOSE_STRATEGY
from ha_tests.test_cov_coordinator_b import HUM, OPTIONS, TEMP, _cleanup_coordinators, _data, _make, _rooms, _with  # noqa: F401
from ha_tests.test_r01_source_vs_temperature_limit_026702 import _cold_bath

WALL = "sensor.bad_wand"


async def _airing(hass, freezer, strategy: str | None, wall: str | None = None):
    rooms = _rooms() if strategy is None else _with(_rooms(), "bad", **{CONF_ROOM_CLOSE_STRATEGY: strategy})
    if wall is not None:   # 1.0.1 (#37): an active wall sensor of the bath
        hass.states.async_set(WALL, wall, TEMP)
        rooms = _with(rooms, "bad", wall_temperature_sensors=[WALL])
    d = await _make(hass, freezer, data=_data(rooms), options={**OPTIONS, "target_rh": 58.0, "min_duration_min": 3})
    for _ in range(2):
        await d.step(60)
    await d.step(60, binary_sensor__bad_fenster="on")
    seen = []
    for rh in (75.0, 70.0, 65.0, 61.0, 58.5, 57.5, 56.5, 56.0):
        await d.step(60, sensor__bad_h=(rh, HUM))
        room = d.room("bad")
        seen.append((rh, room["action"], room["close_recommended"]))
    return d, seen


async def test_goal_strategy_closes_once_the_humidity_goal_is_reached(hass, freezer) -> None:
    d, seen = await _airing(hass, freezer, "goals_reached")
    assert all(not close for rh, _action, close in seen if rh > 58.0), seen      # never before the goal
    assert any(close for rh, _action, close in seen if rh <= 58.0), seen
    last = d.room("bad")
    assert last["close_recommended"] and "goals" in str(last["reason"]).lower() + " ".join(last.get("recommendation_reasons") or []).lower()


async def test_keep_drying_room_keeps_airing_while_the_air_still_dries(hass, freezer) -> None:
    # Testvermerk 0.26.7.1 (IQ2, owner decision of 15.11.2026): this was the default; the F11 behaviour it protects
    # is now the explicit room choice "keep_drying".
    _d, seen = await _airing(hass, freezer, "keep_drying")
    assert all(not close for _rh, _action, close in seen), seen


async def test_default_room_closes_once_the_humidity_goal_is_reached(hass, freezer) -> None:
    """IQ2 default (nothing chosen): the same behaviour as the explicit goal strategy – also for a stored former default."""
    for stored in (None, "continue_while_drying"):
        d, seen = await _airing(hass, freezer, stored)
        assert all(not close for rh, _action, close in seen if rh > 58.0), (stored, seen)
        assert all(close and action == "Close" for rh, action, close in seen if rh <= 58.0), (stored, seen)
        assert d.room("bad")["close_kind"] in {"goals_reached", "goals_held"}


# ---- 1.0.1 (#37): an active wall sensor never changes the ventilation decision (reference: the decision before #37) ----


def _decisions(seen):
    return [(rh, action, close) for rh, action, close in seen]


async def test_goal_close_at_56_percent_is_the_same_with_an_active_wall_sensor(hass, freezer) -> None:
    _d, without = await _airing(hass, freezer, "goals_reached")
    d, with_wall = await _airing(hass, freezer, "goals_reached", wall="14.0")
    assert _decisions(with_wall) == _decisions(without)
    assert with_wall[-1] == (56.0, "Close", True)
    room = d.room("bad")
    assert room["mould_protection"]["source"] == "wall_sensor" and room["surface_rh"] != round(room["mould_protection"]["surface_rh"])
    assert room["mould_protection"]["advice"]["action"] == room["house_aligned_action"] == "close"


@pytest.mark.parametrize("wall", [None, "12.0"])
async def test_the_minimum_temperature_of_the_room_air_closes_with_and_without_a_wall_sensor(hass, freezer, monkeypatch, wall) -> None:
    extra = {}
    if wall is not None:
        hass.states.async_set(WALL, wall, TEMP)
        extra = {"wall_temperature_sensors": [WALL]}
    d = await _cold_bath(hass, freezer, monkeypatch, source=False, options={"airing_min_room_temp_c": 16.0}, room_extra=extra)
    room = d.room("bad")
    assert (room["temperature"], room["close_kind"], room["action"], room["house_aligned_action"]) == (14.9, "temperature_limit", "Close", "close")
    advice = room["mould_protection"]["advice"]
    if wall is None:
        assert room["mould_protection"]["source"] == "internal_estimate"
    else:   # the cold wall stays at risk: no airing advice against the close, the reason and the remedy instead
        assert (room["mould_protection"]["source"], advice["code"], advice["hold"], advice["extra"]) == ("wall_sensor", "warm", "temperature_limit", ["dehumidify"])


@pytest.mark.parametrize("wall", [None, "14.0"])
async def test_a_cold_wall_alone_neither_blocks_the_airing_start_nor_closes(hass, freezer, wall) -> None:
    rooms = _rooms()
    if wall is not None:
        hass.states.async_set(WALL, wall, TEMP)
        rooms = _with(rooms, "bad", wall_temperature_sensors=[WALL])
    d = await _make(hass, freezer, data=_data(rooms), options={**OPTIONS, "target_rh": 58.0, "min_duration_min": 3, "airing_min_room_temp_c": 16.0})
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(75.0, HUM))
    start = d.room("bad")
    assert start["action"] == "Ventilate", (start["action"], start.get("reason"))
    await d.step(60, binary_sensor__bad_fenster="on")
    for rh in (73.0, 71.0, 69.0):
        await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(rh, HUM))
        assert d.room("bad")["action"] != "Close"


@pytest.mark.parametrize("wall", [None, "14.0"])
async def test_fine_dust_above_the_limit_keeps_do_not_ventilate_with_a_wall_sensor(hass, freezer, wall) -> None:
    rooms = _rooms()
    if wall is not None:
        hass.states.async_set(WALL, wall, TEMP)
        rooms = _with(rooms, "bad", wall_temperature_sensors=[WALL])
    data = {**_data(rooms), "outdoor_pm25_entity": "sensor.aussen_pm25"}
    d = await _make(hass, freezer, data=data, options={**OPTIONS, "outdoor_pm25_enabled": True, "outdoor_pm25_max": 35, "mould_critical_surface_rh": 95.0},
                    initial={"sensor.aussen_pm25": ("80", {"device_class": "pm25", "unit_of_measurement": "µg/m³"})})
    await d.step(60, sensor__bad_t=(21.0, TEMP), sensor__bad_h=(75.0, HUM))
    room = d.room("bad")
    assert (room["action"], room["house_aligned_action"]) == ("Do not ventilate", "do_not_ventilate"), room.get("reason")
    if wall is not None:
        advice = room["mould_protection"]["advice"]
        assert advice["code"] != "air_out" and advice["hold"] == "outdoor_blocked" and advice["airing_blocked"] is True
