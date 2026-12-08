"""0.26.5.5 notification hotfix: title with the action, readable text, honest reasons, push retry.

F1  The title names the effective action ("FreshAirIQ · Bad · Jetzt lüften"); a reminder is marked;
    a status (FreshAirIQ switches the fan itself) names no task; a fan-only close never asks to close
    a window; the house push of an automatic airing is a status, not "Jetzt schließen".
F2  Plain text in a fixed order: recommendation, "Warum:" with at most three reasons, details. A room
    never borrows the reasons of a contradicting raw action. Events keep their fields; speech is one line.
F3  The dryness reason names the threshold the decision used (active source, hysteresis, profile), and
    the moisture source shows a model indicator, not a percentage of "Sicherheit".
F4  A room push that was attempted and not accepted is retried (bounded); held-back pushes (options,
    night, room selection, presence, cooldown) are not; "close was said" is stored once it is out.
"""
from __future__ import annotations

import asyncio
import copy
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from tests.test_user_feedback_026409 import T0, _Bus, _options, _room, _Store  # installs the HA stubs

from custom_components.freshairiq.const import DEFAULT_OPTIONS
from custom_components.freshairiq.fan_automation import room_fan_automation
from custom_components.freshairiq.model import RoomInput, absolute_humidity, evaluate_room
from custom_components.freshairiq.notification_policy import PUSH_PENDING, record_room_push
from custom_components.freshairiq.notification_text import message_body, room_title, speech_text
from custom_components.freshairiq.notifications import EVENT_NOTIFICATION, _house_message, process_notifications
from custom_components.freshairiq.room_recommendation import _recommendation

EVENT_FIELDS = {"type", "category", "room_key", "room_name", "title", "message", "speech", "night_quiet_hours", "created_at"}
REASONS = ["Raumluftfeuchte 70 % ist zu hoch (Grenze 68 %)", "Außen-/Referenzluft ist 3.1 g/m³ trockener (mindestens 1.5 g/m³ nötig)",
           "Aktuell sind etwa 120 ml Feuchtigkeit entfernbar", "Windrichtung unterstützt den Luftwechsel"]


class _Services:
    """notify.<name> services that can disappear and come back."""

    def __init__(self, available=("phone",)):
        self.available = set(available)
        self.calls: list[tuple[str, str, dict]] = []

    def has_service(self, domain, service):
        return domain == "notify" and service in self.available

    async def async_call(self, domain, service, data, blocking=False):
        self.calls.append((domain, service, data))


def _hass(language="de", available=("phone",), states=None):
    return SimpleNamespace(services=_Services(available), bus=_Bus(), config=SimpleNamespace(language=language),
                           states=SimpleNamespace(get=lambda entity_id: (states or {}).get(entity_id)))


def _push_options(**extra):
    return _options(**{"notifications_enabled": True, "notification_targets": ["phone"], "notify_cooling": True, **extra})


def _events(hass):
    return [d for e, d in hass.bus.events if e == EVENT_NOTIFICATION]


def _run(hass, store, rooms, now, options=None, iq=None):
    data = {"rooms": rooms, **({"intelligent_recommendation": iq} if iq else {})}
    return asyncio.run(process_notifications(hass, store, data, options or _push_options(), now, []))


def _push(hass, index=-1):
    return hass.services.calls[index][2]


# --- F1 / F2: title and text ----------------------------------------------------------------

def test_f1_f2_ventilate_title_names_the_action_and_the_text_is_ordered() -> None:
    hass, store = _hass(), _Store()
    _run(hass, store, {"bad": _room(recommendation_reasons=REASONS)}, T0)
    push = _push(hass)
    assert push["title"] == "FreshAirIQ · Bad · Jetzt lüften"
    lines = push["message"].split("\n")
    assert lines[0].endswith(". Alternativ den Lüfter einschalten.") and lines[1] == "Warum:"
    assert lines[2:] == [f"• {r}" for r in REASONS[:3]]  # at most three reasons, in their order
    event = _events(hass)[0]
    assert set(event) == EVENT_FIELDS and event["type"] == "ventilate" and event["category"] == "action"
    assert event["title"] == push["title"] and event["message"] == push["message"]
    assert "\n" not in event["speech"] and "•" not in event["speech"]
    assert event["speech"].startswith("Bad: ") and "Warum: Raumluftfeuchte 70 % ist zu hoch (Grenze 68 %)." in event["speech"]


def test_f1_f2_english_title_and_text_keep_the_room_name() -> None:
    hass, store = _hass("en"), _Store()
    _run(hass, store, {"bad": _room(recommendation_reasons=REASONS)}, T0)
    push = _push(hass)
    assert push["title"] == "FreshAirIQ · Bad · Ventilate now"
    lines = push["message"].split("\n")
    assert lines[1] == "Why:" and lines[2] == "• Room humidity 70 % is too high (limit 68 %)"
    assert lines[3] == "• Outdoor/reference air is 3.1 g/m³ drier (at least 1.5 g/m³ needed)"
    assert _events(hass)[0]["speech"].startswith("Bad: ") and "Why: Room humidity 70 %" in _events(hass)[0]["speech"]


@pytest.mark.parametrize(("language", "title", "detail"), [
    ("de", "FreshAirIQ · Bad · Jetzt schließen", "Weitere 5 Min: "),
    ("en", "FreshAirIQ · Bad · Close now", "Next 5 min: "),
])
def test_f1_f2_close_title_and_details_last(language, title, detail) -> None:
    hass, store = _hass(language), _Store()
    room = _room(action="Close", active=True, recommendation_reasons=["Lüftungsziel erreicht oder zusätzlicher Nutzen ist zu gering"],
                 configured_actuators={"window_open": True})
    _run(hass, store, {"bad": room}, T0)
    push = _push(hass)
    lines = push["message"].split("\n")
    assert push["title"] == title and lines[1] in {"Warum:", "Why:"} and lines[-1].startswith(detail) and len(lines) == 4


@pytest.mark.parametrize(("language", "title"), [("de", "FreshAirIQ · Bad · Kühlen"), ("en", "FreshAirIQ · Bad · Cool down")])
def test_f1_cooling_title(language, title) -> None:
    hass, store = _hass(language), _Store()
    _run(hass, store, {"bad": _room(action="Ventilate for cooling", configured_actuators={})}, T0)
    assert _push(hass)["title"] == title and _events(hass)[0]["type"] == "cool"


@pytest.mark.parametrize(("language", "title", "prefix"), [
    ("de", "FreshAirIQ · Bad · Erinnerung: Jetzt schließen", "Erinnerung: "),
    ("en", "FreshAirIQ · Bad · Reminder: Close now", "Reminder: "),
])
def test_f1_a_reminder_is_marked_in_the_title(language, title, prefix) -> None:
    hass, store = _hass(language), _Store()
    options = _push_options(action_reminder_min=15)
    room = _room(action="Close", active=True, configured_actuators={"window_open": True})
    _run(hass, store, {"bad": room}, T0, options)
    _run(hass, store, {"bad": room}, T0 + timedelta(minutes=15), options)
    reminder = _push(hass)
    assert reminder["title"] == title and reminder["message"].startswith(prefix) and _events(hass)[-1]["reminder"] is True


def _auto_fan_room():
    room = {"key": "bad", "name": "Bad", "action": "Close", "active": True, "data_quality": "ok", "mould_level": "Low", "surface_rh": 60,
            "house_aligned_action": "close", "delta_g_m3": 0.2, "recommendation_reasons": ["Lüftungsziel erreicht oder zusätzlicher Nutzen ist zu gering"],
            "configured_actuators": {"exhaust_fan_control": "recommendation", "exhaust_fan": ["switch.a"], "mechanical_exhaust_active": True}}
    room["fan_automation"] = room_fan_automation(room, {"owned": True, "command": "on", "command_state": "confirmed"})
    return room


def test_f1_an_automatic_fan_is_a_status_without_a_task_in_the_title() -> None:
    hass, store = _hass(), _Store()
    _run(hass, store, {"bad": _auto_fan_room()}, T0)
    event = _events(hass)[0]
    assert event["type"] == "fan_auto" and event["category"] == "status"
    assert event["title"] == "FreshAirIQ · Bad" and _push(hass)["title"] == "FreshAirIQ · Bad"
    assert event["message"] == "Lüftungsziel erreicht – FreshAirIQ prüft kurz und schaltet die Lüftung dann aus."


@pytest.mark.parametrize(("language", "title"), [("de", "FreshAirIQ · Bad · Lüfter ausschalten"), ("en", "FreshAirIQ · Bad · Switch off the fan")])
def test_f1_a_fan_only_close_never_asks_to_close_a_window(language, title) -> None:
    hass, store = _hass(language), _Store()
    room = _room(action="Close", active=True, configured_actuators={"exhaust_fan": "fan.bad", "mechanical_exhaust_active": True})
    _run(hass, store, {"bad": room}, T0)
    push = _push(hass)
    assert push["title"] == title
    assert "Fenster" not in push["title"] + push["message"] and "window" not in push["title"] + push["message"]


@pytest.mark.parametrize(("key", "title"), [("failed_off", "Lüfter ausschalten"), ("failed_on", "Lüfter einschalten"), ("partial", "Lüfter prüfen")])
def test_f1_a_fan_task_names_the_fan(key, title) -> None:
    room = {"name": "Bad", "fan_automation": {"user_action_needed": True, "label_key": key}}
    event = "close" if key == "failed_off" else "ventilate"
    from custom_components.freshairiq import notification_text
    original = notification_text.handled_label
    notification_text.handled_label = lambda _room, _code: "x"
    try:
        assert room_title(event, room) == f"FreshAirIQ · Bad · {title}"
    finally:
        notification_text.handled_label = original


