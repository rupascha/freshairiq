"""Home Assistant bus events for user automations (Node-RED, Alexa, scripts).

FreshAirIQ never switches devices by itself. These events let users build their
own reactions on a stable, documented contract instead of parsing dashboard
text: a fan that starts when a room should be aired, an Alexa announcement
"Bitte Schlafzimmerfenster schließen", a Node-RED flow, …

Contract (schema 1, see docs/AUTOMATIONEN.md):

* ``freshairiq_room_action``         a room's recommended action changed
* ``freshairiq_house_recommendation`` the whole-home recommendation changed
* ``freshairiq_mould_risk``          a room's mould risk level changed
* ``freshairiq_room_recommendation`` a room's *effective* recommendation
  (``house_aligned_action``) changed (added 2026-10-16, F05). The raw
  ``freshairiq_room_action`` stream is unchanged; it does not fire when only
  the house context changes (e.g. ``ventilate_later`` -> ``ventilate``).
* ``freshairiq_fan_automation``      the automatic fan control of a room changed
  its state, command result or whether the user has to act (added 0.26.5.4,
  audit S06: the room action stays "ventilate" while the fan goes from
  requested to running or failed).

Events are fired only on *changes*. The first cycle after a (re)start records
the current state silently, so restarts never replay old announcements.
Payloads contain room names chosen by the user and FreshAirIQ's own texts in
the Home Assistant language; they stay inside the local Home Assistant event
bus and are not part of the diagnostics upload.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any

from .close_wording import fan_only
from .fan_automation import automation_text, event_fields, fan_automation, handled_label
from .surface_source import used_mould

EVENT_ROOM_ACTION = "freshairiq_room_action"
EVENT_HOUSE_RECOMMENDATION = "freshairiq_house_recommendation"
EVENT_MOULD_RISK = "freshairiq_mould_risk"
EVENT_ROOM_RECOMMENDATION = "freshairiq_room_recommendation"
# 0.26.5.1 (community: run the bathroom fan only after showering): an internal
# moisture source (shower, bath, cooking, ...) started or ended in a room.
EVENT_MOISTURE_SOURCE = "freshairiq_moisture_source"
EVENT_FAN_AUTOMATION = "freshairiq_fan_automation"
EVENT_SCHEMA_VERSION = 1

# Machine-readable action codes: identical to the states of the room "Aktion"
# sensor (sensor.<room>_aktion), so events and entity triggers use one vocabulary.
ACTION_CODES = {
    "Ventilate": "ventilate",
    "Continue ventilating": "continue_ventilating",
    "Close": "close",
    "Ventilate for cooling": "ventilate_for_cooling",
    "Do not ventilate": "do_not_ventilate",
    "Wait": "wait",
    "Okay": "okay",
    "Check sensor": "check_sensor",
    "Monitor only": "monitor_only",
    "Open fully": "open_fully",
    "Ventilate indirectly": "ventilate_indirectly",
}
_LABELS = {
    "de": {
        "ventilate": "Bitte lüften", "continue_ventilating": "Weiterlüften", "close": "Bitte Fenster schließen",
        "ventilate_for_cooling": "Zum Kühlen lüften", "do_not_ventilate": "Bitte nicht lüften", "wait": "Noch warten",
        "okay": "Alles in Ordnung", "check_sensor": "Sensor prüfen", "monitor_only": "Nur Beobachtung",
        "open_fully": "Fenster ganz öffnen", "close_fan": "Bitte Lüfter ausschalten", "ventilate_fan": "Bitte Ablüfter einschalten",
        "ventilate_indirectly": "Über Nachbarraum lüften", "ventilate_later": "Lüften möglich, noch warten",
        "monitor_open": "Daueröffnung wird beobachtet",
    },
    "en": {
        "ventilate": "Please air the room", "continue_ventilating": "Keep airing", "close": "Please close the window",
        "ventilate_for_cooling": "Air for cooling", "do_not_ventilate": "Please do not air", "wait": "Wait for now",
        "okay": "All good", "check_sensor": "Check sensor", "monitor_only": "Monitoring only",
        "open_fully": "Open the window fully", "close_fan": "Please switch off the fan", "ventilate_fan": "Please switch on the exhaust fan",
        "ventilate_indirectly": "Air via a connected room", "ventilate_later": "Airing possible, wait for now",
        "monitor_open": "Long opening is being monitored",
    },
}


def _label_key(code: str, room: dict[str, Any]) -> str:
    """Fan rooms: switch the fan, not a window (0.26.5.4: also a fan room without a window)."""
    if code == "close" and fan_only(room):
        return "close_fan"
    return "ventilate_fan" if code == "ventilate_indirectly" and room.get("action_hint") else code


_MOULD_ORDER = {"Low": 0, "Slightly elevated": 1, "Elevated": 2, "High": 3, "Very high": 4}
_MOULD_LABELS = {
    "de": {"Low": "niedrig", "Slightly elevated": "leicht erhöht", "Elevated": "erhöht", "High": "hoch", "Very high": "sehr hoch"},
    "en": {"Low": "low", "Slightly elevated": "slightly elevated", "Elevated": "elevated", "High": "high", "Very high": "very high"},
}
_MOULD_SOURCES = {
    "de": {"wall_sensor": "Wandfühler", "ha_mold_indicator": "Schimmelindikator", "external_sensor": "Oberflächen-Sensor", "internal_estimate": "geschätzt"},
    "en": {"wall_sensor": "wall sensor", "ha_mold_indicator": "mold indicator", "external_sensor": "surface sensor", "internal_estimate": "estimated"},
}
_MOULD_TEXT = {
    "de": {True: "{name}: Schimmelrisiko {label}{surface}.", False: "{name}: Schimmelrisiko gesunken auf {label}{surface}."},
    "en": {True: "{name}: mould risk {label}{surface}.", False: "{name}: mould risk down to {label}{surface}."},
}
# 0.26.5.3 (community: flood from the mould node): a lower risk level is only
# reported once it held this long, so a surface humidity hovering around a
# level boundary no longer fires an event every cycle. A rise is immediate.
MOULD_FALL_HOLD_S = 600.0
# audit S12: only the running minutes are ignored ("noch ca. 19 min") – "Fenster 1" -> "Fenster 2" is a new instruction
_MINUTES = re.compile(r"\d+(?:[.,]\d+)?(?=\s*[Mm]in)")  # min, Min., minutes
_SOURCE_LABELS = {
    "de": {"shower": "Dusche", "bath": "Bad", "sauna": "Sauna", "cooking": "Kochen", "washing_machine": "Waschmaschine",
           "dryer": "Trockner", "ironing_station": "Bügelstation", "laundry_drying": "Wäsche trocknen", None: "Feuchtequelle"},
    "en": {"shower": "Shower", "bath": "Bath", "sauna": "Sauna", "cooking": "Cooking", "washing_machine": "Washing machine",
           "dryer": "Dryer", "ironing_station": "Ironing station", "laundry_drying": "Drying laundry", None: "Moisture source"},
}
_SOURCE_PHASE_TEXT = {
    "de": {"started": "{label} erkannt", "ended": "{label} beendet"},
    "en": {"started": "{label} detected", "ended": "{label} ended"},
}


# 0.26.5.3 (community: separate action and status messages). Every event and
# notification carries ``category``: "action" asks the user to do something,
# "warning" reports a risk or a defect, "status" only tells what is going on.
CATEGORY_ACTION = "action"
CATEGORY_STATUS = "status"
CATEGORY_WARNING = "warning"
_ACTION_CODES = frozenset({"ventilate", "close", "close_fan", "ventilate_for_cooling", "open_fully", "ventilate_indirectly", "do_not_ventilate"})
_WARNING_CODES = frozenset({"check_sensor"})
_HOUSE_ACTION_KINDS = frozenset({"ventilate", "close", "start", "prepare"})
_HOUSE_WARNING_KINDS = frozenset({"sensor"})
_NOTIFICATION_ACTION_TYPES = frozenset({"ventilate", "cool", "close"})
_NOTIFICATION_WARNING_TYPES = frozenset({"mould", "sensor"})


def action_category(code: Any) -> str:
    """Category of a room action / recommendation code."""
    code = str(code or "")
    if code in _ACTION_CODES:
        return CATEGORY_ACTION
    return CATEGORY_WARNING if code in _WARNING_CODES else CATEGORY_STATUS


def house_category(kind: Any) -> str:
    kind = str(kind or "")
    if kind in _HOUSE_ACTION_KINDS:
        return CATEGORY_ACTION
    return CATEGORY_WARNING if kind in _HOUSE_WARNING_KINDS else CATEGORY_STATUS


def notification_category(event_type: Any) -> str:
    """Category of a ``freshairiq_notification`` type (``house_<kind>`` uses the house kind)."""
    event_type = str(event_type or "")
    if event_type.startswith("house_"):
        return house_category(event_type.removeprefix("house_"))
    if event_type in _NOTIFICATION_ACTION_TYPES:
        return CATEGORY_ACTION
    return CATEGORY_WARNING if event_type in _NOTIFICATION_WARNING_TYPES else CATEGORY_STATUS


def mould_code(level: Any) -> str | None:
    """Mould level as the room "Schimmelrisiko" sensor state (e.g. "very_high")."""
    if level in (None, ""):
        return None
    return str(level).strip().lower().replace(" ", "_")


def action_code(action: Any) -> str:
    text = str(action or "")
    return ACTION_CODES.get(text, text.strip().lower().replace(" ", "_") or "unknown")


def ventilation_measures_active(room: dict[str, Any]) -> bool:
    """True while something already works against the humidity in this room.

    Window/door session, a running exhaust fan, a detected moisture source such
    as a shower (and its recovery phase) or the post-close buffer observation.
    Mould warnings during such phases tell the user nothing actionable.
    """
    actuators = room.get("configured_actuators") if isinstance(room.get("configured_actuators"), dict) else {}
    return bool(
        room.get("active")
        or actuators.get("mechanical_exhaust_active")
        or room.get("moisture_source_active")
        or room.get("moisture_source_recovery")
        or room.get("post_close_stabilization_active")
    )


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def _language(data: dict[str, Any]) -> str:
    return "en" if str(data.get("output_language") or "").lower() == "en" else "de"


def room_payload(room: dict[str, Any], *, previous_action: Any, language: str, entry_id: str) -> dict[str, Any]:
    code = action_code(room.get("action"))
    # 0.26.4.10: a room aired only by its fan has no window to close.
    label = _LABELS[language].get(_label_key(code, room), str(room.get("action") or ""))
    # 0.26.5.4: FreshAirIQ switches the fan itself - a status, not a task for the user
    automatic = handled_label(room, code, language)
    name = str(room.get("name") or room.get("key") or "")
    reasons = [str(x) for x in (room.get("recommendation_reasons") or []) if str(x).strip()][:4]
    return {
        "schema_version": EVENT_SCHEMA_VERSION,
        "entry_id": entry_id,
        "room_key": str(room.get("key") or ""),
        "room_name": name,
        "floor": room.get("floor"),
        "action": code,
        "category": CATEGORY_STATUS if automatic and not _user_must_act(room) else action_category(code),
        "previous_action": action_code(previous_action) if previous_action is not None else None,
        # 0.26.4.7: the room action considering the whole-house decision
        # ("ventilate_later" while the house deliberately waits).
        "house_aligned_action": room.get("house_aligned_action"),
        "action_label": automatic or label,
        # Ready-to-speak sentence, e.g. "Schlafzimmer: Bitte Fenster schließen."
        "message": f"{name}: {automatic or label}.",
        "reasons": reasons,
        "humidity": _number(room.get("humidity")),
        "temperature": _number(room.get("temperature")),
        "potential_ml": _number(room.get("potential_ml")),
        "recommended_duration_min": _number(room.get("recommended_duration_min")),
        "mould_level": mould_code(room.get("mould_level")),
        "surface_rh": _number(room.get("surface_rh")),
        "ventilation_active": bool(room.get("active")),
        "ventilation_measures_active": ventilation_measures_active(room),
        "data_quality": room.get("data_quality"),
        "fan_automation": event_fields(room),
    }


def _user_must_act(room: dict[str, Any]) -> bool:
    """The automatic fan control needs the user (audit S08: e.g. not every fan came on)."""
    return bool((event_fields(room) or {}).get("user_action_needed"))


def fan_automation_payload(room: dict[str, Any], *, previous: dict[str, Any] | None, language: str, entry_id: str) -> dict[str, Any]:
    """Payload of ``freshairiq_fan_automation`` (audit S06; no entity IDs)."""
    value = fan_automation(room)
    name = str(room.get("name") or room.get("key") or "")
    label = automation_text(value, language)
    must_act = bool(value.get("user_action_needed"))
    return {
        "schema_version": EVENT_SCHEMA_VERSION,
        "entry_id": entry_id,
        "room_key": str(room.get("key") or ""),
        "room_name": name,
        "floor": room.get("floor"),
        "category": CATEGORY_ACTION if must_act else CATEGORY_STATUS,
        "previous_state": (previous or {}).get("state"),
        **{key: value.get(key) for key in ("mode", "state", "owned", "command", "command_state", "user_action_needed",
                                           "fans_on", "fans_total", "group_incomplete")},
        "label": label,
        "message": f"{name}: {label}." if label else None,
        "action": action_code(room.get("action")),
        "house_aligned_action": room.get("house_aligned_action"),
    }


def recommendation_payload(
    room: dict[str, Any], *, previous_recommendation: Any, language: str, entry_id: str,
) -> dict[str, Any]:
    """Payload of ``freshairiq_room_recommendation`` (raw room fields + effective value)."""
    payload = room_payload(room, previous_action=None, language=language, entry_id=entry_id)
    payload.pop("previous_action", None)
    code = str(room.get("house_aligned_action") or "unknown")
    automatic = handled_label(room, code, language)
    label = automatic or _LABELS[language].get(_label_key(code, room), code)
    payload.update({
        "recommendation": code,
        "category": CATEGORY_STATUS if automatic and not _user_must_act(room) else action_category(code),
        "previous_recommendation": previous_recommendation,
        "recommendation_label": label,
        "message": f"{payload['room_name']}: {label}.",
    })
    return payload


def house_payload(iq: dict[str, Any], *, previous_kind: Any, data: dict[str, Any], entry_id: str) -> dict[str, Any]:
    reasons = [str(x) for x in (iq.get("reasons") or []) if str(x).strip()][:4]
    title = str(iq.get("title") or "")
    instruction = str(iq.get("instruction") or "")
    return {
        "schema_version": EVENT_SCHEMA_VERSION,
        "entry_id": entry_id,
        "kind": str(iq.get("kind") or ""),
        "category": house_category(iq.get("kind")),
        "previous_kind": previous_kind,
        "status": str(iq.get("status") or data.get("status") or ""),
        "severity": iq.get("severity"),
        "title": title,
        "instruction": instruction,
        "summary": str(iq.get("summary") or ""),
        "message": " ".join(x for x in (title.rstrip(".") + "." if title else "", instruction) if x).strip(),
        "reasons": reasons,
        "room_keys": [str(x) for x in (iq.get("room_keys") or [])],
        "room_names": [str(x) for x in (iq.get("room_names") or [])],
        "duration_min": _number(iq.get("duration_min")),
        "estimated_removed_ml": _number(iq.get("estimated_removed_ml")),
        "night_strategy": bool(iq.get("night_strategy_primary")),
    }


def mould_message(room: dict[str, Any], level: Any, *, rising: bool, language: str) -> str:
    """Ready-to-speak mould sentence, e.g. "Büro: Schimmelrisiko hoch · Oberflächenfeuchte 82 %."."""
    name = str(room.get("name") or room.get("key") or "")
    label = _MOULD_LABELS[language].get(str(level), str(level or "").lower())
    _level, surface_rh, source = used_mould(room)
    via = _MOULD_SOURCES[language].get(source)
    surface = "" if surface_rh is None else (
        f" · Oberflächenfeuchte {round(surface_rh)} %" if language == "de" else f" · surface humidity {round(surface_rh)} %"
    ) + (f" ({via})" if via and surface_rh is not None and isinstance(room.get("mould_protection"), dict) else "")
    return _MOULD_TEXT[language][rising].format(name=name, label=label, surface=surface)


def house_signature(iq: dict[str, Any]) -> str:
    """Identity of a house recommendation without its running countdown (0.26.5.3).

    "noch ca. 19 min", "18 min", … used to fire one event per minute although
    the recommendation itself did not change.
    """
    instruction = _MINUTES.sub("#", str(iq.get("instruction") or ""))
    return "|".join([str(iq.get("kind") or ""), ",".join(str(x) for x in (iq.get("room_keys") or [])), instruction])


def moisture_source_payload(room: dict[str, Any], *, phase: str, source: Any, language: str, entry_id: str) -> dict[str, Any]:
    """Payload of ``freshairiq_moisture_source`` (``phase``: ``started`` / ``ended``)."""
    source = source if source in _SOURCE_LABELS["de"] else None
    label = _SOURCE_LABELS[language][source]
    name = str(room.get("name") or room.get("key") or "")
    return {
        "schema_version": EVENT_SCHEMA_VERSION,
        "entry_id": entry_id,
        "room_key": str(room.get("key") or ""),
        "room_name": name,
        "floor": room.get("floor"),
        "phase": phase,
        "category": CATEGORY_STATUS,
        "source": source,
        "source_label": label,
        "message": f"{name}: {_SOURCE_PHASE_TEXT[language][phase].format(label=label)}.",
        "confidence": int(_number(room.get("moisture_source_confidence")) or 0),
        "rate_ml_min": _number(room.get("moisture_source_rate_ml_min")),
        "generated_ml": _number(room.get("moisture_source_generated_ml_window")),
        "started_at": room.get("moisture_source_started_at"),
        "ended_at": room.get("moisture_source_last_ended_at") if phase == "ended" else None,
        "humidity": _number(room.get("humidity")),
        "action": action_code(room.get("action")),
    }


class AutomationEventEmitter:
    """Detects changes between coordinator cycles and fires bus events."""

    def __init__(self, fire: Callable[[str, dict[str, Any]], None], entry_id: str, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._fire = fire
        self._clock = clock
        self._mould_lower_since: dict[str, float] = {}
        self._entry_id = entry_id
        self._initialised = False
        self._room_actions: dict[str, Any] = {}
        self._room_mould: dict[str, Any] = {}
        self._room_aligned: dict[str, Any] = {}
        self._room_source: dict[str, tuple[bool, Any]] = {}
        self._room_fan: dict[str, tuple[Any, Any, Any]] = {}
        self._house_signature: str | None = None
        self._house_kind: Any = None
        self._seen_rooms: set[str] = set()
        self.fired = 0

    def process(self, data: dict[str, Any]) -> int:
        """Fire events for changes in ``data``; return how many were fired."""
        rooms_raw = data.get("rooms") if isinstance(data.get("rooms"), dict) else {}
        language = _language(data)
        fired = 0
        initial = not self._initialised
        for key, room in rooms_raw.items():
            if not isinstance(room, dict):
                continue
            key = str(key)
            action = room.get("action")
            previous = self._room_actions.get(key)
            self._room_actions[key] = action
            if not initial and key in self._seen_rooms and action != previous:
                self._fire(EVENT_ROOM_ACTION, room_payload(room, previous_action=previous, language=language, entry_id=self._entry_id))
                fired += 1
            aligned = room.get("house_aligned_action")
            previous_aligned = self._room_aligned.get(key)
            self._room_aligned[key] = aligned
            if not initial and key in self._seen_rooms and aligned is not None and previous_aligned is not None and aligned != previous_aligned:
                self._fire(EVENT_ROOM_RECOMMENDATION, recommendation_payload(room, previous_recommendation=previous_aligned, language=language, entry_id=self._entry_id))
                fired += 1
            source_active = bool(room.get("moisture_source_active"))
            source = room.get("moisture_source_identified_source")
            was_active, previous_source = self._room_source.get(key, (False, None))
            self._room_source[key] = (source_active, source if source_active else previous_source)
            if not initial and key in self._seen_rooms and source_active != was_active:
                self._fire(EVENT_MOISTURE_SOURCE, moisture_source_payload(
                    room, phase="started" if source_active else "ended",
                    source=source if source_active else (source or previous_source), language=language, entry_id=self._entry_id))
                fired += 1
            fired += self._fan_automation_event(key, room, initial=initial, language=language)
            previous_level = self._room_mould.get(key)
            used_level, used_rh, used_source = used_mould(room)
            level = self._reported_mould_level(key, used_level, previous_level)
            self._room_mould[key] = level
            if not initial and previous_level is not None and level != previous_level:
                rising = _MOULD_ORDER.get(str(level), 0) > _MOULD_ORDER.get(str(previous_level), 0)
                payload = room_payload(room, previous_action=previous, language=language, entry_id=self._entry_id)
                payload.update({
                    "mould_level": mould_code(level),
                    "previous_mould_level": mould_code(previous_level),
                    "surface_rh": used_rh,
                    "surface_rh_source": used_source,
                    "rising": rising,
                    "category": CATEGORY_WARNING if rising else CATEGORY_STATUS,
                    # 0.26.5.3: the sentence is about the mould risk; the room
                    # action sentence it carried before stays available.
                    "message": mould_message(room, level, rising=rising, language=language),
                    "action_message": payload["message"],
                })
                self._fire(EVENT_MOULD_RISK, payload)
                fired += 1
        # audit S19: a removed room is forgotten – re-added under the same key it starts silently again
        current = {str(key) for key, room in rooms_raw.items() if isinstance(room, dict)}
        for memory in (self._room_actions, self._room_mould, self._room_aligned, self._room_source, self._room_fan, self._mould_lower_since):
            for gone in set(memory) - current:
                memory.pop(gone, None)
        self._seen_rooms = current

        iq = data.get("intelligent_recommendation") if isinstance(data.get("intelligent_recommendation"), dict) else {}
        signature = house_signature(iq)
        if not initial and iq and signature != self._house_signature:
            self._fire(EVENT_HOUSE_RECOMMENDATION, house_payload(iq, previous_kind=self._house_kind, data=data, entry_id=self._entry_id))
            fired += 1
        self._house_signature = signature
        self._house_kind = iq.get("kind") if iq else None
        self._initialised = True
        self.fired += fired
        return fired

    def _fan_automation_event(self, key: str, room: dict[str, Any], *, initial: bool, language: str) -> int:
        """Audit S06: fire when the fan control's state, command result or need for the user changes."""
        value = fan_automation(room)
        state = (value.get("state"), value.get("command_state"), value.get("user_action_needed")) if value else None
        previous = self._room_fan.get(key)
        if state is None:
            self._room_fan.pop(key, None)
            return 0
        self._room_fan[key] = state
        if initial or key not in self._seen_rooms or previous is None or previous == state:
            return 0
        self._fire(EVENT_FAN_AUTOMATION, fan_automation_payload(room, previous={"state": previous[0]}, language=language, entry_id=self._entry_id))
        return 1

    def _reported_mould_level(self, key: str, level: Any, reported: Any) -> Any:
        """Rise at once, fall only after the lower level held ``MOULD_FALL_HOLD_S``."""
        if reported is None or _MOULD_ORDER.get(str(level), 0) >= _MOULD_ORDER.get(str(reported), 0):
            self._mould_lower_since.pop(key, None)
            return level
        now = self._clock()
        since = self._mould_lower_since.setdefault(key, now)
        if now - since >= MOULD_FALL_HOLD_S:
            self._mould_lower_since.pop(key, None)
            return level
        return reported
