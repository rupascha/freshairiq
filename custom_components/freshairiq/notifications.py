"""Notification routing and anti-spam logic for FreshAirIQ."""
from __future__ import annotations
import asyncio
from contextvars import ContextVar
from datetime import datetime, timedelta
import math
from typing import Any

from homeassistant.core import HomeAssistant

from .automation_events import notification_category
from .actuator_control import configured_automation_lock
from .notification_policy import HOUSE_DELIVERY_EXPIRED, HOUSE_PHASE_HANDLED, LOCK_PAUSE_EXEMPT, auto_house as _auto_house, house_delivery_expired, house_phase, resident_profiles as _resident_profiles, delivery_late, delivery_ledger, house_reopen_held, lock_pause_transition, push_message, record_room_push, reminder_interval_min, room_notification_events, room_push_tag, house_push_tag, settle_delivery, status_messages_wanted
from .notification_text import continuation as _continuation, fan_hint as _fan_hint, house_message, night_message, room_messages, speech_text
from .const import CONF_AUTOMATION_LOCK_PAUSES_NOTIFICATIONS, NOTIFY_SCOPE_BOTH, NOTIFY_SCOPE_HOUSE, NOTIFY_SCOPE_ROOM
from .forecast import in_night_window, night_window_hours
from .intelligence import mark_recommendation_notified
from .localize import Translator, is_german, protected_names
from .presence import normalize_presence_state

# A notify service that does not answer within this time failed for its recipient (tried again like any error).
NOTIFY_CALL_TIMEOUT_S = 30.0
# Set while one notification pass runs for a non-German Home Assistant (0.26.4.5).
_OUTPUT_TRANSLATOR: ContextVar[Translator | None] = ContextVar("freshairiq_notification_translator", default=None)


def _localized(title: str, message: str) -> tuple[str, str]:
    translator = _OUTPUT_TRANSLATOR.get()
    if translator is None:
        return title, message
    # notification hotfix: title segment by segment (room names stay), text line by line (keeps the layout)
    lines = [f"• {translator.text(x[2:])}" if x.startswith("• ") else translator.text(x) for x in str(message or "").split("\n")]
    return " · ".join(x if translator.is_protected(x) else translator.text(x) for x in str(title or "").split(" · ")), "\n".join(lines)