def test_f2_a_house_aligned_action_never_borrows_contradicting_room_reasons() -> None:
    hass, store = _hass(), _Store()
    wait = _room(action="Wait", house_aligned_action="ventilate", configured_actuators={},
                 recommendation_reasons=["Lüften noch nicht wirksam genug: Außen-/Referenzluft ist nur 1.0 g/m³ trockener; benötigt werden etwa 2.5 g/m³"])
    _run(hass, store, {"bad": wait}, T0)
    push = _push(hass)
    assert push["title"] == "FreshAirIQ · Bad · Jetzt lüften"
    assert "Warum" not in push["message"] and "nicht wirksam" not in push["message"] and "\n" not in push["message"]


def test_f1_f2_house_text_is_ordered_and_an_automatic_house_airing_is_a_status() -> None:
    iq = {"kind": "ventilate", "title": "Jetzt lüften", "instruction": "Bad öffnen", "summary": "Etwa 300 ml entfernbar",
          "reasons": ["Grund 1", "Grund 2", "Grund 3", "Grund 4"], "secondary": "Danach schließen", "room_keys": ["bad"]}
    title, text = _house_message(iq, {"bad": _room()})
    assert title == "FreshAirIQ · Jetzt lüften"
    assert text.split("\n") == ["Bad öffnen Alternativ den Lüfter einschalten (Bad).", "Etwa 300 ml entfernbar", "Warum:",
                                "• Grund 1", "• Grund 2", "• Grund 3", "Danach schließen"]
    auto = {"kind": "close", "title": "Jetzt schließen", "instruction": "Bad schließen", "room_keys": ["bad"]}
    title, text = _house_message(auto, {"bad": _auto_fan_room()})
    assert title == "FreshAirIQ · Automatische Lüftung"
    assert text == "Bad: Lüftungsziel erreicht – FreshAirIQ prüft kurz und schaltet die Lüftung dann aus."


def test_f2_helpers() -> None:
    assert message_body("Jetzt lüften.", ["", None, "a"], ["", "Detail"]) == "Jetzt lüften.\nWarum:\n• a\nDetail"
    assert message_body("Jetzt lüften.") == "Jetzt lüften."
    assert speech_text("Jetzt lüften.\nWarum:\n• a\n• b!\n\nDetail") == "Jetzt lüften. Warum: a. b! Detail."
    assert room_title("mould", {"key": "bad"}) == "FreshAirIQ · bad"


# --- F3: the reason names the threshold the decision used --------------------------------------

def _ref_rh(delta, temp, rh, ref_t):
    """Reference humidity at ``ref_t`` that is ``delta`` g/m³ drier than the room."""
    target, low, high = absolute_humidity(temp, rh) - delta, 1.0, 100.0
    for _ in range(60):
        mid = (low + high) / 2
        low, high = (mid, high) if absolute_humidity(ref_t, mid) < target else (low, mid)
    return (low + high) / 2


def _reasons(rh, delta, *, source=False, latched=False, profile="comfort"):
    options = {**DEFAULT_OPTIONS, "operating_profile": profile}
    room = RoomInput("bad", "Bad", 22.0, rh, 15.0, _ref_rh(delta, 22.0, rh, 15.0), 30.0, False, 0, moisture_source_active=source,
                     moisture_source_label="Dusche", moisture_source_confidence=72, moisture_source_rate_ml_min=5.0, ventilation_latched=latched)
    result = evaluate_room(room, options, False)
    action, _text, reasons = _recommendation(result, options, pollen=0.0, co2=None, airflow=1.0, wind_bearing=None, wind_speed=None,
                                             ventilation_latched=latched)
    return action, reasons


def test_f3_an_active_source_needs_only_the_close_threshold() -> None:
    action, reasons = _reasons(63.0, 2.3, source=True)
    assert action == "Ventilate"
    assert "Außen-/Referenzluft ist 2.3 g/m³ trockener; bei aktiver Feuchtequelle genügen 0.4 g/m³" in reasons
    assert not any("mindestens 2.5" in r for r in reasons)
    assert "Dusche wahrscheinlich aktiv (Modellindikator 72/100); interne Feuchteproduktion etwa 300 ml/h" in reasons
    assert not any("Sicherheit" in r or "72 %" in r for r in reasons)


def test_f3_without_a_source_2_3_is_not_enough_and_2_6_meets_the_normal_threshold() -> None:
    assert _reasons(63.0, 2.3)[0] == "Wait"
    action, reasons = _reasons(63.0, 2.6)
    assert action == "Ventilate" and "Außen-/Referenzluft ist 2.6 g/m³ trockener (mindestens 2.5 g/m³ nötig)" in reasons


@pytest.mark.parametrize(("rh", "delta", "kwargs", "needed"), [
    (70.0, 1.6, {}, "1.5"),                                  # high humidity
    (70.0, 3.0, {}, "1.5"),                                  # both met: the smaller one is needed
    (61.0, 2.2, {"latched": True}, "2.1"),                   # hysteresis: 62 − 2 %, 2.5 − 0.4 g/m³
    (61.0, 2.2, {"profile": "dehumidify"}, "2.1"),           # dehumidify: 62 − 2 %, 2.5 × 0.85 g/m³
    (60.0, 1.8, {"profile": "dehumidify", "latched": True}, "1.7"),
])
def test_f3_hysteresis_profile_and_high_humidity(rh, delta, kwargs, needed) -> None:
    action, reasons = _reasons(rh, delta, **kwargs)
    assert action == "Ventilate"
    assert f"Außen-/Referenzluft ist {delta:.1f} g/m³ trockener (mindestens {needed} g/m³ nötig)" in reasons


def test_f3_critical_co2_states_no_dryness_threshold() -> None:
    options = dict(DEFAULT_OPTIONS)
    room = RoomInput("bad", "Bad", 22.0, 50.0, 15.0, _ref_rh(0.5, 22.0, 50.0, 15.0), 30.0, False, 0, co2=1600.0)
    result = evaluate_room(room, options, False)
    action, _text, reasons = _recommendation(result, options, pollen=0.0, co2=1600.0, airflow=1.0, wind_bearing=None, wind_speed=None)
    assert action == "Ventilate" and not any("trockener" in r for r in reasons)


# --- F4: room push retry -------------------------------------------------------------------

def test_f4_a_missing_service_gets_the_push_once_it_is_back() -> None:
    hass, store = _hass(available=()), _Store()
    rooms = {"bad": _room()}
    _run(hass, store, rooms, T0)
    assert hass.services.calls == [] and store.room("bad")[PUSH_PENDING]["action"] == "Ventilate"
    _run(hass, store, rooms, T0 + timedelta(seconds=30))  # still missing, and not yet a minute
    hass.services.available.add("phone")
    _run(hass, store, rooms, T0 + timedelta(seconds=45))
    assert hass.services.calls == []  # at most once a minute
    _run(hass, store, rooms, T0 + timedelta(minutes=1, seconds=30))
    assert len(hass.services.calls) == 1 and _push(hass)["title"] == "FreshAirIQ · Bad · Jetzt lüften"
    assert PUSH_PENDING not in store.room("bad")
    for minute in (3, 5, 30):
        _run(hass, store, rooms, T0 + timedelta(minutes=minute))
    assert len(hass.services.calls) == 1 and [e["type"] for e in _events(hass)] == ["ventilate"]  # the event once


def test_f4_after_a_restart_the_push_follows_once() -> None:
    hass, store = _hass(available=()), _Store()
    rooms = {"bad": _room()}
    _run(hass, store, rooms, T0)
    restarted = _Store()
    restarted.data, restarted.rooms = copy.deepcopy(store.data), copy.deepcopy(store.rooms)
    hass2 = _hass()
    for minute in (2, 3, 4):
        _run(hass2, restarted, rooms, T0 + timedelta(minutes=minute))
    assert len(hass2.services.calls) == 1 and _events(hass2) == []


def test_f4_the_retry_ends_after_its_window() -> None:
    hass, store = _hass(available=()), _Store()
    rooms = {"bad": _room()}
    _run(hass, store, rooms, T0)
    hass.services.available.add("phone")
    _run(hass, store, rooms, T0 + timedelta(minutes=31))
    assert hass.services.calls == [] and PUSH_PENDING not in store.room("bad")


def test_f4_no_late_push_once_the_action_changed_or_was_done() -> None:
    hass, store = _hass(available=()), _Store()
    _run(hass, store, {"bad": _room()}, T0)
    hass.services.available.add("phone")
    _run(hass, store, {"bad": _room(active=True, action="Continue ventilating")}, T0 + timedelta(minutes=2))
    _run(hass, store, {"bad": _room(active=True, action="Continue ventilating")}, T0 + timedelta(minutes=4))
    assert hass.services.calls == []
    # opened: the ventilate push of the same action is no longer valid either
    hass, store = _hass(available=()), _Store()
    _run(hass, store, {"bad": _room()}, T0)
    hass.services.available.add("phone")
    _run(hass, store, {"bad": _room(active=True)}, T0 + timedelta(minutes=2))
    assert hass.services.calls == [] and PUSH_PENDING not in store.room("bad")


def test_f4_a_close_push_is_retried_and_close_is_stored_only_once_it_is_out() -> None:
    hass, store = _hass(available=()), _Store()
    room = _room(action="Close", active=True, configured_actuators={"window_open": True})
    _run(hass, store, {"bad": room}, T0)
    assert "last_close_message_at" not in store.room("bad")
    hass.services.available.add("phone")
    _run(hass, store, {"bad": room}, T0 + timedelta(minutes=2))
    assert len(hass.services.calls) == 1 and store.room("bad")["last_close_message_at"] == (T0 + timedelta(minutes=2)).isoformat()
    # GitHub #15 still holds: no "ventilate" right after the close message
    _run(hass, store, {"bad": _room()}, T0 + timedelta(minutes=5))
    assert len(hass.services.calls) == 1


def test_f4_with_pushes_off_close_is_stored_with_the_event() -> None:
    hass, store = _hass(), _Store()
    room = _room(action="Close", active=True, configured_actuators={"window_open": True})
    _run(hass, store, {"bad": room}, T0, _options())
    assert store.room("bad")["last_close_message_at"] == T0.isoformat() and PUSH_PENDING not in store.room("bad")


