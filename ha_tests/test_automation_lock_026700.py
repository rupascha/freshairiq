"""0.26.7.0 (owner request): optional global automation lock (e.g. input_boolean.urlaub).

Real controller, Home Assistant states and recorded service calls; the status entity and the options page.
"""
from __future__ import annotations

from datetime import timedelta
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.freshairiq.actuator_controller import ActuatorController
from custom_components.freshairiq.binary_sensor import AutomationLockSensor
from custom_components.freshairiq.const import DOMAIN
from custom_components.freshairiq.fan_automation import room_fan_automation
from ha_tests.test_audit_026504c import PRIVATE, SHARED, _room, _services

LOCK = "input_boolean.urlaub"


async def _controller(hass, rooms, options=None):
    entry = MockConfigEntry(domain=DOMAIN, entry_id="lock", data={"rooms": rooms, "levels": ["EG"]},
                            options={"automation_lock_entity": LOCK} if options is None else options)
    entry.add_to_hass(hass)
    coordinator = SimpleNamespace(data={"rooms": {}}, options={}, async_add_listener=lambda cb: (lambda: None))
    controller = ActuatorController(hass, coordinator, entry)
    await controller.async_start()
    return entry, coordinator, controller


async def _cycle(hass, coordinator, controller, **sources: bool) -> None:
    coordinator.data = {"rooms": {key: {"moisture_source_active": active} for key, active in sources.items()}}
    await controller._async_evaluate(fans=True)
    await hass.async_block_till_done()


async def test_no_new_action_while_locked_own_fan_ends_once_nothing_is_queued(hass) -> None:
    log = _services(hass)
    for fan in (SHARED, PRIVATE):
        hass.states.async_set(fan, "off")
    hass.states.async_set(LOCK, "off")
    _entry, coordinator, controller = await _controller(hass, [_room("bad", [SHARED]), _room("kueche", [PRIVATE])])
    await _cycle(hass, coordinator, controller, bad=True)
    assert log == [("turn_on", [SHARED])] and controller.fan_snapshot("bad")["owned"]
    # holidays: FreshAirIQ ends the airing it started itself – once – and starts nothing new
    hass.states.async_set(LOCK, "on")
    await hass.async_block_till_done()
    assert log[-1] == ("turn_off", [SHARED])
    snap = controller.fan_snapshot("bad")
    assert snap["automation_lock"] and not snap["owned"] and snap["reason"] == "automation_lock"
    assert any(row["reason"] == "automation_lock" for row in controller.fan_trace())
    for _ in range(3):
        await _cycle(hass, coordinator, controller, bad=True, kueche=True)   # demand everywhere: still nothing
    assert log == [("turn_on", [SHARED]), ("turn_off", [SHARED])]
    assert controller.fan_snapshot("bad")["command_state"] == "confirmed"
    # the lock ends: the situation at that moment decides (here: only the kitchen needs its fan) – no command of the
    # locked time is caught up, the bath's earlier demand is not repeated
    coordinator.data = {"rooms": {"bad": {"moisture_source_active": False}, "kueche": {"moisture_source_active": True}}}
    hass.states.async_set(LOCK, "off")
    await hass.async_block_till_done()
    assert log == [("turn_on", [SHARED]), ("turn_off", [SHARED]), ("turn_on", [PRIVATE])]
    await _cycle(hass, coordinator, controller, bad=False, kueche=True)
    assert log == [("turn_on", [SHARED]), ("turn_off", [SHARED]), ("turn_on", [PRIVATE])]
    await controller.async_stop()


