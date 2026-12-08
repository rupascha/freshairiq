"""Which room messages are due in a notification cycle (pure, 0.26.5.3).

Community feedback (HarryP): contradicting messages ("Schlafzimmer: Bitte
Fenster schließen" while the house says "Wohnung gemeinsam weiterlüften"),
status messages drowning the actions, and no way to be reminded of an action
that is still open. This module decides per room:

* the *effective* action – the room action as aligned with the house decision
  (``house_aligned_action``), so a room never asks for something the house
  recommendation contradicts;
* reminders of a still-open action after the user's interval (5–60 min, off by
  default);
* whether a message category is wanted at all ("Statusmeldungen ausgeben").
"""
from __future__ import annotations

from datetime import datetime, timedelta
import json
import re
from typing import Any

from .automation_events import CATEGORY_STATUS, action_code, notification_category, ventilation_measures_active
from .close_wording import fan_only, house_handled_by_automation
from .fan_automation import fan_automation, handled_label
from .notification_adaptation import notification_adaptation
from .notification_text import auto_room_event  # noqa: F401 - imported from here by older callers
from .open_connections import connection_map
from .surface_source import used_mould

ROOM_EVENT_ACTIONS = ("Ventilate", "Ventilate for cooling", "Close")
_ALIGNED_TO_ACTION = {"ventilate": "Ventilate", "ventilate_for_cooling": "Ventilate for cooling", "close": "Close"}
REMINDER_OPTION = "action_reminder_min"
# F4 (notification hotfix): a room push that was attempted but not accepted is tried again – at most
# once a minute and only within this window, while the action is unchanged and still open.
PUSH_PENDING = "push_pending"
# the house recommendation whose retry window ran out without a recipient (no new window for it): {"phase": n};
# a marker written by the build before is the signature text and is taken over by the phase it belongs to
HOUSE_DELIVERY_EXPIRED = "house_delivery_expired_signature"
# the running house recommendation: {"key": "<kind>:<rooms>", "id": n} – persisted, so a restart keeps it; the rooms
# are compared as a set
HOUSE_PHASE = "house_recommendation_phase"
# the phase whose house push was handled (sent or deliberately not sent): a new wording of it is not pushed again
HOUSE_PHASE_HANDLED = "last_house_recommendation_phase"
PUSH_RETRY_WINDOW_MIN = 30.0
PUSH_RETRY_STEP_MIN = 1.0
STATUS_OPTION = "notify_status_messages"
REMINDERS_SENT = "action_reminders_sent"


def status_messages_wanted(options: dict[str, Any], event_type: str) -> bool:
    """False for a status message while the user switched status messages off."""
    return bool(options.get(STATUS_OPTION, True)) or notification_category(event_type) != CATEGORY_STATUS


def reminder_interval_min(options: dict[str, Any]) -> float | None:
    """The reminder interval in minutes (5–60) or ``None`` when reminders are off."""
    try:
        value = float(options.get(REMINDER_OPTION) or 0)
    except (TypeError, ValueError):
        return None
    if value != value or value <= 0:
        return None
    return min(max(value, 5.0), 60.0)


def _aligned_action(room: dict[str, Any]) -> Any:
    aligned = str(room.get("house_aligned_action") or "")
    raw = room.get("action")
    return raw if aligned in {"", "unknown", action_code(raw)} else _ALIGNED_TO_ACTION.get(aligned, aligned)


def _fans(room: dict[str, Any]) -> set[str]:
    actuators = room.get("configured_actuators") if isinstance(room.get("configured_actuators"), dict) else {}
    raw = actuators.get("exhaust_fan")
    return {raw} if isinstance(raw, str) and raw else {str(x) for x in (raw or []) if x} if isinstance(raw, list) else set()