def test_f4_two_targets_one_accepted_means_no_duplicate() -> None:
    # 0.26.7.2: the configured "tablet" without a service is waited for within the retry window (not given up at once)
    hass, store = _hass(), _Store()
    options = _push_options(notification_targets=["phone", "tablet"])
    rooms = {"bad": _room()}
    for minute in (0, 2, 4):
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), options)
    assert len(hass.services.calls) == 1 and PUSH_PENDING in store.room("bad")
    for minute in (31, 33, 35):                                                       # the window is over: done, nothing more
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), options)
    assert len(hass.services.calls) == 1 and PUSH_PENDING not in store.room("bad")


@pytest.mark.parametrize("options", [
    _push_options(notify_ventilate=False),                                           # disabled
    _push_options(notification_room_keys=["kueche"]),                                 # room not selected
    _push_options(notification_scope="house"),                                        # scope
    _push_options(suppress_notifications_at_night=True, night_start_hour="09:00", night_end_hour="11:00"),  # night
    _push_options(notify_only_when_home=True, adult_presence_entities=["person.a"]),  # presence: away
])
def test_f4_a_held_back_push_is_not_retried(options) -> None:
    hass, store = _hass(states={"person.a": SimpleNamespace(state="not_home", entity_id="person.a")}), _Store()
    rooms = {"bad": _room()}
    _run(hass, store, rooms, T0, options)
    assert PUSH_PENDING not in store.room("bad")
    later = {**options, "notify_ventilate": True, "notification_room_keys": [], "notification_scope": "both",
             "suppress_notifications_at_night": False, "notify_only_when_home": False}
    for minute in (2, 4):
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), later)
    assert hass.services.calls == [] and len(_events(hass)) == 1


def test_f4_a_push_inside_the_cooldown_is_not_sent_again() -> None:
    hass, store = _hass(), _Store()
    store.data["notifications"] = {"ventilate:bad": (T0 - timedelta(minutes=10)).isoformat()}
    for minute in (0, 2, 4):
        _run(hass, store, {"bad": _room()}, T0 + timedelta(minutes=minute))
    assert hass.services.calls == [] and PUSH_PENDING not in store.room("bad")


def test_f4_an_exception_of_the_notify_service_is_retried() -> None:
    hass, store = _hass(), _Store()

    async def broken(domain, service, data, blocking=False):
        raise RuntimeError("service down")

    working = hass.services.async_call
    hass.services.async_call = broken
    _run(hass, store, {"bad": _room()}, T0)
    assert store.room("bad")[PUSH_PENDING]["first_at"] == T0.isoformat()
    _run(hass, store, {"bad": _room()}, T0 + timedelta(minutes=1))  # fails again: the window still counts from the first try
    assert store.room("bad")[PUSH_PENDING]["first_at"] == T0.isoformat()
    hass.services.async_call = working
    _run(hass, store, {"bad": _room()}, T0 + timedelta(minutes=2))
    assert len(hass.services.calls) == 1


def test_f4_record_and_damaged_state() -> None:
    mem = {"last_action": "Ventilate"}
    assert record_room_push(mem, {"action": None}, False, T0) is False
    assert record_room_push(mem, {"action": "Close"}, False, T0) is False  # not the room's action any more
    hass, store = _hass(), _Store()
    store.room("bad").update(last_action="Ventilate", action_notified_at=T0.isoformat(), **{PUSH_PENDING: "broken"})
    _run(hass, store, {"bad": _room()}, T0 + timedelta(minutes=1))
    assert PUSH_PENDING not in store.room("bad") and hass.services.calls == []


# --- 0.26.7.2 (#30): the room push names the cause the room model decided on ----------------------------------------

from custom_components.freshairiq.room_recommendation import benefit_close_text  # noqa: E402

_BENEFIT_REASON = benefit_close_text(8.0, 24.15, 65.0, {"target_rh": 58.0})


@pytest.mark.parametrize(("kind", "language", "lead"), [
    ("benefit_exhausted", "de", "Weiteres Lüften entfernt kaum noch Feuchtigkeit – das Feuchteziel ist noch nicht erreicht. Jetzt schließen."),
    ("benefit_exhausted", "en", "Further airing hardly removes moisture any more – the humidity target is not reached yet. Close now."),
    ("goals_reached", "de", "Feuchteziel erreicht – die Ziele des Raums sind erfüllt. Jetzt schließen."),
    ("goals_reached", "en", "Humidity target reached – the room's goals are met. Close now."),
    ("temperature_limit", "en", "Your temperature limit for airing is reached – close because of the temperature, not because enough moisture was removed. Close now."),
    ("air_no_longer_helps", "de", "Die Außenluft trocknet den Raum nicht mehr. Jetzt schließen."),
])
def test_the_room_close_push_names_the_actual_cause(kind, language, lead) -> None:
    hass, store = _hass(language), _Store()
    room = _room(action="Close", active=True, close_recommended=True, close_kind=kind, configured_actuators={"window_open": True},
                 recommendation_reasons=[_BENEFIT_REASON] if kind == "benefit_exhausted" else [])
    _run(hass, store, {"bad": room}, T0)
    push = _push(hass)
    assert push["message"].split("\n")[0] == lead
    if kind == "benefit_exhausted":
        assert "Feuchteziel erreicht" not in push["message"] and "target reached" not in push["message"].lower()
        assert ("Feuchteziel von 58 % noch nicht erreicht" if language == "de" else "humidity target of 58 % is not reached yet") in push["message"]
    event = _events(hass)[0]
    assert event["message"] == push["message"] and event["speech"].startswith(f"Bad: {lead}")
    # the same close is pushed once: further cycles, also with a new variant signature, send nothing more
    for minutes in (1, 2, 30):
        _run(hass, store, {"bad": {**room, "learning_samples": 90}}, T0 + timedelta(minutes=minutes))
    assert len(hass.services.calls) == 1


# --- 0.26.7.2 (support diagnosis 21.11.): one phone for two residents, one of them away ------------------------------------
def _shared_phone_options(order, ben_target="notify.phone"):
    profiles = {"adult:0": {"name": "Anna", "room_keys": ["bad"], "notification_targets": ["notify.phone"]},
                "adult:1": {"name": "Ben", "room_keys": ["bad"], "notification_targets": [ben_target]}}
    return _push_options(notification_targets=[], notify_only_when_home=True, adult_presence_entities=["person.anna", "person.ben"],
                         adult_resident_names="Anna, Ben", resident_room_profiles={slot: profiles[slot] for slot in order})


def _presence(ben="home"):
    return {"person.anna": SimpleNamespace(state="not_home", entity_id="person.anna"),
            "person.ben": SimpleNamespace(state=ben, entity_id="person.ben")}


HOUSE_IQ = {"kind": "ventilate", "title": "Jetzt lüften", "instruction": "Bad öffnen", "room_keys": ["bad"]}


@pytest.mark.parametrize("ben_target", ["notify.phone", "phone"])
@pytest.mark.parametrize("order", [("adult:0", "adult:1"), ("adult:1", "adult:0")], ids=["away_first", "home_first"])
@pytest.mark.parametrize("scope", ["room", "house"])
def test_shared_phone_the_present_resident_gets_the_push_once_also_after_a_retry(order, scope, ben_target) -> None:
    hass, store = _hass(available=(), states=_presence()), _Store()
    options = _shared_phone_options(order, ben_target)
    options["notification_scope"] = scope
    iq = HOUSE_IQ if scope == "house" else None
    _run(hass, store, {"bad": _room()}, T0, options, iq)
    assert hass.services.calls == []                                                   # the service is missing
    hass.services.available.add("phone")
    for minute in (2, 4, 6):
        _run(hass, store, {"bad": _room()}, T0 + timedelta(minutes=minute), options, iq)
    assert [(c[1], c[2]["message"][:5]) for c in hass.services.calls] == [("phone", "Ben, ")]


@pytest.mark.parametrize("order", [("adult:0", "adult:1"), ("adult:1", "adult:0")], ids=["anna_first", "ben_first"])
@pytest.mark.parametrize("scope", ["room", "house"])
def test_shared_phone_nobody_at_home_gets_nothing(order, scope) -> None:
    hass, store = _hass(states=_presence(ben="not_home")), _Store()
    options = _shared_phone_options(order)
    options["notification_scope"] = scope
    for minute in (0, 2, 4):
        _run(hass, store, {"bad": _room()}, T0 + timedelta(minutes=minute), options, HOUSE_IQ if scope == "house" else None)
    assert hass.services.calls == [] and PUSH_PENDING not in store.room("bad")


# --- 0.26.7.2 (owner order 21.11.): one recipient key in the delivery ledger, recipients that appear later -------------
def _close_room():
    return _room(action="Close", house_aligned_action="close", active=True)


CLOSE_IQ = {"kind": "close", "title": "Fenster schließen", "instruction": "Bad schließen", "room_keys": ["bad"]}


class _Flaky(_Services):
    """``a`` accepts, ``b`` raises (until healed)."""
    def __init__(self, available, broken=("b",)):
        super().__init__(available)
        self.broken = set(broken)

    async def async_call(self, domain, service, data=None, blocking=False):
        self.calls.append((domain, service, data))
        if service in self.broken:
            raise RuntimeError("Service unavailable")


def _scoped(scope, targets):
    return _push_options(notification_targets=targets, notification_scope=scope, notify_close=True)


@pytest.mark.parametrize("scope", ["room", "house"])
def test_retry_reaches_the_failed_recipient_and_never_the_accepted_one_under_its_alias(scope) -> None:
    hass, store = _hass(available=("a", "b")), _Store()
    hass.services = _Flaky({"a", "b"})
    iq = CLOSE_IQ if scope == "house" else None
    rooms = {"bad": _close_room()}
    _run(hass, store, rooms, T0, _scoped(scope, ["notify.a", "notify.b"]), iq)
    hass.services.broken.clear()
    for minute in (2, 4, 6):                                                           # "a" now listed as "a" (alias)
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), _scoped(scope, ["a", "notify.b"]), iq)
    assert [c[1] for c in hass.services.calls] == ["a", "b", "b"]
    assert store.data.get("notification_deliveries") == {}


