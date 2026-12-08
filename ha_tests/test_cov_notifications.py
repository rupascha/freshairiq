"""Notification dispatch against a real Home Assistant service registry and bus."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import voluptuous as vol
from homeassistant.core import ServiceCall
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_capture_events, async_mock_service

from custom_components.freshairiq import notifications
from custom_components.freshairiq.notifications import process_notifications

NOW = datetime(2026, 9, 14, 16, 0, tzinfo=timezone.utc)  # 18:00 Berlin, outside the night window


class Store:
    def __init__(self) -> None:
        self.data: dict = {}
        self.rooms: dict = {}

    def room(self, key):
        return self.rooms.setdefault(key, {})


def _options(**overrides):
    data = {
        "notifications_enabled": True,
        "notification_targets": ["notify.phone"],
        "notification_scope": "both",
        "notification_cooldown_min": 90,
        "notification_room_keys": [],
        "notify_ventilate": True,
        "notify_close": True,
        "notify_complete": True,
        "notify_cooling": True,
        "notify_mould": True,
        "notify_sensor": True,
        "notify_night": False,
        "notify_learning": True,
        "night_start_hour": "02:00",
        "night_end_hour": "03:00",
    }
    data.update(overrides)
    return data


def _ventilate_room(key="bad", name="Bad"):
    return {"key": key, "name": name, "action": "Ventilate", "data_quality": "ok", "mould_level": "Low"}


def test_available_targets_merge_registry_and_configured_values(hass, monkeypatch) -> None:
    async_mock_service(hass, "notify", "phone")
    er.async_get(hass).async_get_or_create("notify", "demo", "tablet", suggested_object_id="tablet")
    services, entities = notifications._available_notification_targets(
        hass,
        ["entity:notify.kitchen", "notify.phone", "notify.watch", "legacy_service", "entity:light.x", "", None],
    )
    assert "phone" in services and "watch" in services and "legacy_service" in services
    assert services.count("phone") == 1
    assert "notify.kitchen" in entities and "notify.tablet" in entities
    assert "light.x" not in entities

    def _broken(_hass):
        raise AttributeError("registry not ready")

    monkeypatch.setattr(er, "async_get", _broken)
    services, entities = notifications._available_notification_targets(hass, None)
    assert "phone" in services
    assert entities == []


def test_resident_profiles_without_targets_are_ignored() -> None:
    profiles = notifications._resident_profiles({
        "resident_room_profiles": {"adult:0": {"name": "Anna"}, "adult:1": {"notification_targets": ["notify.b"]}},
        "adult_resident_names": "Anna, Ben",
    })
    assert [p["name"] for p in profiles] == ["Ben"]


def test_diagnostic_trace_recovers_from_corrupt_rows() -> None:
    store = Store()
    store.data["notification_diagnostics"] = "corrupt"
    kwargs = dict(now=NOW, event="ventilate", scope="room", status="suppressed",
                  target_count=1, available_service_count=0, reason="cooldown")
    assert notifications._record_notification_diagnostic(store, **kwargs) is True
    assert isinstance(store.data["notification_diagnostics"], list)
    # Non-dict rows are skipped; a row with a broken timestamp stops folding.
    store.data["notification_diagnostics"] = [
        {"event": "ventilate", "scope": "room", "status": "suppressed", "reason": "cooldown", "timestamp": "garbage"},
        "junk",
    ]
    assert notifications._record_notification_diagnostic(store, **kwargs) is True
    assert len(store.data["notification_diagnostics"]) == 3


async def test_room_event_routing_dedupes_resident_and_global_targets(hass) -> None:
    calls = async_mock_service(hass, "notify", "phone")
    anna = async_mock_service(hass, "notify", "anna")
    options = _options(
        notification_scope="room",
        notification_targets=["notify.phone", "notify.anna"],
        resident_room_profiles={
            "adult:0": {"notification_targets": ["notify.anna", "notify.anna", ""], "room_keys": ["bad"]},
        },
        adult_resident_names="Anna",
    )
    store = Store()
    assert await process_notifications(hass, store, {"rooms": {"bad": _ventilate_room()}}, options, NOW, [])
    await hass.async_block_till_done()
    assert len(calls) == 1  # global phone once, neutral text
    assert len(anna) == 1  # resident target deduplicated against itself and the global list
    assert store.data["notification_diagnostics"][-1]["status"] == "sent"


async def test_room_events_suppressed_failed_and_undeliverable(hass) -> None:
    events = async_capture_events(hass, "freshairiq_notification")

    # Room not selected for push.
    store = Store()
    async_mock_service(hass, "notify", "phone")
    options = _options(notification_scope="room", notification_room_keys=["other"])
    assert await process_notifications(hass, store, {"rooms": {"bad": _ventilate_room()}}, options, NOW, [])
    assert store.data["notification_diagnostics"][-1]["reason"] == "room_not_selected"
    assert len(events) == 1

    # A notify service whose schema rejects the call raises synchronously.
    async def _never(call: ServiceCall) -> None:
        raise AssertionError

    hass.services.async_register(
        "notify", "strict", _never, schema=vol.Schema({vol.Required("target"): str}, extra=vol.ALLOW_EXTRA)
    )
    store = Store()
    options = _options(notification_scope="room", notification_targets=["notify.strict"])
    assert await process_notifications(hass, store, {"rooms": {"bad": _ventilate_room()}}, options, NOW, [])
    row = store.data["notification_diagnostics"][-1]
    assert row["status"] == "failed" and row["exception_type"] in {"MultipleInvalid", "ServiceValidationError", "Invalid"}

    # No available service: not_sent and no cooldown mark.
    store = Store()
    options = _options(notification_scope="room", notification_targets=["notify.missing"])
    await process_notifications(hass, store, {"rooms": {"bad": _ventilate_room()}}, options, NOW, [])
    row = store.data["notification_diagnostics"][-1]
    assert row["status"] == "not_sent" and row["reason"] == "no_available_notify_service"
    assert "ventilate:bad" not in store.data.get("notifications", {})


async def test_event_bus_publication_respects_cooldown(hass) -> None:
    events = async_capture_events(hass, "freshairiq_notification")
    store = Store()
    rooms = {"bad": _ventilate_room()}
    assert notifications._publish_event(hass, store, NOW, 90, "ventilate", "T", "M", "bad", rooms, False)
    assert not notifications._publish_event(hass, store, NOW + timedelta(minutes=5), 90, "ventilate", "T", "M", "bad", rooms, False)
    await hass.async_block_till_done()
    assert len(events) == 1


async def test_house_recommendation_recovery_grace_cooldown_and_personal_dedupe(hass) -> None:
    calls = async_mock_service(hass, "notify", "phone")
    anna = async_mock_service(hass, "notify", "anna")
    options = _options(
        notification_scope="house",
        notification_targets=["notify.phone", "notify.anna"],
        resident_room_profiles={"adult:0": {"notification_targets": ["notify.anna", "notify.anna"], "room_keys": ["bad"]}},
        adult_resident_names="Anna",
    )

    # Sensor recommendation during start-up recovery: suppressed, signature not stored.
    store = Store()
    data = {"rooms": {}, "sensor_recovery": {"active": True},
            "intelligent_recommendation": {"kind": "sensor", "room_keys": ["bad"], "instruction": "Sensoren prüfen."}}
    await process_notifications(hass, store, data, options, NOW, [])
    assert store.data["notification_diagnostics"][-1]["reason"] == "sensor_recovery_grace"
    assert "last_house_recommendation_signature" not in store.data

    # Ventilate recommendation: Anna's phone gets the personal text once, global phone the neutral one.
    data = {"rooms": {}, "intelligent_recommendation": {"kind": "ventilate", "room_keys": ["bad"], "instruction": "Fenster öffnen."}}
    await process_notifications(hass, store, data, options, NOW, [])
    await hass.async_block_till_done()
    assert len(calls) == 1 and len(anna) == 1
    assert "one of your assigned rooms" in anna[0].data["message"]
    assert "one of your assigned rooms" not in calls[0].data["message"]
    assert store.data["notification_diagnostics"][-1]["status"] == "sent"

    # 1.1.0: a new wording of the same recommendation is no new message
    data["intelligent_recommendation"] = {"kind": "ventilate", "room_keys": ["bad"], "instruction": "Weiter lüften."}
    await process_notifications(hass, store, data, options, NOW + timedelta(minutes=5), [])
    assert store.data["notification_diagnostics"][-1]["status"] == "sent" and len(calls) == 1
    # A new recommendation within the cooldown window is suppressed.
    data["intelligent_recommendation"] = {"kind": "ventilate", "room_keys": ["bad", "kueche"], "instruction": "Weiter lüften."}
    await process_notifications(hass, store, data, options, NOW + timedelta(minutes=10), [])
    assert store.data["notification_diagnostics"][-1]["reason"] == "cooldown"
    assert len(calls) == 1


async def test_completed_session_without_valid_moisture_measurement(hass) -> None:
    calls = async_mock_service(hass, "notify", "phone")
    store = Store()
    sessions = [{"key": "bad", "name": "Bad", "removed_ml": None}]
    assert await process_notifications(hass, store, {"rooms": {}}, _options(notification_scope="room"), NOW, sessions)
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert "not sufficient for a reliable final evaluation" in calls[0].data["message"]


async def test_automation_lock_can_pause_ventilation_messages_but_not_warnings(hass) -> None:
    # 0.26.7.3: "Lüftungsmeldungen ebenfalls pausieren" (default off) – real bus, states and notify service
    calls = async_mock_service(hass, "notify", "phone")
    events = async_capture_events(hass, "freshairiq_notification")
    hass.states.async_set("input_boolean.urlaub", "off")
    hass.states.async_set("switch.party", "on")
    store = Store()
    mould = {**_ventilate_room("kueche", "Küche"), "action": "OK", "mould_level": "High", "surface_rh": 88}
    options = _options(automation_lock_entity=["input_boolean.urlaub", "switch.party"], automation_lock_pauses_notifications=True)
    data = {"rooms": {"bad": _ventilate_room(), "kueche": mould}}
    await process_notifications(hass, store, data, options, NOW, [])
    await hass.async_block_till_done()
    assert [e.data["type"] for e in events] == ["mould"] and len(calls) == 1
    # the lock ends: the current situation is reported once, nothing of the locked time is caught up
    hass.states.async_set("switch.party", "off")
    await process_notifications(hass, store, data, options, NOW + timedelta(minutes=5), [])
    await hass.async_block_till_done()
    assert [e.data["type"] for e in events].count("ventilate") == 1 and len(calls) == 2
    # without the option the lock leaves the messages alone
    store2 = Store()
    hass.states.async_set("switch.party", "on")
    await process_notifications(hass, store2, data, {**options, "automation_lock_pauses_notifications": False}, NOW, [])
    await hass.async_block_till_done()
    assert [e.data["type"] for e in events].count("ventilate") == 2


# ---- 1.1.0: the house retry window belongs to the recommendation (phase), not to its text ----
VENT_IQ = {"kind": "ventilate", "status": "ventilate", "title": "Jetzt lüften", "instruction": "Im Bad lüften", "room_keys": ["bad"]}
WAIT_IQ = {"kind": "wait", "status": "wait", "title": "Warten", "instruction": "Später lüften", "room_keys": ["bad"]}


async def _house(hass, store, minute, iq=VENT_IQ, targets=("notify.phone",), **extra):
    options = _options(notification_scope="house", notification_cooldown_min=0, notification_targets=list(targets), **extra)
    rooms = {key: _ventilate_room(key, key.capitalize()) for key in iq.get("room_keys") or ["bad"]}
    await process_notifications(hass, store, {"rooms": rooms, "intelligent_recommendation": iq}, options, NOW + timedelta(minutes=minute), [])


def _restart(store: Store) -> Store:
    import json
    fresh = Store()
    fresh.data, fresh.rooms = json.loads(json.dumps(store.data)), json.loads(json.dumps(store.rooms))
    return fresh


import pytest  # noqa: E402


@pytest.mark.parametrize("restart", [False, True], ids=["running", "restart_after_expiry"])
async def test_an_expired_house_push_stays_out_and_the_next_recommendation_with_the_same_text_is_sent(hass, restart) -> None:
    events = async_capture_events(hass, notifications.EVENT_NOTIFICATION)
    store = Store()
    for minute in (0, 15, 31):                                        # no notify service registered yet
        await _house(hass, store, minute)
    assert store.data["house_delivery_expired_signature"] == {"phase": 1}
    if restart:
        store = _restart(store)
    calls = async_mock_service(hass, "notify", "phone")
    await _house(hass, store, 32)
    assert calls == []
    await _house(hass, store, 40, WAIT_IQ)
    await _house(hass, store, 50)
    await _house(hass, store, 55)
    assert len(calls) == 1 and calls[0].data["message"]
    assert [e.data["type"] for e in events if e.data["type"].startswith("house_")] == ["house_ventilate", "house_wait", "house_ventilate"]
    sent = [r for r in store.data["notification_diagnostics"] if r["status"] == "sent"]
    assert len(sent) == 1 and sent[0]["delivery"] == "service_accepted"


async def test_recipients_returning_within_the_window_get_the_push_once(hass) -> None:
    from homeassistant.exceptions import HomeAssistantError
    store, received, broken = Store(), [], {"watch"}

    async def handler(call: ServiceCall) -> None:
        if call.service in broken:
            raise HomeAssistantError("not reachable")
        received.append(call.service)

    hass.services.async_register("notify", "phone", handler)
    await _house(hass, store, 0, targets=("notify.phone", "notify.watch", "notify.tablet"))   # watch fails, tablet is missing
    hass.services.async_register("notify", "watch", handler)
    hass.services.async_register("notify", "tablet", handler)
    broken.clear()
    await _house(hass, store, 20, {**VENT_IQ, "instruction": "Im Bad jetzt lüften"}, targets=("notify.phone", "notify.watch", "notify.tablet"))
    await _house(hass, store, 25, targets=("notify.phone", "notify.watch", "notify.tablet"))
    assert sorted(received) == ["phone", "tablet", "watch"] and store.data["notification_deliveries"] == {}
    assert "house_delivery_expired_signature" not in store.data


# ---- 1.1.0: the house push stays with the running recommendation across an update, a new wording or room order ----
TWO_IQ = {**VENT_IQ, "instruction": "Im Bad und in der Küche lüften", "room_keys": ["bad", "kueche"]}


# Stored by the house delivery of the build before the phases (1.0.0, the same as 1.1.0 CLEAN(4)) at NOW with these
# services: the phone accepted the house airing push, the watch service was not there yet.
_STORED_BEFORE_PHASES = {
    "bad": {"data": {"last_house_event_signature": "ventilate:bad:ventilate", "narrative_variants": {"_active_signature:room_notification:ventilate:bad": "room-notify|ventilate|bad|grundmodell", "_episode:room_notification:ventilate:bad": 1, "room_notification:ventilate:bad": {"episode": 1, "index": 0, "signature": "room-notify|ventilate|bad|grundmodell"}}, "notification_deliveries": {"iq_ventilate:house": {"accepted": ["notify.phone"], "attempt_at": "2026-09-14T16:00:00+00:00", "episode": "None", "failed": {}, "first_at": "2026-09-14T16:00:00+00:00", "signature": "ventilate:bad:Im Bad lüften", "unavailable": {"notify.watch": "2026-09-14T16:00:00+00:00"}}}, "notification_diagnostics": [{"available_service_count": 1, "event": "iq_ventilate", "scope": "house", "status": "sent", "target_count": 2, "timestamp": "2026-09-14T16:00:00+00:00"}], "notifications": {"event:house_ventilate:house": "2026-09-14T16:00:00+00:00", "event:ventilate:bad": "2026-09-14T16:00:00+00:00"}},
            "rooms": {"bad": {"action_notified_at": "2026-09-14T16:00:00+00:00", "action_reminders_sent": 0, "last_action": "Ventilate"}}},
    "bad,kueche": {"data": {"last_house_event_signature": "ventilate:bad,kueche:ventilate", "narrative_variants": {"_active_signature:room_notification:ventilate:bad": "room-notify|ventilate|bad|grundmodell", "_active_signature:room_notification:ventilate:kueche": "room-notify|ventilate|kueche|grundmodell", "_episode:room_notification:ventilate:bad": 1, "_episode:room_notification:ventilate:kueche": 1, "room_notification:ventilate:bad": {"episode": 1, "index": 0, "signature": "room-notify|ventilate|bad|grundmodell"}, "room_notification:ventilate:kueche": {"episode": 1, "index": 0, "signature": "room-notify|ventilate|kueche|grundmodell"}}, "notification_deliveries": {"iq_ventilate:house": {"accepted": ["notify.phone"], "attempt_at": "2026-09-14T16:00:00+00:00", "episode": "None", "failed": {}, "first_at": "2026-09-14T16:00:00+00:00", "signature": "ventilate:bad,kueche:Im Bad und in der Küche lüften", "unavailable": {"notify.watch": "2026-09-14T16:00:00+00:00"}}}, "notification_diagnostics": [{"available_service_count": 1, "event": "iq_ventilate", "scope": "house", "status": "sent", "target_count": 2, "timestamp": "2026-09-14T16:00:00+00:00"}], "notifications": {"event:house_ventilate:house": "2026-09-14T16:00:00+00:00", "event:ventilate:bad": "2026-09-14T16:00:00+00:00", "event:ventilate:kueche": "2026-09-14T16:00:00+00:00"}},
                   "rooms": {"bad": {"action_notified_at": "2026-09-14T16:00:00+00:00", "action_reminders_sent": 0, "last_action": "Ventilate"}, "kueche": {"action_notified_at": "2026-09-14T16:00:00+00:00", "action_reminders_sent": 0, "last_action": "Ventilate"}}},
}


def _clean4(store: Store, rooms: str = "bad") -> Store:
    """State written before 1.1.0 CLEAN(5): the phone accepted the house push, the watch is still waited for."""
    import json
    stored = json.loads(json.dumps(_STORED_BEFORE_PHASES[rooms]))
    store.data.update(stored["data"])
    store.rooms.update(stored["rooms"])
    return store


def _receiver(hass, *names, received=None):
    received = [] if received is None else received

    async def handler(call: ServiceCall) -> None:
        received.append(call.service)

    for name in names:
        hass.services.async_register("notify", name, handler)
    return received


@pytest.mark.parametrize("restart", [False, True], ids=["running", "after_restart"])
@pytest.mark.parametrize("instruction", ["Im Bad lüften", "Im Bad jetzt lüften"], ids=["same_text", "new_text"])
async def test_an_update_serves_only_the_waiting_watch_within_the_window(hass, instruction, restart) -> None:
    store = _clean4(Store())
    if restart:
        store = _restart(store)
    received = _receiver(hass, "phone", "watch")
    await _house(hass, store, 2, {**VENT_IQ, "instruction": instruction}, targets=("notify.phone", "notify.watch"))
    await _house(hass, store, 4, targets=("notify.phone", "notify.watch"))
    assert received == ["watch"] and store.data["notification_deliveries"] == {}


@pytest.mark.parametrize("instruction", ["Im Bad lüften", "Im Bad jetzt lüften"], ids=["same_text", "new_text"])
async def test_an_update_after_the_window_pushes_to_nobody(hass, instruction) -> None:
    store = _clean4(Store())
    received = _receiver(hass, "phone", "watch")
    await _house(hass, store, 32, {**VENT_IQ, "instruction": instruction}, targets=("notify.phone", "notify.watch"))
    store = _restart(store)
    await _house(hass, store, 34, targets=("notify.phone", "notify.watch"))
    assert received == [] and store.data["notification_deliveries"] == {}


@pytest.mark.parametrize("restart", [False, True], ids=["running", "after_restart"])
async def test_the_same_rooms_in_another_order_never_push_twice(hass, restart) -> None:
    events = async_capture_events(hass, notifications.EVENT_NOTIFICATION)
    store, targets = Store(), ("notify.phone", "notify.watch")
    received = _receiver(hass, "phone")
    await _house(hass, store, 0, TWO_IQ, targets=targets)                          # the watch is not there yet
    if restart:
        store = _restart(store)
    _receiver(hass, "watch", received=received)
    reverse = {**TWO_IQ, "room_keys": ["kueche", "bad"]}
    await _house(hass, store, 2, reverse, targets=targets)
    await _house(hass, store, 4, TWO_IQ, targets=targets)
    assert received == ["phone", "watch"]
    assert store.data["notification_deliveries"] == {}
    house = [e.data["room_keys"] for e in events if e.data["type"] == "house_ventilate"]
    assert house[0] == ["bad", "kueche"] and ["kueche", "bad"] in house
    if restart:
        store = _restart(store)
    await _house(hass, store, 10, WAIT_IQ, targets=targets)
    await _house(hass, store, 20, reverse, targets=targets)
    await _house(hass, store, 22, TWO_IQ, targets=targets)
    assert sorted(received) == ["phone", "phone", "watch", "watch"]


@pytest.mark.parametrize("restart", [False, True], ids=["running", "restart_during_wait"])
@pytest.mark.parametrize("minute", [2, 32])
async def test_after_an_update_and_a_wait_without_pushes_the_new_airing_reaches_both_once(hass, minute, restart) -> None:
    store, targets = _clean4(Store()), ("notify.phone", "notify.watch")
    received = _receiver(hass, "phone", "watch")
    await _house(hass, store, minute - 1, WAIT_IQ, targets=targets, notifications_enabled=False)   # the phase change is seen
    assert "iq_ventilate:house" not in store.data["notification_deliveries"]
    if restart:
        store = _restart(store)
    await _house(hass, store, minute, targets=targets)                                  # a new airing, the same rooms and text
    await _house(hass, store, minute + 2, {**VENT_IQ, "instruction": "Im Bad jetzt lüften"}, targets=targets)
    await _house(hass, store, minute + 40, targets=targets)
    assert sorted(received) == ["phone", "watch"] and store.data["notification_deliveries"] == {}


@pytest.mark.parametrize("restart", [False, True], ids=["running", "after_restart"])
@pytest.mark.parametrize(("rooms", "seen"), [
    ("bad", {**VENT_IQ, "instruction": "Im Bad jetzt lüften"}),                                   # a new wording
    ("bad,kueche", {**TWO_IQ, "room_keys": ["kueche", "bad"]}),                                  # another room order
], ids=["new_text", "room_order"])
@pytest.mark.parametrize("minute", [2, 32])
async def test_after_an_update_the_running_airing_keeps_its_window_also_while_pushes_are_off(hass, rooms, seen, minute, restart) -> None:
    store, targets = _clean4(Store(), rooms), ("notify.phone", "notify.watch")
    received = _receiver(hass, "phone", "watch")
    await _house(hass, store, 1, seen, targets=targets, notifications_enabled=False)
    assert store.data["notification_deliveries"]["iq_ventilate:house"]["episode"] == "phase:1"
    if restart:
        store = _restart(store)
    await _house(hass, store, minute, seen, targets=targets)
    await _house(hass, store, minute + 2, seen, targets=targets)
    # within the first window only the watch, after it nobody; the phone never twice
    assert received == (["watch"] if minute == 2 else []) and store.data["notification_deliveries"] == {}
    # a real change opens a new phase: one push per recipient
    await _house(hass, store, 50, WAIT_IQ, targets=targets)
    await _house(hass, store, 60, seen, targets=targets)
    assert sorted(received) == sorted((["watch"] if minute == 2 else []) + ["phone", "watch"])
