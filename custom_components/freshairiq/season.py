"""Seasonal flights over the house map and the gift they leave (pure).

Between 24 and 26 December (Home Assistant's local time) every fixed three-hour
window of the day gets exactly one flight at a random moment; a flight lasts
30 seconds and ends inside its window. The 24 flights of a season are drawn
once, when the season is first reached, and kept with their state
(``planned`` → ``started`` → ``done``, or ``missed``), so restarts never draw
again or shift a window. A flight seen running is stored as ``started``: its
gift is settled once even when the write at its end failed or Home Assistant
restarted meanwhile. A flight never seen running whose end passed while Home
Assistant was not running is missed, never made up later.

A finished flight leaves a gift when none is waiting and none was opened for
that season yet. The gift stays until it is opened – past the season and the
turn of the year. Its place on the map is chosen by the map that shows it first
(plan coordinates of one floor); until then it is waiting to be placed.

Times are milliseconds since the epoch (UTC). Every function returns a new
state; the caller stores it before it replaces the old one.

Pure logic: no Home Assistant imports.
"""
from __future__ import annotations

from collections.abc import Callable
import copy
from datetime import datetime, timedelta, timezone, tzinfo
import math
from typing import Any, Protocol

SCHEMA = 1
MONTH = 12
DAYS = (24, 25, 26)
WINDOW_HOURS = 3
WINDOWS_PER_DAY = 24 // WINDOW_HOURS
FLIGHT_MS = 30_000
# an end noticed this long after it passed (host asleep, clock moved) counts as missed
LATE_MS = 120_000
# outside the season the schedule looks again at most after this long (a moved clock is noticed)
IDLE_WAKE_MS = 12 * 3600 * 1000
EVENT_STATES = ("planned", "started", "done", "missed")
OPEN_STATES = ("planned", "started")
MAX_FLOOR_ID = 64


class Random(Protocol):
    def random(self) -> float: ...


def to_ms(moment: datetime) -> int:
    return int(round(moment.timestamp() * 1000))


def local(now_ms: int, tz: tzinfo) -> datetime:
    return datetime.fromtimestamp(now_ms / 1000, timezone.utc).astimezone(tz)


def in_season(moment: datetime) -> bool:
    return moment.month == MONTH and moment.day in DAYS


def season_start(year: int, tz: tzinfo) -> int:
    return to_ms(datetime(year, MONTH, DAYS[0], tzinfo=tz))


def windows(year: int, tz: tzinfo) -> list[tuple[str, int, int]]:
    """The 24 windows of a season: id, start and end (local wall clock, any UTC offset)."""
    out = []
    for day in DAYS:
        for index in range(WINDOWS_PER_DAY):
            start = datetime(year, MONTH, day, index * WINDOW_HOURS, tzinfo=tz)
            end = datetime(year, MONTH, day, (index + 1) * WINDOW_HOURS, tzinfo=tz) if index + 1 < WINDOWS_PER_DAY \
                else datetime(year, MONTH, day, tzinfo=tz) + timedelta(days=1)
            out.append((f"{year}-{MONTH:02d}-{day:02d}T{index * WINDOW_HOURS:02d}", to_ms(start), to_ms(end)))
    return out