@pytest.mark.parametrize("scope", ["room", "house"])
def test_a_ledger_in_the_old_spelling_is_read_by_recipient(scope) -> None:
    hass, store = _hass(), _Store()
    hass.services = _Flaky({"a", "b"})
    iq = CLOSE_IQ if scope == "house" else None
    rooms = {"bad": _close_room()}
    _run(hass, store, rooms, T0, _scoped(scope, ["a", "b"]), iq)
    (key, entry), = store.data["notification_deliveries"].items()
    assert entry["accepted"] == ["notify.a"] and entry["failed"] == {"notify.b": 1}
    # as written before 0.26.7.2: the spelling of the options, no start time
    store.data["notification_deliveries"][key] = {"signature": entry["signature"], "accepted": ["a"], "failed": {"b": 2}}
    _run(hass, store, rooms, T0 + timedelta(minutes=2), _scoped(scope, ["notify.a", "notify.b"]), iq)
    assert [c[1] for c in hass.services.calls] == ["a", "b", "b"]                      # "a" not again, "b" its third try
    assert store.data["notification_deliveries"] == {}                                 # the attempt limit is unchanged


@pytest.mark.parametrize("scope", ["room", "house"])
def test_a_recipient_whose_service_appears_later_gets_the_message_once(scope) -> None:
    hass, store = _hass(available=("a",)), _Store()
    iq = CLOSE_IQ if scope == "house" else None
    rooms, options = {"bad": _close_room()}, _scoped(scope, ["notify.a", "notify.b"])
    _run(hass, store, rooms, T0, options, iq)
    assert [c[1] for c in hass.services.calls] == ["a"]
    (entry,) = store.data["notification_deliveries"].values()
    assert entry["unavailable"] == {"notify.b": T0.isoformat()}                        # noted, the message stays open
    _run(hass, store, rooms, T0 + timedelta(minutes=2), options, iq)
    hass.services.available.add("b")
    for minute in (10, 12, 14):
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), options, iq)
    assert [c[1] for c in hass.services.calls] == ["a", "b"] and store.data["notification_deliveries"] == {}


@pytest.mark.parametrize("scope", ["room", "house"])
def test_a_notify_entity_that_appears_later_gets_it_once(scope) -> None:
    states = {}
    hass, store = _hass(available=("a", "send_message"), states=states), _Store()
    iq = CLOSE_IQ if scope == "house" else None
    rooms, options = {"bad": _close_room()}, _scoped(scope, ["notify.a", "entity:notify.tablet"])
    _run(hass, store, rooms, T0, options, iq)
    states["notify.tablet"] = SimpleNamespace(state="unknown", entity_id="notify.tablet")
    for minute in (3, 5):
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), options, iq)
    assert [c[1] for c in hass.services.calls] == ["a", "send_message"]
    assert hass.services.calls[1][2]["entity_id"] == "notify.tablet"


@pytest.mark.parametrize("scope", ["room", "house"])
def test_the_late_recipient_gets_nothing_after_the_window_or_for_a_done_recommendation(scope) -> None:
    iq = CLOSE_IQ if scope == "house" else None
    options = _scoped(scope, ["notify.a", "notify.b"])
    hass, store = _hass(available=("a",)), _Store()
    rooms = {"bad": _close_room()}
    for minute in (0, 10, 20, 31):
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), options, iq)
    hass.services.available.add("b")
    for minute in (33, 35):                                                           # after the retry window
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), options, iq)
    assert [c[1] for c in hass.services.calls] == ["a"]
    # done: the window closed while the service was missing; then the recommendation is over
    hass, store = _hass(available=("a",)), _Store()
    _run(hass, store, rooms, T0, options, iq)
    done_rooms = {"bad": _room(action="Wait", house_aligned_action="wait", active=False)}
    done_iq = {"kind": "wait", "title": "Warten", "instruction": "", "room_keys": []} if iq else None
    _run(hass, store, done_rooms, T0 + timedelta(minutes=2), options, done_iq)
    hass.services.available.add("b")
    for minute in (4, 6, 8):
        _run(hass, store, done_rooms, T0 + timedelta(minutes=minute), options, done_iq)
    assert [c[1] for c in hass.services.calls] == ["a"]


@pytest.mark.parametrize("scope", ["room", "house"])
def test_filters_presence_and_quiet_hours_stay_for_the_late_recipient(scope) -> None:
    iq = CLOSE_IQ if scope == "house" else None
    rooms = {"bad": _close_room()}
    states = {"person.anna": SimpleNamespace(state="home", entity_id="person.anna"),
              "person.ben": SimpleNamespace(state="home", entity_id="person.ben")}
    profiles = {"adult:0": {"name": "Anna", "room_keys": ["bad"], "notification_targets": ["notify.a"]},
                "adult:1": {"name": "Ben", "room_keys": ["bad"], "notification_targets": ["notify.b"]}}
    options = _push_options(notification_targets=[], notification_scope=scope, notify_close=True, notify_only_when_home=True,
                            adult_presence_entities=["person.anna", "person.ben"], adult_resident_names="Anna, Ben",
                            resident_room_profiles=profiles)
    hass, store = _hass(available=("a",), states=states), _Store()
    _run(hass, store, rooms, T0, options, iq)
    states["person.ben"] = SimpleNamespace(state="not_home", entity_id="person.ben")   # Ben leaves: no longer waited for
    hass.services.available.add("b")
    for minute in (2, 4):
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), options, iq)
    assert [c[1] for c in hass.services.calls] == ["a"] and store.data["notification_deliveries"] == {}
    quiet = {**_scoped(scope, ["notify.a", "notify.b"]), "suppress_notifications_at_night": True,
             "night_start_hour": "09:30", "night_end_hour": "11:00"}
    hass, store = _hass(available=("a",)), _Store()
    _run(hass, store, rooms, T0, _scoped(scope, ["notify.a", "notify.b"]), iq)
    hass.services.available.add("b")
    _run(hass, store, rooms, T0 + timedelta(minutes=2), quiet, iq)                     # quiet hours: held back
    assert [c[1] for c in hass.services.calls] == ["a"]


# --- 0.26.7.2 (owner order 21.11., third): the retry window counts from the first attempt, before every retry ----------
def _restarted(store):
    fresh = _Store()
    fresh.data, fresh.rooms = json.loads(json.dumps(store.data)), json.loads(json.dumps(store.rooms))
    return fresh


@pytest.mark.parametrize("restart", [False, True], ids=["running", "after_restart"])
@pytest.mark.parametrize("rounds", [False, True], ids=["no_rounds_between", "rounds_between"])
@pytest.mark.parametrize("minute,b_gets", [(29, 1), (31, 0)])
@pytest.mark.parametrize("scope", ["room", "house"])
def test_the_late_recipient_once_within_the_window_never_after_it_and_a_never_again(scope, minute, b_gets, rounds, restart) -> None:
    iq = CLOSE_IQ if scope == "house" else None
    rooms = {"bad": _close_room()}
    hass, store = _hass(available=("a",)), _Store()
    _run(hass, store, rooms, T0, _scoped(scope, ["notify.a", "notify.b"]), iq)
    for between in (range(2, minute - 1, 3) if rounds else ()):                       # B still missing; "a" also as "a"
        _run(hass, store, rooms, T0 + timedelta(minutes=between), _scoped(scope, ["a" if between % 2 else "notify.a", "notify.b"]), iq)
    if restart:
        store, calls = _restarted(store), hass.services.calls
        hass = _hass(available=("a",)); hass.services.calls = calls
    hass.services.available.add("b")
    for late in (minute, minute + 1, minute + 3):
        _run(hass, store, rooms, T0 + timedelta(minutes=late), _scoped(scope, ["a", "notify.b"]), iq)
    sent = [c[1] for c in hass.services.calls]
    assert (sent.count("a"), sent.count("b")) == (1, b_gets)


@pytest.mark.parametrize("scope", ["room", "house"])
def test_a_new_recommendation_with_the_same_text_is_delivered_again(scope) -> None:
    iq = CLOSE_IQ if scope == "house" else None
    hass, store = _hass(available=("a",)), _Store()
    options = _scoped(scope, ["notify.a", "notify.b"])
    _run(hass, store, {"bad": _close_room()}, T0, options, iq)                          # "b" missing: not done
    wait_iq = {"kind": "wait", "title": "Warten", "instruction": "", "room_keys": []} if iq else None
    _run(hass, store, {"bad": _room(action="Wait", house_aligned_action="wait", active=False)}, T0 + timedelta(minutes=5), options, wait_iq)
    later = T0 + timedelta(minutes=200)                                                 # after the cooldown: the same close again
    _run(hass, store, {"bad": _close_room()}, later, options, iq)
    assert [c[1] for c in hass.services.calls] == ["a", "a"]


# GitHub #33 (0.26.7.3): the same room recommendation with a reason text that changes every evaluation is one message –
# the recipients that accepted it and the time of the first attempt stay; only the open recipient is tried again.
def _reasoned(i):
    return {"bad": _room(action="Ventilate", house_aligned_action="ventilate", humidity=70 + i % 3,
                         recommendation_reasons=[f"Raumluftfeuchte {70 + i % 3} % ist zu hoch (Grenze 68 %)", f"Aktuell sind etwa {120 + 7 * i} ml Feuchtigkeit entfernbar"])}


@pytest.mark.parametrize("b_back,b_gets", [(None, 0), (12, 1), (31, 0)], ids=["b_never", "b_back_in_window", "b_back_after_window"])
def test_a_changing_reason_never_repeats_the_push_for_an_accepted_recipient(b_back, b_gets) -> None:
    options = _scoped("room", ["notify.a", "notify.b"])
    assert options["notification_cooldown_min"] == 90
    hass, store = _hass(available=("a",)), _Store()
    texts = set()
    for i, minute in enumerate(range(0, 46, 2)):
        if b_back is not None and minute >= b_back:
            hass.services.available.add("b")
        _run(hass, store, _reasoned(i), T0 + timedelta(minutes=minute), options)
        texts.add(json.dumps(_reasoned(i)))
    assert len(texts) > 20                                                            # the wording changed every time
    calls = [c[1] for c in hass.services.calls]
    assert calls.count("a") == 1 and calls.count("b") == b_gets, calls