def _finite_float(value: Any, default: float = 0.0) -> float:
    """Return a finite float; corrupted/runtime values degrade to a safe default."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)
    return number if math.isfinite(number) else float(default)




def _available_notification_targets(hass: HomeAssistant, configured: list[str] | None = None) -> tuple[list[str], list[str]]:
    """Discover legacy notify services and modern notify entities from HA backend state.

    Configured targets are retained even when temporarily unavailable so opening and
    saving settings never silently loses a valid target during startup/reload.
    """
    services = sorted(
        service for service in (hass.services.async_services().get("notify") or {}).keys()
        if service != "send_message"
    )
    entities: set[str] = set()
    states = getattr(hass, "states", None)
    if states is not None and hasattr(states, "async_all"):
        entities.update(
            str(state.entity_id) for state in states.async_all()
            if str(getattr(state, "entity_id", "")).startswith("notify.")
        )
    # The entity registry is authoritative even when an entity currently has no State
    # object (for example during a platform reload). Keep this optional for test/mocks.
    try:
        from homeassistant.helpers import entity_registry as er
        registry = er.async_get(hass)
        registry_entities = getattr(registry, "entities", {})
        values = registry_entities.values() if hasattr(registry_entities, "values") else []
        entities.update(
            str(entry.entity_id) for entry in values
            if str(getattr(entry, "entity_id", "")).startswith("notify.")
        )
    except (ImportError, AttributeError, TypeError):
        pass
    for target in configured or []:
        value = str(target or "").strip()
        if value.startswith("entity:notify."):
            entities.add(value.split(":", 1)[1])
        elif value.startswith("notify."):
            service = value.split(".", 1)[1]
            if service and service not in services:
                services.append(service)
        elif value and not value.startswith("entity:") and value not in services:
            services.append(value)
    return sorted(set(services)), sorted(entities)

def _target_service(target: str) -> str:
    return target.split(".", 1)[1] if target.startswith("notify.") else target


def _target_entity(target: str) -> str | None:
    """Return a notify entity target encoded by the settings contract."""
    value = str(target or "").strip()
    if value.startswith("entity:notify."):
        return value.split(":", 1)[1]
    return None


def _target_identity(target: str) -> str:
    """The recipient a target reaches, also its key in the delivery ledger: ``notify.phone`` and ``phone`` are both
    ``notify.phone``, ``entity:notify.…`` stays an entity of its own."""
    value = str(target or "").strip()
    entity_id = _target_entity(value)
    return f"entity:{entity_id}" if entity_id is not None else f"notify.{_target_service(value)}"


def _target_available(hass: HomeAssistant, target: str) -> bool:
    entity_id = _target_entity(target)
    if entity_id is not None:
        return bool(hass.services.has_service("notify", "send_message") and hass.states.get(entity_id) is not None)
    return hass.services.has_service("notify", _target_service(str(target)))


async def _send_target(hass: HomeAssistant, target: str, title: str, message: str, tag: str | None = None) -> bool:
    """Send through either a legacy notify service or a modern notify entity (``tag``, GitHub #36: only to ``notify.mobile_app_*``)."""
    title, message = _localized(title, message)
    entity_id = _target_entity(target)
    if entity_id is not None:
        if not _target_available(hass, target):
            return False
        # ``target:`` is automation/script syntax. Direct ServiceRegistry calls
        # pass the resolved entity target as ``entity_id`` in service_data.
        data = {"message": message, "entity_id": entity_id}
        if title:
            data["title"] = title
        await _notify_call(hass, "send_message", data)
        return True
    service = _target_service(str(target))
    if not hass.services.has_service("notify", service):
        return False
    await _notify_call(hass, service, {"title": title, "message": message, **({"data": {"tag": tag}} if tag and service.startswith("mobile_app_") else {})})
    return True


async def _notify_call(hass: HomeAssistant, service: str, data: dict[str, Any]) -> None:
    """Wait for the notify service's own result: an error it raises fails this recipient instead of counting as sent."""
    async with asyncio.timeout(NOTIFY_CALL_TIMEOUT_S):
        await hass.services.async_call("notify", service, data, blocking=True)


async def _deliver(hass: HomeAssistant, target: str, title: str, message: str, outcome: dict[str, Any], tag: str | None = None) -> bool:
    """F14: one recipient – a service error here is recorded for it and never stops the other recipients.

    A recipient that accepted it in an earlier round is not sent it again (0.26.7.2: by recipient; a missing one is unavailable).
    """
    recipient = _target_identity(target)
    if recipient in outcome["skip"]:
        return True
    try:
        accepted = await _send_target(hass, target, title, message, tag)
    except Exception as err:  # noqa: BLE001 - one broken notify service must not silence the others
        outcome["failed"][recipient] = type(err).__name__
        return False
    outcome["accepted" if accepted else "unavailable"].append(recipient)
    return accepted


def _outcome(skip: Any = ()) -> dict[str, Any]:
    return {"skip": set(skip), "accepted": [], "failed": {}, "unavailable": []}


def _allowed_room(room_key: str, options: dict[str, Any]) -> bool:
    selected = options.get("notification_room_keys") or []
    return not selected or room_key in selected


def _due(store, key: str, now: datetime, cooldown_min: float) -> bool:
    sent = store.data.setdefault("notifications", {}).get(key)
    if sent:
        try:
            if now - datetime.fromisoformat(sent) < timedelta(minutes=cooldown_min):
                return False
        except (TypeError, ValueError):
            pass
    return True


def _mark_sent(store, key: str, now: datetime) -> None:
    store.data.setdefault("notifications", {})[key] = now.isoformat()


# Feedback FAIQ-FB-7C943C054B43: optionally only notify residents who are at home.
# Mould and sensor warnings may still go out while away (own option, default on).
_IMPORTANT_WHILE_AWAY = {"mould", "sensor", "iq_sensor"}


def _presence_entities(options: dict[str, Any], role: str) -> list[str]:
    return [str(x) for x in (options.get(f"{role}_presence_entities") or []) if str(x)]


def _household_away(hass: HomeAssistant, options: dict[str, Any]) -> bool:
    """True only when presence trackers exist and every one of them reports away."""
    entities = _presence_entities(options, "adult") + _presence_entities(options, "child")
    if not entities:
        return False
    return all(normalize_presence_state(e, hass.states.get(e)) == "away" for e in entities)


def _profile_away(hass: HomeAssistant, options: dict[str, Any], profile: dict[str, Any], household_away: bool) -> bool:
    """A resident is away when their own tracker says so (slot ``adult:0`` ↔ first adult tracker).

    Residents without a tracker follow the household; an unknown tracker state
    counts as home so nothing is suppressed on missing information.
    """
    role, _sep, index_text = str(profile.get("_slot") or "").partition(":")
    entities = _presence_entities(options, role) if role in {"adult", "child"} else []
    if index_text.isdigit() and int(index_text) < len(entities):
        entity_id = entities[int(index_text)]
        return normalize_presence_state(entity_id, hass.states.get(entity_id)) == "away"
    return household_away


def _absence_filter(hass: HomeAssistant, options: dict[str, Any], event: str | None):
    """Return ``(profile_skipped(profile), global_skipped)`` for one message."""
    if not options.get("notify_only_when_home") or (
        event in _IMPORTANT_WHILE_AWAY and options.get("notify_important_when_away", True)
    ):
        return (lambda _profile: False), False
    household_away = _household_away(hass, options)
    return (lambda profile: _profile_away(hass, options, profile, household_away)), household_away


def _presence_evidence(hass: HomeAssistant, options: dict[str, Any], event: str | None) -> dict[str, Any] | None:
    """0.26.7.0 (support case B): privacy-safe presence at the moment of a send attempt – counts and the rule
    applied, never entity ids or names – so a trace shows why a message went out while someone seemed away."""
    entities = list(dict.fromkeys(_presence_entities(options, "adult") + _presence_entities(options, "child")))
    if not entities:
        return None
    counts = {"home": 0, "away": 0, "unknown": 0}
    for entity_id in entities:
        counts[normalize_presence_state(entity_id, hass.states.get(entity_id))] += 1
    if not options.get("notify_only_when_home"):
        rule = "off"
    elif event in _IMPORTANT_WHILE_AWAY and options.get("notify_important_when_away", True):
        rule = "important_exception"
    else:
        rule = "applied"
    return {**counts, "rule": rule}


def _all_notification_targets(options: dict[str, Any]) -> list[str]:
    """Return global and resident targets once, preserving configured order."""
    result: list[str] = []
    seen: set[str] = set()
    for target in options.get("notification_targets") or []:
        value = str(target)
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    for profile in _resident_profiles(options):
        for target in profile.get("notification_targets") or []:
            value = str(target)
            if value and value not in seen:
                seen.add(value)
                result.append(value)
    return result


def _has_notification_targets(options: dict[str, Any]) -> bool:
    return bool(_all_notification_targets(options))


_RECOMMENDATION_EVENTS = {"ventilate", "cool", "iq_ventilate", "iq_continue", "iq_wait", "iq_pollen_wait", "iq_prepare"}
# Repeated suppressions / undeliverable attempts are folded into one trace row.
_FOLDABLE_TRACE_STATUSES = {"suppressed", "not_sent"}
TRACE_FOLD_WINDOW_SECONDS = 30 * 60


def _record_notification_diagnostic(
    store, *, now: datetime, event: str, scope: str, status: str,
    target_count: int, available_service_count: int, reason: str | None = None,
    exception_type: str | None = None, presence: dict[str, Any] | None = None,
) -> bool:
    """Persist a bounded privacy-safe notification delivery trace.

    Never stores notify entity IDs, service names, titles, messages, resident names
    or other user content. The trace exists so a later manual diagnostic export can
    distinguish suppression/configuration problems from HA notify-service failures.

    0.26.4.7 (support exports): a suppressed or undeliverable message is retried
    every coordinator cycle. Repeats of the same row are folded into the previous
    row (``repeat_count``/``last_seen_at``) instead of appending a new row every
    10 seconds, which pushed real deliveries out of the 50-row window and forced
    an immediate storage write on every cycle. Returns ``True`` only when a new
    row was added (the caller then persists immediately).
    """
    trace = store.data.setdefault("notification_diagnostics", [])
    if not isinstance(trace, list):
        trace = []
        store.data["notification_diagnostics"] = trace
    if status in _FOLDABLE_TRACE_STATUSES and not exception_type:
        signature = (str(event)[:48], str(scope)[:16], str(status)[:24], str(reason)[:64] if reason else None)
        for previous in reversed(trace[-10:]):
            if not isinstance(previous, dict):
                continue
            if (previous.get("event"), previous.get("scope"), previous.get("status"), previous.get("reason")) != signature:
                continue
            try:
                last_seen = datetime.fromisoformat(str(previous.get("last_seen_at") or previous.get("timestamp")))
                age_s = (now - last_seen).total_seconds()
            except (TypeError, ValueError):
                break
            if 0 <= age_s <= TRACE_FOLD_WINDOW_SECONDS:
                previous["repeat_count"] = int(previous.get("repeat_count", 0) or 0) + 1
                previous["last_seen_at"] = now.isoformat()
                previous["target_count"] = max(int(target_count), 0)
                previous["available_service_count"] = max(int(available_service_count), 0)
                return False
            break
    row = {
        "timestamp": now.isoformat(),
        "event": str(event)[:48],
        "scope": str(scope)[:16],
        "status": str(status)[:24],
        "target_count": max(int(target_count), 0),
        "available_service_count": max(int(available_service_count), 0),
    }
    if reason:
        row["reason"] = str(reason)[:64]
    if row["status"] == "sent":  # the notify service accepted it; FreshAirIQ gets no confirmation that a phone showed it
        row["delivery"] = "service_accepted"
    if exception_type:
        row["exception_type"] = str(exception_type)[:64]
    if presence:
        row["presence"] = {k: presence[k] for k in ("home", "away", "unknown", "rule") if k in presence}
    trace.append(row)
    store.data["notification_diagnostics"] = trace[-50:]
    # 0.26.4.3: link delivery to the active recommendation episode so the follow
    # rate can be split into "notified" and "only shown on the dashboard".
    if row["status"] == "sent" and row["event"] in _RECOMMENDATION_EVENTS:
        mark_recommendation_notified(store.data, now)
    return True


def _room_can_raise_sensor_alerts(room: dict[str, Any]) -> bool:
    """Only rooms FreshAirIQ actually calculates can have a sensor problem.

    0.26.4.7 (support case "Benachrichtigungen für Räume ohne Berechnung und
    Sensoren"): rooms kept only as building structure or as live-value displays
    report ``data_quality`` "not_configured"/"monitor_only". That is their
    intended state, not a fault, so they must never trigger "Sensoren prüfen".
    """
    if room.get("calculation_enabled") is False or room.get("monitor_only"):
        return False
    return str(room.get("action") or "") != "Monitor only"


def _notification_service_counts(hass: HomeAssistant, options: dict[str, Any]) -> tuple[int, int]:
    targets = _all_notification_targets(options)
    available = sum(1 for target in targets if _target_available(hass, str(target)))
    return len(targets), available


async def _send_targets(
    hass: HomeAssistant, targets: list[str], title: str, message: str, outcome: dict[str, Any] | None = None, tag: str | None = None,
) -> bool:
    outcome = _outcome() if outcome is None else outcome
    sent = False
    used: set[str] = set()
    for target in targets:
        value = str(target)
        if not value or _target_identity(value) in used:
            continue
        used.add(_target_identity(value))
        if await _deliver(hass, value, title, message, outcome, tag):
            sent = True
    return sent


async def _send(hass: HomeAssistant, options: dict[str, Any], title: str, message: str, event: str | None = None,
                outcome: dict[str, Any] | None = None, tag: str | None = None) -> bool:
    """Send a household message to all configured global/personal devices."""
    profile_skipped, global_skipped = _absence_filter(hass, options, event)
    targets: list[str] = []
    skipped: set[str] = set()
    for profile in _resident_profiles(options):
        values = [str(t) for t in (profile.get("notification_targets") or []) if str(t)]
        (skipped.update if profile_skipped(profile) else targets.extend)(values)
    blocked = {_target_identity(t) for t in skipped} - {_target_identity(t) for t in targets}
    if not global_skipped:
        targets.extend(str(t) for t in (options.get("notification_targets") or []))
    ordered = [t for t in _all_notification_targets(options) if t in set(targets) and _target_identity(t) not in blocked]
    return await _send_targets(hass, ordered, title, message, outcome, tag)


async def _send_room_personalised(
    hass: HomeAssistant,
    options: dict[str, Any],
    title: str,
    message: str,
    room_key: str,
    event: str | None = None,
    outcome: dict[str, Any] | None = None, tag: str | None = None,
) -> bool:
    """Route a room event to global targets plus residents assigned to that room."""
    profile_skipped, global_skipped = _absence_filter(hass, options, event)
    personal: list[tuple[dict[str, Any], str]] = []
    away: list[dict[str, Any]] = []
    for profile in _resident_profiles(options):
        if room_key not in {str(x) for x in (profile.get("room_keys") or [])}:
            continue
        if profile_skipped(profile):
            away.append(profile)
            continue
        name = str(profile.get("name") or "").strip()
        personal.append((profile, f"{name}, {message}" if name else message))
    return await _send_recipients(hass, options, title, message, personal, away, global_skipped, outcome, tag)


async def _send_recipients(hass: HomeAssistant, options: dict[str, Any], title: str, message: str,
                           personal: list[tuple[dict[str, Any], str]], away: list[dict[str, Any]], global_skipped: bool,
                           outcome: dict[str, Any] | None, tag: str | None = None) -> bool:
    """Allowed residents first (own wording), then global targets, each recipient once – decided per profile before merging,
    so an absent resident never takes a shared phone from a present one (0.26.7.2); absent-only phones stay quiet."""
    outcome = _outcome() if outcome is None else outcome
    rows = [(str(target), text) for profile, text in personal for target in profile.get("notification_targets") or []]
    reached = {_target_identity(target) for target, _text in rows if target}
    used = {_target_identity(str(t)) for profile in away for t in profile.get("notification_targets") or [] if str(t)} - reached
    rows += [] if global_skipped else [(str(target), message) for target in options.get("notification_targets") or []]
    sent = False
    for target, text in rows:
        identity = _target_identity(target)
        if not target or identity in used:
            continue
        used.add(identity)
        if await _deliver(hass, target, title, text, outcome, tag):
            sent = True
    return sent


async def _send_personalised(hass: HomeAssistant, options: dict[str, Any], title: str, message: str, iq: dict[str, Any], event: str | None = None,
                             outcome: dict[str, Any] | None = None, tag: str | None = None) -> bool:
    """Send one resident-specific wording per assigned phone/notify service.

    The physical recommendation remains identical; only address, room context
    and comfort wording differ per resident. Unassigned global targets still
    receive the neutral household message.
    """
    selected = set(str(x) for x in (iq.get("room_keys") or []))
    temp = _finite_float(iq.get("expected_temperature_change_c"), 0.0)
    profile_skipped, global_skipped = _absence_filter(hass, options, event)
    personal: list[tuple[dict[str, Any], str]] = []
    away: list[dict[str, Any]] = []
    for profile in _resident_profiles(options):
        if profile_skipped(profile):
            away.append(profile)
            continue
        name = str(profile.get("name") or "").strip()
        assigned = set(str(x) for x in (profile.get("room_keys") or []))
        thermal = str(profile.get("thermal_preference") or "inherit")
        prefix = f"{name}, " if name else ""
        context = ""
        if selected & assigned:
            context = "Diese Empfehlung betrifft einen deiner hinterlegten Räume. "
        if thermal == "warm" and temp < -0.2:
            context += "Dein eher warmes Komfortprofil ist beim Temperaturverlust berücksichtigt. "
        personal.append((profile, prefix + context + message))
    return await _send_recipients(hass, options, title, message, personal, away, global_skipped, outcome, tag)


async def _push(hass: HomeAssistant, store, options: dict[str, Any], now: datetime, send: Any, *, event: str, scope: str, key: str,
                signature: str, episode: Any = None, adopt: bool = False) -> tuple[bool, bool, bool]:
    """F14: one push to every recipient – (some recipient accepted it, held back because all are away, store changed).

    Each recipient is served on its own: a recipient whose notify service fails is recorded and tried again with the
    next cycles (bounded), while recipients that accepted the message never get it twice. "Accepted" means the notify
    service took the call – not that a phone showed the message. The cooldown starts once the message is done.
    """
    target_count, available_count = _notification_service_counts(hass, options)
    ledger = delivery_ledger(store.data, key, signature, now, _target_identity, episode, adopt)
    outcome = _outcome(ledger["accepted"])
    try:
        if not delivery_late(ledger, now):  # 0.26.7.2: never a retry after the window, counted from the first attempt
            await send(outcome)
    except Exception as err:  # noqa: BLE001 - outside one recipient (presence, wording): nothing was sent
        _record_notification_diagnostic(store, now=now, event=event, scope=scope, status="failed", target_count=target_count,
                                        available_service_count=available_count, reason="notify_service_exception", exception_type=type(err).__name__)
        return False, False, True
    done = settle_delivery(store.data, key, outcome["accepted"], outcome["failed"], outcome["unavailable"], now)
    changed = not done or bool(outcome["accepted"])
    for error in dict.fromkeys(outcome["failed"].values()):
        changed = _record_notification_diagnostic(store, now=now, event=event, scope=scope, status="failed", target_count=target_count,
                                                  available_service_count=available_count, reason="notify_service_exception",
                                                  exception_type=error) or changed
    reached = bool(outcome["accepted"] or outcome["skip"])
    away = not reached and _absence_filter(hass, options, event)[1]
    if outcome["accepted"] or not outcome["failed"]:
        changed = _record_notification_diagnostic(
            store, now=now, event=event, scope=scope, status="sent" if outcome["accepted"] else "not_sent", target_count=target_count,
            available_service_count=available_count, reason=None if outcome["accepted"] else ("recipients_away" if away else "no_available_notify_service"),
            presence=_presence_evidence(hass, options, event),
        ) or changed
    if not done:
        return False, False, changed
    if reached:
        _mark_sent(store, key, now)
    return reached, away, changed


EVENT_NOTIFICATION = "freshairiq_notification"


def _house_message(iq: dict[str, Any], rooms: dict[str, Any]) -> tuple[str, str]:
    """Title and text of a whole-house recommendation (push and event)."""
    return house_message(iq, rooms, _auto_house(iq, rooms))


def _publish_event(
    hass: HomeAssistant, store, now: datetime, cooldown: float, event: str, title: str, message: str,
    room_key: str | None, rooms: dict[str, Any], night_quiet: bool, extra: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
) -> bool:
    """Fire ``freshairiq_notification`` once per message (same cooldown as push).

    0.26.5.3: carries ``category`` (action / status / warning); status messages
    stay off while the user switched them off; a reminder has its own interval.
    """
    options = options or {}
    if not status_messages_wanted(options, event):
        return False
    reminder = bool((extra or {}).get("reminder"))
    key = f"event:{'reminder:' if reminder else ''}{event}:{room_key or 'house'}"
    if not _due(store, key, now, min(cooldown, reminder_interval_min(options) or cooldown) if reminder else cooldown):
        return False
    title_out, message_out = _localized(title, message)
    room = rooms.get(room_key) if room_key and isinstance(rooms.get(room_key), dict) else {}
    payload: dict[str, Any] = {
        "type": event,
        "category": notification_category(event),
        "room_key": room_key,
        "room_name": room.get("name") if room else None,
        "title": title_out,
        "message": message_out,
        # Speech-friendly text for Alexa & co.: without the "FreshAirIQ ·" prefix.
        "speech": speech_text(message_out) if not room else f"{room.get('name')}: {speech_text(message_out)}",
        "night_quiet_hours": bool(night_quiet),
        "created_at": now.isoformat(),
    }
    if extra:
        payload.update(extra)
    try:
        hass.bus.async_fire(EVENT_NOTIFICATION, payload)
    except Exception:  # noqa: BLE001 - an event listener must never break the coordinator
        return False
    _mark_sent(store, key, now)
    return True


def notification_translator(hass: HomeAssistant, data: dict[str, Any], options: dict[str, Any]) -> Translator | None:
    """English output for every Home Assistant language except German."""
    language = getattr(getattr(hass, "config", None), "language", None)
    if not isinstance(language, str) or is_german(language):
        return None
    rooms = data.get("rooms") if isinstance(data.get("rooms"), dict) else {}
    entry_like = {
        "rooms": [r for r in rooms.values() if isinstance(r, dict)],
        "levels": data.get("levels") if isinstance(data.get("levels"), list) else [],
    }
    return Translator(protected_names(entry_like, options))


async def process_notifications(hass: HomeAssistant, store, data: dict[str, Any], options: dict[str, Any], now: datetime, completed_sessions: list[dict[str, Any]], entry_id: str | None = None) -> bool:
    token = _OUTPUT_TRANSLATOR.set(notification_translator(hass, data, options))
    try:
        return await _process_notifications(hass, store, data, options, now, completed_sessions, entry_id)
    finally:
        _OUTPUT_TRANSLATOR.reset(token)


async def _process_notifications(hass: HomeAssistant, store, data: dict[str, Any], options: dict[str, Any], now: datetime, completed_sessions: list[dict[str, Any]], entry_id: str | None = None) -> bool:
    # 0.26.4.9: every message is also published as Home Assistant event
    # ``freshairiq_notification`` (Node-RED, Alexa announcements, own
    # automations) – even when phone notifications are off or no notify
    # service is configured. Phone delivery itself is unchanged.
    push_enabled = bool(options.get("notifications_enabled")) and _has_notification_targets(options)
    changed = False
    cooldown = max(_finite_float(options.get("notification_cooldown_min", 90), 90.0), 0.0)
    scope = options.get("notification_scope", NOTIFY_SCOPE_HOUSE)
    rooms_raw = data.get("rooms", {})
    rooms = rooms_raw if isinstance(rooms_raw, dict) else {}
    suppress_at_night = bool(
        options.get("suppress_notifications_at_night")
        and options.get("night_forecast_enabled", True)
        and in_night_window(now, options.get("night_start_hour"), options.get("night_end_hour"))
    )
    # A Home Assistant restart can restore FreshAirIQ before its source integrations.
    # The coordinator already protects decisions for 90 seconds while those sources
    # recover. Mirror that guard for sensor-error notifications: keep the safe
    # sensor_error state internally, but do not alarm the user about a condition
    # which the runtime is explicitly treating as transient.
    recovery = data.get("sensor_recovery") if isinstance(data.get("sensor_recovery"), dict) else {}
    sensor_recovery_active = bool(recovery.get("active"))
    # 0.26.7.3: the automation lock may pause the ventilation messages (pushes and events); warnings continue
    lock = configured_automation_lock(options, lambda entity: getattr(hass.states.get(entity), "state", None))
    paused = bool(options.get(CONF_AUTOMATION_LOCK_PAUSES_NOTIFICATIONS)) and lock["active"]
    changed = lock_pause_transition(store, paused, rooms)

    # Per-room messages on the house-aligned action, plus reminders (0.26.5.3).
    room_events, room_state_changed = room_notification_events(
        rooms, store, now, options, data.get("intelligent_recommendation"), sensor_alerts=_room_can_raise_sensor_alerts,
        quiet=suppress_at_night)
    changed = changed or room_state_changed

    def publish(event: str, title: str, message: str, room_key: str | None = None, extra: dict[str, Any] | None = None) -> None:
        nonlocal changed
        if paused and event not in LOCK_PAUSE_EXEMPT:
            return
        if _publish_event(hass, store, now, cooldown, event, title, message, room_key, rooms, suppress_at_night, extra, options):
            changed = True

    async def emit(event: str, title: str, message: str, room_key: str | None = None, *, push: bool = True, reminder: bool = False, publish_event: bool = True, tag: str | None = None) -> bool:
        """False only when a push was attempted and not accepted (F4: a held-back push is no failure)."""
        nonlocal changed
        if publish_event:
            publish(event, title, message, room_key, {"reminder": True} if reminder else None)
        if not push_enabled or not push or not status_messages_wanted(options, event) or (paused and event not in LOCK_PAUSE_EXEMPT):
            return True
        target_count, available_count = _notification_service_counts(hass, options)
        if suppress_at_night:
            if _record_notification_diagnostic(store, now=now, event=event, scope="room" if room_key else "house", status="suppressed", target_count=target_count, available_service_count=available_count, reason="night_suppression"):
                changed = True
            return True
        if room_key and not _allowed_room(room_key, options):
            if _record_notification_diagnostic(store, now=now, event=event, scope="room", status="suppressed", target_count=target_count, available_service_count=available_count, reason="room_not_selected"):
                changed = True
            return True
        key = f"{'reminder:' if reminder else ''}{event}:{room_key or 'house'}"
        if not _due(store, key, now, min(cooldown, reminder_interval_min(options) or cooldown) if reminder else cooldown):
            if _record_notification_diagnostic(store, now=now, event=event, scope="room" if room_key else "house", status="suppressed", target_count=target_count, available_service_count=available_count, reason="cooldown"):
                changed = True
            return True
        reached, away, pushed = await _push(
            hass, store, options, now,
            (lambda outcome: _send_room_personalised(hass, options, title, message, room_key, event, outcome, tag)) if room_key
            else (lambda outcome: _send(hass, options, title, message, event, outcome, tag)),
            event=event, scope="room" if room_key else "house", key=key, **push_message(store, room_key, event, reminder, f"{title}|{message}"))
        changed = changed or pushed
        return reached or away

    # Room-scope messages (events always; phone push per scope and toggle). F4: a push that was
    # attempted and not accepted is retried (bounded); "close was said" is stored once it is out.
    for m in room_messages(room_events, store, options, scope in {NOTIFY_SCOPE_ROOM, NOTIFY_SCOPE_BOTH}, sensor_recovery=sensor_recovery_active):
        if paused and m["event"] not in LOCK_PAUSE_EXEMPT:
            continue  # neither sent nor queued nor stored as said (a paused "close" holds no reopen)
        accepted = await emit(m["event"], m["title"], m["message"], m["room_key"], push=m["push"], reminder=m["reminder"], publish_event=not m["retry"], tag=room_push_tag(entry_id, m))
        if record_room_push(store.room(m["room_key"]), m, accepted, now):
            changed = True

    # House-scope messages use Recommendation Engine v2. The user receives one
    # coherent action instead of a dump of competing room recommendations.
    house_iq = data.get("intelligent_recommendation") if isinstance(data.get("intelligent_recommendation"), dict) else {}
    house_kind = str(house_iq.get("kind") or "")
    # Language-neutral (German and English installations keep identical state).
    house_signature = f"{house_kind}:{','.join(str(k) for k in (house_iq.get('room_keys') or []))}:{house_iq.get('status') or ''}"
    # A sensor recommendation during the start-up recovery grace is not stored, so it
    # is still published if the recovery really fails.
    if house_kind and house_signature != store.data.get("last_house_event_signature") and not (house_kind == "sensor" and sensor_recovery_active):
        store.data["last_house_event_signature"] = house_signature
        changed = True
        title_text, message_text = _house_message(house_iq, rooms)
        publish(f"house_{house_kind}", title_text, message_text, None, {"kind": house_kind, "room_keys": [str(k) for k in (house_iq.get("room_keys") or [])], **({"category": "status", "fan_automation_only": True} if _auto_house(house_iq, rooms) else {})})
    phase, phase_changed = house_phase(store.data, "fan_auto" if _auto_house(house_iq, rooms) else house_kind, house_iq.get("room_keys")) if house_kind else (0, False)
    changed = changed or phase_changed
    if push_enabled and scope in {NOTIFY_SCOPE_HOUSE, NOTIFY_SCOPE_BOTH}:
        iq_raw = data.get("intelligent_recommendation") or {}
        iq = iq_raw if isinstance(iq_raw, dict) else {}
        kind = "fan_auto" if _auto_house(iq, rooms) else str(iq.get("kind") or "")  # 0.26.5.4: FreshAirIQ switches the fans itself
        signature = f"{kind}:{','.join(iq.get('room_keys') or [])}:{iq.get('instruction','')}"
        previous_signature = store.data.get("last_house_recommendation_signature")
        # a recommendation whose retry window ran out without any recipient gets no new window – only a new one is sent
        if signature != previous_signature and store.data.get(HOUSE_PHASE_HANDLED) != phase and not house_delivery_expired(store.data, phase) and not house_reopen_held(kind, store.data.get("notifications", {}).get("iq_close:house"), now, options, iq, rooms):  # GitHub #15
            title, message = _house_message(iq, rooms)
            # 0.26.4.9 (user feedback): "Lüftung läuft · Lüftung weiter beobachten"
            # asks nothing of the user, so a running airing is no longer pushed.
            enabled = ((kind in {"ventilate", "pollen_wait"} and options.get("notify_ventilate")) or (kind == "close" and options.get("notify_close")) or (kind == "sensor" and options.get("notify_sensor")) or (kind == "fan_auto" and status_messages_wanted(options, "fan_auto") and (options.get("notify_close") or options.get("notify_ventilate"))))
            handled = True
            event_key = f"iq_{kind}:house"
            target_count, available_count = _notification_service_counts(hass, options)
            if kind == "sensor" and sensor_recovery_active:
                # Do not persist this transient signature. If recovery really fails
                # beyond the coordinator grace period, the unchanged recommendation
                # is then still eligible for delivery on the next cycle.
                handled = False
                if _record_notification_diagnostic(store, now=now, event="iq_sensor", scope="house", status="suppressed", target_count=target_count, available_service_count=available_count, reason="sensor_recovery_grace"):
                    changed = True
            elif paused and f"iq_{kind}" not in LOCK_PAUSE_EXEMPT:
                enabled = False  # nothing is queued: after the lock only the current situation is reported
                if _record_notification_diagnostic(store, now=now, event=f"iq_{kind}", scope="house", status="suppressed", target_count=target_count, available_service_count=available_count, reason="automation_lock"):
                    changed = True
            elif not enabled:
                if _record_notification_diagnostic(store, now=now, event=f"iq_{kind}", scope="house", status="suppressed", target_count=target_count, available_service_count=available_count, reason="event_type_disabled"):
                    changed = True
            elif suppress_at_night:
                if _record_notification_diagnostic(store, now=now, event=f"iq_{kind}", scope="house", status="suppressed", target_count=target_count, available_service_count=available_count, reason="night_suppression"):
                    changed = True
            elif not _due(store, event_key, now, cooldown):
                if _record_notification_diagnostic(store, now=now, event=f"iq_{kind}", scope="house", status="suppressed", target_count=target_count, available_service_count=available_count, reason="cooldown"):
                    changed = True
            if enabled and not suppress_at_night and not (kind == "sensor" and sensor_recovery_active) and _due(store, event_key, now, cooldown):
                # the window belongs to the phase: a new wording of the same recommendation keeps it and its recipients
                handled, _away, pushed = await _push(
                    hass, store, options, now, lambda outcome: _send_personalised(hass, options, title, message, iq, f"iq_{kind}", outcome, house_push_tag(entry_id, kind)),
                    event=f"iq_{kind}", scope="house", key=event_key, signature=signature, episode=f"phase:{phase}", adopt=True)
                changed = changed or pushed
                if not handled and not _away and event_key not in store.data.get("notification_deliveries", {}):
                    store.data[HOUSE_DELIVERY_EXPIRED], changed = {"phase": phase}, True  # given up: neither sent nor a cooldown
            if handled:
                store.data["last_house_recommendation_signature"], store.data[HOUSE_PHASE_HANDLED] = signature, phase
                changed = True

    for event in completed_sessions:
        if not isinstance(event, dict) or not event.get("key"):
            continue
        if event.get("learning_valid"):
            await emit("learning", f"FreshAirIQ · {event['name']}", "Neue gültige Lernprobe übernommen. Das Raum-Modell wurde aktualisiert.", event["key"], push=bool(options.get("notify_learning")) and _allowed_room(str(event["key"]), options))

    for event in completed_sessions:
        if not isinstance(event, dict) or not event.get("key"):
            continue
        room_key = str(event["key"])
        moisture_valid = bool(
            event.get("moisture_measurement_valid", event.get("removed_ml") is not None)
            and event.get("removed_ml") is not None
        )
        name = str(event.get("name") or room_key)
        if not moisture_valid:
            message = (
                "Lüftung beendet. Die Feuchtemessung war für eine belastbare Abschlussauswertung nicht ausreichend; "
                "der Vorgang wird nicht für Feuchte-Lernen oder Prognosekalibrierung verwendet."
            )
        else:
            removed_ml = _finite_float(event.get("removed_ml"), 0.0)
            temp_delta = _finite_float(event.get("temp_delta_c"), 0.0)
            cost = max(_finite_float(event.get("cost"), 0.0), 0.0)
            message = (
                (f"Lüftung beendet: {round(removed_ml)} ml entfernt" if removed_ml >= 0 else f"Lüftung beendet: {round(abs(removed_ml))} ml eingetragen")
                + f" · Temperatur {temp_delta:+.1f} °C · geschätzte Energiekosten {cost:.2f} €."
            )
        await emit("complete", f"FreshAirIQ · {name}", message, room_key, push=bool(options.get("notify_complete")) and _allowed_room(room_key, options))

    # One optional evening forecast per date.
    start_raw = options.get("night_start_hour", "22:00")
    try:
        raw = str(start_raw)
        if ":" in raw:
            h_raw, m_raw = raw.split(":", 1)
            night_start_min = (int(h_raw) % 24) * 60 + min(max(int(m_raw[:2]), 0), 59)
        else:
            night_start_min = (int(raw) % 24) * 60
    except (TypeError, ValueError):
        night_start_min = 22 * 60
    current_min = now.hour * 60 + now.minute + now.second / 60.0
    hours_to_night = ((night_start_min - current_min) % 1440.0) / 60.0
    night_window_enabled = night_window_hours(
        options.get("night_start_hour", "22:00"), options.get("night_end_hour", "07:00")
    ) > 0.0
    if paused:
        return changed
    if night_window_enabled and hours_to_night <= 3.0:
        today=now.date().isoformat()
        if store.data.get("last_night_notification_date") != today and (options.get("notify_night") or store.data.get("last_night_event_date") != today):
            ns = data.get("night_strategy") if isinstance(data.get("night_strategy"), dict) else {}
            message = night_message(data, ns)
            if store.data.get("last_night_event_date") != today:
                store.data["last_night_event_date"] = today
                publish("night", "FreshAirIQ · Nachtstrategie", message, None, {"kind": str(ns.get("action") or "")})
                changed = True
            if push_enabled and options.get("notify_night") and not suppress_at_night and await _send(hass, options, "FreshAirIQ · Nachtstrategie", message, "night"):
                store.data["last_night_notification_date"] = today
                changed=True

    return changed