def effective_room_action(
    room: dict[str, Any], house: dict[str, Any] | None = None, rooms: dict[str, Any] | None = None,
    connections: dict[str, set[str]] | None = None,
) -> Any:
    """Room action as the user should act on it.

    The house-aligned recommendation wins over the raw room action (a room the
    house deliberately holds is "ventilate later", a long opening the house
    tolerates is "monitored"). A room is not asked to close while the running
    house airing keeps it open together with others, while an openly connected
    room keeps airing, or – aired by a fan alone – while another room still
    needs the same fan. A room whose openly connected neighbour is being aired
    is aired through that connection ("Ventilate indirectly"). Hard protection
    closes always stay.
    """
    action = _aligned_action(room)
    key = str(room.get("key") or "")
    house = house if isinstance(house, dict) else {}
    others = [r for k, r in (rooms or {}).items() if str(k) != key and isinstance(r, dict)]
    linked = [r for r in others if str(r.get("key") or "") in (connections or {}).get(key, set())]
    if action == "Close" and not (room.get("goal_state") or {}).get("hard_close"):
        keep = {"Continue ventilating", "Ventilate", "Ventilate for cooling"}
        if str(house.get("kind") or "") == "continue" and key in {str(k) for k in (house.get("room_keys") or [])}:
            return "Continue ventilating"
        if any(r.get("active") and _aligned_action(r) in keep for r in linked):
            return "Continue ventilating"
        if fan_only(room) and any(_fans(room) & _fans(r) and _aligned_action(r) in keep for r in others):
            return "Continue ventilating"
    if action == "Ventilate" and not room.get("active") and any(r.get("active") for r in linked):
        return "Ventilate indirectly"
    return action


def _automatic(action: Any, room: dict[str, Any]) -> bool:
    """0.26.5.4: FreshAirIQ carries the action out itself - nothing to remind of."""
    return handled_label(room, action_code(action)) is not None and not fan_automation(room).get("user_action_needed")


def _still_open(action: Any, room: dict[str, Any]) -> bool:
    """The asked action has not been done yet."""
    return bool(room.get("active")) if action == "Close" else not room.get("active")


def room_notification_events(
    rooms: dict[str, Any], store: Any, now: datetime, options: dict[str, Any], house: dict[str, Any] | None,
    *, sensor_alerts: Any, quiet: bool = False,
) -> tuple[dict[str, list[dict[str, Any]]], bool]:
    """Room messages due in this cycle and whether the persisted state changed.

    ``reminder`` lists rooms whose action is unchanged and still open after the
    reminder interval. The action state is persisted, so a restart does not spam.
    """
    events: dict[str, list[dict[str, Any]]] = {**{name: [] for name in ROOM_EVENT_ACTIONS}, "sensor": [], "mould": [], "reminder": [], "retry": []}
    changed = False
    interval = reminder_interval_min(options)
    connections = connection_map(options, rooms)
    for key, room in rooms.items():
        if not isinstance(room, dict):
            continue
        mem = store.room(key)
        action = effective_room_action(room, house, rooms, connections)
        # 0.26.7.0 (behaviour learning): how this room's reminders are adapted – visible for diagnostics
        adaptation = room["notification_adaptation"] = notification_adaptation(room, options, interval)
        if action != mem.get("last_action") and _reopen_held(action, room, mem, now, options):
            pass  # announced once the repeat cooldown is over (the last action stays)
        elif action != mem.get("last_action"):
            mem["last_action"] = action
            mem["action_notified_at"] = now.isoformat()
            mem[REMINDERS_SENT] = 0
            mem.pop(PUSH_PENDING, None)  # F4: a push of the previous action is no longer valid
            changed = True
            if action in events:
                events[action].append(room)
        elif PUSH_PENDING in mem:
            due, dropped = _push_retry(action, room, mem, now)
            changed = changed or dropped
            if due:
                events["retry"].append(room)
        elif interval is not None and action in ROOM_EVENT_ACTIONS and _still_open(action, room) and not _automatic(action, room):
            due, touched = _reminder_due(room, mem, now, adaptation, quiet=quiet)
            changed = changed or touched
            if due:
                events["reminder"].append(room)
        if room.get("data_quality") != "ok" and sensor_alerts(room):
            events["sensor"].append(room)
        # 0.26.4.6 (user feedback): no mould alarm while something already works
        # against the humidity (shower with running fan, open window, recovery).
        if used_mould(room)[0] in {"High", "Very high"} and not ventilation_measures_active(room):
            events["mould"].append(room)
    return events, changed