@pytest.mark.parametrize("b_back,b_gets", [(None, 0), (12, 1), (31, 0)], ids=["b_never", "b_back_in_window", "b_back_after_window"])
def test_an_update_from_0_26_7_2_keeps_the_open_delivery_of_the_same_recommendation(b_back, b_gets, monkeypatch) -> None:
    """#33 on update: the ledger 0.26.7.2 wrote (text signature) is taken over – A accepted, B was missing."""
    from custom_components.freshairiq import notifications
    from custom_components.freshairiq.notification_policy import push_episode

    options = _scoped("room", ["notify.a", "notify.b"])
    hass, store = _hass(available=("a",)), _Store()
    # 0.26.7.2 told the room messages apart by their text
    monkeypatch.setattr(notifications, "push_message", lambda store, room_key, event, reminder, text:
                        {"signature": text, "episode": push_episode(store, room_key, event, reminder)})
    _run(hass, store, _reasoned(0), T0, options)
    ledger = dict(store.data["notification_deliveries"])
    assert [c[1] for c in hass.services.calls] == ["a"] and len(ledger) == 1
    (key, entry), = ledger.items()
    assert "|" in entry["signature"] and entry["accepted"] == ["notify.a"] and entry["unavailable"]
    monkeypatch.undo()
    store, calls = _restarted(store), hass.services.calls                              # restart with 0.26.7.3
    hass = _hass(available=("a",)); hass.services.calls = calls
    for i, minute in enumerate(range(2, 46, 2), start=1):
        if b_back is not None and minute >= b_back:
            hass.services.available.add("b")
        _run(hass, store, _reasoned(i), T0 + timedelta(minutes=minute), options)
        current = store.data.get("notification_deliveries", {}).get(key)
        if current is not None:                                                        # taken over, not started anew
            assert current["first_at"] == entry["first_at"] and "notify.a" in current["accepted"]
    calls = [c[1] for c in hass.services.calls]
    assert calls.count("a") == 1 and calls.count("b") == b_gets, calls


def test_an_update_from_0_26_7_1_sends_a_new_recommendation_to_both_phones_once(monkeypatch) -> None:
    """A partial delivery of 0.26.7.1 (ledger without episode or first attempt), then "ventilate → wait → ventilate":
    the new recommendation reaches both phones exactly once – the old history of that room action is not taken over."""
    from custom_components.freshairiq import notifications
    from custom_components.freshairiq.notification_policy import push_episode

    options = _scoped("room", ["notify.a", "notify.b"])
    hass, store = _hass(available=("a",)), _Store()
    monkeypatch.setattr(notifications, "push_message", lambda store, room_key, event, reminder, text:
                        {"signature": text, "episode": push_episode(store, room_key, event, reminder)})
    _run(hass, store, _reasoned(0), T0, options)
    monkeypatch.undo()
    for entry in store.data["notification_deliveries"].values():                     # what 0.26.7.1 kept
        entry.pop("episode"); entry.pop("first_at")
    assert [c[1] for c in hass.services.calls] == ["a"]
    store, calls = _restarted(store), hass.services.calls
    hass = _hass(available=("a", "b")); hass.services.calls = calls
    wait = {"bad": _room(action="Wait", house_aligned_action="wait", humidity=60)}
    _run(hass, store, wait, T0 + timedelta(minutes=4), options)
    for i, minute in enumerate(range(8, 40, 2)):                                       # the same text again and again
        _run(hass, store, _reasoned(0), T0 + timedelta(minutes=minute), options)
    after = [c[1] for c in hass.services.calls][1:]
    assert after.count("a") == 1 and after.count("b") == 1, after


@pytest.mark.parametrize("stored", ["no_episode", "other_episode", "same_text_before_the_recommendation"])
def test_a_room_ledger_of_another_or_no_recommendation_is_never_taken_over(stored) -> None:
    from custom_components.freshairiq.notification_policy import delivery_ledger
    old = {"signature": "Bad|Jetzt lüften", "accepted": ["notify.a"], "failed": {}, "attempt_at": "2026-10-09T10:00:00+00:00"}
    if stored == "same_text_before_the_recommendation":                              # 0.26.7.1, provably older
        old["signature"] = "ventilate|bad"
    if stored == "other_episode":
        old.update(episode="2026-10-09T09:00:00+00:00", first_at="2026-10-09T09:00:00+00:00")
    data = {"notification_deliveries": {"ventilate:bad": old}}
    entry = delivery_ledger(data, "ventilate:bad", "ventilate|bad", T0, str, "2026-10-09T10:05:00+00:00", True)
    assert entry["accepted"] == [] and entry["episode"] == "2026-10-09T10:05:00+00:00"
    # a house message keeps reading a ledger without episode as its own, as before
    house = {"notification_deliveries": {"iq_close:house": {"signature": "s", "accepted": ["notify.a"], "failed": {}}}}
    assert delivery_ledger(house, "iq_close:house", "s", T0, str, "previous")["accepted"] == ["notify.a"]


# --- GitHub #36: Companion pushes of one recommendation replace each other ---------------------------------------------

PHONE = "notify.mobile_app_pixel"


def _tagged(hass, store, rooms, now, options, iq=None, entry_id="E1"):
    data = {"rooms": rooms, **({"intelligent_recommendation": iq} if iq else {})}
    return asyncio.run(process_notifications(hass, store, data, options, now, [], entry_id))


def _phone_options(**extra):
    return _push_options(notification_targets=[PHONE], **extra)


def _sent(hass):
    return [(service, data) for _domain, service, data in hass.services.calls]


def test_36_ventilate_then_close_of_one_room_share_its_tag_on_the_companion_app() -> None:
    hass, store = _hass(available=("mobile_app_pixel",)), _Store()
    options = _phone_options(notification_scope="room")
    _tagged(hass, store, {"bad": _room()}, T0, options)
    close = _room(action="Close", active=True, configured_actuators={"window_open": True})
    _tagged(hass, store, {"bad": close}, T0 + timedelta(minutes=10), options)
    sent = _sent(hass)
    assert [service for service, _ in sent] == ["mobile_app_pixel", "mobile_app_pixel"]
    assert sent[0][1]["title"] == "FreshAirIQ · Bad · Jetzt lüften" and sent[1][1]["title"] == "FreshAirIQ · Bad · Jetzt schließen"
    assert sent[0][1]["data"] == sent[1][1]["data"] == {"tag": "freshairiq-E1-room-bad"}
    # the HA event keeps its fields (no tag there)
    assert all(set(event) == EVENT_FIELDS for event in _events(hass))


def test_36_cooling_and_reminders_keep_the_room_tag_other_rooms_and_installations_their_own() -> None:
    hass, store = _hass(available=("mobile_app_pixel",)), _Store()
    options = _phone_options(notification_scope="room", action_reminder_min=15)
    rooms = {"bad": _room(action="Ventilate for cooling", configured_actuators={}),
             "kueche": _room(key="kueche", name="Küche", action="Close", active=True, configured_actuators={"window_open": True})}
    _tagged(hass, store, rooms, T0, options)
    _tagged(hass, store, rooms, T0 + timedelta(minutes=15), options)
    tags = {(data["title"], data["data"]["tag"]) for _service, data in _sent(hass)}
    assert ("FreshAirIQ · Bad · Kühlen", "freshairiq-E1-room-bad") in tags
    assert ("FreshAirIQ · Küche · Jetzt schließen", "freshairiq-E1-room-kueche") in tags
    assert any(title.startswith("FreshAirIQ · Küche · Erinnerung") and tag == "freshairiq-E1-room-kueche" for title, tag in tags)
    other = _hass(available=("mobile_app_pixel",))
    _tagged(other, _Store(), {"bad": _room()}, T0, options, entry_id="E2")
    assert _sent(other)[0][1]["data"] == {"tag": "freshairiq-E2-room-bad"}


def test_36_the_house_recommendation_has_its_own_tag_warnings_and_status_have_none() -> None:
    hass, store = _hass(available=("mobile_app_pixel",)), _Store()
    iq = {"kind": "ventilate", "status": "ventilate", "room_keys": ["bad"], "title": "Jetzt lüften", "instruction": "Fenster im Bad öffnen"}
    _tagged(hass, store, {"bad": _room()}, T0, _phone_options(notification_scope="both"), iq)
    by_title = {data["title"]: data for _service, data in _sent(hass)}
    assert by_title["FreshAirIQ · Jetzt lüften"]["data"] == {"tag": "freshairiq-E1-house"}
    assert by_title["FreshAirIQ · Bad · Jetzt lüften"]["data"] == {"tag": "freshairiq-E1-room-bad"}
    # a sensor warning of the house and a mould warning of the room are never replaced by a recommendation
    hass, store = _hass(available=("mobile_app_pixel",)), _Store()
    sensor = {"kind": "sensor", "status": "sensor", "room_keys": ["bad"], "title": "Sensor prüfen", "instruction": "Sensor im Bad prüfen"}
    mould = _room(action="Okay", house_aligned_action="okay", mould_level="High", surface_rh=88)
    _tagged(hass, store, {"bad": mould}, T0, _phone_options(notification_scope="both"), sensor)
    sent = _sent(hass)
    assert sent and all("data" not in data for _service, data in sent)
    assert any("Schimmelrisiko" in data["message"] for _service, data in sent)
    # an automatic fan airing is a status: no tag either
    hass, store = _hass(available=("mobile_app_pixel",)), _Store()
    _tagged(hass, store, {"bad": _auto_fan_room()}, T0, _phone_options(notification_scope="both"))
    assert _sent(hass) and all("data" not in data for _service, data in _sent(hass))
    # "Lüften verschieben" (pollen) is a warning: the following "Jetzt lüften" of the house never replaces it
    hass, store = _hass(available=("mobile_app_pixel",)), _Store()
    pollen = {"kind": "pollen_wait", "status": "pollen_wait", "room_keys": ["bad"], "title": "Lüften verschieben",
              "instruction": "Pollenbelastung hoch – Fenster geschlossen lassen"}
    _tagged(hass, store, {"bad": _room()}, T0, _phone_options(notification_scope="house"), pollen)
    _tagged(hass, store, {"bad": _room()}, T0 + timedelta(minutes=20), _phone_options(notification_scope="house"), iq)
    sent = _sent(hass)
    assert [(service, data["title"]) for service, data in sent] == [("mobile_app_pixel", "FreshAirIQ · Lüften verschieben"),
                                                                    ("mobile_app_pixel", "FreshAirIQ · Jetzt lüften")]
    assert "data" not in sent[0][1] and sent[1][1]["data"] == {"tag": "freshairiq-E1-house"}


