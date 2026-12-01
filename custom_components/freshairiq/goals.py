"""Multi-goal ventilation evaluation for FreshAirIQ.

Pure logic: humidity, CO2 and thermal comfort are evaluated in parallel. User
priority resolves soft conflicts; hard protection can always recommend closing.
"""
from __future__ import annotations
from math import isfinite
from typing import Any

from .humidity_plateau import goal_unreachable, humidity_eta

GOALS = ("humidity", "co2", "temperature")
# Goals a user may switch off per room. Humidity stays: moisture and mould
# protection is the core of every room evaluation.
SWITCHABLE_GOALS = ("co2", "temperature")

def _f(v: Any, default: float | None = None) -> float | None:
    try:
        x=float(v)
        return x if isfinite(x) else default
    except (TypeError,ValueError): return default


# GitHub #31: a CO2 airing whose CO2 hardly falls any more – judged per interval between two real sensor reports
# (coordinator_room._track_co2_plateau). Fixed limits, no settings.
CO2_FALL_PPM_MIN, CO2_RISE_PPM_MIN, CO2_REACH_MIN = 20.0, 10.0, 2.0
CO2_CONFIRMATIONS = 2  # like the humidity benefit check: two consecutive intervals with little benefit


def co2_airing_exhausted(co2: Any, slope: Any, release: float, warn: float) -> bool:
    """Little benefit in one interval: release <= CO2 < warn, neither falling faster than 20 ppm/min nor rising faster
    than 10 ppm/min, and the release level not reached within the next 2 minutes at the interval's slope (ppm/min)."""
    c, s = _f(co2), _f(slope)
    if c is None or s is None or not release <= c < warn or s < -CO2_FALL_PPM_MIN or s > CO2_RISE_PPM_MIN:
        return False
    return s >= 0.0 or (c - release) / -s > CO2_REACH_MIN

def normalise_priorities(value: Any, available: Any = None) -> list[str]:
    """Return only goals that actually exist for this room.

    Missing optional sensors/features never create phantom priorities. Stored
    legacy priorities are harmless because unavailable goals are filtered here.
    """
    allowed = [x for x in (available if isinstance(available, (list, tuple, set)) else GOALS) if x in GOALS]
    vals = value if isinstance(value, list) else []
    out = [str(x) for x in vals if str(x) in allowed]
    return out + [x for x in allowed if x not in out]

def normalise_disabled_goals(value: Any) -> list[str]:
    """Return the switched-off goals of a room (unknown or protected ids dropped)."""
    vals = value if isinstance(value, (list, tuple, set)) else []
    return [g for g in SWITCHABLE_GOALS if g in {str(x) for x in vals}]

def room_comfort_target(cfg: dict[str, Any], mem: dict[str, Any]) -> tuple[float | None, str]:
    """The room's comfort target: manual value, running session, thermostat, fallback."""
    mode = str(cfg.get("target_temperature_mode", "automatic"))
    return effective_temperature_target(
        manual=cfg.get("target_temperature") if mode == "manual" else None,
        session_target=mem.get("session_comfort_target_c") if mem.get("session_active") else None,
        thermostat_target=mem.get("last_plausible_comfort_target_c") if mode == "automatic" else None,
        fallback=cfg.get("target_temperature_fallback"),
    )

def effective_temperature_target(*, manual: Any=None, session_target: Any=None, thermostat_target: Any=None, fallback: Any=None) -> tuple[float|None,str]:
    """Resolve a plausible comfort target without accepting frost-protection values."""
    for value, source in ((manual,"manual"),(session_target,"session"),(thermostat_target,"thermostat"),(fallback,"fallback")):
        x=_f(value)
        if x is not None and 12.0 <= x <= 30.0:
            return round(x,1),source
    return None,"none"

def evaluate_goals(*, humidity: Any, target_rh: Any, co2: Any, co2_warn: Any,
                   temperature: Any, temperature_target: Any, temperature_rate_c_min: Any=None,
                   co2_rate_ppm_min: Any=None, humidity_rate_pct_min: Any=None,
                   priorities: Any=None, available_goals: Any=None, hard_close: bool=False,
                   disabled_goals: Any=None, humidity_floor_rh: Any=None,
                   co2_release: Any=None, co2_latched: bool=False) -> dict[str,Any]:
    rh=_f(humidity); rh_target=_f(target_rh,55.0) or 55.0
    c=_f(co2); c_warn=_f(co2_warn,1000.0) or 1000.0
    # K01 (0.26.7.1): the CO2 goal follows the same entry/exit band as ``model.co2_lead``.
    # A started CO2 airing (latched) only ends below the release level; before it is
    # reached the goal is open and its target is the release level, not the warning value.
    c_release=_f(co2_release)
    c_release=c_release if c_release is not None and 0.0 < c_release < c_warn else None
    c_hold=bool(co2_latched) and c_release is not None and c is not None and c >= c_release
    c_target=c_release if c_hold else c_warn
    c_reached=c is not None and not (c >= c_warn or c_hold)
    t=_f(temperature); tt=_f(temperature_target)
    rows=[]
    def eta(delta: float|None, rate: float|None) -> float|None:
        if delta is None or delta <= 0: return 0.0
        r=_f(rate)
        if r is None or r >= -0.001: return None
        return round(min(max(delta/abs(r),0.0),240.0),1)
    # 0.26.5.3: with the window open / fan running the room only comes down to
    # what the supply air allows; an unreachable target gets no countdown.
    floor=_f(humidity_floor_rh)
    rows.append({"id":"humidity","active":rh is not None,"reached":rh is not None and rh <= rh_target,
                 "value":rh,"target":rh_target,"eta_min":humidity_eta(rh, rh_target, _f(humidity_rate_pct_min), floor),
                 "unreachable":goal_unreachable(rh, rh_target, floor),"floor_rh":None if floor is None else round(floor,1)})
    rows.append({"id":"co2","active":c is not None,"reached":c_reached,
                 "value":c,"target":c_target,
                 "eta_min":0.0 if c_reached else eta(None if c is None else max(c-c_target,0.001), co2_rate_ppm_min),
                 "warn_ppm":c_warn,"release_ppm":c_release,"latched":c_hold})
    rows.append({"id":"temperature","active":t is not None and tt is not None,"reached":t is not None and tt is not None and t <= tt+0.3,
                 "value":t,"target":tt,"eta_min":eta(None if t is None or tt is None else t-tt, temperature_rate_c_min)})
    disabled = normalise_disabled_goals(disabled_goals)
    for r in rows:
        if r["id"] in disabled:
            # A switched-off goal is neither shown nor allowed to drive airing.
            r.update({"active":False,"reached":False,"disabled":True,"eta_min":None})
    active_ids = [r["id"] for r in rows if r["active"]]
    allowed = [g for g in (available_goals if isinstance(available_goals, (list, tuple, set)) else active_ids) if g in active_ids]
    order=normalise_priorities(priorities, allowed); rank={g:i for i,g in enumerate(order)}
    rows.sort(key=lambda r: rank.get(r["id"], 99))
    open_goals=[r for r in rows if r["active"] and not r["reached"]]
    out = {"priorities":order,"goals":rows,"all_active_goals_reached":not open_goals,
           "highest_open_goal":open_goals[0]["id"] if open_goals else None,
           "hard_close":bool(hard_close)}
    if disabled:
        out["disabled_goals"] = disabled
    return out
