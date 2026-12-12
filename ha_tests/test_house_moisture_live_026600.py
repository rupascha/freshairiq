"""0.26.6.0 (order 9): the house map's "removable now" has the very basis of the FreshAirIQ dashboard card.

Both cards take the value from the live channel's ``potential_total_ml`` (while airing ``live_balance_ml``) and the
time from ``recommended_duration_min`` / ``remaining_duration_min`` – through one shared function in the card
(``removableNow``). This checks that the live channel carries exactly the coordinator's values for that basis.
Real Home Assistant, websocket subscription.
"""
from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from ha_tests.test_recorder_load_026503 import _entry, _set_sources, _setup

KEYS = ("potential_total_ml", "live_balance_ml", "recommended_duration_min", "remaining_duration_min", "prognosis_confidence")


async def test_the_live_channel_carries_the_basis_of_removable_now(hass, hass_ws_client) -> None:
    _set_sources(hass, "wohnzimmer")
    entry = await _setup(hass, _entry())
    coordinator = entry.runtime_data
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "freshairiq/dashboard/subscribe"})
    assert (await client.receive_json())["success"] is True
    event = (await client.receive_json())["event"]
    assert {k: event[k] for k in KEYS} == {k: coordinator.data[k] for k in KEYS}
    assert "theoretical_potential_total_ml" not in event       # no second, differing "removable" value


# 1.1.1 (F02): readings that reach Home Assistant during a running airing reach the live balance – through the real
# state listener, the coalesced refresh and the live channel, no direct refresh. Steps stay below the websocket
# heartbeat of the test server.
async def _tick(hass, freezer, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def _reading(hass, freezer, humidity: str, temperature: str) -> None:
    hass.states.async_set("sensor.wohnzimmer_humidity", humidity, {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.wohnzimmer_temperature", temperature, {"unit_of_measurement": "°C"})
    await hass.async_block_till_done()
    await _tick(hass, freezer, 1)


async def _event_with(client, humidity) -> dict:
    # every data change is pushed; the push of the current data is the last one with that humidity
    while True:
        event = (await client.receive_json())["event"]
        if event["rooms"]["wohnzimmer"].get("humidity") == humidity:
            return event


async def _subscribed(hass_ws_client, hass):
    # a subscriber that is read at once; an idle test client would be closed by the server's heartbeat
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "freshairiq/dashboard/subscribe"})
    assert (await client.receive_json())["success"] is True
    await client.receive_json()
    return client


async def _airing(hass, freezer):
    _set_sources(hass, "wohnzimmer")
    hass.states.async_set("sensor.wohnzimmer_humidity", "72", {"unit_of_measurement": "%"})
    entry = await _setup(hass, _entry())
    hass.states.async_set("binary_sensor.wohnzimmer_window", "on")
    await hass.async_block_till_done()
    for _ in range(5):
        await _tick(hass, freezer, 11)
    return entry, entry.runtime_data


async def test_new_readings_during_airing_reach_the_live_balance_and_the_live_channel(hass, freezer, hass_ws_client) -> None:
    entry, coordinator = await _airing(hass, freezer)
    balances = []
    for humidity, temperature in (("70", "20.6"), ("67", "20.2"), ("64", "19.9")):
        client = await _subscribed(hass_ws_client, hass)
        await _reading(hass, freezer, humidity, temperature)
        room = coordinator.data["rooms"]["wohnzimmer"]
        assert room["active"] is True and room["data_quality"] == "ok"
        assert room["humidity"] == float(humidity)
        event = await _event_with(client, float(humidity))
        assert event["live_balance_ml"] == coordinator.data["live_balance_ml"] == room["result_ml"]
        balances.append(event["live_balance_ml"])
        for _ in range(5):
            await _tick(hass, freezer, 11)
    assert 0 < balances[0] < balances[1] < balances[2]
    state = hass.states.get("sensor.freshairiq_live_moisture_balance")
    assert state is not None and float(state.state) == coordinator.data["live_balance_ml"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_fast_readings_end_on_the_last_value_in_one_refresh(hass, freezer, hass_ws_client) -> None:
    entry, coordinator = await _airing(hass, freezer)
    client = await _subscribed(hass_ws_client, hass)
    for humidity in ("71", "69", "68", "66"):
        hass.states.async_set("sensor.wohnzimmer_humidity", humidity, {"unit_of_measurement": "%"})
    await hass.async_block_till_done()
    await _tick(hass, freezer, 1)
    assert coordinator.data["rooms"]["wohnzimmer"]["humidity"] == 66.0
    event = await _event_with(client, 66.0)
    assert event["live_balance_ml"] == coordinator.data["live_balance_ml"] > 0
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_sensor_dropout_during_airing_is_no_house_result_of_zero(hass, freezer, hass_ws_client) -> None:
    entry, coordinator = await _airing(hass, freezer)
    await _reading(hass, freezer, "67", "20.2")
    measured = coordinator.data["live_balance_ml"]
    assert measured > 0
    for _ in range(5):
        await _tick(hass, freezer, 11)
    hass.states.async_set("sensor.wohnzimmer_humidity", "unavailable")
    await hass.async_block_till_done()
    for _ in range(6):
        await _tick(hass, freezer, 11)
    room = coordinator.data["rooms"]["wohnzimmer"]
    assert room["active"] is True and room["data_quality"] != "ok"
    # the house keeps the measured balance of its room; before 1.1.1 it fell to 0 ml while the window was open
    assert coordinator.data["live_balance_ml"] == room["result_ml"] == measured
    client = await _subscribed(hass_ws_client, hass)
    await _reading(hass, freezer, "63", "19.5")
    assert coordinator.data["rooms"]["wohnzimmer"]["data_quality"] == "ok"
    event = await _event_with(client, 63.0)
    assert event["live_balance_ml"] == coordinator.data["live_balance_ml"] > measured
    assert await hass.config_entries.async_unload(entry.entry_id)
