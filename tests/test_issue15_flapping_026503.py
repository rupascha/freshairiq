"""0.26.5.3 (GitHub #15): Ventilate/Close flapping in small, chronically humid rooms.

Reported room: 9.4 m³, 61–68 % RH, surface humidity 77–87 % (always above the
mould warning). Observed: "Lüften" – window opened – "Schließen" after about
3 minutes – "Lüften" again 20 minutes later, all day.

* a window opened without a shown FreshAirIQ duration gets a default plan
  (10 min, within min/max duration) instead of being closed at the earliest
  legal moment;
* the repeat cooldown after a close is no longer lifted by "surface RH above
  the warning" – only by the critical level, a rise of >= 3 points since the
  close, critical CO2 (and, unchanged, a strong new source or drier weather);
* no "ventilate" message for a room within the repeat cooldown after its
  "close" message, unless protection is needed (critical mould risk or CO2).
"""
from __future__ import annotations

import asyncio
from datetime import timedelta

from tests.test_user_feedback_026409 import T0, _hass, _options, _room, _Store  # installs the HA stubs

from custom_components.freshairiq.const import DEFAULT_OPTIONS
from custom_components.freshairiq.consolidation import SELF_STARTED_PLAN_MIN, session_target_min
from custom_components.freshairiq.model import RoomInput, evaluate_room
from custom_components.freshairiq.notifications import EVENT_NOTIFICATION, process_notifications
from custom_components.freshairiq.repeat_cooldown import SURFACE_RISE_PCT, remember_close_surface_rh, repeat_cooldown_urgent
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

OPTIONS = {**DEFAULT_OPTIONS, "operating_profile": "comfort"}


def _types(hass) -> list[str]:
    return [d["type"] for e, d in hass.bus.events if e == EVENT_NOTIFICATION]


def _reported_room(elapsed: float, target: float | None) -> RoomInput:
    return RoomInput(
        "gast", "Gästezimmer", 21.0, 65.0, 10.0, 75.0, 9.4, True, 600,
        session_active=True, session_elapsed_min=elapsed, session_start_temp=21.0,
        learning_rate=0.03, session_fresh_measurements=2, session_target_min=target,
    )


# --- point 2: default plan for a self-started airing ---------------------------------------
def test_a_self_started_airing_gets_the_default_plan() -> None:
    assert SELF_STARTED_PLAN_MIN == 10.0
    assert session_target_min({"rooms": {}}, OPTIONS) == 10.0
    assert session_target_min({"rooms": {}}, {**OPTIONS, "max_duration_min": 6}) == 6.0
    assert session_target_min({"rooms": {}}, {**OPTIONS, "min_duration_min": 12}) == 12.0
    assert session_target_min({"rooms": {}, "recommended_duration_min": 7}, OPTIONS) == 7.0  # a shown duration wins
    assert session_target_min(None, OPTIONS) is None


def test_the_reported_small_room_is_aired_for_the_plan_not_three_minutes() -> None:
    # Testvermerk 0.26.7.0 (F11): the outdoor air here is ~4.9 g/m³ drier. Neither the minimum time (3.5 min without
    # a plan) nor the end of the plan closes the small room any more – only air that no longer dries does.
    plan = session_target_min({"rooms": {}}, OPTIONS)
    for elapsed, target in ((3.5, None), (3.5, plan), (plan + 0.5, plan), (60.0, plan)):
        result = evaluate_room(_reported_room(elapsed, target), OPTIONS, False)
        assert result.action == "Continue ventilating" and not result.close_recommended, (elapsed, target)
    dried = RoomInput(
        "gast", "Gästezimmer", 21.0, 40.0, 10.0, 75.0, 9.4, True, 600,
        session_active=True, session_elapsed_min=plan + 0.5, session_start_temp=21.0,
        learning_rate=0.03, session_fresh_measurements=2, session_target_min=plan,
    )
    assert evaluate_room(dried, OPTIONS, False).action == "Close"


