"""House map season in a real Home Assistant: one timer, stored schedule, gift placement and opening.

The schedule's clock (``house_season._now``) and its timer (``house_season.async_call_later``) are replaced where a test
walks through the season; the websocket test uses the real clock, frozen.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import random
from zoneinfo import ZoneInfo

import pytest

from custom_components.freshairiq import house_map, house_season, season
from ha_tests.test_cov_setup_and_platforms import _entry, _room, _set_sources, _setup, _unload
from ha_tests.test_house_map_026504 import _call

BERLIN = ZoneInfo("Europe/Berlin")
KEY = "freshairiq.house_season.{}"


def ms(*args: int) -> int:
    return season.to_ms(datetime(*args, tzinfo=BERLIN))


class Timers:
    """Stands in for async_call_later: records every timer; ``fire`` runs the last one."""

    def __init__(self) -> None:
        self.calls: list = []
        self.cancelled = 0

    def __call__(self, hass, delay, job):
        self.calls.append((delay, job))

        def cancel() -> None:
            self.cancelled += 1

        return cancel

    @property
    def delay(self) -> float:
        return self.calls[-1][0]

    def fire(self) -> None:
        self.calls[-1][1].target(None)


@pytest.fixture
async def clock(hass, monkeypatch):
    await hass.config.async_set_time_zone("Europe/Berlin")
    now = [ms(2026, 12, 23, 23, 0, 0)]
    timers = Timers()
    monkeypatch.setattr(house_season, "_now", lambda: now[0])
    monkeypatch.setattr(house_season, "async_call_later", timers)
    monkeypatch.setattr(house_season.random, "SystemRandom", lambda: random.Random(5))  # a fixed draw for the walk
    return now, timers


async def test_season_walk_flight_gift_and_restart(hass, hass_storage, clock) -> None:
    now, timers = clock
    notes: list = []
    stop = await house_season.async_start_season(hass, "e1", lambda: notes.append(now[0]))
    # outside the season: nothing stored, nothing to show, one timer for the season's start
    assert KEY.format("e1") not in hass_storage
    assert house_season.season_payload(hass, "e1") is None
    assert timers.delay == 3600
    job = timers.calls[-1][1]
    assert job.cancel_on_shutdown is True

    now[0] = ms(2026, 12, 24, 0, 0, 0)
    timers.fire()
    await hass.async_block_till_done()
    stored = hass_storage[KEY.format("e1")]["data"]
    assert len(stored["plan"]["events"]) == 24 and stored["plan"]["year"] == 2026
    assert house_season.season_payload(hass, "e1") == {"active": True, "flight": None, "gift": None}
    first = stored["plan"]["events"][0]
    assert timers.delay == (first["start"] - now[0]) / 1000

    now[0] = first["start"]
    timers.fire()
    await hass.async_block_till_done()
    shown = house_season.season_payload(hass, "e1")
    assert shown["flight"]["id"] == first["id"] and shown["flight"]["end"] == first["start"] + season.FLIGHT_MS
    assert timers.delay == season.FLIGHT_MS / 1000

    now[0] = first["start"] + season.FLIGHT_MS
    timers.fire()
    await hass.async_block_till_done()
    gift = house_season.season_payload(hass, "e1")["gift"]
    assert gift["year"] == 2026 and gift["x"] is None and hass_storage[KEY.format("e1")]["data"]["gift"]["id"] == gift["id"]
    assert len(notes) == 4  # start, season begins, flight begins, flight ends

    # restart (Home Assistant, integration reload or update): same times, gift kept, nothing drawn again
    stop()
    assert "e1" not in hass.data.get("freshairiq_house_season", {})
    starts = [e["start"] for e in hass_storage[KEY.format("e1")]["data"]["plan"]["events"]]
    stop = await house_season.async_start_season(hass, "e1", lambda: None)
    runtime = hass.data["freshairiq_house_season"]["e1"]
    assert [e["start"] for e in runtime.state["plan"]["events"]] == starts
    assert runtime.state["gift"]["id"] == gift["id"]
    stop()


async def test_missed_flights_are_not_made_up_after_a_restart(hass, hass_storage, clock) -> None:
    now, timers = clock
    plan = season.make_plan(2026, BERLIN, random.Random(3))
    hass_storage[KEY.format("e2")] = {"version": 1, "minor_version": 1, "key": KEY.format("e2"), "data": {"plan": plan}}
    first = plan["events"][0]
    now[0] = first["start"] + season.FLIGHT_MS + 60_000  # Home Assistant was off over the whole flight
    stop = await house_season.async_start_season(hass, "e2", lambda: None)
    runtime = hass.data["freshairiq_house_season"]["e2"]
    assert runtime.state["plan"]["events"][0]["state"] == "missed" and runtime.state["gift"] is None
    assert hass_storage[KEY.format("e2")]["data"]["plan"]["events"][0]["state"] == "missed"
    stop()


async def test_storage_trouble_never_loses_the_gift(hass, hass_storage, clock) -> None:
    now, timers = clock
    gift = {"id": "g1", "year": 2026, "created": 1, "floor_id": None, "x": None, "y": None, "rev": 0}
    hass_storage[KEY.format("e3")] = {"version": 1, "minor_version": 1, "key": KEY.format("e3"), "data": {"gift": gift}}
    stop = await house_season.async_start_season(hass, "e3", lambda: None)
    runtime = hass.data["freshairiq_house_season"]["e3"]

    async def broken(data) -> None:
        raise OSError("disk full")

    real = runtime._store.async_save
    runtime._store.async_save = broken
    with pytest.raises(OSError):
        await runtime.async_change(lambda state: season.open_gift(state, "g1", 5))
    assert runtime.state["gift"]["id"] == "g1"  # not opened: it stays
    assert await runtime.async_change(lambda state: season.open_gift(state, "nope", 5)) == "gone"
    # the season begins while the store fails: the drawn plan is not published, the same change is tried again soon
    now[0] = ms(2026, 12, 24, 0, 0, 0)
    await runtime.async_wake()
    assert runtime.state["plan"] is None and runtime._pending["plan"] is not None
    assert house_season.season_payload(hass, "e3") == {"active": True, "flight": None, "gift": {k: gift[k] for k in ("id", "year", "floor_id", "x", "y", "rev")}}
    assert timers.delay <= house_season.RETRY_S
    drawn = [e["start"] for e in runtime._pending["plan"]["events"]]
    now[0] += 30_000
    await runtime.async_wake()                               # still failing: kept, not drawn again
    assert [e["start"] for e in runtime._pending["plan"]["events"]] == drawn
    runtime._store.async_save = real
    now[0] += 30_000
    await runtime.async_wake()
    assert runtime._pending is None and [e["start"] for e in runtime.state["plan"]["events"]] == drawn
    assert [e["start"] for e in hass_storage[KEY.format("e3")]["data"]["plan"]["events"]] == drawn
    assert timers.cancelled >= 1  # a direct wake replaces the pending timer
    stop()
    await runtime.async_wake()  # stopped: does nothing
    timers.fire()  # a timer that still fires after the stop does nothing either
    await hass.async_block_till_done()


async def test_a_started_flight_gives_its_gift_once_after_a_failed_end_write_and_a_restart(hass, hass_storage, clock) -> None:
    now, timers = clock
    plan = season.make_plan(2026, BERLIN, random.Random(4))
    first = plan["events"][0]
    hass_storage[KEY.format("e6")] = {"version": 1, "minor_version": 1, "key": KEY.format("e6"), "data": {"plan": plan}}
    now[0] = first["start"] + 2000
    stop = await house_season.async_start_season(hass, "e6", lambda: None)
    runtime = hass.data["freshairiq_house_season"]["e6"]
    assert hass_storage[KEY.format("e6")]["data"]["plan"]["events"][0]["state"] == "started"   # secured at once

    async def broken(data) -> None:
        raise OSError("disk full")

    runtime._store.async_save = broken
    now[0] = first["start"] + season.FLIGHT_MS
    await runtime.async_wake()
    assert runtime.state["gift"] is None and runtime._pending["gift"] is not None   # not published before it is stored
    stop()
    # restart much later: the stored "started" flight gives its gift exactly once
    now[0] = first["start"] + 4 * 3600 * 1000
    stop = await house_season.async_start_season(hass, "e6", lambda: None)
    runtime = hass.data["freshairiq_house_season"]["e6"]
    gift = runtime.state["gift"]
    assert gift is not None and gift["year"] == 2026 and hass_storage[KEY.format("e6")]["data"]["gift"]["id"] == gift["id"]
    await runtime.async_wake()
    assert runtime.state["gift"] == gift
    stop()


async def test_a_failed_start_write_hides_the_flight_until_stored_and_a_restart_after_it_misses_it(hass, hass_storage, clock) -> None:
    now, timers = clock

    async def broken(data) -> None:
        raise OSError("disk full")

    for entry_id, restart in (("e7", False), ("e8", True)):
        plan = season.make_plan(2026, BERLIN, random.Random(6))
        first = plan["events"][0]
        key = KEY.format(entry_id)
        hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": {"plan": plan}}
        now[0] = first["start"] - 1000
        stop = await house_season.async_start_season(hass, entry_id, lambda: None)
        runtime = hass.data["freshairiq_house_season"][entry_id]
        real = runtime._store.async_save
        runtime._store.async_save = broken
        now[0] = first["start"]
        await runtime.async_wake()
        assert runtime._pending["plan"]["events"][0]["state"] == "started"
        assert house_season.season_payload(hass, entry_id)["flight"] is None   # not stored: not shown
        assert timers.delay <= house_season.RETRY_S
        if not restart:
            runtime._store.async_save = real
            now[0] = first["start"] + 20_000
            await runtime.async_wake()                            # the retry stores it: shown from its own start
            shown = house_season.season_payload(hass, entry_id)
            assert shown["flight"]["start"] == first["start"] and shown["now"] == first["start"] + 20_000
            assert hass_storage[key]["data"]["plan"]["events"][0]["state"] == "started"
            stop()
            continue
        stop()
        later = first["start"] + 3600 * 1000                     # restart long after: never stored, so missed
        now[0] = later
        stop = await house_season.async_start_season(hass, entry_id, lambda: None)
        runtime = hass.data["freshairiq_house_season"][entry_id]
        assert runtime.state["plan"]["events"][0]["state"] == "missed" and runtime.state["gift"] is None
        assert house_season.season_payload(hass, entry_id)["flight"] is None
        stop()


async def test_start_replaces_an_old_run_and_a_failed_start_leaves_nothing(hass, clock, monkeypatch) -> None:
    first = await house_season.async_start_season(hass, "e4", lambda: None)
    old = hass.data["freshairiq_house_season"]["e4"]
    second = await house_season.async_start_season(hass, "e4", lambda: None)
    assert old._stopped is True and hass.data["freshairiq_house_season"]["e4"] is not old
    first()  # the old stop no longer removes the new run
    assert "e4" in hass.data["freshairiq_house_season"]
    second()

    async def broken(self):
        raise RuntimeError("store")

    monkeypatch.setattr(house_season.SeasonRuntime, "async_start", broken)
    with pytest.raises(RuntimeError):
        await house_season.async_start_season(hass, "e5", lambda: None)
    assert "e5" not in hass.data["freshairiq_house_season"]


async def test_websocket_place_open_and_the_map_channel(hass, hass_ws_client, hass_storage, hass_read_only_access_token, monkeypatch) -> None:
    # only the schedule's clock is fixed (any real date gives the same result); the real clock stays for the auth tokens
    monkeypatch.setattr(house_season, "_now", lambda: season.to_ms(datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc)))
    _set_sources(hass, "bad", "flur")
    entry = _entry(rooms=[_room("bad", "Bad"), _room("flur", "Flur")])
    gift = {"id": "g1", "year": 2025, "created": 1, "floor_id": None, "x": None, "y": None, "rev": 0}
    key = KEY.format(entry.entry_id)
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": {"gift": gift, "redeemed": {}}}
    await _setup(hass, entry)
    client = await hass_ws_client(hass)

    await client.send_json({"id": 1, "type": house_map.SUBSCRIBE, "entry_id": entry.entry_id})
    assert (await client.receive_json())["success"] is True
    event = (await client.receive_json())["event"]
    assert event["season"] == {"active": False, "flight": None, "gift": {k: gift[k] for k in ("id", "year", "floor_id", "x", "y", "rev")}}

    seen: list = []
    reply = await _call(client, 2, seen, type=house_season.PLACE, gift_id="g1", floor_id="f_eg", x=11.5, y=-1.25, rev=0)
    assert reply["result"] == {"result": "ok"}
    assert (await _call(client, 3, seen, type=house_season.PLACE, gift_id="g1", floor_id="f_og", x=1, y=1, rev=0))["result"] == {"result": "conflict"}
    assert (await _call(client, 4, seen, type=house_season.PLACE, gift_id="zz", floor_id="f_og", x=1, y=1, rev=1, entry_id=entry.entry_id))["result"] == {"result": "gone"}
    assert hass_storage[key]["data"]["gift"]["floor_id"] == "f_eg" and hass_storage[key]["data"]["gift"]["rev"] == 1
    while not any((e.get("season") or {}).get("gift") and e["season"]["gift"]["rev"] == 1 for e in seen):
        seen.append((await asyncio.wait_for(client.receive_json(), 2))["event"])

    # only an administrator places and opens it (as saving the plan); a refused call changes neither place nor redemption
    reader = await hass_ws_client(hass, hass_read_only_access_token)
    before = {"stored": dict(hass_storage[key]["data"]["gift"]), "payload": house_season.season_payload(hass, entry.entry_id)}
    for number, call in enumerate(({"type": house_season.PLACE, "gift_id": "g1", "floor_id": "f_og", "x": 2, "y": 2, "rev": 1},
                                   {"type": house_season.OPEN, "gift_id": "g1"}), start=1):
        assert (await _call(reader, number, **call))["error"]["code"] == "unauthorized"
    await hass.async_block_till_done()
    assert hass_storage[key]["data"]["gift"] == before["stored"] and hass_storage[key]["data"]["redeemed"] == {}
    assert house_season.season_payload(hass, entry.entry_id) == before["payload"]
    # two clicks at once: one succeeds
    other = await hass_ws_client(hass)
    assert (await _call(other, 1, type=house_season.OPEN, gift_id="g1"))["result"] == {"result": "ok"}
    assert (await _call(client, 5, seen, type=house_season.OPEN, gift_id="g1"))["result"] == {"result": "gone"}
    assert hass_storage[key]["data"]["gift"] is None and set(hass_storage[key]["data"]["redeemed"]) == {"2025"}
    while not any(e.get("revision") is not None and "season" not in e for e in seen):
        seen.append((await asyncio.wait_for(client.receive_json(), 2))["event"])

    await _unload(hass, entry)
    assert (await _call(client, 6, type=house_season.PLACE, gift_id="g1", floor_id="f", x=1, y=1, rev=0))["error"]["code"] == "not_loaded"
    assert (await _call(client, 7, type=house_season.OPEN, gift_id="g1"))["error"]["code"] == "not_loaded"
    assert house_season.season_payload(hass, entry.entry_id) is None


async def test_setup_goes_on_when_the_schedule_cannot_start(hass, monkeypatch) -> None:
    import custom_components.freshairiq as integration

    async def broken(hass, entry_id):
        raise RuntimeError("store")

    monkeypatch.setattr(integration, "async_start_house_extras", broken)
    _set_sources(hass, "wohnzimmer")
    entry = await _setup(hass, _entry())
    assert "freshairiq_house_season" not in hass.data or entry.entry_id not in hass.data["freshairiq_house_season"]
    await _unload(hass, entry)


async def test_unload_stops_and_removal_deletes_the_schedule(hass, hass_storage) -> None:
    _set_sources(hass, "wohnzimmer")
    entry = _entry()
    key = KEY.format(entry.entry_id)
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": {"redeemed": {"2025": 1}}}
    await _setup(hass, entry)
    assert entry.entry_id in hass.data["freshairiq_house_season"]
    await _unload(hass, entry)
    assert entry.entry_id not in hass.data["freshairiq_house_season"]
    assert key in hass_storage  # unload and reload keep it
    assert (await hass.config_entries.async_remove(entry.entry_id))["require_restart"] is False
    await hass.async_block_till_done()
    assert key not in hass_storage