async def test_a_fan_freshairiq_does_not_own_is_never_touched_and_covers_stay(hass) -> None:
    log = _services(hass)
    hass.states.async_set(SHARED, "on")   # switched on by hand
    hass.states.async_set(LOCK, "on")
    _entry, coordinator, controller = await _controller(hass, [_room("bad", [SHARED])])
    controller._async_covers = AsyncMock(return_value=False)
    # plus a room with covers only (no fan control): nothing to end there either
    controller._rooms = [{**controller._rooms[0], "covers": ["cover.bad"]}, {"key": "flur", "exhaust_fan_control": "off", "covers": ["cover.flur"]}]
    await _cycle(hass, coordinator, controller, bad=True)
    await controller._async_evaluate(fans=False)   # a contact changed
    assert log == [] and hass.states.get(SHARED).state == "on"
    controller._async_covers.assert_not_awaited()
    await controller.async_stop()


async def test_a_switch_off_that_does_not_arrive_is_followed_to_its_result(hass, freezer) -> None:
    log = _services(hass, report=False)   # the fan never reports off
    hass.states.async_set(SHARED, "off")
    hass.states.async_set(LOCK, "off")
    _entry, coordinator, controller = await _controller(hass, [_room("bad", [SHARED])])
    await _cycle(hass, coordinator, controller, bad=True)
    hass.states.async_set(SHARED, "on")
    hass.states.async_set(LOCK, "on")
    await hass.async_block_till_done()
    assert log[-1] == ("turn_off", [SHARED]) and controller.fan_snapshot("bad")["command_state"] == "pending"
    room = {"configured_actuators": {"exhaust_fan_control": "moisture_source", "exhaust_fan": [SHARED], "mechanical_exhaust_active": True}}
    assert room_fan_automation(room, controller.fan_snapshot("bad"))["state"] == "stopping"
    freezer.tick(600)
    await _cycle(hass, coordinator, controller, bad=True)
    assert controller.fan_snapshot("bad")["command_state"] == "failed"
    assert room_fan_automation(room, controller.fan_snapshot("bad"))["state"] == "failed"
    await controller.async_stop()


@pytest.mark.parametrize("reload", [False, True], ids=["running", "reloaded"])
@pytest.mark.parametrize("case", ["start_pending", "unavailable"])
async def test_an_own_fan_not_reported_on_when_the_lock_starts_is_switched_off_once_it_reports_on(hass, freezer, case, reload) -> None:
    """Hotfix 01.12.: FreshAirIQ's start is not reported yet, or its running fan is unavailable, when the lock starts.

    The fan reports on later: it is switched off then, and the stop is confirmed only by its off report – also after
    a reload in between. The kitchen fan, switched on by hand, stays under the user's control.
    """
    log = _services(hass, report=False)   # every state below is reported by the test itself
    for fan in (SHARED, PRIVATE):
        hass.states.async_set(fan, "off")
    hass.states.async_set(LOCK, "off")
    entry, coordinator, controller = await _controller(hass, [_room("bad", [SHARED]), _room("kueche", [PRIVATE])])
    await _cycle(hass, coordinator, controller, bad=True)
    assert log == [("turn_on", [SHARED])]
    hass.states.async_set(PRIVATE, "on")   # by hand
    if case == "unavailable":
        hass.states.async_set(SHARED, "on")
        await _cycle(hass, coordinator, controller, bad=True)
        assert controller.fan_snapshot("bad")["command_state"] == "confirmed"
        hass.states.async_set(SHARED, "unavailable")
        hass.states.async_set(PRIVATE, "unavailable")
    hass.states.async_set(LOCK, "on")
    await hass.async_block_till_done()
    snap = controller.fan_snapshot("bad")
    assert log == [("turn_on", [SHARED])] and not snap["owned"] and snap["reason"] == "automation_lock" and snap["command_state"] == "pending"
    if case == "start_pending":
        freezer.tick(10)
        await _cycle(hass, coordinator, controller, bad=True, kueche=True)   # an off read before the start was reported
        assert controller.fan_snapshot("bad")["command_state"] == "pending"
    if reload:
        await controller.async_stop()
        controller = ActuatorController(hass, coordinator, entry)
        await controller.async_start()
        await hass.async_block_till_done()
        assert controller.fan_snapshot("bad")["command_state"] == "pending"
    hass.states.async_set(SHARED, "on")
    if case == "unavailable":
        hass.states.async_set(PRIVATE, "on")
    await _cycle(hass, coordinator, controller, bad=True, kueche=True)
    assert log == [("turn_on", [SHARED]), ("turn_off", [SHARED])]
    await _cycle(hass, coordinator, controller, bad=True, kueche=True)
    assert controller.fan_snapshot("bad")["command_state"] == "pending"   # sent, not reported yet
    hass.states.async_set(SHARED, "off")
    await _cycle(hass, coordinator, controller, bad=True, kueche=True)
    assert controller.fan_snapshot("bad")["command_state"] == "confirmed"
    for _ in range(2):
        await _cycle(hass, coordinator, controller, bad=True, kueche=True)
    assert log == [("turn_on", [SHARED]), ("turn_off", [SHARED])]
    assert hass.states.get(PRIVATE).state == "on" and not controller.fan_snapshot("kueche")["owned"]
    await controller.async_stop()