def test_36_only_direct_mobile_app_services_get_the_tag_mixed_recipients_keep_their_payload() -> None:
    states = {"notify.tablet": SimpleNamespace(state="unknown")}
    hass, store = _hass(available=("mobile_app_pixel", "familie", "send_message"), states=states), _Store()
    options = _push_options(notification_targets=[PHONE, "notify.familie", "entity:notify.tablet"], notification_scope="room")
    _tagged(hass, store, {"bad": _room()}, T0, options)
    sent = dict(_sent(hass))
    assert sent["mobile_app_pixel"]["data"] == {"tag": "freshairiq-E1-room-bad"}
    assert set(sent["familie"]) == {"title", "message"}                       # a group or another service: as before
    assert set(sent["send_message"]) == {"title", "message", "entity_id"} and sent["send_message"]["entity_id"] == "notify.tablet"
    # residents with their own wording reach their phone with the same tag
    hass, store = _hass(available=("mobile_app_ben", "familie")), _Store()
    options = _push_options(notification_targets=["notify.familie"], notification_scope="room", adult_resident_names="Ben",
                            resident_room_profiles={"adult:0": {"name": "Ben", "room_keys": ["bad"], "notification_targets": ["notify.mobile_app_ben"]}})
    _tagged(hass, store, {"bad": _room()}, T0, options)
    sent = _sent(hass)
    assert [(service, data.get("data")) for service, data in sent] == [("mobile_app_ben", {"tag": "freshairiq-E1-room-bad"}), ("familie", None)]
    assert sent[0][1]["message"].startswith("Ben, ") and not sent[1][1]["message"].startswith("Ben, ")


def test_36_without_an_entry_the_payload_stays_unchanged() -> None:
    hass, store = _hass(available=("mobile_app_pixel",)), _Store()
    _run(hass, store, {"bad": _room()}, T0, _phone_options(notification_scope="room"))
    assert set(_push(hass)) == {"title", "message"}


# --- 1.1.0: an error only the notify service's own result shows; a house retry window that ran out --------------------
class HomeAssistantError(Exception):
    """Stand-in for the error a notify integration raises while its call runs."""


class _Scheduled(_Services):
    """As in Home Assistant: a call that is only scheduled (``blocking=False``) never shows the service's error."""
    def __init__(self, available, fail_once=("b",)):
        super().__init__(available)
        self.fail_once, self.blocking = set(fail_once), []

    async def async_call(self, domain, service, data=None, blocking=False):
        self.calls.append((domain, service, data))
        self.blocking.append(blocking)
        if service in self.fail_once:
            self.fail_once.discard(service)
            if blocking:
                raise HomeAssistantError("Companion app not reachable")


@pytest.mark.parametrize("scope", ["room", "house"])
def test_an_error_raised_by_the_notify_service_is_retried_for_that_recipient_only(scope) -> None:
    hass, store = _hass(available=("a", "b")), _Store()
    hass.services = _Scheduled({"mobile_app_a", "mobile_app_b"}, fail_once=("mobile_app_b",))
    iq = CLOSE_IQ if scope == "house" else None
    rooms, options = {"bad": _close_room()}, _scoped(scope, ["notify.mobile_app_a", "notify.mobile_app_b"])
    _run(hass, store, rooms, T0, options, iq)
    trace = store.data["notification_diagnostics"]
    assert [c[1] for c in hass.services.calls] == ["mobile_app_a", "mobile_app_b"] and all(hass.services.blocking)
    assert [r["exception_type"] for r in trace if r["status"] == "failed"] == ["HomeAssistantError"]
    (entry,) = store.data["notification_deliveries"].values()
    assert entry["accepted"] == ["notify.mobile_app_a"] and entry["failed"] == {"notify.mobile_app_b": 1}
    for minute in (2, 4, 6):
        _run(hass, store, rooms, T0 + timedelta(minutes=minute), options, iq)
    # A never twice, B once more and then reached with the same message
    assert [c[1] for c in hass.services.calls] == ["mobile_app_a", "mobile_app_b", "mobile_app_b"]
    assert len({json.dumps(c[2], sort_keys=True) for c in hass.services.calls}) == 1
    assert store.data["notification_deliveries"] == {}
    # the HA event of the message was fired once, not again with the retried push
    kinds = [e["type"] for e in _events(hass)]
    assert all(kinds.count(kind) == 1 for kind in kinds) and ("house_close" in kinds if iq else "close" in kinds)
    # "sent" says the notify service accepted it – never that a phone showed it
    sent = [r for r in store.data["notification_diagnostics"] if r["status"] == "sent"]
    assert len(sent) == 2 and {r["delivery"] for r in sent} == {"service_accepted"}
    assert not {"delivery"} & {k for r in store.data["notification_diagnostics"] if r["status"] != "sent" for k in r}


def _house_round(hass, store, minute, iq=CLOSE_IQ):
    _run(hass, store, {"bad": _close_room()}, T0 + timedelta(minutes=minute), _scoped("house", ["notify.a"]), iq)


@pytest.mark.parametrize("restart", [False, True], ids=["running", "after_restart"])
def test_the_house_retry_window_opens_once_per_recommendation(restart) -> None:
    hass, store = _hass(available=()), _Store()
    for minute in (0, 15, 31):                                                         # no notify service at all
        _house_round(hass, store, minute)
    assert store.data.get("notification_deliveries") == {} and hass.services.calls == []
    if restart:
        calls, store = hass.services.calls, _restarted(store)
        hass = _hass(available=()); hass.services.calls = calls
    hass.services.available.add("a")
    for minute in (32, 34, 70):                                                        # the same recommendation: no new window
        _house_round(hass, store, minute)
    assert hass.services.calls == []
    trace = store.data["notification_diagnostics"]
    assert not [r for r in trace if r["status"] == "sent"] and "iq_close:house" not in store.data.get("notifications", {})
    # a really new recommendation is sent
    _house_round(hass, store, 71, {**CLOSE_IQ, "instruction": "Bad und Küche schließen", "room_keys": ["bad", "kueche"]})
    assert [c[1] for c in hass.services.calls] == ["a"]


def test_the_house_push_follows_when_the_service_returns_within_the_window() -> None:
    hass, store = _hass(available=()), _Store()
    for minute in (0, 15):
        _house_round(hass, store, minute)
    hass.services.available.add("a")
    for minute in (20, 22, 40):
        _house_round(hass, store, minute)
    assert [c[1] for c in hass.services.calls] == ["a"] and "house_delivery_expired_signature" not in store.data
    assert [r["delivery"] for r in store.data["notification_diagnostics"] if r["status"] == "sent"] == ["service_accepted"]


# --- 1.1.0: the mould warning follows the mould protection result that the dashboard shows -------------------------------
def _mould_room(protection=None, **extra):
    room = _room(**{"action": "Okay", "house_aligned_action": "okay", "active": False, "mould_level": "Elevated", "surface_rh": 72.0, **extra})
    return {**room, **({"mould_protection": protection} if protection is not None else {})}


@pytest.mark.parametrize(("language", "text"), [
    ("de", "Schimmelrisiko sehr hoch · Oberflächenfeuchte 100 % (Wandfühler)."),
    ("en", "Mould risk very high · surface humidity 100 % (wall sensor)."),
])
def test_the_mould_warning_names_the_protection_value_level_and_source(language, text) -> None:
    hass, store = _hass(language=language), _Store()
    wall = {"surface_rh": 100.0, "mould_level": "Very high", "source": "wall_sensor"}
    _run(hass, store, {"bad": _mould_room(wall)}, T0, _push_options(notification_scope="room", notify_mould=True))
    (event,) = [e for e in _events(hass) if e["type"] == "mould"]
    assert text in event["message"] and text in _push(hass)["message"]
    assert not any(word in event["message"] for word in ("72 %", "erhöht", "elevated", "Schimmelrisiko high"))


def test_the_mould_warning_stays_off_while_the_protection_says_elevated_and_never_reads_a_missing_value_as_0() -> None:
    options = _push_options(notification_scope="room", notify_mould=True)
    hass, store = _hass(), _Store()
    # the decision's own estimate says high (84 %), the mould protection 70 % "erhöht": no warning
    _run(hass, store, {"bad": _mould_room({"surface_rh": 70.0, "mould_level": "Elevated", "source": "wall_sensor"},
                                          mould_level="High", surface_rh=84.0)}, T0, options)
    assert not [e for e in _events(hass) if e["type"] == "mould"] and hass.services.calls == []
    # a high level without a value: the level only, never "0 %"
    _run(hass, store, {"bad": _mould_room({"surface_rh": None, "mould_level": "High", "source": "external_sensor"})}, T0, options)
    (event,) = [e for e in _events(hass) if e["type"] == "mould"]
    assert event["message"].startswith("Schimmelrisiko hoch.") and "%" not in event["message"]
    # no valid mould result: nothing to warn about
    hass, store = _hass(), _Store()
    _run(hass, store, {"bad": _mould_room({"surface_rh": None, "mould_level": None, "source": "internal_estimate"}, mould_level="Very high")}, T0, options)
    assert not [e for e in _events(hass) if e["type"] == "mould"]