# --- point 3: stricter cooldown override ---------------------------------------------------
def test_the_close_humidity_is_remembered_once_per_airing() -> None:
    mem: dict = {}
    assert not remember_close_surface_rh(mem, 80.0)  # no airing ended yet
    mem["last_ventilation_ended_at"] = "2026-10-09T10:00:00+00:00"
    assert remember_close_surface_rh(mem, 81.04) and mem["repeat_surface_rh_at_close"] == 81.0
    assert not remember_close_surface_rh(mem, 86.0) and mem["repeat_surface_rh_at_close"] == 81.0
    mem["last_ventilation_ended_at"] = "2026-10-09T12:00:00+00:00"
    assert remember_close_surface_rh(mem, 79.0) and mem["repeat_surface_rh_at_close"] == 79.0


def test_only_critical_values_or_a_clear_rise_lift_the_cooldown() -> None:
    def urgent(surface, at_close=80.0, co2=None, **options):
        return repeat_cooldown_urgent(surface_rh=surface, surface_rh_at_close=at_close, co2=co2, options={**OPTIONS, **options})

    assert SURFACE_RISE_PCT == 3.0
    # the reported room: 77–87 %, always above the 80 % warning – no longer urgent by itself
    assert not any(urgent(s, at_close=s) for s in (77.0, 80.0, 84.0, 87.0))
    assert not urgent(82.9, at_close=80.0)
    assert urgent(83.0, at_close=80.0)  # clear rise since the close
    assert not urgent(79.0, at_close=70.0)  # a rise below the warning is no mould urgency
    assert urgent(90.0, at_close=89.0) and urgent(86.0, mould_critical_surface_rh=85.0)
    assert urgent(60.0, co2=1400.0) and not urgent(60.0, co2=1399.0)
    assert not urgent(87.0, at_close=None) and not urgent(87.0, at_close="kaputt")


def test_the_cooldown_uses_the_stricter_rule() -> None:
    source = (ROOT / "custom_components/freshairiq/coordinator_room_result.py").read_text(encoding="utf-8")
    assert "changed |= remember_close_surface_rh(mem, float(result.surface_rh or 0.0))" in source
    assert "urgent_override = repeat_cooldown_urgent(" in source
    assert 'surface_rh >= float(options.get("mould_warn_surface_rh"' not in source


# --- point 4: no "ventilate" right after "close" -------------------------------------------
def _cycle(hass, store, minute, action, *, active=False, **room):
    data = {"rooms": {"bad": _room(action=action, active=active, surface_rh=room.pop("surface_rh", 84), **room)}}
    asyncio.run(process_notifications(hass, store, data, _options(), T0 + timedelta(minutes=minute), []))


def test_no_ventilate_message_within_the_cooldown_after_close() -> None:
    hass, store = _hass(), _Store()
    _cycle(hass, store, 0, "Close", active=True)
    _cycle(hass, store, 5, "Okay")
    _cycle(hass, store, 25, "Ventilate")
    _cycle(hass, store, 119, "Ventilate")
    assert _types(hass) == ["close"]
    assert store.room("bad")["last_action"] == "Okay"
    _cycle(hass, store, 120, "Ventilate")
    assert _types(hass) == ["close", "ventilate"]


def test_a_held_ventilate_that_disappears_is_never_sent() -> None:
    hass, store = _hass(), _Store()
    _cycle(hass, store, 0, "Close", active=True)
    _cycle(hass, store, 20, "Ventilate")
    _cycle(hass, store, 40, "Close", active=False)
    _cycle(hass, store, 200, "Close", active=False)
    assert _types(hass) == ["close"]