async def test_an_unavailable_or_missing_lock_does_not_lock(hass) -> None:
    log = _services(hass)
    hass.states.async_set(SHARED, "off")
    _entry, coordinator, controller = await _controller(hass, [_room("bad", [SHARED])])
    lock = controller.automation_lock()
    assert {k: lock[k] for k in ("configured", "entity_id", "active", "source_state")} == {"configured": True, "entity_id": LOCK, "active": False, "source_state": "missing"}
    hass.states.async_set(LOCK, "unavailable")
    await _cycle(hass, coordinator, controller, bad=True)
    assert log == [("turn_on", [SHARED])]
    await controller.async_stop()
    _entry2, _c2, free = await _controller(hass, [], options={})
    assert free.automation_lock()["configured"] is False and free.automation_lock()["active"] is False


async def test_status_entity_follows_the_lock_for_other_automations(hass) -> None:
    hass.states.async_set(LOCK, "off")
    entry = MockConfigEntry(domain=DOMAIN, entry_id="lock-status", data={"rooms": []}, options={"automation_lock_entity": LOCK})
    entry.add_to_hass(hass)
    coordinator = SimpleNamespace(data={"rooms": {}}, last_update_success=True, async_add_listener=lambda cb, ctx=None: (lambda: None))
    sensor = AutomationLockSensor(coordinator, entry)
    sensor.hass = hass
    sensor.entity_id = "binary_sensor.freshairiq_automation_lock"
    sensor.async_write_ha_state = lambda: written.append(sensor.is_on)
    written: list = []
    await sensor.async_added_to_hass()
    assert sensor.entity_registry_enabled_default is True and sensor.is_on is False
    hass.states.async_set(LOCK, "on")
    await hass.async_block_till_done()
    assert written == [True] and sensor.is_on is True
    attrs = sensor.extra_state_attributes
    assert attrs["lock_entity"] == LOCK and attrs["lock_entity_state"] == "on" and attrs["configured"] is True
    assert attrs["freshairiq_entity_key"] == "automation_lock"
    plain = MockConfigEntry(domain=DOMAIN, entry_id="no-lock", data={"rooms": []}, options={})
    plain.add_to_hass(hass)
    off = AutomationLockSensor(coordinator, plain)
    off.hass = hass
    await off.async_added_to_hass()
    assert off.entity_registry_enabled_default is False and off.is_on is False and off.extra_state_attributes["lock_entity"] is None