@pytest.mark.parametrize(("language", "text"), [
    ("de", "Schimmelrisiko hoch · geschätzte Oberflächenfeuchte 88 %."), ("en", "Mould risk high · estimated surface humidity 88 %.")])
def test_a_room_without_the_mould_protection_block_keeps_its_own_warning(language, text) -> None:
    hass, store = _hass(language=language), _Store()
    _run(hass, store, {"bad": _mould_room(mould_level="High", surface_rh=88.0)}, T0, _push_options(notification_scope="room", notify_mould=True))
    assert text in _push(hass)["message"]


def test_running_counter_measures_and_the_mould_option_still_hold_the_warning_back() -> None:
    wall = {"surface_rh": 100.0, "mould_level": "Very high", "source": "wall_sensor"}
    hass, store = _hass(), _Store()
    _run(hass, store, {"bad": _mould_room(wall, active=True)}, T0, _push_options(notification_scope="room", notify_mould=True))
    assert not [e for e in _events(hass) if e["type"] == "mould"]
    hass, store = _hass(), _Store()
    _run(hass, store, {"bad": _mould_room(wall)}, T0, _push_options(notification_scope="room", notify_mould=False))
    assert [e["type"] for e in _events(hass)] == ["mould"] and hass.services.calls == []


def test_resident_profiles_without_a_phone_or_readable_profile_are_skipped() -> None:
    from custom_components.freshairiq.notification_policy import resident_profiles
    options = {"adult_resident_names": "Anna, Ben, Cem",
               "resident_room_profiles": {"adult:0": {"name": "Anna"}, "adult:1": "kaputt", "adult:2": {"notification_targets": ["notify.c"]}}}
    assert [(p["_slot"], p["name"], p["notification_targets"]) for p in resident_profiles(options)] == [("adult:2", "Cem", ["notify.c"])]


# --- 1.1.0: the expiry of a house push belongs to the recommendation, not to its text ---------------------------------
VENT_IQ = {"kind": "ventilate", "status": "ventilate", "title": "Jetzt lüften", "instruction": "Im Bad lüften", "room_keys": ["bad"]}
WAIT_IQ = {"kind": "wait", "status": "wait", "title": "Warten", "instruction": "Später lüften", "room_keys": ["bad"]}


def _vent_round(hass, store, minute, iq=VENT_IQ):
    options = _push_options(notification_targets=["notify.a"], notification_scope="house", notify_ventilate=True, notification_cooldown_min=0)
    _run(hass, store, {"bad": _room(action="Ventilate", house_aligned_action="ventilate")}, T0 + timedelta(minutes=minute), options, iq)


@pytest.mark.parametrize("restart", [False, True], ids=["running", "restart_after_expiry"])
def test_air_wait_air_with_the_same_text_opens_a_new_window_after_an_expired_one(restart) -> None:
    hass, store = _hass(available=()), _Store()
    for minute in (0, 15, 31):
        _vent_round(hass, store, minute)
    if restart:
        calls, bus, store = hass.services.calls, hass.bus, _restarted(store)
        hass = _hass(available=()); hass.services.calls, hass.bus = calls, bus
    hass.services.available.add("a")
    _vent_round(hass, store, 32)
    assert hass.services.calls == []                                              # the expired one stays out
    _vent_round(hass, store, 33, {**VENT_IQ, "instruction": "Im Bad jetzt lüften"})   # a new wording alone: no new window
    assert hass.services.calls == []
    _vent_round(hass, store, 40, WAIT_IQ)
    _vent_round(hass, store, 50)                                                  # a new recommendation, the same text
    _vent_round(hass, store, 52)
    assert [c[1] for c in hass.services.calls] == ["a"]
    kinds = [e["type"] for e in _events(hass)]
    assert kinds.count("house_ventilate") == 2 and kinds.count("house_wait") == 1
    sent = [r for r in store.data["notification_diagnostics"] if r["status"] == "sent"]
    assert len(sent) == 1 and sent[0]["event"] == "iq_ventilate"


def test_a_new_wording_keeps_the_window_and_its_recipients() -> None:
    hass, store = _hass(available=("a", "b")), _Store()
    hass.services = _Flaky({"a", "b"})
    options = _push_options(notification_targets=["notify.a", "notify.b"], notification_scope="house", notify_ventilate=True, notification_cooldown_min=0)
    room = {"bad": _room(action="Ventilate", house_aligned_action="ventilate")}
    _run(hass, store, room, T0, options, VENT_IQ)
    first = dict(store.data["notification_deliveries"]["iq_ventilate:house"])
    hass.services.broken.clear()
    _run(hass, store, room, T0 + timedelta(minutes=2), options, {**VENT_IQ, "instruction": "Im Bad jetzt lüften"})
    # B is reached with the new text, A never twice; the window started with the first attempt
    assert [c[1] for c in hass.services.calls] == ["a", "b", "b"] and first["first_at"] == T0.isoformat()
    assert store.data["notification_deliveries"] == {}


def test_an_expiry_marker_and_a_running_window_written_before_are_taken_over() -> None:
    # expired before the update: the same recommendation stays out, the next real one is sent
    hass, store = _hass(available=("a",)), _Store()
    store.data["house_delivery_expired_signature"] = "ventilate:bad:Im Bad lüften"
    _vent_round(hass, store, 0)
    _vent_round(hass, store, 1, {**VENT_IQ, "instruction": "Im Bad jetzt lüften"})
    assert hass.services.calls == [] and store.data["house_delivery_expired_signature"] == {"phase": 1}
    _vent_round(hass, store, 2, WAIT_IQ)
    _vent_round(hass, store, 3)
    assert [c[1] for c in hass.services.calls] == ["a"]
    # a marker of another recommendation is dropped; a running window keeps its first attempt and its recipients
    hass, store = _hass(available=("a", "b")), _Store()
    hass.services = _Flaky({"a", "b"})
    store.data.update({"house_delivery_expired_signature": "close:bad:Bad schließen", "notification_deliveries": {"iq_ventilate:house": {
        "signature": "ventilate:bad:Im Bad lüften", "episode": "None", "accepted": ["notify.a"], "failed": {"notify.b": 1},
        "first_at": (T0 - timedelta(minutes=5)).isoformat(), "attempt_at": (T0 - timedelta(minutes=1)).isoformat()}}})
    hass.services.broken.clear()
    options = _push_options(notification_targets=["notify.a", "notify.b"], notification_scope="house", notify_ventilate=True, notification_cooldown_min=0)
    _run(hass, store, {"bad": _room(action="Ventilate", house_aligned_action="ventilate")}, T0, options, VENT_IQ)
    assert [c[1] for c in hass.services.calls] == ["b"] and "house_delivery_expired_signature" not in store.data


# --- 1.1.0: the house push follows the running recommendation (kind and set of rooms) across updates -------------------
TWO_IQ = {**VENT_IQ, "instruction": "Im Bad und in der Küche lüften", "room_keys": ["bad", "kueche"]}
TWO_ROOMS = {"bad": _room(action="Ventilate", house_aligned_action="ventilate"),
             "kueche": _room(key="kueche", name="Küche", action="Ventilate", house_aligned_action="ventilate")}


def _two_targets(hass, store, minute, iq=TWO_IQ):
    options = _push_options(notification_targets=["notify.a", "notify.b"], notification_scope="house", notify_ventilate=True, notification_cooldown_min=0)
    _run(hass, store, TWO_ROOMS, T0 + timedelta(minutes=minute), options, iq)


# Stored at T0 by the house delivery of the build before the phases (1.0.0, the same as 1.1.0 CLEAN(4)): A accepted the
# house airing push, B failed once and is still open.
_STORED_BEFORE_PHASES = {
    "data": {"last_house_event_signature": "ventilate:bad:ventilate", "narrative_variants": {"_active_signature:room_notification:ventilate:bad": "room-notify|ventilate|bad|grundmodell", "_episode:room_notification:ventilate:bad": 1, "room_notification:ventilate:bad": {"episode": 1, "index": 0, "signature": "room-notify|ventilate|bad|grundmodell"}}, "notification_deliveries": {"iq_ventilate:house": {"accepted": ["notify.a"], "attempt_at": "2026-10-09T10:00:00+00:00", "episode": "None", "failed": {"notify.b": 1}, "first_at": "2026-10-09T10:00:00+00:00", "signature": "ventilate:bad:Im Bad lüften", "unavailable": {}}}, "notification_diagnostics": [{"available_service_count": 2, "event": "iq_ventilate", "exception_type": "RuntimeError", "reason": "notify_service_exception", "scope": "house", "status": "failed", "target_count": 2, "timestamp": "2026-10-09T10:00:00+00:00"}, {"available_service_count": 2, "event": "iq_ventilate", "scope": "house", "status": "sent", "target_count": 2, "timestamp": "2026-10-09T10:00:00+00:00"}], "notifications": {"event:house_ventilate:house": "2026-10-09T10:00:00+00:00", "event:ventilate:bad": "2026-10-09T10:00:00+00:00"}},
    "rooms": {"bad": {"action_notified_at": "2026-10-09T10:00:00+00:00", "action_reminders_sent": 0, "last_action": "Ventilate"}},
}


def _clean4_store(**stored):
    """State of the build before 1.1.0 CLEAN(5): a running house window (A accepted, B still open), no phase."""
    assert _STORED_BEFORE_PHASES["data"]["notification_deliveries"]["iq_ventilate:house"]["first_at"] == T0.isoformat()
    store = _Store()
    copied = json.loads(json.dumps(_STORED_BEFORE_PHASES))
    store.data.update({**copied["data"], **stored})
    store.rooms.update(copied["rooms"])
    return store


