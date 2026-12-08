"""Title and plain text of room and house messages (pure, 0.26.5.5 notification hotfix).

F1  The title names the effective action ("FreshAirIQ · Wohnzimmer · Jetzt lüften"); a reminder is
    marked as one. A status (FreshAirIQ switches the fan itself) names no task, and a close aired by
    the fan alone asks to switch the fan off, never to close a window.
F2  The body is plain text in a fixed order: the recommendation, then "Warum:" with at most three
    reasons, then details where there are any. A room's own reasons are only used while its own
    action is the action of the message: a house-aligned action never borrows the reasons of a
    contradicting room action.
"""
from __future__ import annotations

import math
from typing import Any

from .close_wording import fan_only
from .fan_automation import auto_start, fan_automation, handled_label
from .language_confidence import room_notification_message
from .surface_source import used_mould

ACTION_TITLES = {"ventilate": "Jetzt lüften", "close": "Jetzt schließen", "cool": "Kühlen"}
FAN_OFF_TITLE = "Lüfter ausschalten"
# the fan control asks for a hand (audit S08): the title names that task
_FAN_TASK_TITLES = {"failed_on": "Lüfter einschalten", "partial": "Lüfter prüfen", "failed_off": FAN_OFF_TITLE}
AUTO_HOUSE_TITLE = "Automatische Lüftung"
REASONS_HEADING = "Warum:"
BULLET = "• "
MAX_REASONS = 3
_RAW_ACTION = {"ventilate": "Ventilate", "cool": "Ventilate for cooling", "close": "Close"}
_EVENT_OF_ACTION = {"Ventilate": "ventilate", "Ventilate for cooling": "cool", "Close": "close"}