async def test_the_options_page_sets_and_clears_the_lock(hass) -> None:
    from homeassistant.data_entry_flow import FlowResultType
    from ha_tests.test_cov_options_flow import _entry as _opt_entry, _open, _room as _opt_room, _submit

    hass.states.async_set(LOCK, "off")
    entry = _opt_entry(rooms=[_opt_room()])
    entry.add_to_hass(hass)
    result = await _open(hass, entry, "notification_energy_settings", "automation_lock")
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "automation_lock"
    result = await _submit(hass, result, {"automation_lock_entity": [LOCK, "switch.party", LOCK]})
    assert result["step_id"] == "notification_energy_settings"
    result = await _open(hass, entry, "finish")
    assert entry.options["automation_lock_entity"] == [LOCK, "switch.party"]  # unique list
    assert entry.options["automation_lock_pauses_notifications"] is False   # default off
    # shown again with the stored entities, then cleared: the lock is gone (not kept from before)
    result = await _open(hass, entry, "notification_energy_settings", "automation_lock")
    key = next(k for k in result["data_schema"].schema if str(k) == "automation_lock_entity")
    assert key.description == {"suggested_value": [LOCK, "switch.party"]}
    assert result["data_schema"].schema[key].config["multiple"] is True
    result = await _submit(hass, result, {})
    result = await _open(hass, entry, "finish")
    assert entry.options["automation_lock_entity"] is None
    # a single entity stored by 0.26.7.0–0.26.7.2 is read and preselected
    hass.config_entries.async_update_entry(entry, options={**entry.options, "automation_lock_entity": LOCK})
    result = await _open(hass, entry, "notification_energy_settings", "automation_lock")
    key = next(k for k in result["data_schema"].schema if str(k) == "automation_lock_entity")
    assert key.description == {"suggested_value": [LOCK]}


async def test_several_sources_lock_while_one_is_active(hass) -> None:
    log = _services(hass)
    hass.states.async_set(SHARED, "off")
    for entity in (LOCK, "switch.party"):
        hass.states.async_set(entity, "off")
    _entry, coordinator, controller = await _controller(hass, [_room("bad", [SHARED])], options={"automation_lock_entity": [LOCK, "switch.party"]})
    await _cycle(hass, coordinator, controller, bad=True)
    assert log == [("turn_on", [SHARED])]
    hass.states.async_set("switch.party", "on")   # the second source alone locks, at once
    await hass.async_block_till_done()
    assert log[-1] == ("turn_off", [SHARED]) and controller.automation_lock()["active_entities"] == ["switch.party"]
    hass.states.async_set(LOCK, "on")
    hass.states.async_set("switch.party", "off")   # still locked by the first source
    await hass.async_block_till_done()
    await _cycle(hass, coordinator, controller, bad=True)
    assert log == [("turn_on", [SHARED]), ("turn_off", [SHARED])]
    hass.states.async_set(LOCK, "unavailable")     # no source active any more: decided anew
    await hass.async_block_till_done()
    assert log[-1] == ("turn_on", [SHARED])
    await controller.async_stop()


async def test_status_entity_is_enabled_by_the_first_source_and_follows_a_changed_source(hass) -> None:
    """Running Home Assistant: repro 1 (installed without a source) and repro 2 (source A replaced by B)."""
    from homeassistant.helpers import entity_registry as er
    from ha_tests.test_cov_setup_and_platforms import _entry as _setup_entry, _set_sources, _setup, _unload

    _set_sources(hass, "wohnzimmer")
    hass.states.async_set(LOCK, "off")
    hass.states.async_set("switch.party", "off")
    entry = await _setup(hass, _setup_entry())
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{entry.entry_id}_automation_lock")
    assert registry.async_get(entity_id).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    hass.config_entries.async_update_entry(entry, options={**entry.options, "automation_lock_entity": [LOCK]})
    await hass.async_block_till_done()
    assert registry.async_get(entity_id).disabled_by is None   # only the integration's own disable is lifted
    assert hass.states.get(entity_id).state == "off"
    # repro 2: A is replaced by B and B is switched on – the status and the controller follow at once
    hass.config_entries.async_update_entry(entry, options={**entry.options, "automation_lock_entity": ["switch.party"]})
    await hass.async_block_till_done()
    hass.states.async_set("switch.party", "on")
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "on"
    assert entry.runtime_data.actuator_controller.automation_lock()["active"] is True
    hass.states.async_set(LOCK, "on")   # the old source no longer counts
    hass.states.async_set("switch.party", "off")
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "off"
    # a status entity the user disabled stays disabled
    registry.async_update_entity(entity_id, disabled_by=er.RegistryEntryDisabler.USER)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "automation_lock_entity": [LOCK, "switch.party"]})
    await hass.async_block_till_done()
    assert registry.async_get(entity_id).disabled_by is er.RegistryEntryDisabler.USER
    await _unload(hass, entry)