@pytest.mark.parametrize("restart", [False, True], ids=["running", "after_restart"])
@pytest.mark.parametrize("instruction", ["Im Bad lüften", "Im Bad jetzt lüften"], ids=["same_text", "new_text"])
def test_an_update_keeps_the_open_house_window_of_the_running_recommendation(instruction, restart) -> None:
    hass, store = _hass(available=("a", "b")), _clean4_store()
    hass.services = _Flaky({"a", "b"}, broken=())
    if restart:
        store = _restarted(store)
    _two_targets(hass, store, 2, {**VENT_IQ, "instruction": instruction})
    # only the waiting recipient, the first attempt stays the window's start
    assert [c[1] for c in hass.services.calls] == ["b"] and store.data["notification_deliveries"] == {}
    assert store.data["house_recommendation_phase"] == {"key": "ventilate:bad", "id": 1}
    _two_targets(hass, store, 4, {**VENT_IQ, "instruction": "Bad lüften"})
    assert [c[1] for c in hass.services.calls] == ["b"]


@pytest.mark.parametrize("restart", [False, True], ids=["running", "after_restart"])
@pytest.mark.parametrize("instruction", ["Im Bad lüften", "Im Bad jetzt lüften"], ids=["same_text", "new_text"])
def test_an_update_after_the_window_sends_the_running_recommendation_to_nobody(instruction, restart) -> None:
    hass, store = _hass(available=("a", "b")), _clean4_store()
    hass.services = _Flaky({"a", "b"}, broken=())
    _two_targets(hass, store, 32, {**VENT_IQ, "instruction": instruction})
    # A has it, B is not served after the window: the phase is done
    assert hass.services.calls == [] and store.data["notification_deliveries"] == {} and store.data["last_house_recommendation_phase"] == 1
    if restart:
        store = _restarted(store)
    _two_targets(hass, store, 34, {**VENT_IQ, "instruction": "Bad lüften"})
    assert hass.services.calls == []
    assert not [r for r in store.data["notification_diagnostics"] if r["status"] == "sent" and r["timestamp"] > T0.isoformat()]
    # air → wait → air: one push per recipient
    _two_targets(hass, store, 40, WAIT_IQ)
    _two_targets(hass, store, 50, VENT_IQ)
    assert [c[1] for c in hass.services.calls] == ["a", "b"]


def test_an_update_never_hands_an_old_window_or_marker_to_a_new_recommendation() -> None:
    # the window was opened before another house recommendation was handled: the airing now is a new one
    hass, store = _hass(available=("a", "b")), _clean4_store(last_house_recommendation_signature="wait:bad:Später lüften")
    hass.services = _Flaky({"a", "b"}, broken=())
    _two_targets(hass, store, 2, {**VENT_IQ, "instruction": "Im Bad jetzt lüften"})
    assert [c[1] for c in hass.services.calls] == ["a", "b"]
    # a window of other rooms is not taken over either
    hass, store = _hass(available=("a", "b")), _clean4_store()
    hass.services = _Flaky({"a", "b"}, broken=())
    _two_targets(hass, store, 2)
    assert [c[1] for c in hass.services.calls] == ["a", "b"]
    # an expiry marker of the same rooms in another order is kept, one of other rooms is dropped
    hass, store = _hass(available=("a", "b")), _Store()
    store.data["house_delivery_expired_signature"] = "ventilate:kueche,bad:Küche und Bad lüften"
    _two_targets(hass, store, 0)
    assert hass.services.calls == [] and store.data["house_delivery_expired_signature"] == {"phase": 1}
    hass, store = _hass(available=("a", "b")), _Store()
    store.data["house_delivery_expired_signature"] = "ventilate:bad:Im Bad lüften"
    _two_targets(hass, store, 0)
    assert [c[1] for c in hass.services.calls] == ["a", "b"] and "house_delivery_expired_signature" not in store.data


@pytest.mark.parametrize("restart", [False, True], ids=["running", "after_restart"])
def test_the_same_rooms_in_another_order_are_the_same_house_recommendation(restart) -> None:
    hass, store = _hass(available=("a", "b")), _Store()
    hass.services = _Flaky({"a", "b"})
    _two_targets(hass, store, 0)
    if restart:
        store = _restarted(store)
    hass.services.broken.clear()
    reverse = {**TWO_IQ, "room_keys": ["kueche", "bad"]}
    _two_targets(hass, store, 2, reverse)
    assert [c[1] for c in hass.services.calls] == ["a", "b", "b"] and store.data["notification_deliveries"] == {}
    _two_targets(hass, store, 4)
    _two_targets(hass, store, 6, {**reverse, "instruction": "Küche und Bad lüften"})
    assert len(hass.services.calls) == 3
    # display and events keep the order of the recommendation
    assert [e["room_keys"] for e in _events(hass) if e["type"] == "house_ventilate"][-1] == ["kueche", "bad"]
    if restart:
        store = _restarted(store)
    _two_targets(hass, store, 10, WAIT_IQ)
    _two_targets(hass, store, 20, reverse)
    _two_targets(hass, store, 22)
    assert [c[1] for c in hass.services.calls] == ["a", "b", "b", "a", "b"]


@pytest.mark.parametrize("handled", [False, True], ids=["window_open", "handled"])
def test_a_phase_stored_in_another_room_order_is_continued(handled) -> None:
    hass, store = _hass(available=("a", "b")), _Store()
    hass.services = _Flaky({"a", "b"}, broken=())
    store.data.update({"house_recommendation_phase": {"key": "ventilate:kueche,bad", "id": 4}, "notification_deliveries": {"iq_ventilate:house": {
        "signature": "ventilate:kueche,bad:Küche und Bad lüften", "episode": "phase:4", "accepted": ["notify.a"], "failed": {"notify.b": 1},
        "unavailable": {}, "first_at": T0.isoformat(), "attempt_at": T0.isoformat()}}})
    if handled:
        store.data.update({"last_house_recommendation_phase": 4, "notification_deliveries": {}})
    _two_targets(hass, store, 2)
    assert [c[1] for c in hass.services.calls] == ([] if handled else ["b"])
    assert store.data["house_recommendation_phase"] == {"key": "ventilate:kueche,bad", "id": 4}


def _two_targets_off(hass, store, minute, iq):
    options = _push_options(notifications_enabled=False, notification_targets=["notify.a", "notify.b"], notification_scope="house", notify_ventilate=True, notification_cooldown_min=0)
    _run(hass, store, TWO_ROOMS, T0 + timedelta(minutes=minute), options, iq)


@pytest.mark.parametrize("restart", [False, True], ids=["running", "restart_during_wait"])
@pytest.mark.parametrize("minute", [2, 32])
def test_after_an_update_a_wait_without_pushes_ends_the_old_window(minute, restart) -> None:
    hass, store = _hass(available=("a", "b")), _clean4_store()
    hass.services = _Flaky({"a", "b"}, broken=())
    _two_targets_off(hass, store, minute - 1, WAIT_IQ)
    assert hass.services.calls == [] and "iq_ventilate:house" not in store.data["notification_deliveries"]
    if restart:
        store = _restarted(store)
    for at, iq in ((minute, VENT_IQ), (minute + 2, {**VENT_IQ, "instruction": "Im Bad jetzt lüften"}), (minute + 40, VENT_IQ)):
        _two_targets(hass, store, at, iq)
    assert sorted(c[1] for c in hass.services.calls) == ["a", "b"] and store.data["notification_deliveries"] == {}


@pytest.mark.parametrize("restart", [False, True], ids=["running", "after_restart"])
@pytest.mark.parametrize("minute", [2, 32])
def test_after_an_update_the_running_airing_is_bound_while_pushes_are_off(minute, restart) -> None:
    hass, store = _hass(available=("a", "b")), _clean4_store()
    hass.services = _Flaky({"a", "b"}, broken=())
    _two_targets_off(hass, store, 1, {**VENT_IQ, "instruction": "Im Bad jetzt lüften"})
    window = store.data["notification_deliveries"]["iq_ventilate:house"]
    assert window["episode"] == "phase:1" and window["first_at"] == T0.isoformat() and window["accepted"] == ["notify.a"]
    if restart:
        store = _restarted(store)
    _two_targets(hass, store, minute, VENT_IQ)
    _two_targets(hass, store, minute + 2, VENT_IQ)
    assert [c[1] for c in hass.services.calls] == (["b"] if minute == 2 else []) and store.data["notification_deliveries"] == {}
    # an observed change opens a new phase, later the airing is sent to both once
    _two_targets(hass, store, 50, WAIT_IQ)
    _two_targets(hass, store, 60, VENT_IQ)
    assert sorted(c[1] for c in hass.services.calls) == sorted((["b"] if minute == 2 else []) + ["a", "b"])


def test_only_house_windows_written_before_the_phases_are_bound_or_dropped() -> None:
    from custom_components.freshairiq.notification_policy import house_phase
    data = {"last_house_recommendation_signature": "close:bad:Bad schließen", "notification_deliveries": {
        "iq_ventilate:house": {"signature": "ventilate:bad:Im Bad lüften", "episode": "close:bad:Bad schließen"},
        "iq_close:house": {"signature": "close:bad:Bad schließen", "episode": "None"},
        "iq_wait:house": {"signature": "wait:bad:Warten", "episode": "phase:3"},
        "iq_sensor:house": "kaputt",
        "ventilate|bad": {"signature": "ventilate|bad", "episode": None}}}
    assert house_phase(data, "ventilate", ["bad"]) == (1, True)
    assert set(data["notification_deliveries"]) == {"iq_ventilate:house", "iq_wait:house", "iq_sensor:house", "ventilate|bad"}
    assert data["notification_deliveries"]["iq_ventilate:house"]["episode"] == "phase:1"
    assert house_phase(data, "ventilate", ["bad"]) == (1, False)
    # before 0.26.7.2 (no episode): the running one keeps its signature, another phase drops it
    data["notification_deliveries"]["iq_close:house"] = old = {"signature": "close:bad:Bad schließen", "accepted": ["a"]}
    assert house_phase(data, "close", ["bad"]) == (2, True) and data["notification_deliveries"]["iq_close:house"] is old
    assert house_phase(data, "wait", ["bad"]) == (3, True) and "iq_close:house" not in data["notification_deliveries"]
    assert house_phase({"house_recommendation_phase": {"key": "ventilate:bad", "id": 2}, "notification_deliveries": []}, "ventilate", ["bad"]) == (2, False)