def test_protection_still_asks_to_ventilate_at_once() -> None:
    hass, store = _hass(), _Store()
    _cycle(hass, store, 0, "Close", active=True)
    _cycle(hass, store, 20, "Ventilate", surface_rh=90)
    assert _types(hass) == ["close", "ventilate"]
    hass, store = _hass(), _Store()
    _cycle(hass, store, 0, "Close", active=True)
    _cycle(hass, store, 20, "Ventilate for cooling", co2=1500)
    assert store.room("bad")["last_action"] == "Ventilate for cooling"
    hass, store = _hass(), _Store()
    _cycle(hass, store, 0, "Close", active=True)
    _cycle(hass, store, 20, "Ventilate", co2=1500, co2_available=False)
    assert _types(hass) == ["close"]  # a CO2 value the room does not use is no protection
    _cycle(hass, store, 21, "Ventilate", surface_rh="kaputt")
    assert _types(hass) == ["close", "ventilate"]  # unreadable value: never hold a message


def test_older_state_and_other_options() -> None:
    hass, store = _hass(), _Store()
    store.room("bad")["last_action"] = "Close"  # stored by 0.26.5.2: no close time
    _cycle(hass, store, 0, "Ventilate")
    assert _types(hass) == ["ventilate"]
    hass, store = _hass(), _Store()
    data = {"rooms": {"bad": _room(action="Close", active=True)}}
    short = _options(repeat_recommendation_cooldown_min=20)
    asyncio.run(process_notifications(hass, store, data, short, T0, []))
    asyncio.run(process_notifications(hass, store, {"rooms": {"bad": _room()}}, short, T0 + timedelta(minutes=20), []))
    assert _types(hass) == ["close", "ventilate"]
    hass, store = _hass(), _Store()
    broken = _options(repeat_recommendation_cooldown_min="x")
    asyncio.run(process_notifications(hass, store, data, broken, T0, []))
    asyncio.run(process_notifications(hass, store, {"rooms": {"bad": _room()}}, broken, T0 + timedelta(minutes=60), []))
    assert _types(hass) == ["close"]  # falls back to 120 min