async def test_a_source_saved_while_the_status_entity_stayed_disabled_enables_it_at_the_next_start(hass, caplog) -> None:
    """Update case: an older version saved the source (single value) and left the status entity disabled."""
    from homeassistant.helpers import entity_registry as er
    from ha_tests.test_cov_setup_and_platforms import _entry as _setup_entry, _set_sources, _unload

    _set_sources(hass, "wohnzimmer")
    hass.states.async_set(LOCK, "on")
    entry = _setup_entry(options={"automation_lock_entity": LOCK})
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    entity_id = registry.async_get_or_create("binary_sensor", DOMAIN, f"{entry.entry_id}_automation_lock", config_entry=entry,
                                             disabled_by=er.RegistryEntryDisabler.INTEGRATION).entity_id
    def diagnosis() -> str:
        # the complete picture when this update case fails: entry, registry, state and every logged problem
        registry_entry = registry.async_get(entity_id)
        state = hass.states.get(entity_id)
        return (f"entry={entry.state} reason={entry.reason!r} options={dict(entry.options)} "
                f"registry=(disabled_by={getattr(registry_entry, 'disabled_by', 'missing')}, platform={getattr(registry_entry, 'platform', None)}) "
                f"state={state.state if state else None} attributes={dict(state.attributes) if state else None} "
                f"log={[r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]}")

    setup_ok = await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert setup_ok and entry.state is ConfigEntryState.LOADED, diagnosis()   # the first setup call succeeds
    assert registry.async_get(entity_id).disabled_by is None, diagnosis()
    assert hass.states.get(entity_id) is not None and hass.states.get(entity_id).state == "on", diagnosis()
    assert hass.states.get(entity_id).attributes["lock_entity"] == LOCK, diagnosis()
    # Home Assistant reloads an entry 30 s after one of its entities was enabled: the status stays, nothing lingers
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED and hass.states.get(entity_id).state == "on", diagnosis()
    await _unload(hass, entry)


async def test_status_entity_shows_every_source_when_several_are_chosen(hass) -> None:
    hass.states.async_set(LOCK, "off")
    hass.states.async_set("timer.party", "active")
    entry = MockConfigEntry(domain=DOMAIN, entry_id="lock-multi", data={"rooms": []},
                            options={"automation_lock_entity": [LOCK, "timer.party", "schedule.weg"]})
    entry.add_to_hass(hass)
    coordinator = SimpleNamespace(data={"rooms": {}}, last_update_success=True, async_add_listener=lambda cb, ctx=None: (lambda: None))
    sensor = AutomationLockSensor(coordinator, entry)
    sensor.hass = hass
    sensor.entity_id = "binary_sensor.freshairiq_automation_lock"
    sensor.async_write_ha_state = lambda: None
    await sensor.async_added_to_hass()
    attrs = sensor.extra_state_attributes
    assert sensor.is_on is True and attrs["lock_entity"] == LOCK and attrs["lock_entity_state"] == "off"
    assert attrs["lock_entities"] == [LOCK, "timer.party", "schedule.weg"] and attrs["active_lock_entities"] == ["timer.party"]
    assert attrs["lock_entity_states"] == {LOCK: "off", "timer.party": "active", "schedule.weg": "missing"}

