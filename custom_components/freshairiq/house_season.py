"""House map: the seasonal schedule and its gift, per FreshAirIQ entry.

The schedule runs in Home Assistant, whether a map is open or not: one timer
for the next thing to do (a flight begins or ends, the next season begins).
State lives in its own store (``freshairiq.house_season.<entry_id>``) and
reaches the maps with ``freshairiq/house_map/subscribe`` (key ``season``, only
while there is something to show). A plan, a flight and a gift are published
only once they are stored; a failed write of the same change is tried again
within ``RETRY_S`` (independent of the next flight), so a failed write never
loses the gift.

Commands:

* ``freshairiq/house_map/season_place`` – a map puts the waiting gift on a floor;
* ``freshairiq/house_map/season_open``  – the gift was opened.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import random
import secrets
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HassJob, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import season
from .const import DOMAIN
from .house_map import EXTRAS, async_refresh_house_map

_LOGGER = logging.getLogger(__name__)

PLACE, OPEN = (f"{DOMAIN}/house_map/season_{name}" for name in ("place", "open"))
STORE_VERSION = 1
RETRY_S = 30
_RUNTIMES = f"{DOMAIN}_house_season"


def _now() -> int:
    return season.to_ms(dt_util.utcnow())


def _zone(hass: HomeAssistant) -> Any:
    return dt_util.get_time_zone(hass.config.time_zone) or dt_util.get_default_time_zone()


class SeasonRuntime:
    """The schedule of one entry: its state, its store and its single timer."""

    def __init__(self, hass: HomeAssistant, entry_id: str, notify: Callable[[], None]) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self._notify = notify
        self._store = Store(hass, STORE_VERSION, f"{DOMAIN}.house_season.{entry_id}")
        self.state = season.normalise(None)
        self.lock = asyncio.Lock()
        self._rng = random.SystemRandom()
        self._since = 0
        self._cancel: Callable[[], None] | None = None
        self._pending: dict[str, Any] | None = None   # a change not stored yet (not published)
        self._stopped = False

    async def async_start(self) -> None:
        self.state = season.normalise(await self._store.async_load())
        self._since = _now()
        await self.async_wake()

    @callback
    def stop(self) -> None:
        self._stopped = True
        if self._cancel is not None:
            self._cancel()
            self._cancel = None

    async def async_wake(self) -> None:
        async with self.lock:
            if self._stopped:
                return
            now, tz = _now(), _zone(self.hass)
            base = self._pending if self._pending is not None else self.state
            state, changed = season.advance(base, now, tz, self._since, self._rng, lambda: secrets.token_hex(8))
            if changed or self._pending is not None:
                await self._async_commit(state)
            delay = season.next_wake(state, now, tz) - now
            self._schedule(min(delay, RETRY_S * 1000) if self._pending is not None else delay)
        self._notify()

    async def _async_commit(self, state: dict[str, Any]) -> None:
        """Store, then publish; a failed write keeps the same change for the next try."""
        try:
            await self._store.async_save(state)
        except Exception:  # noqa: BLE001 - storage trouble must not stop the schedule
            self._pending = state
            _LOGGER.debug("Could not store the house map schedule", exc_info=True)
            return
        self.state = state
        self._pending = None

    def _schedule(self, delay_ms: int) -> None:
        if self._cancel is not None:
            self._cancel()
        self._cancel = async_call_later(self.hass, delay_ms / 1000, HassJob(self._fire, "freshairiq house map schedule", cancel_on_shutdown=True))

    @callback
    def _fire(self, _now_dt: Any) -> None:
        self._cancel = None
        if not self._stopped:
            self.hass.async_create_task(self.async_wake(), eager_start=True)

    async def async_change(self, change: Callable[[dict[str, Any]], tuple[dict[str, Any], str]]) -> str:
        """Apply a map's change; it takes effect only once it is stored (a waiting change is stored with it)."""
        async with self.lock:
            state, code = change(self._pending if self._pending is not None else self.state)
            if code == "ok":
                await self._store.async_save(state)
                self.state = state
                self._pending = None
        if code == "ok":
            self._notify()
        return code


def season_payload(hass: HomeAssistant, entry_id: str) -> dict[str, Any] | None:
    runtime = hass.data.get(_RUNTIMES, {}).get(entry_id)
    return season.payload(runtime.state, _now(), _zone(hass)) if runtime is not None else None


async def async_start_season(hass: HomeAssistant, entry_id: str, notify: Callable[[], None]) -> Callable[[], None]:
    """Load and run the schedule of an entry; the returned callback stops it (unload)."""
    runtimes = hass.data.setdefault(_RUNTIMES, {})
    old = runtimes.pop(entry_id, None)
    if old is not None:
        old.stop()
    runtime = runtimes[entry_id] = SeasonRuntime(hass, entry_id, notify)
    try:
        await runtime.async_start()
    except Exception:
        runtime.stop()
        runtimes.pop(entry_id, None)
        raise

    @callback
    def stop() -> None:
        runtime.stop()
        if runtimes.get(entry_id) is runtime:
            runtimes.pop(entry_id)

    return stop


async def async_start_house_extras(hass: HomeAssistant, entry_id: str) -> Callable[[], None]:
    """Run the schedule of an entry and put its state on the house map's live channel."""
    stop_season = await async_start_season(hass, entry_id, lambda: async_refresh_house_map(hass, entry_id))
    extras = hass.data.setdefault(EXTRAS, {})

    def provide() -> dict[str, Any]:
        state = season_payload(hass, entry_id)
        return {"season": state} if state is not None else {}

    extras[entry_id] = provide

    @callback
    def stop() -> None:
        stop_season()
        if extras.get(entry_id) is provide:
            extras.pop(entry_id)

    return stop


async def async_remove_season(hass: HomeAssistant, entry_id: str) -> None:
    await Store(hass, STORE_VERSION, f"{DOMAIN}.house_season.{entry_id}").async_remove()


def _runtime(hass: HomeAssistant, entry_id: str | None) -> SeasonRuntime | None:
    runtimes = hass.data.get(_RUNTIMES, {})
    return runtimes.get(entry_id) if entry_id else next(iter(runtimes.values()), None)


@callback
def async_register_house_season(hass: HomeAssistant) -> None:
    for command in (ws_season_place, ws_season_open):
        websocket_api.async_register_command(hass, command)


@websocket_api.websocket_command({
    vol.Required("type"): PLACE, vol.Optional("entry_id"): str, vol.Required("gift_id"): str,
    vol.Required("floor_id"): str, vol.Required("x"): vol.Coerce(float), vol.Required("y"): vol.Coerce(float), vol.Required("rev"): int,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_season_place(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    runtime = _runtime(hass, msg.get("entry_id"))
    if runtime is None:
        connection.send_error(msg["id"], "not_loaded", "FreshAirIQ is not loaded")
        return
    code = await runtime.async_change(lambda state: season.place(state, msg["gift_id"], msg["floor_id"], msg["x"], msg["y"], msg["rev"]))
    connection.send_result(msg["id"], {"result": code})


@websocket_api.websocket_command({vol.Required("type"): OPEN, vol.Optional("entry_id"): str, vol.Required("gift_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_season_open(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    runtime = _runtime(hass, msg.get("entry_id"))
    if runtime is None:
        connection.send_error(msg["id"], "not_loaded", "FreshAirIQ is not loaded")
        return
    code = await runtime.async_change(lambda state: season.open_gift(state, msg["gift_id"], _now()))
    connection.send_result(msg["id"], {"result": code})
