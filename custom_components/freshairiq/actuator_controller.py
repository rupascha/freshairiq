"""Home Assistant side of the optional cover/exhaust-fan control (0.26.5.1).

Only active for rooms where the user switched it on (see ``actuator_control``).
Contacts and covers are watched directly so a cover reacts at once when a
window opens; sun protection and fans follow each coordinator update.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .actuator_control import (
    AUTOMATION_LOCK_REASON,
    configured_automation_lock,
    lock_entities,
    clock_minutes,
    fan_block_active,
    lock_switch_off, lock_watch_late,
    COVER_CLOSE,
    COVER_OPEN,
    COVER_POSITION,
    DEFAULT_FAN_FOLLOW_UP_MIN,
    DEFAULT_FAN_MAX_RUNTIME_MIN,
    FAN_CONTROL_MOISTURE_SOURCE,
    FAN_CONTROL_OFF,
    FAN_BLOCK_ATTEMPTS,
    FAN_BLOCK_RETRY_S,
    FAN_COMMAND_TIMEOUT_S,
    FAN_CONTROL_RECOMMENDATION,
    FAN_OFF_CONFIRM_S,
    FAN_RECOMMENDATION_ON,
    CoverSetup,
    CoverView,
    combine_cover_setups,
    cover_command_result,
    cover_setups,
    decide_cover,
    decide_fan,
    external_lock_active,
    fan_demand,
    own_fans,
    room_controls_covers,
    settle_removed_off,
    still_holding,
)
from .actuator_override import CoverOverride, cover_call
from .const import CONF_AUTOMATION_LOCK_ENTITY, DOMAIN
from .fan_automation import fan_restart_lock_min, fan_trace_row, settle_failed_off, starting_rooms
from .opening_state import normalize_opening_state

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1
_COVER_SERVICES = {COVER_OPEN: "open_cover", COVER_CLOSE: "close_cover", "stop": "stop_cover", COVER_POSITION: "set_cover_position"}


def _fan_entities(room: dict[str, Any]) -> list[str]:
    raw = room.get("exhaust_fan")
    return [raw] if isinstance(raw, str) and raw else [str(x) for x in (raw or []) if x]


def _room_controls_fan(room: dict[str, Any]) -> bool:
    return str(room.get("exhaust_fan_control") or FAN_CONTROL_OFF) != FAN_CONTROL_OFF and bool(_fan_entities(room))

class ActuatorController(CoverOverride):
    """Moves covers and switches exhaust fans for rooms that allow it."""

    def __init__(self, hass: HomeAssistant, coordinator: Any, entry: Any) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self.entry = entry
        self._store: Store | None = None
        self._memory: dict[str, Any] = {"covers": {}, "fans": {}, "fan_trace": []}
        self._unsubs: list[Any] = []
        self._rooms: list[dict[str, Any]] = []
        self._attached_locks: list[str] = []
        self._lock = asyncio.Lock()
        # 1.1.1: the contexts of FreshAirIQ's own cover commands, and the controlled covers with their position sense
        self._own_contexts: dict[str, float] = {}
        self._covers: dict[str, bool] = {}

    def _configured_rooms(self) -> list[dict[str, Any]]:
        return [
            room for room in self.entry.data.get("rooms", [])
            if isinstance(room, dict) and room.get("key") and (room_controls_covers(room) or _room_controls_fan(room))
        ]

    async def async_start(self) -> None:
        if await self._async_attach():
            await self._async_release_orphans()   # without a controlled room: with the first update (store loaded there)
            await self._async_evaluate(fans=True)

    async def _async_release(self, key: str, mem: dict[str, Any], fans: list[str]) -> None:
        """Switch off what FreshAirIQ itself started for a room whose control (or the room) is gone: a fan another room
        still needs or holds, or that another automation locks, stays on (``deferred_off``); followed to its result."""
        needed = self._held_fans()
        now_off = [fan for fan in own_fans(mem, fans) if fan not in needed]
        sent = await self._async_switch_fans("turn_off", now_off) if now_off else True
        mem.update(owned=False, command="off", command_at=dt_util.now().isoformat(),
                   command_state=("pending" if now_off else "waiting") if sent else "failed", reason="control_removed",
                   off_entities=now_off if sent else None, deferred_off=[fan for fan in own_fans(mem, fans) if fan in needed] or None)
        mem.pop("owned_fans", None)
        self._trace(key, FAN_CONTROL_OFF, mem, dt_util.now())

    async def _async_release_orphans(self) -> None:
        """Fans started for a room that was removed (options or its sub-entry) – the structural reload or a restart passes
        no ``async_reload``: what the stored record says FreshAirIQ owns is released against the current setup."""
        await self._async_load_store()
        async with self._lock:
            controlled = {str(room["key"]) for room in self._rooms if _room_controls_fan(room)}
            orphans = [(key, mem) for key, mem in self._memory["fans"].items() if ":" not in key and key not in controlled and isinstance(mem, dict) and mem.get("owned")]
            for key, mem in orphans:
                await self._async_release(key, mem, list(mem.get("owned_fans") or []))
            if orphans and self._store is not None:
                await self._store.async_save(self._memory)

    async def _async_attach(self) -> bool:
        self._rooms = self._configured_rooms()
        # 0.26.5.3: always follow coordinator updates, also with no controlled
        # room yet, so a control switched on later works without a restart.
        self._unsubs.append(self.coordinator.async_add_listener(self._on_update))
        if not self._rooms:
            return False
        await self._async_load_store()
        watched: set[str] = set()
        self._covers = {}
        for room in self._rooms:
            if room_controls_covers(room):
                for cover, setup in cover_setups(room).items():
                    watched.add(cover)
                    watched.update(setup.contacts)
                    self._covers[cover] = self._covers.get(cover, self._zero_means_open(room))
        if watched:
            self._unsubs.append(async_track_state_change_event(self.hass, sorted(watched), self._on_state_change))
        if self._covers:
            self._unsubs.append(self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._on_cover_call, event_filter=cover_call))
        # 0.26.7.0: the lock takes effect when switched; 0.26.7.3: every source, re-attached by async_sync
        self._attached_locks = self._lock_entities()
        if self._attached_locks:
            self._unsubs.append(async_track_state_change_event(self.hass, self._attached_locks, self._on_lock_change))
        # 0.26.5.5: the fan lock period starts and ends on time, not only with the next coordinator update
        edges = {clock_minutes(room.get(key)) for room in self._rooms if _room_controls_fan(room) and self._block_times(room)
                 for key in ("exhaust_fan_block_start", "exhaust_fan_block_end")}
        for minute in sorted(m for m in edges if m is not None):
            self._unsubs.append(async_track_time_change(self.hass, self._on_block_edge, hour=minute // 60, minute=minute % 60, second=0))
        return True

    @staticmethod
    def _block_times(room: dict[str, Any]) -> tuple[Any, Any] | None:
        start, end = room.get("exhaust_fan_block_start"), room.get("exhaust_fan_block_end")
        return (start, end) if clock_minutes(start) is not None and clock_minutes(end) is not None and clock_minutes(start) != clock_minutes(end) else None

    def _block_fans(self) -> set[str]:
        """0.26.5.5: fans in a running lock period of any controlled room – the lock protects the device,
        so a room sharing it does not start it either."""
        now = dt_util.now()
        blocked: set[str] = set()
        for room in self._rooms:
            times = self._block_times(room) if _room_controls_fan(room) else None
            if times and fan_block_active(times[0], times[1], now):
                blocked.update(_fan_entities(room))
        return blocked

    @callback
    def _on_block_edge(self, _now: Any) -> None:
        self.hass.async_create_task(self._async_evaluate(fans=True), eager_start=True)

    async def async_sync(self) -> None:
        """Re-read the room setup when it changed since the last attach (0.26.5.3) – from every editor, also a cover,
        window contact or follow switch added to a room whose control was already on."""
        if self._configured_rooms() != self._rooms or (self._rooms and self._lock_entities() != self._attached_locks):  # 0.26.7.3
            await self.async_reload()

    async def async_reload(self) -> None:
        """Pick up an edited room setup without restarting Home Assistant (0.26.5.2); a fan FreshAirIQ switched on in a
        room whose fan control was switched off again is switched off."""
        async with self._lock:
            while self._unsubs:
                self._unsubs.pop()()
            before = {str(room["key"]): room for room in self._rooms}
            await self._async_attach()
            still = {str(room["key"]) for room in self._rooms if _room_controls_fan(room)}
            for key, room in before.items():
                mem = self._memory["fans"].get(key)
                if key not in still and isinstance(mem, dict) and mem.get("owned"):
                    await self._async_release(key, mem, _fan_entities(room))   # 0.26.5.4 A06, S05, P2-08, N02, hotfix F1
                elif key in still and isinstance(mem, dict) and mem.get("owned"):
                    # F08: a run from before the per-device record owns the fans the room had when it started
                    mem.setdefault("owned_fans", sorted(_fan_entities(room)))
                    await self._async_drop_fans(key, room)
        if self._rooms or self._removed_pending():
            await self._async_evaluate(fans=True)

    async def async_stop(self) -> None:
        while self._unsubs:
            self._unsubs.pop()()
        # nothing is written for an installation without any controlled device (audit S11 loads early)
        if self._store is not None and (self._rooms or any(self._memory.values())):
            await self._store.async_save(self._memory)

    @callback
    def _on_state_change(self, event: Event) -> None:
        if event.data.get("entity_id") in self._covers:
            self._note_cover_move(event)
        self.hass.async_create_task(self._async_evaluate(fans=False), eager_start=True)

    @callback
    def _on_lock_change(self, event: Event) -> None:
        self.hass.async_create_task(self._async_evaluate(fans=True), eager_start=True)

    def _lock_entities(self) -> list[str]:
        return lock_entities((self.entry.options or {}).get(CONF_AUTOMATION_LOCK_ENTITY))

    def automation_lock(self) -> dict[str, Any]:
        """0.26.7.0: the global automation lock (configured, sources, active, source states)."""
        return configured_automation_lock(self.entry.options, lambda entity: getattr(self.hass.states.get(entity), "state", None))

    @callback
    def _on_update(self) -> None:
        self.hass.async_create_task(self._async_update(), eager_start=True)

    async def _async_load_store(self) -> None:
        if self._store is None:
            self._store = Store(self.hass, STORAGE_VERSION, f"{DOMAIN}.actuators.{self.entry.entry_id}")
            stored = await self._store.async_load()
            if isinstance(stored, dict):
                self._memory["covers"] = dict(stored.get("covers") or {})
                self._memory["fans"] = dict(stored.get("fans") or {})
                self._memory["fan_trace"] = [row for row in (stored.get("fan_trace") or []) if isinstance(row, dict)][-30:]

    async def _async_update(self) -> None:
        # audit S11: loaded also without a controlled room – a switch-off still pending before a
        # restart (control removed) is followed to its result
        await self._async_release_orphans()
        if self._configured_rooms() != self._rooms:
            await self.async_reload()
        elif self._rooms or self._removed_pending():
            await self._async_evaluate(fans=True)

    def _room_data(self, key: str) -> dict[str, Any]:
        rooms = (self.coordinator.data or {}).get("rooms") or {}
        room = rooms.get(key)
        return room if isinstance(room, dict) else {}

    def _contact_mode(self, entity_id: str) -> str:
        state = self.hass.states.get(entity_id)
        return normalize_opening_state(state.state) if state is not None else "unknown"

    def _cover_view(self, entity_id: str, zero_means_open: bool) -> CoverView:
        return self._view_of(self.hass.states.get(entity_id), zero_means_open)

    async def _async_evaluate(self, *, fans: bool) -> None:
        async with self._lock:
            await self._async_evaluate_locked(fans=fans)

    async def _async_evaluate_locked(self, *, fans: bool) -> None:
        if self.automation_lock()["active"]:
            # 0.26.7.0: no new automatic action – covers stay as they are, no fan is switched on; FreshAirIQ only
            # ends the airing it started itself. Nothing is queued: after the lock the situation is decided anew.
            changed = await self._async_hold_for_lock() if fans else False
            if changed and self._store is not None:
                self._store.async_delay_save(lambda: self._memory, 5)
            return
        changed = await self._async_settle_removed() if fans else False
        if fans:
            changed |= self._block_after_manual_off()  # hotfix A2: before any room may switch the fan on again
        demanded = self._fan_holding_by_room() if fans else {}
        changed |= await self._async_covers([room for room in self._rooms if room_controls_covers(room)])
        for room in self._rooms:
            data = self._room_data(str(room["key"]))
            if fans and _room_controls_fan(room):
                shared = set().union(*(d for k, d in demanded.items() if k != str(room["key"])))
                changed |= await self._async_fans(room, data, needed_elsewhere=shared)
        if changed and self._store is not None:
            self._store.async_delay_save(lambda: self._memory, 5)

    def _zero_means_open(self, room: dict[str, Any]) -> bool:
        """F15: the room's own setting, else the global one, else "0 = closed" (as the cover learning guard)."""
        options = getattr(self.coordinator, "options", None) or self.entry.options or {}
        return str(room.get("cover_position_zero_means", options.get("cover_position_zero_means", "closed")) or "closed") == "open"

    def _cover_requests(self, rooms: list[dict[str, Any]]) -> dict[str, tuple[CoverSetup, bool, bool, bool]]:
        """F06: every physical cover once – the contacts of all rooms it belongs to decide together."""
        merged: dict[str, tuple[CoverSetup, bool, bool, bool]] = {}
        for room in rooms:
            sun_auto = bool(room.get("auto_sun_protection"))
            sun_covers = set((self._room_data(str(room["key"])).get("shading") or {}).get("covers_to_close") or [])
            for cover, setup in cover_setups(room).items():
                known = merged.get(cover)
                if known is None:
                    merged[cover] = (setup, sun_auto, sun_auto and cover in sun_covers, self._zero_means_open(room))
                    continue
                merged[cover] = (combine_cover_setups(known[0], setup), known[1] or sun_auto, known[2] or (sun_auto and cover in sun_covers), known[3])
        return merged

    async def _async_covers(self, rooms: list[dict[str, Any]]) -> bool:
        changed = False
        for cover, (setup, sun_auto, sun_wants_close, zero_means_open) in self._cover_requests(rooms).items():
            mem = self._memory["covers"].setdefault(cover, {})
            before = dict(mem)
            commands = decide_cover(
                view=self._cover_view(cover, zero_means_open),
                setup=setup,
                contact_modes={contact: self._contact_mode(contact) for contact in setup.contacts},
                sun_auto=sun_auto,
                sun_wants_close=sun_wants_close,
                mem=mem,
            )
            sent = True
            for command, position in commands:
                service_data: dict[str, Any] = {"entity_id": cover}
                if command == COVER_POSITION:
                    service_data["position"] = position
                sent = await self._async_call("cover", _COVER_SERVICES[command], service_data, context=self._own_context()) and sent
            if commands:
                cover_command_result(mem, before, sent)
            changed |= mem != before
        return changed

    async def _async_hold_for_lock(self) -> bool:
        """0.26.7.0: while the automation lock is on.

        A fan FreshAirIQ switched on itself (``owned``) is switched off once and released – it would otherwise run
        unattended for as long as the lock lasts; the switch-off is followed to its result. A fan FreshAirIQ does
        not own (switched on by hand, by another automation, for another room's lock) is never touched.
        """
        changed = False
        now = dt_util.now()
        locked = self._locked_fans()
        for room in self._rooms:
            if not _room_controls_fan(room):
                continue
            key = str(room["key"])
            mem = self._memory["fans"].setdefault(key, {})
            before = dict(mem)
            if mem.get("owned"):
                running, watch = lock_switch_off(mem, [fan for fan in own_fans(mem, _fan_entities(room)) if fan not in locked], lambda fan: getattr(self.hass.states.get(fan), "state", None))
                sent = await self._async_switch_fans("turn_off", running) if running else True
                mem.update(owned=False, command="off", command_at=now.isoformat(), reason=AUTOMATION_LOCK_REASON, lock_watch=watch if sent and watch else None,
                           command_state=("pending" if running or watch else "confirmed") if sent else "failed", off_entities=running if running and sent else None)
                self._trace(key, FAN_CONTROL_OFF, mem, now)
            elif mem.get("reason") == AUTOMATION_LOCK_REASON and mem.get("command_state") == "pending":
                await self._async_switch_fans("turn_off", lock_watch_late(mem, locked, lambda fan: getattr(self.hass.states.get(fan), "state", None), now))  # a failed one fails by timeout
                fan_on, _all_on, _count, all_off = self._fan_states(sent_to := list(mem.get("off_entities") or []))
                if settle_removed_off(mem, fan_on if sent_to else False, now, all_off=all_off, reason=AUTOMATION_LOCK_REASON):
                    self._trace(key, FAN_CONTROL_OFF, mem, now)
            changed |= mem != before
        return changed

    def _removed_pending(self) -> bool:
        return any(isinstance(mem, dict) and mem.get("reason") == "control_removed" and (mem.get("command_state") == "pending" or mem.get("deferred_off"))
                   for mem in self._memory["fans"].values())

    async def _async_settle_removed(self) -> bool:
        """Result of the switch-off sent when a room's fan control was removed (audit P2-08, S05)."""
        changed = False
        for key, mem in self._memory["fans"].items():
            if not (isinstance(mem, dict) and mem.get("reason") == "control_removed"):
                continue
            # audit N02: the switch-off already sent gets its result while a shared fan still waits
            sent_to = list(mem.get("off_entities") or [])
            fan_on, _all_on, _count, all_off = self._fan_states(sent_to)
            if settle_removed_off(mem, fan_on, dt_util.now(), all_off=all_off):
                self._remember_removed_result(mem, sent_to)
                self._trace(str(key), FAN_CONTROL_OFF, mem, dt_util.now())
                changed = True
            elif mem.get("off_failed") and self._fan_states(list(mem["off_failed"]))[3]:
                # a fan that did not react reports off later: the failure is resolved
                mem["off_failed"] = None
                if mem.get("command_state") == "failed" and not mem.get("deferred_off"):
                    mem["command_state"] = "confirmed"
                    self._trace(str(key), FAN_CONTROL_OFF, mem, dt_util.now())
                changed = True
            deferred = list(mem.get("deferred_off") or [])
            if not deferred or mem.get("command_state") == "pending":
                continue  # nothing waits, or the switch-off sent before is still open
            # Hotfix F2: per device – a free fan goes off, a fan another room still holds (or another
            # automation controls) keeps waiting
            held = self._held_fans()
            free = [fan for fan in deferred if fan not in held]
            if not free:
                continue
            sent = await self._async_switch_fans("turn_off", free)
            mem.update(off_entities=free, deferred_off=[fan for fan in deferred if fan in held] or None, command_at=dt_util.now().isoformat(),
                       command_state="pending" if sent else "failed")
            self._trace(str(key), FAN_CONTROL_OFF, mem, dt_util.now())
            changed = True
        return changed

    @staticmethod
    def _remember_removed_result(mem: dict[str, Any], sent_to: list[str]) -> None:
        """Audit F02: a failed part stays failed – "confirmed" only when every fan FreshAirIQ switched off is off."""
        if mem.get("command_state") == "failed":
            mem["off_failed"] = sorted({*(mem.get("off_failed") or []), *sent_to})
        elif mem.get("off_failed"):
            mem["command_state"] = "failed"

    def _fan_states(self, fans: list[str]) -> tuple[bool | None, bool, int, bool]:
        """(any on – None without a known state, all on, number on, all off).

        audit S02: "all off" only when every fan reports off – "off + unavailable" is not.
        """
        known = [state.state for state in (self.hass.states.get(fan) for fan in fans) if state is not None and state.state in {"on", "off"}]
        count = known.count("on")
        complete = len(known) == len(fans)
        return (count > 0) if known else None, complete and count == len(fans), count, complete and count == 0

    def fan_snapshot(self, key: str) -> dict[str, Any]:
        """What FreshAirIQ is doing with the room's fan (0.26.5.4; no entity IDs)."""
        mem = self._memory["fans"].get(str(key))
        mem = mem if isinstance(mem, dict) else {}
        return {
            "owned": bool(mem.get("owned")),
            "blocked": bool(mem.get("blocked")),
            "command": mem.get("command"),
            "command_state": mem.get("command_state"),
            "command_at": mem.get("command_at"),
            "reason": mem.get("reason"),
            "off_pending_since": mem.get("off_pending_since"),
            "completed_at": mem.get("completed_at"),
            "restart_locked": self._restart_locked(key, mem), "await_new_demand": bool(mem.get("await_new_demand")),
            **self._sharing(key, mem),
            "own_off": (mem.get("own_off") or {}).get("state"),
            "automation_lock": self.automation_lock()["active"],
            "block_time": bool(set(_fan_entities(next((r for r in self._rooms if str(r.get("key")) == str(key)), {}))) & self._block_fans()),
            "fans_unknown": self._fans_unknown(_fan_entities(next((r for r in self._rooms if str(r.get("key")) == str(key)), {}))),
            **self._fan_group(key),
        }

    def _sharing(self, key: str, mem: dict[str, Any]) -> dict[str, Any]:
        """0.26.5.5: one picture of a fan several rooms share (no entity IDs). ``shared_owner``: another room's control started it (FreshAirIQ's,
        not the user's); ``shared_for``: this room started it, it runs on for another room; ``external_lock``: another automation controls it now."""
        room = next((r for r in self._rooms if str(r.get("key")) == str(key)), {})
        fans = set(_fan_entities(room)) if room else set()
        if not fans or not _room_controls_fan(room):
            return {}
        sharers = [r for r in self._rooms if str(r["key"]) != str(key) and _room_controls_fan(r) and set(_fan_entities(r)) & fans]
        owner = any(isinstance(m := self._memory["fans"].get(str(r["key"])), dict) and m.get("owned") for r in sharers)
        holding = self._fan_holding_by_room()
        others = any(str(r["key"]) in holding for r in sharers)
        return {"shared_owner": bool(owner and not mem.get("owned")), "shared_for": bool(mem.get("owned") and others and str(key) not in holding),
                "shared_started_by": starting_rooms(mem, fans, [(r, _fan_entities(r)) for r in sharers], self._memory["fans"], self.hass.states),
                "external_lock": fans <= self._locked_fans(), **self._timing([room, *sharers])}

    def _timing(self, rooms: list[dict[str, Any]]) -> dict[str, Any]:
        """0.26.5.5: when the follow-up of the fans ends and when the owner's maximum runtime stops them.

        Fixed points in time from the control data (the card counts down itself, nothing changes
        every minute); the latest follow-up of all rooms sharing the fans counts.
        """
        now = dt_util.now()
        ends, limits = [], []
        for room in rooms:
            mem = self._memory["fans"].get(str(room["key"])) or {}
            last = dt_util.parse_datetime(str(mem.get("last_demand") or ""))
            if str(room.get("exhaust_fan_control")) == "moisture_source" and last is not None:
                ends.append(last + timedelta(minutes=float(room.get("exhaust_fan_follow_up_min", DEFAULT_FAN_FOLLOW_UP_MIN))))
            since = dt_util.parse_datetime(str(mem.get("since") or ""))
            if mem.get("owned") and since is not None:
                limits.append(since + timedelta(minutes=float(room.get("exhaust_fan_max_runtime_min", DEFAULT_FAN_MAX_RUNTIME_MIN))))
        end = max((e for e in ends if e > now), default=None)
        return {"follow_up_until": end.isoformat() if end else None, "runtime_limit_at": min(limits).isoformat() if limits else None}

    def _fan_group(self, key: str) -> dict[str, Any]:
        """Audit P1-05: how many of several fans are on (no entity IDs); empty for a single fan."""
        room = next((r for r in self._rooms if str(r.get("key")) == str(key)), {})
        fans = _fan_entities(room) if room else []
        if len(fans) < 2:
            return {}
        return {"fans_total": len(fans), "fans_on": self._fan_states(fans)[2], "fans_unknown": self._fans_unknown(fans)}

    def _fans_unknown(self, fans: list[str]) -> int:
        """Hotfix F3: fans without an on/off state (unavailable, unknown, missing)."""
        return sum(1 for fan in fans if (state := self.hass.states.get(fan)) is None or state.state not in {"on", "off"})

    def _restart_locked(self, key: str, mem: dict[str, Any]) -> bool:
        room = next((r for r in self._rooms if str(r.get("key")) == str(key)), {})
        if str(room.get("exhaust_fan_control") or FAN_CONTROL_OFF) != FAN_CONTROL_RECOMMENDATION:
            return False
        try:
            completed = dt_util.parse_datetime(str(mem.get("completed_at") or ""))
        except (TypeError, ValueError):
            completed = None
        lock = fan_restart_lock_min(getattr(self.coordinator, "options", None) or {})
        return completed is not None and (dt_util.now() - completed).total_seconds() < lock * 60.0

    def fan_trace(self) -> list[dict[str, Any]]:
        """Recent fan commands for the support diagnostics (room key, command, reason, result)."""
        return [dict(row) for row in self._memory.get("fan_trace") or []]

    def _demand(self, room: dict[str, Any], data: dict[str, Any]) -> bool:
        actuators = data.get("configured_actuators") if isinstance(data.get("configured_actuators"), dict) else {}
        return fan_demand(
            str(room.get("exhaust_fan_control") or FAN_CONTROL_OFF),
            source_active=bool(data.get("moisture_source_active")),
            recommendation=str(data.get("house_aligned_action") or ""),
            window_open=bool(actuators.get("window_open")),
        )

    @staticmethod
    def _source_hold(room: dict[str, Any], data: dict[str, Any]) -> bool:
        """Community hotfix: after a moisture source (recovery window, at most 15 min) the room's valid
        recommendation still says to air – the fan it already runs keeps running."""
        actuators = data.get("configured_actuators") if isinstance(data.get("configured_actuators"), dict) else {}
        return (str(room.get("exhaust_fan_control") or FAN_CONTROL_OFF) == FAN_CONTROL_MOISTURE_SOURCE
                and bool(data.get("moisture_source_recovery")) and not actuators.get("window_open")
                and str(data.get("house_aligned_action") or "") in FAN_RECOMMENDATION_ON)

    def _fan_demand_by_room(self) -> dict[str, set[str]]:
        """Fans each controlled room needs right now (0.26.5.3: one fan, several rooms)."""
        return {
            str(room["key"]): set(_fan_entities(room))
            for room in self._rooms
            if _room_controls_fan(room) and self._demand(room, self._room_data(str(room["key"])))
        }

    def _fan_holding_by_room(self) -> dict[str, set[str]]:
        """Fans each controlled room needs now or still holds (0.26.5.5: follow-up, off confirmation)."""
        now = dt_util.now()
        holding = self._fan_demand_by_room()
        for room in self._rooms:
            key = str(room["key"])
            mem = self._memory["fans"].get(key)
            if key not in holding and _room_controls_fan(room) and isinstance(mem, dict) and self._source_hold(room, self._room_data(key)):
                holding[key] = set(_fan_entities(room))  # community hotfix: a shared fan is held the same way
            elif key not in holding and _room_controls_fan(room) and isinstance(mem, dict) and still_holding(
                str(room.get("exhaust_fan_control") or FAN_CONTROL_OFF), mem, now,
                follow_up_min=float(room.get("exhaust_fan_follow_up_min", DEFAULT_FAN_FOLLOW_UP_MIN)), off_confirm_s=FAN_OFF_CONFIRM_S,
            ):
                holding[key] = set(_fan_entities(room))
        return holding

    def _held_fans(self) -> set[str]:
        """Fans another room needs now or still holds, or another automation controls (hotfix F1/F2)."""
        return set().union(*self._fan_holding_by_room().values()) | self._locked_fans()

    async def _async_drop_fans(self, key: str, room: dict[str, Any]) -> None:
        """Hotfix F1: fans FreshAirIQ switched on that were removed from a still controlled room's list – switched off like
        a removed control, recorded under ``<room>:removed_fans`` so the room's own control state is unchanged."""
        current = next((r for r in self._rooms if str(r["key"]) == key), {})
        owner = self._memory["fans"].get(key) or {}
        dropped = [fan for fan in own_fans(owner, _fan_entities(room)) if fan not in set(_fan_entities(current))]
        if not dropped:
            return
        owner["owned_fans"] = [fan for fan in owner.get("owned_fans") or [] if fan not in dropped]
        needed = self._held_fans()
        now_off = [fan for fan in dropped if fan not in needed]
        sent = await self._async_switch_fans("turn_off", now_off) if now_off else True
        mem = self._memory["fans"].setdefault(f"{key}:removed_fans", {})
        mem.update(owned=False, command="off", command_at=dt_util.now().isoformat(),
                   command_state=("pending" if now_off else "waiting") if sent else "failed", reason="control_removed",
                   off_entities=now_off if sent else None, deferred_off=[fan for fan in dropped if fan in needed] or None)
        self._trace(f"{key}:removed_fans", FAN_CONTROL_OFF, mem, dt_util.now())

    def _locked(self, room: dict[str, Any]) -> bool:
        lock = str(room.get("exhaust_fan_external_lock") or "").strip()
        state = self.hass.states.get(lock) if lock else None
        return external_lock_active(state.state if state is not None else None)

    def _locked_fans(self) -> set[str]:
        """Every fan an active lock of any room covers (F01): the lock protects the device, not one room (a shared fan
        another automation runs because of room B is never switched by room A either)."""
        locked: set[str] = set()
        for room in self.entry.data.get("rooms", []) or []:
            if isinstance(room, dict) and self._locked(room):
                locked.update(_fan_entities(room))
        return locked

    async def _async_switch_fans(self, service: str, entities: list[str]) -> bool:
        """Switch fans – never one another automation controls right now (F01: reload, deferred, own)."""
        locked = self._locked_fans()
        free = [fan for fan in entities if fan not in locked]
        return await self._async_call("homeassistant", service, {"entity_id": free}) if free else True

    async def _async_fans(self, room: dict[str, Any], data: dict[str, Any], *, needed_elsewhere: set[str] = frozenset()) -> bool:
        locked = self._locked_fans()
        fans = [fan for fan in _fan_entities(room) if fan not in locked]  # F01: locked fans are not this room's to switch
        fan_on, all_on, _count, all_off = self._fan_states(fans)  # 0.26.5.4 (review A05): confirmed only when all on
        mode = str(room.get("exhaust_fan_control") or FAN_CONTROL_OFF)
        mem = self._memory["fans"].setdefault(str(room["key"]), {})
        before = dict(mem)
        now = dt_util.now()
        for row in settle_failed_off(mem, _fan_entities(room), lambda group: self._fan_states(group)[3]):
            self._trace(str(room["key"]), mode, row, now)
        if not fans:
            # 0.26.5.5: another automation (Alexa, washing machine …) controls the fans – FreshAirIQ
            # sends nothing and gives up its ownership: it never switches off what the other one runs
            mem.update(owned=False, reason="external_lock")
            mem.pop("off_pending_since", None)
            return mem != before
        if set(fans) & self._block_fans():
            changed = await self._async_block_time(room, fans, mode, mem, now, fan_on, all_off)
            return mem != before or changed
        runtime_over = bool(mem.get("owned")) and now - (dt_util.parse_datetime(str(mem.get("since") or "")) or now) >= timedelta(
            minutes=float(room.get("exhaust_fan_max_runtime_min", DEFAULT_FAN_MAX_RUNTIME_MIN)))
        if fan_on and mem.get("owned") and set(fans) & needed_elsewhere and not self._demand(room, data) and not runtime_over:
            # another room still needs this fan: it stays on, this room keeps
            # trying to switch it off once nobody needs it any more
            if mem.get("command") == "on" and mem.get("command_state") == "pending" and all_on:
                mem["command_state"] = "confirmed"  # the start this room sent is reported
            own_changed = await self._async_stopown_fans(room, [fan for fan in own_fans(mem, fans) if fan not in needed_elsewhere], mode, mem, now)
            return mem != before or own_changed  # audit F01: own_off changes in place (a flat copy cannot see it)
        # Hotfix A1 (01.11.): own fans this room already switched off on their own (confirmed) are no
        # longer FreshAirIQ's – one that is on again (switched on by hand) is not part of the group's
        # later switch-off (still off, it stays in the group as before). They are taken over again
        # only by a new automatic start of the group.
        own_off = mem.get("own_off") if isinstance(mem.get("own_off"), dict) else {}
        if own_off.get("state") == "confirmed":
            mem["released_fans"] = sorted(set(mem.get("released_fans") or []) | set(own_off.get("entities") or []))
        mem.pop("own_off", None)  # the room decides for its whole group again
        released = set(mem.get("released_fans") or [])
        group = [fan for fan in fans if fan not in released or getattr(self.hass.states.get(fan), "state", None) != "on"] or fans
        # F08: FreshAirIQ's own run (and its pending switch-off) is judged and ended on the fans it started itself
        view = (own_fans(mem, group) or group) if mem.get("owned") or mem.get("command_state") == "pending" else group
        if view != fans:
            fan_on, all_on, _count, all_off = self._fan_states(view)
        options = getattr(self.coordinator, "options", None) or {}
        recommendation = mode == FAN_CONTROL_RECOMMENDATION
        decision = decide_fan(
            mode=mode,
            fan_on=fan_on,
            demand=self._demand(room, data),
            now=now,
            follow_up_min=float(room.get("exhaust_fan_follow_up_min", DEFAULT_FAN_FOLLOW_UP_MIN)),
            max_runtime_min=float(room.get("exhaust_fan_max_runtime_min", DEFAULT_FAN_MAX_RUNTIME_MIN)),
            mem=mem,
            off_confirm_s=FAN_OFF_CONFIRM_S if recommendation else 0.0,
            restart_lock_min=fan_restart_lock_min(options) if recommendation else 0.0,
            urgent=bool(data.get("moisture_source_active")) or _co2_critical(data, options),
            safety_off=_moisture_coming_in(data),
            all_on=all_on,
            all_off=all_off,
            source_hold=self._source_hold(room, data), held=bool(data.get("repeat_cooldown_demoted")),
            renewed=bool(data.get("repeat_cooldown_override")), idle=not data.get("active"), evaluated=data.get("data_quality") == "ok",
        )
        if decision == "off" and mem.get("reason") == "max_runtime":
            self._block_sharers(room, fans)  # 0.26.5.5: the maximum runtime protects the device, not one room
        if decision == "on":
            # A1: a new automatic start takes the whole group over again, with this room's released fans (F08: no foreign one)
            retry, group = mem.get("reason") == "partial_start", fans
            mem.pop("released_fans", None)
            started = {fan for fan in group if getattr(self.hass.states.get(fan), "state", None) != "on"}
            kept = set(mem.get("owned_fans") or []) if retry else released & set(fans)
            mem["owned_fans"] = sorted(kept | started)
        elif decision == "off":
            group = view
        if decision is not None:
            mem.update(off_targets=list(group) if decision == "off" else None, trigger=str(data.get("house_aligned_action") or "unknown"))
            if not await self._async_call("homeassistant", f"turn_{decision}", {"entity_id": group}):
                mem["command_state"] = "failed"
                if decision == "on":
                    mem["owned"] = False
                    mem["blocked"] = True
        # 0.26.5.4 (review A10): the trace also records how a command ended (confirmed / failed)
        if decision is not None or (before.get("command_state") == "pending" and mem.get("command_state") != "pending"):
            self._trace(str(room["key"]), mode, mem, now)
        return mem != before

    async def _async_block_time(self, room: dict[str, Any], fans: list[str], mode: str, mem: dict[str, Any], now: Any,
                                fan_on: bool | None, all_off: bool) -> bool:
        """0.26.5.5: inside the room's lock period nothing is switched on; FreshAirIQ's own run is switched off.

        Before moisture source, follow-up and recommendation. A fan switched on by hand or by another
        automation is not FreshAirIQ's and stays as it is. The switch-off is followed to its result once.
        """
        mem.pop("off_pending_since", None)
        mem.pop("own_off", None)
        key = str(room["key"])
        if mem.get("command") == "off" and mem.get("command_state") == "pending":
            at = dt_util.parse_datetime(str(mem.get("command_at") or "")) or now
            if all_off or (now - at).total_seconds() >= FAN_COMMAND_TIMEOUT_S:
                # hotfix 0.26.6.0: a switch-off that did not arrive keeps the run FreshAirIQ's (failed, retried below)
                if all_off:
                    mem["command_state"] = "confirmed"
                    mem.pop("block_attempts", None)
                else:
                    mem.update(command_state="failed", owned=True)
                self._trace(key, mode, mem, now)
            return False
        if mem.get("owned") and fan_on:
            attempts = int(mem.get("block_attempts") or 0)
            if mem.get("command") == "off" and mem.get("command_state") == "failed":
                at = dt_util.parse_datetime(str(mem.get("command_at") or "")) or now
                if attempts >= FAN_BLOCK_ATTEMPTS or (now - at).total_seconds() < FAN_BLOCK_RETRY_S:
                    return False  # stays failed and FreshAirIQ's: shown as "please switch off by hand", no retry storm
            else:
                attempts = 0
            mem.update(owned=False, command="off", command_at=now.isoformat(), command_state="pending", reason="block_time",
                       block_attempts=attempts + 1)
            if not await self._async_call("homeassistant", "turn_off", {"entity_id": own_fans(mem, fans) or fans}):
                mem.update(command_state="failed", owned=True)
            self._trace(key, mode, mem, now)
            return True
        if mem.get("owned") and fan_on is None:
            return False  # the fan's state is unknown: the switch-off is not proven, the run stays FreshAirIQ's
        mem.update(owned=False, reason="block_time")
        mem.pop("block_attempts", None)
        return False

    def _block_after_manual_off(self) -> bool:
        """Hotfix A2 (01.11.): a fan switched off by hand stays off for every room that controls it.

        Room A had started the shared fan, room B still needs it; the user switches it off. Only A
        noticed ("manual_off") – B, never its owner and not blocked, switched it on again at once
        (in the same cycle when B came first). The owner's manual switch-off now blocks every
        sharer that needs the fan right now, the same way as the maximum runtime does; each block
        ends when that room's own demand has ended. A start that is not reported yet is no manual off.
        """
        changed = False
        locked = self._locked_fans()
        for room in self._rooms:
            mem = self._memory["fans"].get(str(room["key"]))
            if not _room_controls_fan(room) or not isinstance(mem, dict) or not mem.get("owned"):
                continue
            if mem.get("command") == "on" and mem.get("command_state") == "pending":
                continue
            fans = [fan for fan in own_fans(mem, _fan_entities(room)) if fan not in locked]
            if not fans or self._fan_states(fans)[0] is not False:
                continue
            before = {key: bool(m.get("blocked")) for key, m in self._memory["fans"].items() if isinstance(m, dict)}
            self._block_sharers(room, fans)
            changed |= before != {key: bool(m.get("blocked")) for key, m in self._memory["fans"].items() if isinstance(m, dict)}
        return changed

    def _block_sharers(self, room: dict[str, Any], fans: list[str]) -> None:
        """Rooms sharing a fan stopped at its maximum runtime do not restart it until their demand ends."""
        for other in self._rooms:
            if str(other["key"]) != str(room["key"]) and _room_controls_fan(other) and set(_fan_entities(other)) & set(fans):
                mem = self._memory["fans"].setdefault(str(other["key"]), {})
                mem["blocked"] = mem.get("blocked") or self._demand(other, self._room_data(str(other["key"])))

    async def _async_stopown_fans(self, room: dict[str, Any], own: list[str], mode: str, mem: dict[str, Any], now: Any) -> bool:
        """Audit S03: the shared fan stays on for the other room, this room's own fans are switched off.

        Same off confirmation as a normal switch-off in the recommendation mode.
        """
        own_off = mem.get("own_off") if isinstance(mem.get("own_off"), dict) else None
        if own_off:
            # audit N01: one switch-off, followed to its result (no repeated commands); a fan switched on
            # again by hand afterwards is left alone
            if own_off.get("state") == "pending":
                _on, _all_on, _count, all_off = self._fan_states(list(own_off.get("entities") or []))
                at = dt_util.parse_datetime(str(own_off.get("at") or "")) or now
                if all_off or (now - at).total_seconds() >= FAN_COMMAND_TIMEOUT_S:
                    own_off["state"] = "confirmed" if all_off else "failed"
                    self._trace(str(room["key"]), mode, {"command": "off", "reason": "shared_fan_kept", "command_state": own_off["state"]}, now)
                    return True
            return False
        running = [fan for fan in own if (state := self.hass.states.get(fan)) is not None and state.state == "on"]
        if not running:
            mem.pop("off_pending_since", None)
            return False
        pending = dt_util.parse_datetime(str(mem.setdefault("off_pending_since", now.isoformat()))) or now
        if mode == FAN_CONTROL_RECOMMENDATION and (now - pending).total_seconds() < FAN_OFF_CONFIRM_S:
            return False
        sent = await self._async_switch_fans("turn_off", running)
        mem.pop("off_pending_since", None)
        mem["own_off"] = {"entities": running, "at": now.isoformat(), "state": "pending" if sent else "failed"}
        self._trace(str(room["key"]), mode, {"command": "off", "reason": "shared_fan_kept", "command_state": mem["own_off"]["state"]}, now)
        return True

    def _trace(self, room_key: str, mode: str, mem: dict[str, Any], now: Any) -> None:
        self._memory["fan_trace"] = [*self._memory.get("fan_trace", []), fan_trace_row(room_key, mode, mem, now)][-30:]

    async def _async_call(self, domain: str, service: str, data: dict[str, Any], *, context: Context | None = None) -> bool:
        try:
            await self.hass.services.async_call(domain, service, data, blocking=False, context=context)
        except Exception:  # noqa: BLE001 - a broken device must not stop the other rooms
            _LOGGER.warning("FreshAirIQ could not call %s.%s for %s", domain, service, data.get("entity_id"), exc_info=True)
            return False
        return True


def _moisture_coming_in(data: dict[str, Any]) -> bool:
    """The running fan brings in moisture: stop without waiting (protection)."""
    try:
        return bool(data.get("active")) and float(data.get("moisture_effect_next_5_min_ml")) < 0
    except (TypeError, ValueError):
        return False


def _co2_critical(data: dict[str, Any], options: dict[str, Any]) -> bool:
    try:
        return bool(data.get("co2_available", True)) and float(data.get("co2")) >= float(options.get("co2_critical", 1400.0))
    except (TypeError, ValueError):
        return False