def test_a_whole_day_of_the_reported_room_flaps_at_most_once_per_cooldown() -> None:
    """Room recommendation flips every 20 minutes for 24 h: messages stay rare."""
    hass, store = _hass(), _Store()
    for minute in range(0, 24 * 60, 20):
        closing = (minute // 20) % 2 == 0
        _cycle(hass, store, minute, "Close" if closing else "Ventilate", active=closing)
    sent = _types(hass)
    assert sent.count("ventilate") <= 24 * 60 // 120
    assert len(sent) <= 2 * (24 * 60 // 120) + 1
    # before 0.26.5.3 every flip was a message: 72 per day
    assert len(sent) == 19



# --- slowly drying laundry (Heinzel): an active moisture source lifts the repeat lock for its own room only -----------
def test_an_active_source_lifts_the_hold_for_its_room_only() -> None:
    hass, store = _hass(), _Store()
    _cycle(hass, store, 0, "Close", active=True)
    _cycle(hass, store, 5, "Okay")
    _cycle(hass, store, 25, "Ventilate", moisture_source_recovery=True)   # only the after-run of an old source: held
    assert _types(hass) == ["close"]
    _cycle(hass, store, 30, "Ventilate", moisture_source_active=True)     # the source runs in this room: sent
    assert _types(hass) == ["close", "ventilate"]
    # the source ended: a new ventilate waits for the rest of the cooldown after the close (normal push spacing stays)
    _cycle(hass, store, 40, "Okay")
    _cycle(hass, store, 50, "Ventilate", moisture_source_active=False)
    _cycle(hass, store, 119, "Ventilate")
    assert _types(hass) == ["close", "ventilate"]
    _cycle(hass, store, 120, "Ventilate")
    assert _types(hass) == ["close", "ventilate", "ventilate"]


def test_the_house_push_waits_unless_a_named_room_has_the_active_source() -> None:
    from custom_components.freshairiq.notification_policy import house_reopen_held

    now, closed = T0 + timedelta(minutes=35), T0.isoformat()
    options = _options()
    rooms = {"bad": _room(action="Ventilate", moisture_source_active=True), "flur": _room(action="Ventilate")}
    assert house_reopen_held("ventilate", closed, now, options, {"room_keys": ["bad"]}, rooms) is False
    assert house_reopen_held("ventilate", closed, now, options, {"room_keys": ["flur"]}, rooms) is True   # another room's source
    rooms["bad"]["moisture_source_active"] = False
    rooms["bad"]["moisture_source_recovery"] = True
    assert house_reopen_held("ventilate", closed, now, options, {"room_keys": ["bad"]}, rooms) is True   # after-run alone
    assert house_reopen_held("ventilate", closed, T0 + timedelta(minutes=120), options, {"room_keys": ["bad"]}, rooms) is False
    assert house_reopen_held("close", closed, now, options, {"room_keys": ["bad"]}, rooms) is False


def test_the_room_cooldown_lifts_only_for_an_active_source_and_says_so() -> None:
    source = (ROOT / "custom_components/freshairiq/coordinator_room_result.py").read_text(encoding="utf-8")
    assert 'cooldown_override = bool(strong_new_source or weather_override_allowed or urgent_override or moisture_source.get("active"))' in source
    assert "einer aktiven Feuchtequelle im Raum" in source and "einer starken neuen Feuchtequelle" not in source
    from custom_components.freshairiq.localize import Translator
    german = ("Vor 12 min gelüftet: eine erneute Lüftungsempfehlung folgt erst nach der Wiederholungssperre von 120 min, außer bei kritischer "
              "Luftqualität, einer aktiven Feuchtequelle im Raum oder deutlich trockenerer Außenluft")
    assert Translator().text(german) == ("Aired 12 min ago: a new airing recommendation follows only after the repeat cooldown of 120 min, unless air "
                                      "quality is critical, a moisture source is active in the room or the outdoor air is clearly drier")


# --- the same on the real coordinator (golden harness: frozen clock, offline), with and without an inside door ------
LAUNDRY_DRIVE = r'''
import asyncio
import copy
import json
import sys
import types
from datetime import datetime
sys.path.insert(0, sys.argv[1] + "/tools"); sys.argv = sys.argv[:2]
import coordinator_golden as g
from coordinator_golden import ha_stub, coord_mod, LearningStore, TZ

async def run(inside):
    ha_stub.Store._MEMORY.clear(); ha_stub.CLOCK.now = datetime(2026, 11, 30, 14, 0, tzinfo=TZ); ha_stub.CLOCK._perf = 1000.0
    hass = ha_stub.HomeAssistant()
    base = g._house_states()
    for e, v in base.items():
        hass.states.async_set(e, v[0], v[1])
    hass.services.forecast = g._forecast(ha_stub.CLOCK.now)
    data = copy.deepcopy(g.BASE_DATA)
    for room in data["rooms"]:
        if room["key"] == "buero":
            room["moisture_sources"] = ["laundry_drying"]
            if inside:
                room["inside_contacts"] = ["binary_sensor.buero_tuer"]
    if inside:
        hass.states.async_set("binary_sensor.buero_tuer", "on", {"device_class": "door"})
    entry = types.SimpleNamespace(entry_id="laundry", title="FreshAirIQ", version=8, minor_version=1, data=data,
                                  options={**g.BASE_OPTIONS, "repeat_recommendation_cooldown_min": 120}, subentries={}, runtime_data=None, async_on_unload=lambda f: None)
    store = LearningStore(hass, entry.entry_id); await store.async_load()
    c = coord_mod.FreshAirIQCoordinator(hass, entry, store); await c.async_start_listeners()
    rows = []
    hum = {"device_class": "humidity", "unit_of_measurement": "%", "state_class": "measurement"}
    temp = {"device_class": "temperature", "unit_of_measurement": "°C", "state_class": "measurement"}
    async def cycle(minute, **states):
        for e, v in states.items():
            hass.states.async_set(e, v, hum if e.endswith("_h") else temp if e.endswith("_t") else {})
        d = await c._async_update_data(); c.data = d; await hass.async_block_till_done()
        r = d["rooms"]["buero"]; iq = d.get("intelligent_recommendation") or {}
        rows.append({"m": minute, "action": r["action"], "src": r.get("moisture_source_active"), "label": r.get("moisture_source_label"),
                     "recent": r.get("recently_ventilated"), "override": r.get("repeat_cooldown_override"), "reason": r.get("reason"),
                     "house": iq.get("kind"), "keys": iq.get("room_keys"), "potential": r.get("potential_ml")})
    minute = 0
    hass.states.async_set("sensor.buero_t", "21.0", temp); hass.states.async_set("sensor.buero_h", "70", hum)
    for other in ("bad", "flur", "kueche", "schlaf"):
        hass.states.async_set(f"sensor.{other}_h", "45", hum)
    for _ in range(3):
        ha_stub.CLOCK.advance(60); minute += 1; await cycle(minute)
    ha_stub.CLOCK.advance(60); minute += 1; await cycle(minute, **{"binary_sensor.buero_fenster": "on"})
    for i in range(10):
        ha_stub.CLOCK.advance(60); minute += 1; await cycle(minute, **{"sensor.buero_h": str(round(70 - 1.6 * (i + 1), 1))})
    ha_stub.CLOCK.advance(60); minute += 1; await cycle(minute, **{"binary_sensor.buero_fenster": "off"})
    closed = minute
    rh = 54.0
    reports = {3, 9, 16, 20, 29, 34, 43, 50, 58, 64, 73, 80}
    for k in range(1, 131):
        ha_stub.CLOCK.advance(60); minute += 1
        if k in reports and k <= 43:
            rh = round(rh + 0.21 * (8 if k == 3 else (k - max(r for r in reports if r < k))), 1)
            await cycle(minute, **{"sensor.buero_h": str(rh)})
        elif k in reports:
            await cycle(minute, **{"sensor.buero_h": str(rh)})   # flat: the laundry is dry
        else:
            await cycle(minute)
    await c.async_stop_listeners()
    return closed, rows

out = {}
for inside in (False, True):
    out["inside" if inside else "plain"] = asyncio.run(run(inside))
print(json.dumps(out))
'''


def test_laundry_lifts_the_room_cooldown_while_active_and_the_rest_counts_from_the_real_end() -> None:
    import json as _json
    import subprocess
    import sys

    run = subprocess.run([sys.executable, "-c", LAUNDRY_DRIVE, str(ROOT)], cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stderr[-2000:]
    for variant, (closed, rows) in _json.loads(run.stdout.strip().splitlines()[-1]).items():
        by = {r["m"]: r for r in rows}
        on = [r["m"] for r in rows if r["src"]]
        assert on and closed + 15 <= on[0] <= closed + 30, (variant, on[:1])           # the slow rise, irregular reports
        assert on == list(range(on[0], on[-1] + 1)), variant                            # one continuous episode
        assert closed + 50 <= on[-1] <= closed + 70, (variant, on[-1])                  # ends once the rise stopped
        for m in range(closed + 1, on[0]):                                              # cooldown before the source
            assert by[m]["action"] == "Wait" and by[m]["recent"] is True, (variant, m)
        for m in on:                                                                    # lifted for this room only
            assert by[m]["action"] == "Ventilate" and by[m]["override"] is True and by[m]["recent"] is False, (variant, m)
            assert by[m]["label"] == "Wäsche trocknen" and "buero" in (by[m]["keys"] or []), (variant, m, by[m]["keys"])
        for m in range(on[-1] + 1, closed + 120):                                       # the rest of the cooldown
            row = by[m]
            assert row["action"] == "Wait" and row["recent"] is True and "buero" not in (row["keys"] or []), (variant, m)
            assert f"Vor {m - closed} min gelüftet" in row["reason"] and "einer aktiven Feuchtequelle im Raum" in row["reason"], (variant, m)
        assert by[closed + 120]["action"] == "Ventilate" and by[closed + 120]["recent"] is False, variant
