"""House map season: schedule, flights, gift, placement and opening (pure logic, controllable time)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import re
from zoneinfo import ZoneInfo

import pytest

from custom_components.freshairiq import season

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components/freshairiq"
BERLIN = ZoneInfo("Europe/Berlin")
FLIGHT = season.FLIGHT_MS


def ms(*args: int, tz=BERLIN) -> int:
    return season.to_ms(datetime(*args, tzinfo=tz))


class Ids:
    def __init__(self) -> None:
        self.n = 0

    def __call__(self) -> str:
        self.n += 1
        return f"gift{self.n}"


def fresh() -> dict:
    return season.normalise(None)


def run(state: dict, now: int, *, since: int | None = None, seed: int = 1, tz=BERLIN, ids: Ids | None = None):
    return season.advance(state, now, tz, now - 1 if since is None else since, random.Random(seed), ids or Ids())


def planned(now: int = None, seed: int = 1, tz=BERLIN) -> dict:
    state, _ = run(fresh(), ms(2026, 12, 24, 0, 0, 0, tz=tz) if now is None else now, seed=seed, tz=tz)
    return state


# ---- activation period and windows -------------------------------------------------------------------------------

@pytest.mark.parametrize(("moment", "active"), [
    ((2026, 12, 23, 23, 59, 59), False), ((2026, 12, 24, 0, 0, 0), True), ((2026, 12, 25, 12, 0, 0), True),
    ((2026, 12, 26, 0, 0, 0), True), ((2026, 12, 26, 23, 59, 59), True), ((2026, 12, 27, 0, 0, 0), False),
    ((2026, 11, 24, 12, 0, 0), False), ((2027, 12, 24, 0, 0, 1), True),
])
def test_active_only_from_24th_to_26th_december(moment, active) -> None:
    assert season.in_season(datetime(*moment, tzinfo=BERLIN)) is active
    state, changed = run(fresh(), ms(*moment))
    assert (state["plan"] is not None) is active and changed is active


def test_no_plan_and_nothing_to_show_on_the_23rd() -> None:
    state, changed = run(fresh(), ms(2026, 12, 23, 23, 59, 59))
    assert state == fresh() and changed is False
    assert season.payload(state, ms(2026, 12, 23, 23, 59, 59), BERLIN) is None


def test_home_assistant_time_zone_decides() -> None:
    # 24 Dec 00:30 in Berlin is still 23 Dec in New York: active here, not there
    moment = ms(2026, 12, 24, 0, 30, 0)
    assert season.in_season(season.local(moment, BERLIN)) is True
    assert season.in_season(season.local(moment, ZoneInfo("America/New_York"))) is False
    assert season.payload(fresh(), moment, ZoneInfo("America/New_York")) is None
    assert season.payload(fresh(), moment, BERLIN) == {"active": True, "flight": None, "gift": None}
    # windows follow the zone's own wall clock
    for tz in (ZoneInfo("Pacific/Kiritimati"), ZoneInfo("America/Los_Angeles"), ZoneInfo("Australia/Sydney"), timezone.utc):
        rows = season.windows(2026, tz)
        assert rows[0][1] == ms(2026, 12, 24, 0, 0, 0, tz=tz) and rows[-1][2] == ms(2026, 12, 27, 0, 0, 0, tz=tz)


def test_eight_three_hour_windows_a_day_and_24_per_season() -> None:
    rows = season.windows(2026, BERLIN)
    assert len(rows) == 24
    by_day: dict[str, list] = {}
    for event_id, start, end in rows:
        by_day.setdefault(event_id[:10], []).append((event_id, start, end))
        assert end - start == 3 * 3600 * 1000
    assert sorted(by_day) == ["2026-12-24", "2026-12-25", "2026-12-26"] and all(len(v) == 8 for v in by_day.values())
    assert [season.local(s, BERLIN).hour for _i, s, _e in by_day["2026-12-25"]] == [0, 3, 6, 9, 12, 15, 18, 21]
    assert all(rows[i][2] == rows[i + 1][1] for i in range(23))  # no gap, no overlap
    assert rows[7][0] == "2026-12-24T21" and season.local(rows[7][2], BERLIN) == datetime(2026, 12, 25, tzinfo=BERLIN)


def test_one_flight_per_window_inside_it_ending_at_the_latest_with_it() -> None:
    for seed in range(40):
        plan = planned(seed=seed)["plan"]
        windows = season.windows(2026, BERLIN)
        assert len(plan["events"]) == 24
        for event, (event_id, start, end) in zip(plan["events"], windows, strict=True):
            assert event["id"] == event_id and event["state"] == "planned"
            assert start <= event["start"] <= end - FLIGHT
            assert event["start"] + FLIGHT <= end and event["start"] % 1000 == 0
            assert event["dir"] in (1, -1) and 0 <= event["lane"] <= 1


def test_extreme_draws_stay_inside_the_window() -> None:
    class Edge:
        def __init__(self, value: float) -> None:
            self.value = value

        def random(self) -> float:
            return self.value

    for value in (0.0, 0.999999999):
        plan = season.make_plan(2026, BERLIN, Edge(value))
        for event, (_id, start, end) in zip(plan["events"], season.windows(2026, BERLIN), strict=True):
            assert start <= event["start"] <= end - FLIGHT
    assert season.make_plan(2026, BERLIN, Edge(0.0))["events"][0]["start"] == ms(2026, 12, 24, 0, 0, 0)
    assert season.make_plan(2026, BERLIN, Edge(0.999999999))["events"][0]["start"] == ms(2026, 12, 24, 2, 59, 30)


def test_independent_random_times_per_window_and_random_directions() -> None:
    plan = planned(seed=7)["plan"]
    offsets = [e["start"] - s for e, (_i, s, _e) in zip(plan["events"], season.windows(2026, BERLIN), strict=True)]
    assert len(set(offsets)) > 20  # not one offset repeated for every window
    other = planned(seed=8)["plan"]
    assert [e["start"] for e in plan["events"]] != [e["start"] for e in other["events"]]
    directions = {e["dir"] for seed in range(5) for e in planned(seed=seed)["plan"]["events"]}
    assert directions == {1, -1}
    source = (COMP / "season.py").read_text(encoding="utf-8")
    assert not re.search(r"\b\d{1,2}:\d{2}\b", source)  # no fixed clock times in the code


# ---- persistence: no new draw, no shifted window ----------------------------------------------------------------------

def test_restart_keeps_the_drawn_times_and_draws_nothing_again() -> None:
    state = planned(seed=3)
    stored = json.loads(json.dumps(state))
    again, changed = run(season.normalise(stored), ms(2026, 12, 24, 0, 0, 5), seed=99)
    assert changed is False and again["plan"] == state["plan"]
    later, _ = run(season.normalise(stored), ms(2026, 12, 25, 10, 0, 0), seed=1234)
    assert [e["start"] for e in later["plan"]["events"]] == [e["start"] for e in state["plan"]["events"]]
    assert later["plan"]["year"] == 2026


def test_a_missed_flight_is_never_made_up_and_leaves_no_gift() -> None:
    state = planned(seed=4)
    first = state["plan"]["events"][0]
    # Home Assistant was off over the whole flight and starts afterwards
    after = first["start"] + FLIGHT + 60_000
    state, changed = run(state, after, since=after)
    assert changed and state["plan"]["events"][0]["state"] == "missed" and state["gift"] is None
    assert season.live(state, first["start"] + 1000) is None
    # an end noticed long after it passed (host asleep): missed as well
    state = planned(seed=4)
    late = first["start"] + FLIGHT + season.LATE_MS + 1
    state, _ = run(state, late, since=first["start"] - 10)
    assert state["plan"]["events"][0]["state"] == "missed" and state["gift"] is None


def test_started_during_a_flight_it_still_ends_on_time_and_leaves_the_gift() -> None:
    state = planned(seed=5)
    first = state["plan"]["events"][0]
    since = first["start"] + 10_000
    state, changed = run(state, since, since=since)
    assert changed is True and state["plan"]["events"][0]["state"] == "started"   # secured as seen running
    assert season.live(state, since)["id"] == first["id"]
    state, changed = run(state, first["start"] + FLIGHT, since=since, ids=Ids())
    assert changed and state["plan"]["events"][0]["state"] == "done"
    assert state["gift"] == {"id": "gift1", "year": 2026, "created": first["start"] + FLIGHT, "floor_id": None, "x": None, "y": None, "rev": 0}


def test_flight_runs_exactly_30_seconds_then_the_gift_appears() -> None:
    state = planned(seed=6)
    first = state["plan"]["events"][0]
    assert season.live(state, first["start"] - 1) is None
    assert season.payload(state, first["start"] + 12_000, BERLIN)["flight"] is None   # its start is not stored yet
    secured, _ = run(state, first["start"] + 1000, since=first["start"] - 5)
    shown = season.payload(secured, first["start"] + 12_000, BERLIN)
    assert shown["flight"] == {"id": first["id"], "start": first["start"], "end": first["start"] + FLIGHT, "dir": first["dir"], "lane": first["lane"]}
    assert shown["now"] == first["start"] + 12_000 and shown["gift"] is None
    assert season.live(state, first["start"] + FLIGHT - 1)["id"] == first["id"]
    assert season.live(state, first["start"] + FLIGHT) is None
    # not before the end: no gift
    early, _ = run(state, first["start"] + FLIGHT - 1, since=first["start"] - 5)
    assert early["gift"] is None and early["plan"]["events"][0]["state"] == "started"
    done, _ = run(state, first["start"] + FLIGHT, since=first["start"] - 5)
    assert done["gift"]["created"] == first["start"] + FLIGHT
    assert "now" not in season.payload(done, first["start"] + FLIGHT, BERLIN)


def test_whole_season_with_open_dashboards_or_none_gives_24_flights_and_one_gift() -> None:
    state, since, ids = planned(seed=9), ms(2026, 12, 23, 23, 0, 0), Ids()
    wakes, flights = 0, 0
    now = ms(2026, 12, 24, 0, 0, 0)
    end = ms(2026, 12, 27, 0, 0, 0)
    while now < end:
        if season.live(state, now) is not None:
            flights += 1
        state, _ = run(state, now, since=since, ids=ids)
        nxt = season.next_wake(state, now, BERLIN)
        assert nxt > now
        now, wakes = nxt, wakes + 1
    assert flights == 24 and wakes <= 2 * 24 + 2
    assert [e["state"] for e in state["plan"]["events"]] == ["done"] * 24
    assert ids.n == 1 and state["gift"]["year"] == 2026  # at most one waiting gift
    assert season.next_wake(state, end, BERLIN) == min(ms(2027, 12, 24, 0, 0, 0), end + season.IDLE_WAKE_MS)


def test_flights_go_on_with_a_waiting_gift_and_after_it_was_opened() -> None:
    state, ids = planned(seed=10), Ids()
    events = state["plan"]["events"]
    state, _ = run(state, events[0]["start"] + FLIGHT, since=events[0]["start"] - 1, ids=ids)
    gift = state["gift"]
    assert season.live(state, events[1]["start"] + 1)["id"] == events[1]["id"]  # waiting gift: still flying
    state, _ = run(state, events[1]["start"] + FLIGHT, since=events[0]["start"] - 1, ids=ids)
    assert state["gift"] == gift and ids.n == 1  # no second gift
    state, code = season.open_gift(state, gift["id"], events[1]["start"] + FLIGHT + 5)
    assert code == "ok" and state["gift"] is None and state["redeemed"] == {"2026": events[1]["start"] + FLIGHT + 5}
    assert season.live(state, events[2]["start"] + 1)["id"] == events[2]["id"]  # opened: still flying
    state, _ = run(state, events[2]["start"] + FLIGHT, since=events[0]["start"] - 1, ids=ids)
    assert state["gift"] is None and ids.n == 1  # one gift per season at most
    assert season.payload(state, ms(2026, 12, 27, 0, 0, 0), BERLIN) is None


def test_no_flight_from_the_27th_and_the_next_season_starts_by_itself() -> None:
    state = planned(seed=11)
    last = state["plan"]["events"][-1]
    assert last["start"] + FLIGHT <= ms(2026, 12, 27, 0, 0, 0)
    after = ms(2026, 12, 27, 0, 0, 0)
    state, _ = run(state, after, since=ms(2026, 12, 20, 0, 0, 0))
    assert all(e["state"] != "planned" for e in state["plan"]["events"])
    assert season.live(state, after + 1) is None
    assert season.next_wake(state, after, BERLIN) == after + season.IDLE_WAKE_MS  # a light look twice a day, no polling
    begins = ms(2027, 12, 24, 0, 0, 0)
    assert season.next_wake(state, begins - 1000, BERLIN) == begins
    nxt, changed = run(state, begins, since=after)
    assert changed and nxt["plan"]["year"] == 2027 and len(nxt["plan"]["events"]) == 24
    assert all(e["state"] == "planned" for e in nxt["plan"]["events"])


def test_next_wake_points_at_the_next_start_or_end() -> None:
    state = planned(seed=12)
    first = state["plan"]["events"][0]
    assert season.next_wake(state, ms(2026, 12, 24, 0, 0, 0) - 5000, BERLIN) == ms(2026, 12, 24, 0, 0, 0)
    assert season.next_wake(state, first["start"] - 10, BERLIN) == first["start"]
    assert season.next_wake(state, first["start"] + 10, BERLIN) == first["start"] + FLIGHT
    november = ms(2026, 11, 30, 21, 0, 0)
    assert season.next_wake(fresh(), november, BERLIN) == november + season.IDLE_WAKE_MS
    assert season.next_wake(fresh(), ms(2026, 12, 23, 22, 0, 0), BERLIN) == ms(2026, 12, 24, 0, 0, 0)
    # a moved clock can never give a moment in the past
    stale = {**fresh(), "plan": {"year": 2026, "events": [{**first, "start": first["start"] - 10 * FLIGHT}]}}
    assert season.next_wake(stale, first["start"], BERLIN) == first["start"] + 1


# ---- the gift ----------------------------------------------------------------------------------------------------

def test_gift_survives_the_season_and_the_turn_of_the_year_and_blocks_no_flight() -> None:
    state, ids = planned(seed=13), Ids()
    first = state["plan"]["events"][0]
    state, _ = run(state, first["start"] + FLIGHT, since=first["start"] - 1, ids=ids)
    state, code = season.place(state, "gift1", "f_eg", 12.5, 3.0, 0)
    stored = json.loads(json.dumps(state))
    for moment in (ms(2026, 12, 27, 0, 0, 0), ms(2027, 1, 1, 0, 0, 0), ms(2027, 6, 1, 0, 0, 0)):
        again, _ = run(season.normalise(stored), moment, since=moment)
        assert again["gift"] == state["gift"]
        assert season.payload(again, moment, BERLIN) == {"active": False, "flight": None, "gift": {k: state["gift"][k] for k in ("id", "year", "floor_id", "x", "y", "rev")}}
    # next season: the old gift is neither replaced nor deleted, and no second one is added
    next_year, _ = run(season.normalise(stored), ms(2027, 12, 24, 0, 0, 0), since=ms(2027, 12, 1, 0, 0, 0), ids=ids)
    for event in next_year["plan"]["events"][:4]:
        next_year, _ = run(next_year, event["start"] + FLIGHT, since=ms(2027, 12, 1, 0, 0, 0), ids=ids)
    assert next_year["gift"] == state["gift"] and ids.n == 1
    # opened in 2027: the 2026 season is redeemed, the next 2027 flight brings a 2027 gift
    opened, code = season.open_gift(next_year, "gift1", ms(2027, 12, 24, 15, 0, 0))
    assert code == "ok" and opened["redeemed"] == {"2026": ms(2027, 12, 24, 15, 0, 0)}
    event = next(e for e in opened["plan"]["events"] if e["state"] == "planned" and e["start"] > ms(2027, 12, 24, 15, 0, 0))
    after, _ = run(opened, event["start"] + FLIGHT, since=ms(2027, 12, 1, 0, 0, 0), ids=ids)
    assert after["gift"]["year"] == 2027 and after["gift"]["id"] == "gift2"


def test_one_redeemed_gift_per_season() -> None:
    state = {**fresh(), "redeemed": {"2026": 5}}
    state["plan"] = planned(seed=14)["plan"]
    first = state["plan"]["events"][0]
    state, _ = run(state, first["start"] + FLIGHT, since=first["start"] - 1)
    assert state["plan"]["events"][0]["state"] == "done" and state["gift"] is None


def test_place_first_map_wins_conflicts_and_invalid_input() -> None:
    state = {**fresh(), "gift": {"id": "g", "year": 2026, "created": 1, "floor_id": None, "x": None, "y": None, "rev": 0}}
    placed, code = season.place(state, "g", "f_eg", 11.0, -2.5, 0)
    assert code == "ok" and placed["gift"] == {**state["gift"], "floor_id": "f_eg", "x": 11.0, "y": -2.5, "rev": 1}
    assert state["gift"]["x"] is None  # a new state; the old one is untouched until stored
    assert season.place(placed, "g", "f_og", 1.0, 1.0, 0)[1] == "conflict"  # a second map with the old revision
    assert season.place(placed, "other", "f_og", 1.0, 1.0, 1)[1] == "gone"
    assert season.place(fresh(), "g", "f_og", 1.0, 1.0, 0)[1] == "gone"
    for floor, x, y in (("", 1.0, 1.0), ("x" * 65, 1.0, 1.0), ("f", float("nan"), 1.0), ("f", 1.0, float("inf")), (5, 1.0, 1.0)):
        assert season.place(placed, "g", floor, x, y, 1) == (placed, "invalid")
    moved, code = season.place(placed, "g", "f_og", 2, 3, 1)  # a map moves it (changed plan)
    assert code == "ok" and moved["gift"]["floor_id"] == "f_og" and moved["gift"]["rev"] == 2


def test_open_twice_at_once_only_one_succeeds() -> None:
    state = {**fresh(), "gift": {"id": "g", "year": 2026, "created": 1, "floor_id": "f", "x": 1.0, "y": 1.0, "rev": 1}}
    first, code_a = season.open_gift(state, "g", 100)
    second, code_b = season.open_gift(first, "g", 101)
    assert (code_a, code_b) == ("ok", "gone") and second is first
    assert first["redeemed"] == {"2026": 100} and first["gift"] is None
    assert state["gift"] is not None  # untouched until stored
    assert season.open_gift(state, "other", 5) == (state, "gone")


def test_damaged_store_keeps_the_gift_and_repairs_the_rest() -> None:
    assert season.normalise(None) == {"schema": 1, "plan": None, "gift": None, "redeemed": {}}
    assert season.normalise([1, 2]) == season.normalise(None)
    raw = {
        "plan": {"year": 2026, "events": [
            {"id": "a", "start": 10, "dir": -1, "lane": 3, "state": "done"},
            {"id": "b", "start": 20, "dir": 7, "lane": "x", "state": "weird"},
            {"id": 5, "start": 30}, {"id": "c", "start": True}, "junk",
        ]},
        "gift": {"year": 2025, "created": 77, "floor_id": "f", "x": 1, "y": "bad", "rev": -3},
        "redeemed": {"2024": 9, "x": 3, "2023": "no"},
    }
    state = season.normalise(raw)
    assert state["plan"] == {"year": 2026, "events": [
        {"id": "a", "start": 10, "dir": -1, "lane": 1.0, "state": "done"},
        {"id": "b", "start": 20, "dir": 1, "lane": 0.5, "state": "planned"},
    ]}
    assert state["gift"] == {"id": "g202577", "year": 2025, "created": 77, "floor_id": None, "x": None, "y": None, "rev": 0}
    assert state["redeemed"] == {"2024": 9}
    assert season.normalise({"plan": {"year": 2026, "events": []}})["plan"] is None
    assert season.normalise({"plan": {"year": "2026", "events": []}})["plan"] is None
    assert season.normalise({"gift": {"year": None}})["gift"] is None
    kept = season.normalise({"gift": {"id": "k", "year": 2026, "floor_id": "f", "x": 2.0, "y": 3, "rev": 4}})["gift"]
    assert kept == {"id": "k", "year": 2026, "created": 0, "floor_id": "f", "x": 2.0, "y": 3.0, "rev": 4}


def test_payload_outside_the_season_only_for_a_waiting_gift() -> None:
    november = ms(2026, 11, 30, 21, 49, 0)
    assert season.payload(fresh(), november, BERLIN) is None
    state = {**fresh(), "gift": {"id": "g", "year": 2025, "created": 1, "floor_id": None, "x": None, "y": None, "rev": 0}}
    assert season.payload(state, november, BERLIN) == {"active": False, "flight": None,
                                                       "gift": {"id": "g", "year": 2025, "floor_id": None, "x": None, "y": None, "rev": 0}}


def test_time_helpers() -> None:
    moment = datetime(2026, 12, 24, 1, 2, 3, tzinfo=BERLIN)
    assert season.local(season.to_ms(moment), BERLIN) == moment
    assert season.season_start(2026, BERLIN) == season.to_ms(moment - timedelta(hours=1, minutes=2, seconds=3))


# ---- contracts: integration, store, map, size, secrecy ---------------------------------------------------------------

def test_wiring_between_runtime_map_and_setup() -> None:
    init = (COMP / "__init__.py").read_text(encoding="utf-8")
    house_map = (COMP / "house_map.py").read_text(encoding="utf-8")
    runtime = (COMP / "house_season.py").read_text(encoding="utf-8")
    setup = init[init.index("async def async_setup_entry("):init.index("def _async_follow_entry_updates(")]
    assert "entry.async_on_unload(await async_start_house_extras(hass, entry.entry_id))" in setup
    assert "async_register_house_season(hass)" in init[init.index("async def async_setup("):init.index("async def async_setup_entry(")]
    assert "await async_remove_season(hass, entry.entry_id)" in init[init.index("async def async_remove_entry("):]
    # the map's live channel takes additional keys from a provider; the map module imports nothing new
    assert "extras = hass.data.get(EXTRAS, {}).get(entry_id)" in house_map and "house_season" not in house_map and "season" not in house_map
    assert 'return {"season": state} if state is not None else {}' in runtime
    assert "from .house_map import EXTRAS, async_refresh_house_map" in runtime
    assert 'f"{DOMAIN}.house_season.{entry_id}"' in runtime
    assert "cancel_on_shutdown=True" in runtime and "async_call_later" in runtime
    assert "async_track_time_interval" not in runtime  # one timer for the next moment, no polling


def test_frontend_hooks_and_no_external_resources() -> None:
    front = COMP / "frontend"
    card = (front / "freshairiq-house-card.js").read_text(encoding="utf-8")
    module = (front / "freshairiq-house-season.js").read_text(encoding="utf-8")
    assert "const SE = await import(new URL(`./freshairiq-house-season.js${Q}`, import.meta.url).href);" in card
    assert "this._house = payload; SE.note(payload);" in card
    assert "this._syncForecast(); SE.sync(this);" in card
    assert "this._stop(); this._windStop(); SE.stop(this);" in card
    assert not re.search(r"https?://", module) and "fetch(" not in module and "new Audio" not in module and "<audio" not in module
    assert "localStorage" not in module and "sessionStorage" not in module  # the state lives in Home Assistant
    assert "setInterval" not in module and "requestAnimationFrame" not in module  # no polling, no own frame loop
    assert "duration: FLIGHT_MS" in module and "export const FLIGHT_MS = 30000;" in module
    for text in ("Auch frische Luft gehört zu einem gemütlichen Zuhause.", "Fresh air is part of a cozy home, too.",
                 "Herzliche Weihnachtsgrüße", "Warm Christmas wishes,"):
        assert text in module


def test_kept_secret_in_public_texts_and_settings() -> None:
    words = re.compile(r"weihnacht|christmas|xmas|santa|easter.?egg|house_season|season_place|season_open|fqs-", re.I)
    public = [ROOT / "README.md", ROOT / "README_DE.md", ROOT / "README_EN.md", ROOT / "CHANGELOG.md", ROOT / "hacs.json",
              COMP / "manifest.json", COMP / "strings.json", *sorted((COMP / "translations").glob("*.json")),
              *sorted((ROOT / "docs").rglob("*.md")), *sorted((ROOT / "docs/releases").glob("*"))]
    for path in public:
        if path.is_file():
            assert not words.search(path.read_text(encoding="utf-8", errors="ignore")), path.name
    # no setting, option or entity of its own
    for name in ("const.py", "config_flow_options_settings.py", "sensor.py", "binary_sensor.py", "services.yaml"):
        assert not words.search((COMP / name).read_text(encoding="utf-8")), name


def test_scope_and_size_limits() -> None:
    omit = (ROOT / ".coveragerc-pure").read_text(encoding="utf-8")
    assert "custom_components/freshairiq/house_season.py" in omit and "custom_components/freshairiq/season.py" not in omit
    assert len((COMP / "frontend/freshairiq-house-card.js").read_bytes()) <= 200_000
    assert "freshairiq-house-season.js" in (ROOT / "tools/quality_gate.py").read_text(encoding="utf-8")


# ---- order 2026-12-01: a started flight is secured; its gift is rebuilt once after a failed write and a restart ----

def test_a_started_flight_leaves_its_gift_once_even_after_a_failed_write_and_a_restart() -> None:
    state, ids = planned(seed=21), Ids()
    first = state["plan"]["events"][0]
    started, changed = run(state, first["start"] + 1000, since=first["start"] - 60_000, ids=ids)
    assert changed and started["plan"]["events"][0]["state"] == "started"
    stored = json.loads(json.dumps(started))          # what the store holds: the write at the end then failed
    # Home Assistant restarts 3 h later: the end passed long ago and before this run – still settled, once
    later = first["start"] + 3 * 3600 * 1000
    rebuilt, changed = run(season.normalise(stored), later, since=later, ids=ids)
    assert changed and rebuilt["plan"]["events"][0]["state"] == "done" and rebuilt["gift"]["id"] == "gift1"
    again, changed = run(rebuilt, later + 1000, since=later, ids=ids)
    assert again["gift"] == rebuilt["gift"] and ids.n == 1
    # a flight never seen running stays missed
    assert all(e["state"] == "missed" for e in rebuilt["plan"]["events"][1:] if e["start"] + FLIGHT <= later)
    assert season.normalise(stored)["plan"]["events"][0]["state"] == "started"


def test_a_running_started_flight_is_still_shown_and_woken_for() -> None:
    state = planned(seed=22)
    first = state["plan"]["events"][0]
    started, _ = run(state, first["start"] + 5000, since=first["start"] - 1)
    assert season.payload(started, first["start"] + 6000, BERLIN)["flight"]["id"] == first["id"]
    assert season.next_wake(started, first["start"] + 6000, BERLIN) == first["start"] + FLIGHT


# ---- order 2026-12-01 (2): a flight is published only with its start stored as "started" ---------------------------

def test_a_flight_is_shown_only_once_its_start_is_stored() -> None:
    state = planned(seed=23)
    first = state["plan"]["events"][0]
    # the start write failed: the published state still has "planned" – nothing is shown
    hidden = season.payload(state, first["start"] + 2000, BERLIN)
    assert hidden["flight"] is None and "now" not in hidden
    # the retry stores "started" 20 s later: shown from its own start time (not from second zero)
    retried, _ = run(state, first["start"] + 20_000, since=first["start"] - 60_000)
    shown = season.payload(retried, first["start"] + 20_000, BERLIN)
    assert shown["flight"]["start"] == first["start"] and shown["now"] - shown["flight"]["start"] == 20_000
    # never stored and over: never shown afterwards, and missed after a restart (no gift)
    assert season.payload(state, first["start"] + FLIGHT + 1, BERLIN)["flight"] is None
    later = first["start"] + FLIGHT + 3600_000
    after, _ = run(season.normalise(json.loads(json.dumps(state))), later, since=later)
    assert after["plan"]["events"][0]["state"] == "missed" and after["gift"] is None