def _reminder_due(room: dict[str, Any], mem: dict[str, Any], now: datetime, adaptation: dict[str, Any], *, quiet: bool = False) -> tuple[bool, bool]:
    """(reminder due now, persisted state changed) – after the (adapted) interval, at most ``max_reminders`` times.
    A reminder in the quiet night window (push held back) does not use up the limit."""
    notified = _parse(mem.get("action_notified_at"))
    if notified is None:
        # state from before 0.26.5.3 or a damaged value: count from now
        mem["action_notified_at"] = now.isoformat()
        return False, True
    if now - notified < timedelta(minutes=float(adaptation["reminder_interval_min"])):
        return False, False
    limit = adaptation.get("max_reminders")
    sent = int(mem.get(REMINDERS_SENT) or 0) if str(mem.get(REMINDERS_SENT) or "0").isdigit() else 0
    if limit is not None and sent >= int(limit):
        return False, False  # no reminder loop: the action stays visible on the dashboard
    mem["action_notified_at"] = now.isoformat()
    mem[REMINDERS_SENT] = sent if quiet else sent + 1
    room["reminder_summarize"] = bool(adaptation.get("summarize"))
    return True, True


def _push_retry(action: Any, room: dict[str, Any], mem: dict[str, Any], now: datetime) -> tuple[bool, bool]:
    """F4: (push due again, pending state dropped) for a room push that was not accepted."""
    pending = mem.get(PUSH_PENDING) if isinstance(mem.get(PUSH_PENDING), dict) else {}
    first, attempt = _parse(pending.get("first_at")), _parse(pending.get("attempt_at"))
    if (pending.get("action") != action or first is None or attempt is None or now - first > timedelta(minutes=PUSH_RETRY_WINDOW_MIN)
            or not _still_open(action, room) or _automatic(action, room)):
        mem.pop(PUSH_PENDING, None)
        return False, True
    return now - attempt >= timedelta(minutes=PUSH_RETRY_STEP_MIN), False


def record_room_push(mem: dict[str, Any], message: dict[str, Any], accepted: bool, now: datetime) -> bool:
    """F4: after a room message of an action – whether the persisted state changed.

    ``accepted`` is False only when a push was attempted and no notify service accepted it (a push the
    user's options, the night window, the room selection, presence or the cooldown hold back is not a
    failure). Only then the push is kept for a bounded retry. "Close was said" (GitHub #15 hold) is
    stored once the close message is out, never before.
    """
    action = message.get("action")
    if action not in ROOM_EVENT_ACTIONS or mem.get("last_action") != action:
        return False
    if not accepted:
        pending = mem.get(PUSH_PENDING) if isinstance(mem.get(PUSH_PENDING), dict) else {}
        first = pending.get("first_at") if pending.get("action") == action else None
        mem[PUSH_PENDING] = {"action": action, "first_at": first or now.isoformat(), "attempt_at": now.isoformat()}
        return True
    mem.pop(PUSH_PENDING, None)
    if action == "Close":
        mem["last_close_message_at"] = now.isoformat()
    return True


# GitHub #36: recommendations – not warnings or status messages – share the Companion app's ``data.tag``
TAGGED_ROOM_EVENTS = frozenset({"ventilate", "cool", "close"})
TAGGED_HOUSE_KINDS = frozenset({"ventilate", "close"})


def companion_tag(entry_id: str | None, room_key: str | None = None) -> str | None:
    """The tag of a recommendation per config entry and room, or for the house; None without an entry.

    A newer ventilate, cool or close message (or its reminder) for the same room replaces the older one on the phone
    instead of piling up; other rooms, the house and other installations keep their own.
    """
    if not entry_id:
        return None
    return f"freshairiq-{entry_id}-room-{room_key}" if room_key else f"freshairiq-{entry_id}-house"


