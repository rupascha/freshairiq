"""0.26.7.0 (owner request): the global automation lock – pure parts (no Home Assistant)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.freshairiq.actuator_control import (
    AUTOMATION_LOCK_REASON, FAN_COMMAND_TIMEOUT_S, automation_lock_state, configured_automation_lock, lock_entities, lock_switch_off,
    lock_watch_late, settle_removed_off,
)
from custom_components.freshairiq.fan_automation import automation_text, auto_start, auto_stop, room_fan_automation

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)
ROOM = {"configured_actuators": {"exhaust_fan_control": "moisture_source", "exhaust_fan": ["switch.fan"], "mechanical_exhaust_active": True},
        "house_aligned_action": "close"}


def test_lock_state_from_the_chosen_entity() -> None:
    assert automation_lock_state(None, None) == {"configured": False, "entity_id": None, "active": False, "source_state": None,
                                                 "entities": [], "active_entities": [], "source_states": {}}
    assert automation_lock_state(" input_boolean.urlaub ", "on")["active"] is True
    for state in ("on", "ON", "true", "active", "paused"):
        assert automation_lock_state("timer.x", state)["active"] is True
    for state in ("off", "idle", "unavailable", "unknown", "false"):
        lock = automation_lock_state("input_boolean.urlaub", state)
        assert lock["active"] is False and lock["source_state"] == state.lower()
    assert automation_lock_state("input_boolean.weg", None) == {
        "configured": True, "entity_id": "input_boolean.weg", "active": False, "source_state": "missing",
        "entities": ["input_boolean.weg"], "active_entities": [], "source_states": {"input_boolean.weg": "missing"}}


def test_several_sources_lock_while_one_is_active_and_old_single_values_are_read() -> None:
    # 0.26.7.3 (simon42 #343): holidays, a short absence and a party as separate helpers
    sources = ["input_boolean.urlaub", "switch.party", "binary_sensor.weg", "timer.kurz", "schedule.abwesend"]
    assert lock_entities(sources + ["input_boolean.urlaub", " ", None, "light.flur", "sensor.x"]) == sources
    assert lock_entities("input_boolean.urlaub") == ["input_boolean.urlaub"]  # stored by 0.26.7.0–0.26.7.2
    assert lock_entities(None) == [] and lock_entities([]) == []
    states = {"input_boolean.urlaub": "off", "switch.party": "unavailable", "binary_sensor.weg": "unknown", "timer.kurz": "idle"}
    lock = automation_lock_state(sources, states)
    assert lock["active"] is False and lock["configured"] is True and lock["entity_id"] == "input_boolean.urlaub"
    assert lock["source_states"]["schedule.abwesend"] == "missing" and lock["active_entities"] == []
    for entity, state in (("switch.party", "on"), ("binary_sensor.weg", "ON"), ("timer.kurz", "paused"), ("schedule.abwesend", "true")):
        locked = automation_lock_state(sources, {**states, entity: state})
        assert locked["active"] is True and locked["active_entities"] == [entity]
    both = automation_lock_state(sources, {**states, "switch.party": "on", "timer.kurz": "active"})
    assert both["active_entities"] == ["switch.party", "timer.kurz"]
    # released only when no source is active any more
    assert automation_lock_state(sources, {**states, "timer.kurz": "active"})["active"] is True
    assert automation_lock_state(sources, states)["active"] is False


def test_controller_status_and_messages_share_one_evaluation() -> None:
    states = {"input_boolean.urlaub": "off", "switch.party": "on"}
    options = {"automation_lock_entity": ["input_boolean.urlaub", "switch.party"]}
    lock = configured_automation_lock(options, states.get)
    assert lock == automation_lock_state(["input_boolean.urlaub", "switch.party"], states)
    assert lock["active"] is True and lock["active_entities"] == ["switch.party"]
    assert configured_automation_lock({"automation_lock_entity": "input_boolean.urlaub"}, states.get)["active"] is False
    assert configured_automation_lock({}, states.get)["configured"] is False
    assert configured_automation_lock(None, states.get)["configured"] is False


def test_the_lock_switch_off_is_settled_like_a_removed_control() -> None:
    mem = {"reason": AUTOMATION_LOCK_REASON, "command_state": "pending", "command_at": NOW.isoformat(), "off_entities": ["switch.fan"]}
    assert settle_removed_off(dict(mem), False, NOW) is False   # another reason: not this one's to settle
    done = dict(mem)
    assert settle_removed_off(done, False, NOW, all_off=True, reason=AUTOMATION_LOCK_REASON) is True
    assert done["command_state"] == "confirmed" and "off_entities" not in done
    late = dict(mem)
    assert settle_removed_off(late, True, NOW + timedelta(minutes=5), reason=AUTOMATION_LOCK_REASON) is True and late["command_state"] == "failed"


def test_own_fans_not_reported_on_at_the_lock_are_watched_and_switched_off_once_they_report_on() -> None:
    """Hotfix 01.12.: a start not reported yet or an unavailable own fan – watched per device, stopped when it reports on."""
    states = {"switch.a": "off", "switch.b": "on", "switch.c": "unavailable"}
    start = (NOW - timedelta(seconds=5)).isoformat()
    pending = {"command": "on", "command_state": "pending", "command_at": start, "off_pending_since": "x"}
    assert lock_switch_off(pending, ["switch.a", "switch.b", "switch.c"], states.get) == (["switch.b"], {"switch.a": start, "switch.c": start})
    assert "off_pending_since" not in pending
    running = {"command": "on", "command_state": "confirmed", "command_at": start}
    assert lock_switch_off(running, ["switch.a", "switch.b", "switch.c"], states.get) == (["switch.b"], {"switch.c": None})
    # the watch: an off read before the start was reported keeps it; on joins the switch-off; a locked fan is left alone
    mem = {"reason": AUTOMATION_LOCK_REASON, "command_state": "pending", "command_at": NOW.isoformat(), "off_entities": ["switch.b"],
           "lock_watch": {"switch.a": start, "switch.c": None, "switch.d": None}}
    assert lock_watch_late(mem, {"switch.d"}, states.get, NOW) == [] and mem["lock_watch"] == {"switch.a": start, "switch.c": None}
    assert settle_removed_off(mem, False, NOW, all_off=True, reason=AUTOMATION_LOCK_REASON) is False   # still watched
    assert mem["command_state"] == "pending" and mem["off_entities"] == ["switch.b"]
    later = NOW + timedelta(seconds=10)
    states.update({"switch.a": "on", "switch.c": "off"})
    assert lock_watch_late(mem, set(), states.get, later) == ["switch.a"]
    assert mem["lock_watch"] is None and mem["off_entities"] == ["switch.a", "switch.b"] and mem["command_at"] == later.isoformat()
    assert settle_removed_off(mem, False, later, all_off=True, reason=AUTOMATION_LOCK_REASON) is True and mem["command_state"] == "confirmed"
    # a watched start that never came: its off counts once the start timed out; a fan still on fails by timeout
    late = NOW + timedelta(seconds=FAN_COMMAND_TIMEOUT_S + 6)
    gone = {"reason": AUTOMATION_LOCK_REASON, "command_state": "pending", "command_at": NOW.isoformat(), "lock_watch": {"switch.e": start}}
    assert lock_watch_late(gone, set(), {"switch.e": "off"}.get, NOW) == [] and gone["lock_watch"] == {"switch.e": start}
    assert lock_watch_late(gone, set(), {"switch.e": "off"}.get, late) == [] and gone["lock_watch"] is None
    stuck = {"reason": AUTOMATION_LOCK_REASON, "command_state": "pending", "command_at": NOW.isoformat(), "lock_watch": {"switch.f": None}}
    assert settle_removed_off(stuck, True, late, all_off=False, reason=AUTOMATION_LOCK_REASON) is True and stuck["command_state"] == "failed"


def test_fan_states_under_the_lock_nothing_automatic_is_promised() -> None:
    locked = room_fan_automation(ROOM, {"automation_lock": True})
    assert locked["state"] == "locked" and locked["label_key"] == "automation_lock"
    assert "Automationssperre" in locked["label"] and not locked["user_action_needed"]
    assert not auto_stop({"fan_automation": locked}) and not auto_start({"fan_automation": locked})   # the user decides
    stopping = room_fan_automation(ROOM, {"automation_lock": True, "command": "off", "command_state": "pending"})
    assert stopping["state"] == "stopping" and stopping["label_key"] == "automation_lock_off" and auto_stop({"fan_automation": stopping})
    failed = room_fan_automation(ROOM, {"automation_lock": True, "command": "off", "command_state": "failed"})
    assert failed["state"] == "failed" and failed["user_action_needed"]
    assert automation_text(locked, "en") == "Automation lock active – FreshAirIQ does not switch the exhaust fan automatically"
    assert automation_text(stopping, "en") == "Automation lock active – FreshAirIQ only ends its own airing"
    # the device lock of another automation still comes first
    assert room_fan_automation(ROOM, {"automation_lock": True, "external_lock": True})["state"] == "external"


# --- 0.26.7.3: "Lüftungsmeldungen ebenfalls pausieren" ---------------------------------------------------

def _notify(states, *, pause=True):
    import asyncio
    from types import SimpleNamespace

    from tests.test_notification_hotfix_026505 import _hass, _push_options
    from tests.test_user_feedback_026409 import _Store

    hass = _hass()
    hass.states = SimpleNamespace(get=lambda entity: SimpleNamespace(state=states[entity]) if entity in states else None)  # live
    options = _push_options(automation_lock_entity=["input_boolean.urlaub", "switch.party"], automation_lock_pauses_notifications=pause,
                            notify_night=True)
    return asyncio, hass, _Store(), options


def _cycle(asyncio, hass, store, options, rooms, now, iq=None, night=None):
    from custom_components.freshairiq.notifications import process_notifications

    data = {"rooms": rooms, **({"intelligent_recommendation": iq} if iq else {}), **({"night_strategy": night} if night else {})}
    return asyncio.run(process_notifications(hass, store, data, options, now, []))


def _messages(hass):
    from custom_components.freshairiq.notifications import EVENT_NOTIFICATION

    return [d["type"] for e, d in hass.bus.events if e == EVENT_NOTIFICATION], [c[2]["title"] for c in hass.services.calls]


def test_ventilation_messages_pause_with_the_lock_warnings_continue_and_only_the_current_situation_follows() -> None:
    from tests.test_user_feedback_026409 import T0, _room

    states = {"input_boolean.urlaub": "off", "switch.party": "on"}
    asyncio, hass, store, options = _notify(states)
    mould = _room(key="kueche", name="Küche", action="OK", mould_level="High", surface_rh=88)
    sensor = _room(key="flur", name="Flur", action="OK", data_quality="sensor_error")
    rooms = {"bad": _room(), "kueche": mould, "flur": sensor}
    house = {"kind": "ventilate", "status": "ventilate", "room_keys": ["bad"], "title": "Jetzt lüften", "instruction": "Fenster im Bad öffnen"}
    assert _cycle(asyncio, hass, store, options, rooms, NOW - timedelta(hours=2), iq=house) is True
    events, pushes = _messages(hass)
    assert "ventilate" not in events and "house_ventilate" not in events and not any("Bad" in t for t in pushes)
    assert "mould" in events and "sensor" in events  # warnings continue
    assert store.data["notifications_paused_by_lock"] is True
    # the situation changes during the lock (close, a reminder would be due): nothing is queued
    rooms["bad"] = _room(action="Close", active=True)
    _cycle(asyncio, hass, store, options, rooms, NOW - timedelta(hours=1), iq={**house, "kind": "close", "status": "close"})
    events, pushes = _messages(hass)
    assert not {"ventilate", "close", "house_ventilate", "house_close"} & set(events)
    # lock ends (the party switch goes off): only the current situation is reported, once
    states["switch.party"] = "off"
    hass.bus.events.clear(); hass.services.calls.clear()
    rooms["bad"] = _room()
    _cycle(asyncio, hass, store, options, rooms, NOW, iq=house)
    events, pushes = _messages(hass)
    assert events.count("ventilate") == 1 and "close" not in events and "house_ventilate" in events
    assert sum("Bad" in t for t in pushes) >= 1 and "notifications_paused_by_lock" not in store.data
    hass.bus.events.clear(); hass.services.calls.clear()
    _cycle(asyncio, hass, store, options, rooms, NOW + timedelta(minutes=1), iq=house)
    assert _messages(hass) == ([], [])  # nothing again


def test_without_the_pause_option_the_lock_keeps_messages_and_the_night_strategy_pauses_with_it() -> None:
    from tests.test_user_feedback_026409 import _room

    evening = datetime(2026, 11, 6, 20, 30, tzinfo=timezone.utc)
    night = {"action": "keep_closed", "instruction": "Fenster geschlossen lassen", "forecast_without_action_ml": 120}
    asyncio, hass, store, options = _notify({"switch.party": "on"}, pause=False)
    _cycle(asyncio, hass, store, options, {"bad": _room()}, evening, night=night)
    events, _pushes = _messages(hass)
    assert "ventilate" in events and "night" in events
    asyncio, hass, store, options = _notify({"switch.party": "on"})
    _cycle(asyncio, hass, store, options, {"bad": _room()}, evening, night=night)
    events, pushes = _messages(hass)
    assert "night" not in events and not any("Nachtstrategie" in t for t in pushes)
    assert store.data.get("last_night_event_date") is None  # the night message stays possible once the lock ends