def _number(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def room_title(event: str, room: dict[str, Any], *, reminder: bool = False) -> str:
    """``FreshAirIQ · <Raum> · <Aktion>`` for a task, ``FreshAirIQ · <Raum>`` for anything else."""
    name = room.get("name") or room.get("key")
    action = ACTION_TITLES.get(event)
    if event in {"ventilate", "close"} and handled_label(room, event) and fan_automation(room).get("user_action_needed"):
        action = _FAN_TASK_TITLES.get(str(fan_automation(room).get("label_key")), action)
    elif event == "close" and fan_only(room):
        action = FAN_OFF_TITLE
    if not action:
        return f"FreshAirIQ · {name}"
    return f"FreshAirIQ · {name} · Erinnerung: {action}" if reminder else f"FreshAirIQ · {name} · {action}"


def message_body(recommendation: str, reasons: Any = (), details: Any = ()) -> str:
    """Recommendation, then "Warum:" with at most three reasons, then the details (one per line)."""
    lines = [str(recommendation or "").strip()]
    picked = [str(r).strip() for r in (reasons or []) if str(r or "").strip()][:MAX_REASONS]
    if picked:
        lines += [REASONS_HEADING, *(BULLET + reason for reason in picked)]
    lines += [str(detail or "").strip() for detail in details]
    return "\n".join(line for line in lines if line)


def room_reasons(event: str, room: dict[str, Any]) -> list[Any]:
    """The room's reasons – only while the room's own action is the action of the message."""
    return list(room.get("recommendation_reasons") or []) if room.get("action") == _RAW_ACTION.get(event) else []


def speech_text(message: str) -> str:
    """One readable line for voice output: bullets become sentences."""
    sentences = []
    for raw in str(message or "").split("\n"):
        line = raw.strip().removeprefix(BULLET.strip()).strip()
        if line:
            sentences.append(line if line[-1] in ".!?:" else f"{line}.")
    return " ".join(sentences)


def continuation(room: dict[str, Any]) -> str:
    """User-facing forecast using the configured horizon, never the internal 5-min gate."""
    horizon = max(int(round(_number(room.get("forecast_horizon_min", 5), 5.0))), 1)
    effect = _number(room.get("forecast_moisture_effect_ml", room.get("forecast_5_min_moisture_effect_ml", 0)))
    dt = _number(room.get("forecast_temperature_change_c", room.get("forecast_5_min_temperature_change_c", 0)))
    cost = max(_number(room.get("forecast_cost", room.get("next_5_min_cost", 0))), 0.0)
    moisture = f"−{round(abs(effect))} ml" if effect > 0 else f"+{round(abs(effect))} ml" if effect < 0 else "±0 ml"
    sign = "+" if dt > 0 else "−" if dt < 0 else "±"
    temp = f"{sign}{abs(dt):.1f} °C" if dt else "±0.0 °C"
    return f"Weitere {horizon} Min: {moisture} · Temperatur {temp} · Energiekosten ca. {cost:.2f} €"


# 13a (0.26.7.3): the cooling reason of the room, told with the direction of the moisture
_COOL_REASON = "Außenluft ist ausreichend kühler und der Feuchteeintrag bleibt vertretbar"


def cool_continuation(room: dict[str, Any]) -> str:
    """Cooling message: temperature and where the moisture goes, with the sign the room's moisture changes by."""
    horizon = max(int(round(_number(room.get("forecast_horizon_min", 5), 5.0))), 1)
    effect = _number(room.get("forecast_moisture_effect_ml", room.get("forecast_5_min_moisture_effect_ml", 0)))
    dt = _number(room.get("forecast_temperature_change_c", room.get("forecast_5_min_temperature_change_c", 0)))
    temp = f"{'+' if dt > 0 else '−' if dt < 0 else '±'}{abs(dt):.1f} °C"
    amount = round(abs(effect))
    if amount and effect < 0:
        moisture = f"dabei kommen etwa {amount} ml Feuchtigkeit herein (Raumfeuchte +{amount} ml)"
    elif amount:
        moisture = f"dabei gehen etwa {amount} ml Feuchtigkeit hinaus (Raumfeuchte −{amount} ml)"
    else:
        moisture = "die Raumfeuchte bleibt etwa gleich (±0 ml)"
    return f"Weitere {horizon} Min Kühlen: Temperatur {temp}, {moisture}"


def cool_reasons(room: dict[str, Any]) -> list[Any]:
    effect = _number(room.get("forecast_moisture_effect_ml", room.get("forecast_5_min_moisture_effect_ml", 0)))
    told = ("Die Außenluft ist ausreichend kühler; die Feuchtigkeit, die sie hereinbringt, bleibt in einem vertretbaren Rahmen"
            if round(effect) < 0 else "Die Außenluft ist ausreichend kühler und bringt keine zusätzliche Feuchtigkeit herein")
    return [told if reason == _COOL_REASON else reason for reason in room_reasons("cool", room)]


MOULD_LEVELS_DE = {"Low": "niedrig", "Slightly elevated": "leicht erhöht", "Elevated": "erhöht", "High": "hoch", "Very high": "sehr hoch"}
_MOULD_SOURCES_DE = {"wall_sensor": "Wandfühler", "ha_mold_indicator": "Schimmelindikator", "external_sensor": "Oberflächen-Sensor"}


def mould_text(room: dict[str, Any]) -> str:
    """The mould warning from the mould protection result really used: level, surface humidity and its source."""
    level, value, source = used_mould(room)
    label = MOULD_LEVELS_DE.get(str(level), str(level or "unbekannt").lower())
    if value is None:
        return f"Schimmelrisiko {label}."
    if source in _MOULD_SOURCES_DE:
        return f"Schimmelrisiko {label} · Oberflächenfeuchte {round(value)} % ({_MOULD_SOURCES_DE[source]})."
    return f"Schimmelrisiko {label} · geschätzte Oberflächenfeuchte {round(value)} %."


def fan_hint(room: dict[str, Any]) -> str:
    """0.26.4.9: rooms with an exhaust fan can also be aired by the fan."""
    actuators = room.get("configured_actuators") if isinstance(room.get("configured_actuators"), dict) else {}
    if not actuators.get("exhaust_fan") or actuators.get("mechanical_exhaust_active") or auto_start(room):
        return ""  # 0.26.5.4: not while FreshAirIQ switches the fan itself
    return " Alternativ den Lüfter einschalten."


def auto_room_event(event: str, room: dict[str, Any], message: str) -> tuple[str, str, str]:
    """0.26.5.4: event, title and text of a room message.

    When FreshAirIQ switches the room's fan itself, the message is a status
    ("fan_auto") with the automation's wording instead of a task for the user.
    """
    label = handled_label(room, "close" if event == "close" else "ventilate")
    if label and fan_automation(room).get("user_action_needed"):
        return event, room_title(event, room), f"{label}."  # audit S08: e.g. not every fan came on – a task, not a status
    return ("fan_auto", room_title("fan_auto", room), f"{label}.") if label else (event, room_title(event, room), message)


def action_message(action: Any, room: dict[str, Any], store_data: dict[str, Any]) -> tuple[str, str, str]:
    """Event, title and body of the first message of a room action (also used to retry its push)."""
    event = _EVENT_OF_ACTION[action]
    text = room_notification_message(event, room, store_data)
    if event == "ventilate":
        return auto_room_event(event, room, message_body(f"{text}{fan_hint(room)}", room_reasons(event, room)))
    if event == "cool":
        return event, room_title(event, room), message_body(text, cool_reasons(room), [cool_continuation(room)])
    return auto_room_event(event, room, message_body(text, room_reasons(event, room), [continuation(room)]))


def _reminder_groups(rooms: list[dict[str, Any]], store: Any) -> list[tuple[str, list[dict[str, Any]]]]:
    """Reminders in send order; rooms marked for summarising are grouped per action, every other room alone."""
    groups: list[tuple[str, list[dict[str, Any]]]] = []
    summary: dict[str, list[dict[str, Any]]] = {}
    for room in rooms:
        event = _EVENT_OF_ACTION.get(store.room(room["key"]).get("last_action"), "close")
        if room.get("reminder_summarize"):
            if event not in summary:
                summary[event] = []
                groups.append((event, summary[event]))
            summary[event].append(room)
        else:
            groups.append((event, [room]))
    return groups


def room_messages(events: dict[str, list[dict[str, Any]]], store: Any, options: dict[str, Any], room_push: bool, *, sensor_recovery: bool) -> list[dict[str, Any]]:
    """Every room message of this cycle in send order (events are published, pushes per option)."""
    data = store.data
    wanted = {"ventilate": "notify_ventilate", "cool": "notify_cooling", "close": "notify_close", "fan_auto": "notify_close"}
    out: list[dict[str, Any]] = []

    def add(event: str, title: str, message: str, room: dict[str, Any], option: str, **extra: Any) -> None:
        out.append({"event": event, "title": title, "message": message, "room_key": room["key"],
                    "push": room_push and bool(options.get(option)), "reminder": False, "retry": False, "action": None, **extra})

    for action in ("Ventilate", "Ventilate for cooling", "Close"):
        for room in events[action]:
            event, title, message = action_message(action, room, data)
            add(event, title, message, room, wanted[_EVENT_OF_ACTION[action]], action=action)
    for room in events["mould"]:
        add("mould", f"FreshAirIQ · {room['name']}", f"{mould_text(room)}{fan_hint(room)}", room, "notify_mould")
    for event, group in _reminder_groups(events["reminder"], store):
        room = group[0]
        if len(group) == 1:
            add(event, room_title(event, room, reminder=True), f"Erinnerung: {room_notification_message(event, room, data)}", room,
                wanted[event], reminder=True)
            continue
        # 0.26.7.0 (behaviour learning): rooms whose reminders are mostly not acted on are summarised in one message
        names = ", ".join(str(r.get("name") or r.get("key")) for r in group)
        text = " ".join(room_notification_message(event, r, data) for r in group)
        add(event, room_title(event, {**room, "name": names}, reminder=True), f"Erinnerung: {text}", room, wanted[event],
            reminder=True, summarized_room_keys=[str(r["key"]) for r in group])
    for room in [] if sensor_recovery else events["sensor"]:
        add("sensor", f"FreshAirIQ · {room['name']}", room_notification_message("sensor", room, data), room, "notify_sensor")
    for room in events.get("retry", []):
        # F4: the push of an action that was attempted but not accepted (the event was published already)
        action = store.room(room["key"]).get("last_action")
        event, title, message = action_message(action, room, data)
        add(event, title, message, room, wanted[_EVENT_OF_ACTION[action]], action=action, retry=True)
    return out


def house_message(iq: dict[str, Any], rooms: dict[str, Any], automatic: bool) -> tuple[str, str]:
    """Title and text of a whole-house recommendation (push and event)."""
    keys = [str(x) for x in (iq.get("room_keys") or [])]
    picked = [(k, rooms[k]) for k in keys if isinstance(rooms.get(k), dict)]
    if automatic:
        # F1: FreshAirIQ switches every fan itself – a status, not "Jetzt schließen"
        code = "close" if str(iq.get("kind") or "") == "close" else "ventilate"
        lines = [f"{room.get('name') or key}: {handled_label(room, code)}." for key, room in picked if handled_label(room, code)]
        return f"FreshAirIQ · {AUTO_HOUSE_TITLE}", "\n".join(lines)
    first = str(iq.get("instruction") or "").strip()
    if str(iq.get("kind") or "") == "ventilate":
        fan_rooms = [str(room.get("name") or key) for key, room in picked if fan_hint(room)]
        if fan_rooms:
            first = f"{first} Alternativ den Lüfter einschalten ({', '.join(fan_rooms)}).".strip()
    summary = str(iq.get("summary") or "").strip()
    head = "\n".join(x for x in (first, summary) if x)
    return f"FreshAirIQ · {iq.get('title', 'Empfehlung')}", message_body(head, iq.get("reasons"), [iq.get("secondary") or ""])


def night_message(data: dict[str, Any], ns: dict[str, Any]) -> str:
    """Text of the evening night-strategy message (push and event)."""
    detail = str(ns.get("summary") or "").strip()
    instruction = str(ns.get("instruction") or data.get("night_recommendation", "")).strip()
    without_action = ns.get("forecast_without_action_ml")
    with_strategy = ns.get("forecast_with_strategy_ml")
    if without_action is not None and with_strategy is not None and ns.get("action") == "open_selected":
        message = (
            f"Ohne Nachtlüftung werden bis morgen früh etwa {_number(without_action):+.0f} ml erwartet; "
            f"mit der empfohlenen Strategie etwa {_number(with_strategy):+.0f} ml. {instruction}"
        )
    elif without_action is not None:
        message = f"Bei geschlossenen Fenstern werden bis morgen früh etwa {_number(without_action):+.0f} ml erwartet. {instruction}"
    else:
        message = f"Bis morgen früh werden voraussichtlich etwa {round(_number(data.get('overnight_forecast_ml', 0)))} ml Feuchtigkeit hinzukommen. {instruction}"
    if detail and detail not in message:
        message += f" {detail}"
    return message