def room_push_tag(entry_id: str | None, message: dict[str, Any]) -> str | None:
    """The tag of one room message; a reminder that sums up several rooms keeps its own display."""
    if message["event"] not in TAGGED_ROOM_EVENTS or message.get("summarized_room_keys"):
        return None
    return companion_tag(entry_id, message["room_key"])


def house_push_tag(entry_id: str | None, kind: str) -> str | None:
    """The house recommendation's own tag (its sensor warning and the automatic fan status have none)."""
    return companion_tag(entry_id) if kind in TAGGED_HOUSE_KINDS else None


NOTIFY_TARGET_ATTEMPTS = 3
_ACTION_EVENTS = {"ventilate", "cool", "close", "fan_auto"}


def delivery_ledger(store_data: dict[str, Any], key: str, signature: str, now: datetime | None = None,
                    recipient: Any = str, episode: Any = None, adopt: bool = False) -> dict[str, Any]:
    """F14: the recipients that already accepted one message, and the failed attempts per recipient.

    A new message (another signature) under the same key starts a new ledger, so every recipient gets it. 0.26.7.2:
    so does a new recommendation with the same text (``episode``: the house recommendation it follows, the start of the
    room's action). The first attempt (``first_at``) is kept apart from the last round (``attempt_at``) – further
    rounds, a restart or another spelling of a recipient never move it. The lists are read by ``recipient``; ledgers
    written before keep their spelling ("phone" and "notify.phone" are one recipient), no episode (theirs is the
    current one) and no first attempt (their earliest known time counts). GitHub #33 (``adopt``, a room recommendation
    told apart by room, action and episode): a ledger of the same key that names this episode is taken over with its
    accepted recipients and first attempt, also under another signature (the text signature of 0.26.7.2). One of
    another episode starts over; so does one without an episode (0.26.7.1) unless it has this signature and was written
    after this recommendation began – a recommendation that started later is provably a new one.
    """
    deliveries = store_data.get("notification_deliveries")
    if not isinstance(deliveries, dict):
        deliveries = store_data["notification_deliveries"] = {}
    entry = deliveries.get(key)
    if adopt and isinstance(entry, dict) and "episode" in entry:
        same = episode is not None and entry["episode"] == episode
    elif adopt:
        began, written = _parse(episode), _parse(entry.get("attempt_at")) if isinstance(entry, dict) else None
        same = isinstance(entry, dict) and entry.get("signature") == signature and not (began and written and began > written)
    else:
        same = isinstance(entry, dict) and entry.get("episode", episode) == episode
    if same and adopt:
        entry["signature"] = signature
    elif not same or entry.get("signature") != signature:
        entry = deliveries[key] = {"signature": signature, "accepted": [], "failed": {}}
    failed: dict[str, int] = {}
    for target, count in (entry.get("failed") if isinstance(entry.get("failed"), dict) else {}).items():
        failed[recipient(target)] = max(failed.get(recipient(target), 0), _count(count))
    unavailable: dict[str, Any] = {}
    for target, since in (entry.get("unavailable") if isinstance(entry.get("unavailable"), dict) else {}).items():
        unavailable.setdefault(recipient(target), since)
    first = entry.get("first_at") if _parse(entry.get("first_at")) else None
    if first is None:
        known = [t for t in (_parse(x) for x in (entry.get("attempt_at"), *unavailable.values())) if t is not None]
        first = min(known).isoformat() if known else now.isoformat() if now is not None else None
    entry.update(accepted=sorted({recipient(target) for target in entry.get("accepted") or []}), failed=failed, unavailable=unavailable,
                 episode=episode, first_at=first)
    return entry