def make_plan(year: int, tz: tzinfo, rng: Random) -> dict[str, Any]:
    """One random start per window (whole seconds), at the latest 30 s before the window ends."""
    events = []
    for event_id, start, end in windows(year, tz):
        span = (end - start - FLIGHT_MS) // 1000
        events.append({
            "id": event_id,
            "start": start + int(rng.random() * (span + 1)) * 1000,
            "dir": 1 if rng.random() < 0.5 else -1,
            "lane": round(rng.random(), 4),
            "state": "planned",
        })
    return {"year": year, "events": events}


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _event(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or _int(raw.get("start")) is None:
        return None
    lane = _number(raw.get("lane"))
    return {"id": raw["id"], "start": raw["start"], "dir": -1 if raw.get("dir") == -1 else 1,
            "lane": min(max(lane, 0.0), 1.0) if lane is not None else 0.5,
            "state": raw.get("state") if raw.get("state") in EVENT_STATES else "planned"}


def _plan(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or _int(raw.get("year")) is None or not isinstance(raw.get("events"), list):
        return None
    events = [e for e in (_event(item) for item in raw["events"]) if e is not None]
    return {"year": raw["year"], "events": events} if events else None


def _gift(raw: Any) -> dict[str, Any] | None:
    """A stored gift is never dropped for a damaged detail: a broken place only makes it wait for a new one."""
    if not isinstance(raw, dict) or _int(raw.get("year")) is None:
        return None
    created = _int(raw.get("created")) or 0
    gift_id = raw.get("id") if isinstance(raw.get("id"), str) and raw.get("id") else f"g{raw['year']}{created}"
    floor, x, y = raw.get("floor_id"), _number(raw.get("x")), _number(raw.get("y"))
    placed = isinstance(floor, str) and 0 < len(floor) <= MAX_FLOOR_ID and x is not None and y is not None
    rev = _int(raw.get("rev"))
    return {"id": gift_id, "year": raw["year"], "created": created, "floor_id": floor if placed else None,
            "x": x if placed else None, "y": y if placed else None, "rev": rev if rev is not None and rev >= 0 else 0}


def normalise(raw: Any) -> dict[str, Any]:
    """The stored state, repaired: unknown or damaged parts fall back to "nothing", a gift is kept."""
    data = raw if isinstance(raw, dict) else {}
    redeemed = data.get("redeemed") if isinstance(data.get("redeemed"), dict) else {}
    return {
        "schema": SCHEMA,
        "plan": _plan(data.get("plan")),
        "gift": _gift(data.get("gift")),
        "redeemed": {str(k): v for k, v in redeemed.items() if str(k).isdigit() and _int(v) is not None},
    }


def advance(state: dict[str, Any], now: int, tz: tzinfo, since: int, rng: Random,
            new_id: Callable[[], str]) -> tuple[dict[str, Any], bool]:
    """Draw the season's plan when it begins, secure a running flight and settle every flight whose end has passed.

    ``since`` is when this run of Home Assistant began. A flight seen running (``started``) is always settled as
    done, also late (a failed write, a restart). A flight never seen running is done only when its end passed while
    this run lasted and just now; otherwise it is missed. A done flight may leave the gift.
    """
    out = copy.deepcopy(state)
    changed = False
    today = local(now, tz)
    plan = out["plan"]
    if in_season(today) and (plan is None or plan["year"] != today.year):
        plan = out["plan"] = make_plan(today.year, tz, rng)
        changed = True
    if plan is None:
        return out, changed
    for event in plan["events"]:
        end = event["start"] + FLIGHT_MS
        if event["state"] not in OPEN_STATES:
            continue
        if end > now:
            if event["state"] == "planned" and event["start"] <= now:
                event["state"] = "started"
                changed = True
            continue
        changed = True
        seen = event["state"] == "started" or (since < end and now - end <= LATE_MS)
        event["state"] = "done" if seen else "missed"
        if event["state"] == "done" and out["gift"] is None and str(plan["year"]) not in out["redeemed"]:
            out["gift"] = {"id": new_id(), "year": plan["year"], "created": end, "floor_id": None, "x": None, "y": None, "rev": 0}
    return out, changed


def live(state: dict[str, Any], now: int) -> dict[str, Any] | None:
    plan = state.get("plan")
    for event in plan["events"] if plan else []:
        if event["state"] in OPEN_STATES and event["start"] <= now < event["start"] + FLIGHT_MS:
            return event
    return None


def next_wake(state: dict[str, Any], now: int, tz: tzinfo) -> int:
    """The next moment the schedule has something to do: a flight begins or ends, or the next season begins."""
    year = local(now, tz).year
    begins = season_start(year, tz)
    moments = [begins if begins > now else season_start(year + 1, tz), now + IDLE_WAKE_MS]
    plan = state.get("plan")
    for event in plan["events"] if plan else []:
        if event["state"] in OPEN_STATES:
            end = event["start"] + FLIGHT_MS
            moments.append(event["start"] if event["start"] > now else end)
    return max(min(moments), now + 1)


def payload(state: dict[str, Any], now: int, tz: tzinfo) -> dict[str, Any] | None:
    """What the map needs; nothing at all outside the season while no gift is waiting.

    ``state`` is the published (stored) state: a flight is shown only once its start is stored as ``started`` – a
    failed start write keeps it hidden until the retry succeeds (then it runs on from its own start time).
    """
    active = in_season(local(now, tz))
    flight, gift = live(state, now), state.get("gift")
    if flight is not None and flight["state"] != "started":
        flight = None
    if not active and flight is None and gift is None:
        return None
    out: dict[str, Any] = {"active": active, "flight": None, "gift": None}
    if flight is not None:
        out["flight"] = {"id": flight["id"], "start": flight["start"], "end": flight["start"] + FLIGHT_MS,
                         "dir": flight["dir"], "lane": flight["lane"]}
        out["now"] = now  # the map's clock may be off: it runs the flight on this one
    if gift is not None:
        out["gift"] = {key: gift[key] for key in ("id", "year", "floor_id", "x", "y", "rev")}
    return out


def place(state: dict[str, Any], gift_id: str, floor_id: str, x: float, y: float, rev: int) -> tuple[dict[str, Any], str]:
    """Put the waiting gift on a floor (first map wins; a map that finds the place invalid moves it)."""
    gift = state.get("gift")
    if gift is None or gift["id"] != gift_id:
        return state, "gone"
    if gift["rev"] != rev:
        return state, "conflict"
    px, py = _number(x), _number(y)
    if not isinstance(floor_id, str) or not 0 < len(floor_id) <= MAX_FLOOR_ID or px is None or py is None:
        return state, "invalid"
    out = copy.deepcopy(state)
    out["gift"].update({"floor_id": floor_id, "x": px, "y": py, "rev": rev + 1})
    return out, "ok"


def open_gift(state: dict[str, Any], gift_id: str, now: int) -> tuple[dict[str, Any], str]:
    """The gift is opened: it is gone for good and its season counts as redeemed."""
    gift = state.get("gift")
    if gift is None or gift["id"] != gift_id:
        return state, "gone"
    out = copy.deepcopy(state)
    out["redeemed"].setdefault(str(gift["year"]), now)
    out["gift"] = None
    return out, "ok"