def delivery_late(entry: dict[str, Any], now: datetime | None) -> bool:
    """0.26.7.2: the retry window since the first attempt is over – the message is sent to nobody any more."""
    first = _parse(entry.get("first_at"))
    return now is not None and first is not None and now - first > timedelta(minutes=PUSH_RETRY_WINDOW_MIN)


def push_episode(store: Any, room_key: str | None, event: str, reminder: bool) -> Any:
    """0.26.7.2: the recommendation a room push belongs to – an action message and its reminder to the start of the
    room's action (``action_notified_at``); other room messages are not tied to one."""
    return store.room(room_key).get("action_notified_at") if room_key and (reminder or event in _ACTION_EVENTS) else None


def push_message(store: Any, room_key: str | None, event: str, reminder: bool, text: str) -> dict[str, Any]:
    """GitHub #33: the ledger's message (``signature``) and recommendation (``episode``) of one push.

    A room's recommendation stays one message while room, action and episode stay – its reason text may change with
    every evaluation without starting a new ledger, so recipients that accepted it and the first attempt are kept.
    Messages tied to no recommendation are told apart by their text, as before.
    """
    episode = push_episode(store, room_key, event, reminder)
    bound = bool(room_key) and episode is not None
    return {"signature": f"{event}|{room_key}" if bound else text, "episode": episode, "adopt": bound}


def settle_delivery(store_data: dict[str, Any], key: str, accepted: list[str], failed: dict[str, Any],
                    unavailable: Any = (), now: datetime | None = None) -> bool:
    """F14: one sending round of a message – True when it is done (no recipient left to try again).

    A recipient whose service failed is tried again with the next rounds, at most ``NOTIFY_TARGET_ATTEMPTS`` times.
    0.26.7.2: a recipient allowed to get it whose service or entity is not there (yet) keeps the message open – also
    after another one accepted it – until it appears within the retry window (``PUSH_RETRY_WINDOW_MIN``) counted from
    the first attempt; after the window the message is done. A recipient no longer tried (away, filtered out) is no
    longer waited for. A finished message leaves no ledger behind.
    """
    entry = store_data["notification_deliveries"][key]
    entry["accepted"] = sorted({*entry["accepted"], *accepted})
    counts = {target: count for target, count in entry["failed"].items() if target not in accepted}
    for target in failed:
        counts[target] = int(counts.get(target) or 0) + 1
    entry["failed"] = counts
    since = entry.get("unavailable") if isinstance(entry.get("unavailable"), dict) else {}
    stamp = now.isoformat() if now is not None else None
    entry["unavailable"] = {target: since.get(target) or stamp for target in unavailable}
    entry["attempt_at"] = stamp
    late = delivery_late(entry, now)
    done = late or (all(count >= NOTIFY_TARGET_ATTEMPTS for count in counts.values()) and not (now is not None and entry["unavailable"]))
    if done:
        store_data["notification_deliveries"].pop(key, None)
    return done


def _count(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _reopen_held(action: Any, room: dict[str, Any], mem: dict[str, Any], now: datetime, options: dict[str, Any]) -> bool:
    """0.26.5.3 (GitHub #15): no "ventilate" right after "close" for the same room.

    Within the repeat cooldown after a close message, a new ventilate message
    waits – unless the room needs protection (critical mould risk or CO2) or a
    moisture source is active in this room right now.
    """
    if action not in {"Ventilate", "Ventilate for cooling"} or room.get("moisture_source_active") is True:
        return False
    closed = _parse(mem.get("last_close_message_at"))
    try:
        cooldown = float(options.get("repeat_recommendation_cooldown_min", 120.0))
    except (TypeError, ValueError):
        cooldown = 120.0
    if closed is None or now - closed >= timedelta(minutes=cooldown):
        return False
    return not _protection_needed(room, options)


def house_reopen_held(kind: str, last_close_at: Any, now: datetime, options: dict[str, Any], iq: dict[str, Any], rooms: dict[str, Any]) -> bool:
    """Community hotfix (GitHub #15): the house "ventilate" push waits after a house "close" push.

    The two pushes have separate cooldowns, so "open" could follow "close" within minutes. Same rule
    as ``_reopen_held`` for room messages: within the repeat cooldown, unless a named room needs
    protection (critical mould risk or CO2) or has an active moisture source. Not stored as sent – it
    follows once the time is over.
    """
    if kind != "ventilate":
        return False
    held = _reopen_held("Ventilate", {}, {"last_close_message_at": last_close_at}, now, options)  # the time rule only
    keys = [str(k) for k in (iq.get("room_keys") or [])]
    named = [rooms[k] for k in keys if isinstance(rooms.get(k), dict)]
    return held and not any(_protection_needed(room, options) or room.get("moisture_source_active") is True for room in named)


def _protection_needed(room: dict[str, Any], options: dict[str, Any]) -> bool:
    try:
        surface = float(room.get("surface_rh") or 0.0)
        co2 = float(room.get("co2") or 0.0) if room.get("co2_available", True) else 0.0
        return surface >= float(options.get("mould_critical_surface_rh", 90.0)) or co2 >= float(options.get("co2_critical", 1400.0))
    except (TypeError, ValueError):
        return True


def _parse(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def auto_house(iq: dict[str, Any], rooms: dict[str, Any]) -> bool:
    """A house close/ventilate that only concerns fans FreshAirIQ switches itself."""
    return house_handled_by_automation(iq.get("kind"), iq.get("room_keys"), rooms)


# 0.26.7.3: events that the automation lock never pauses (sensor and mould warnings)
LOCK_PAUSE_EXEMPT = frozenset({"sensor", "mould", "house_sensor", "iq_sensor"})
LOCK_PAUSE_FLAG = "notifications_paused_by_lock"


def lock_pause_transition(store: Any, paused: bool, rooms: dict[str, Any]) -> bool:
    """Remember a notification pause of the automation lock; whether the persisted state changed.

    While paused nothing is queued. When the pause ends, what was announced is forgotten, so the
    next cycle reports only the current situation of every room and the house.
    """
    if paused == bool(store.data.get(LOCK_PAUSE_FLAG)):
        return False
    if paused:
        store.data[LOCK_PAUSE_FLAG] = True
        return True
    store.data.pop(LOCK_PAUSE_FLAG, None)
    for key in rooms:
        mem = store.room(key)
        mem.pop("last_action", None)
        mem.pop(PUSH_PENDING, None)
    for key in ("last_house_event_signature", "last_house_recommendation_signature", HOUSE_DELIVERY_EXPIRED, HOUSE_PHASE_HANDLED):
        store.data.pop(key, None)
    return True


# Slot labels the dashboard shows for residents without a name ("Erwachsener 1").
_PLACEHOLDER_NAME = re.compile(r"(?:erwachsene[rn]?|kind|adult|child|person)\s*\d+", re.IGNORECASE)


def resident_profiles(options: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        raw = options.get("resident_room_profiles") or "{}"
        data = raw if isinstance(raw, dict) else json.loads(str(raw))
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    if not isinstance(data, dict):
        return []
    def _names(value: Any) -> list[str]:
        text = str(value or "").replace(";", ",").replace("\n", ",")
        return [part.strip() for part in text.split(",") if part.strip()]
    adult_names = _names(options.get("adult_resident_names"))
    child_names = _names(options.get("child_resident_names"))
    result: list[dict[str, Any]] = []
    for slot, raw_profile in data.items():
        if not isinstance(raw_profile, dict) or not raw_profile.get("notification_targets"):
            continue
        profile = dict(raw_profile)
        role, sep, index_text = str(slot).partition(":")
        names = adult_names if role == "adult" else child_names if role == "child" else []
        stored = " ".join(str(profile.get("name") or "").split())
        # 0.26.4.1 (community report): profiles saved before a name was entered kept
        # the placeholder "Erwachsener 1" and every message started with it. Only a
        # name that is configured for this household may address someone.
        if stored and stored in names:
            profile["name"] = stored
        elif sep and index_text.isdigit() and 0 <= int(index_text) < len(names):
            profile["name"] = names[int(index_text)]
        elif stored and not _PLACEHOLDER_NAME.fullmatch(stored):
            profile["name"] = stored
        else:
            profile["name"] = ""
        profile["_slot"] = str(slot)
        result.append(profile)
    return result


def _phase_key(kind: Any, room_keys: Any) -> str:
    """Kind and set of rooms of a house recommendation; another order of the same rooms is the same one."""
    return f"{kind}:{','.join(sorted({str(k) for k in (room_keys or [])}))}"


def _signature_phase(signature: Any, parts: int) -> str | None:
    """The phase key of a stored "<kind>:<rooms>" phase key (``parts`` 2) or "<kind>:<rooms>:<text>" signature (3)."""
    fields = signature.split(":", parts - 1) if isinstance(signature, str) else []
    return _phase_key(fields[0], fields[1].split(",") if fields[1] else []) if len(fields) == parts else None


def house_phase(store_data: dict[str, Any], kind: str, room_keys: Any) -> tuple[int, bool]:
    """1.1.0: the running house recommendation, told apart by its kind and set of rooms, not by its text or the order
    of its rooms. A real change ("air → wait → air") starts a new phase and with it a new delivery window; a new wording
    alone does not. Returns (phase, changed)."""
    identity = _phase_key(kind, room_keys)
    phase = store_data.get(HOUSE_PHASE) if isinstance(store_data.get(HOUSE_PHASE), dict) else None
    if phase is not None and _signature_phase(phase.get("key"), 2) == identity and isinstance(phase.get("id"), int):
        return phase["id"], _bind_house_windows(store_data, kind, identity, phase["id"])
    number = (phase["id"] if phase is not None and isinstance(phase.get("id"), int) else 0) + 1
    marker = store_data.get(HOUSE_DELIVERY_EXPIRED)
    if isinstance(marker, str):   # written before: still valid while the recommendation it names runs on
        if phase is None and _signature_phase(marker, 3) == identity:
            store_data[HOUSE_DELIVERY_EXPIRED] = {"phase": number}
        else:
            store_data.pop(HOUSE_DELIVERY_EXPIRED, None)
    store_data[HOUSE_PHASE] = {"key": f"{kind}:{','.join(str(k) for k in (room_keys or []))}", "id": number}
    _bind_house_windows(store_data, kind, identity, number)
    return number, True


def _bind_house_windows(store_data: dict[str, Any], kind: str, identity: str, phase: int) -> bool:
    """House delivery windows opened by the build before (episode: the house signature handled before them, no phase),
    bound at the first evaluation that sees a house recommendation, whether a push may be sent then or not. The window
    of the running recommendation joins its phase while the signature it names is still the last handled one; its text
    may differ. Every other one belongs to a recommendation that is over and is dropped, so a later phase never takes
    it over (also after a restart). A window without an episode (before 0.26.7.2) of the running recommendation stays
    with its signature."""
    deliveries = store_data.get("notification_deliveries")
    if not isinstance(deliveries, dict):
        return False
    changed = False
    for key, window in list(deliveries.items()):
        if not (str(key).startswith("iq_") and str(key).endswith(":house")) or not isinstance(window, dict) or str(window.get("episode")).startswith("phase:"):
            continue
        running = key == f"iq_{kind}:house" and _signature_phase(window.get("signature"), 3) == identity
        if running and "episode" not in window:
            continue
        if running and window["episode"] == str(store_data.get("last_house_recommendation_signature")):
            window["episode"] = f"phase:{phase}"
        else:
            deliveries.pop(key)
        changed = True
    return changed


def house_delivery_expired(store_data: dict[str, Any], phase: int) -> bool:
    """The retry window of this house recommendation ran out without a recipient."""
    return store_data.get(HOUSE_DELIVERY_EXPIRED) == {"phase": phase}
