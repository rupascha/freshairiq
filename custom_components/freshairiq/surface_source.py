"""Surface humidity sources and the mould protection of a room (v0.26.6.1 issue #21, 1.0.1 issue #37).

FreshAirIQ estimates the relative humidity at the coldest surface of a room from
an assumed surface temperature (``model.surface_relative_humidity``). A room may
instead name a Mold Indicator helper (integration ``mold_indicator``) or a
template sensor that reports the surface humidity in %, and – most precise – one
or more wall surface temperature sensors. Order: the coldest valid wall sensor,
then a valid external surface humidity, then the internal estimate.

Mould protection 2.0 adds the room humidity target that keeps the governing
surface at 75 %, the dew point (acute condensation), the exposure above that
target over 24 hours and 14 days, repeatedly cold measuring points (a possible
thermal bridge) and an advice that fits the cause. None of it claims mould – it
is a risk with its data quality.

Pure logic: no Home Assistant imports.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from math import exp, isfinite, log
from typing import Any

from .model import ROOM_TOO_DRY_CLOSE_REASON

MOLD_INDICATOR_PLATFORM = "mold_indicator"
SOURCE_HELPER = "ha_mold_indicator"
SOURCE_EXTERNAL = "external_sensor"
SOURCE_WALL = "wall_sensor"
SOURCE_INTERNAL = "internal_estimate"

PROTECTION_RH = 75.0            # protection target at the surface (the warn/critical limits stay own settings)
MAX_GAP_S = 300.0               # longer without a sample: a gap (sensor outage, restart) – never counted as observed time
KEEP_DAYS = 14
KEEP_HOURS = 24
FRSI_LIMIT = 0.70               # temperature factor of a surface below which it counts as remarkably cold
COLD_MIN_S = 1800.0             # a cold point must stay cold this long on a day – single spikes are no finding
COLD_STEP_S = 300.0             # two cold readings further apart (or an invalid one between) are no continuous cold spell
BRIDGE_DAYS = 3                 # days with such a cold spell before a possible thermal bridge is pointed out
MIN_INDOOR_OUTDOOR_K = 5.0      # below this difference the temperature factor says nothing


UNREGISTERED = "unregistered"
def sensor_origin(platform: Any, proven_mold_indicator: bool, has_state: bool) -> str | None:
    """The integration a surface sensor really comes from: the entity registry's platform; an entity without a registry
    entry (YAML without ``unique_id``) only counts as a Mold Indicator when Home Assistant's mold_indicator platform holds
    it – attributes such as ``dewpoint`` prove nothing (a template can carry them). Without registry entry and state
    nothing is known (None)."""
    if platform is not None:
        return str(platform)
    if proven_mold_indicator:
        return MOLD_INDICATOR_PLATFORM
    return UNREGISTERED if has_state else None


def helper_reading(state: Any, unit: Any, platform: Any, device_class: Any = None) -> tuple[float | None, str]:
    """(value, "ok") for a usable surface humidity reading, else (None, reason).

    Taken: a registered ``mold_indicator`` entity, an unregistered one (a YAML helper without unique id – then only value
    and unit can be checked) and – 1.0.1 (#37) – a sensor reporting humidity (``device_class: humidity``, e.g. a template
    sensor for the surface). Only a finite percentage from 0 to 100 counts."""
    if platform is not None and platform != MOLD_INDICATOR_PLATFORM and str(device_class or "") != "humidity":
        return None, "not_mold_indicator"
    if state is None:
        return None, "missing"
    if str(state) in ("unknown", "unavailable", ""):
        return None, "unavailable"
    if unit != "%":
        return None, "wrong_unit"
    try:
        value = float(state)
    except (TypeError, ValueError):
        return None, "invalid"
    if not isfinite(value):
        return None, "invalid"
    if not 0.0 <= value <= 100.0:
        return None, "out_of_range"
    return value, "ok"


def external_kind(platform: Any) -> str:
    """The Mold Indicator helper keeps its source name; any other surface humidity sensor is an external sensor."""
    return SOURCE_HELPER if platform in (None, MOLD_INDICATOR_PLATFORM) else SOURCE_EXTERNAL


def source_fields(entity: str, value: float | None, reason: str, kind: str = SOURCE_HELPER) -> dict[str, Any]:
    """What the room publishes about its configured surface-humidity sensor (only when one is configured)."""
    fields: dict[str, Any] = {"surface_rh_source": kind if value is not None else SOURCE_INTERNAL, "surface_rh_source_entity": entity}
    if value is None:
        fields["surface_rh_source_issue"] = reason
    return fields


def wall_reading(value_c: Any, reason: str = "ok") -> tuple[float | None, str]:
    """A wall surface temperature in °C (already converted), or None with the reason. Only -40 to 60 °C is believed."""
    if value_c is None:
        return None, reason if reason != "ok" else "missing"
    try:
        value = float(value_c)
    except (TypeError, ValueError):
        return None, "invalid"
    if not isfinite(value):
        return None, "invalid"
    if not -40.0 <= value <= 60.0:
        return None, "out_of_range"
    return value, "ok"


def saturation_pressure(temp_c: float) -> float:
    """Saturation vapour pressure in hPa – the Magnus formula of the model (model.absolute_humidity)."""
    return 6.112 * exp((17.62 * temp_c) / (243.12 + temp_c))


def surface_rh_at(temp_c: float, rh: float, surface_c: float) -> float:
    """Relative humidity at a surface: the room air's vapour pressure over the saturation pressure at the surface."""
    return min(100.0, 100.0 * (rh / 100.0) * saturation_pressure(temp_c) / saturation_pressure(surface_c))


def room_rh_target(temp_c: float, surface_c: float, protect: float = PROTECTION_RH) -> float:
    """The room humidity that keeps the surface at ``protect`` %: protect × p_sat(T_surface) / p_sat(T_room)."""
    return min(100.0, protect * saturation_pressure(surface_c) / saturation_pressure(temp_c))


def dew_point(temp_c: float, rh: float) -> float:
    """Dew point of the room air (inverse Magnus, same constants)."""
    gamma = log(max(rh, 0.1) / 100.0) + (17.62 * temp_c) / (243.12 + temp_c)
    return 243.12 * gamma / (17.62 - gamma)


def estimated_surface_temperature(temp_c: float, wall_reference_c: float, surface_factor: float) -> float:
    """The surface temperature the internal estimate assumes (model.surface_relative_humidity)."""
    return temp_c - (temp_c - wall_reference_c) * surface_factor


def _r(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def resolve(
    *, temp_c: float | None, rh: float | None, walls: list[tuple[str, float | None, str]],
    external: tuple[str, float | None, str, str] | None, estimated_surface_c: float | None, estimated_rh: float | None,
) -> dict[str, Any]:
    """Which surface value governs the room and why.

    ``walls``: (entity, °C or None, reason) per wall sensor; ``external``: (entity, % or None, reason, kind) of the surface
    humidity sensor. The coldest valid wall sensor governs (chosen and calculated from the unrounded readings), the next
    takes over when it fails; without a valid wall value a valid external value, else the internal estimate. A missing
    room value leaves everything unknown (never 0)."""
    valid_room = temp_c is not None and rh is not None and isfinite(temp_c) and isfinite(rh)
    points, exact = [], []
    for entity, value, reason in walls:
        surface_rh = surface_rh_at(temp_c, rh, value) if value is not None and valid_room else None
        points.append({"entity": entity, "temperature_c": _r(value), "surface_rh": _r(surface_rh), "issue": None if value is not None else reason})
        exact.append((value, surface_rh))
    good = sorted((i for i, (value, _) in enumerate(exact) if value is not None), key=lambda i: exact[i][0])
    failed = [p for p in points if p["temperature_c"] is None]
    out: dict[str, Any] = {"points": points, "governing_entity": None, "fallback": None, "protection_rh": PROTECTION_RH}
    if not valid_room:
        return out | {"source": None, "data_quality": "unknown", "surface_rh": None, "surface_temperature_c": None,
                      "surface_temperature_kind": None, "target_rh": None, "target_kind": None, "dew_point_c": None,
                      "condensation": None, "above_target": None}
    surface_c: float | None
    if good:
        surface_c, surface = exact[good[0]]
        kind, quality, source = "measured", "measured", SOURCE_WALL
        out["governing_entity"] = points[good[0]]["entity"]
        if failed:   # another wall sensor took over from the failed one(s)
            out["fallback"] = {"reason": "wall_sensor_failed", "entity": failed[0]["entity"], "issue": failed[0]["issue"]}
    elif external is not None and external[1] is not None:
        source, surface, quality = external[3], float(external[1]), "external"
        surface_c, kind = estimated_surface_c, "estimated" if estimated_surface_c is not None else None
        out["governing_entity"] = external[0]
        if walls:
            out["fallback"] = {"reason": "walls_unavailable", "entity": failed[0]["entity"], "issue": failed[0]["issue"]}
    else:
        source, quality = SOURCE_INTERNAL, "estimated"
        surface = estimated_rh
        surface_c, kind = estimated_surface_c, "estimated" if estimated_surface_c is not None else None
        if walls:
            out["fallback"] = {"reason": "walls_unavailable", "entity": failed[0]["entity"], "issue": failed[0]["issue"]}
        elif external is not None:
            out["fallback"] = {"reason": "external_unavailable", "entity": external[0], "issue": external[2]}
    target = room_rh_target(temp_c, surface_c) if surface_c is not None else None
    dew = dew_point(temp_c, rh)
    if source == SOURCE_WALL:
        condensation = surface_c <= dew
    elif quality == "external":
        condensation = surface >= 100.0
    else:
        condensation = None   # an estimate is no reliable surface value
    return out | {
        "source": source, "data_quality": quality, "surface_rh": _r(surface), "surface_temperature_c": _r(surface_c),
        "surface_temperature_kind": kind, "target_rh": _r(target), "target_kind": ("measured" if kind == "measured" else "estimated") if target is not None else None,
        "dew_point_c": round(dew, 1), "condensation": condensation, "above_target": None if surface is None else surface >= PROTECTION_RH,
    }


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except (TypeError, ValueError):
        return None


MAX_SEGMENTS = 120              # observed stretches kept per hour; more (a flapping value) fall back to minute bins
MAX_EVENTS = 720                # exact exceedance times kept in a compacted hour (one every 5 s); more are only counted


def _rows(rows: Any, size: int, first: str) -> dict[str, list[Any]]:
    """The kept day buckets from ``first`` on (older stored rows are read as they are; malformed ones are dropped)."""
    if not isinstance(rows, dict):
        return {}
    kept = {}
    for key, row in rows.items():
        if str(key) >= first and isinstance(row, list) and len(row) == size:
            kept[str(key)] = [float(row[0]), float(row[1]), *(int(v) for v in row[2:])]
    return kept


def _utc(moment: datetime) -> datetime:
    """One unambiguous time axis: a local time as UTC (a naive one is taken as UTC)."""
    return moment.astimezone(timezone.utc) if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def _hour_moment(key: str, tz: Any) -> datetime | None:
    """The UTC start of an hour bucket. Keys end in "Z" (UTC, 1.1.0); a key stored before is a local hour and read in the
    current time zone (the doubled autumn hour of such old data stays one bucket)."""
    try:
        if key.endswith("Z"):
            return datetime.strptime(key, "%Y-%m-%dT%HZ").replace(tzinfo=timezone.utc)
        local = datetime.strptime(key, "%Y-%m-%dT%H")
    except ValueError:
        return None
    return _utc(local.replace(tzinfo=tz) if tz is not None else local)


def _hours(rows: Any, first: datetime | None, tz: Any) -> dict[str, list[Any]]:
    """The hour buckets that still reach past ``first`` (the window's real start): [above min, observed min, exceedances,
    observed stretches, exceedance offsets].

    A stretch is [from s, to s, above] within the hour, so the rolling 24 hours can cut the first hour exactly. Rows stored
    before (three values, no stretches) are read on: their stretches are unknown (None). Unreadable keys are dropped."""
    if not isinstance(rows, dict):
        return {}
    kept = {}
    for key, row in rows.items():
        moment = _hour_moment(str(key), tz)
        # kept while the interval reaches into the window: an hour of older data starts at :30 in a half-hour time zone
        if moment is None or (first is not None and moment + timedelta(hours=1) <= first) or not isinstance(row, list) or len(row) not in (3, 5):
            continue
        segments = row[3] if len(row) == 5 and isinstance(row[3], (list, dict)) else None
        if isinstance(segments, dict):   # 1.1.0: a compacted hour keeps its time in minute bins
            segments = _compacted(segments)
        elif segments is not None:
            segments = [[float(x[0]), float(x[1]), int(x[2])] for x in segments]
        events = [float(t) for t in row[4]] if len(row) == 5 and isinstance(row[4], list) else None if len(row) == 5 and isinstance(segments, dict) else []
        kept[str(key)] = [float(row[0]), float(row[1]), int(row[2]), segments, events]
    return kept


def _hour_start(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def _next_midnight(moment: datetime, tz: Any) -> datetime:
    """The next local midnight after ``moment`` (UTC), where the local day statistics turn over."""
    local = moment.astimezone(tz) if tz is not None else moment
    return _utc(datetime.combine(local.date() + timedelta(days=1), time(), tzinfo=tz if tz is not None else timezone.utc))


def _credit(days: dict[str, list[Any]], hours: dict[str, list[Any]], start: datetime, end: datetime, above: bool, tz: Any = None) -> None:
    """Credit the observed interval [start, end) to its UTC hours and local days, split exactly at every hour and local
    midnight; each hour also keeps the stretch itself (joined to the previous one when it continues it in the same state)."""
    start, end = _utc(start), _utc(end)
    while start < end:
        hour = _hour_start(start)
        step_end = min(end, hour + timedelta(hours=1), _next_midnight(start, tz))
        minutes = (step_end - start).total_seconds() / 60.0
        drow = days.setdefault((start.astimezone(tz) if tz is not None else start).date().isoformat(), [0.0, 0.0, 0, 0])
        hrow = hours.setdefault(hour.strftime("%Y-%m-%dT%HZ"), [0.0, 0.0, 0, [], []])
        drow[1] += minutes; hrow[1] += minutes
        if above:
            drow[0] += minutes; hrow[0] += minutes
        a, b, segments = (start - hour).total_seconds(), (step_end - hour).total_seconds(), hrow[3]
        if isinstance(segments, dict):
            _bin(segments, a, b, above)
            if segments.get("s") is not None:
                _span(segments["s"], a, b, b - a)
            if above and segments.get("a") is not None:
                _span(segments["a"], a, b, b - a)
        elif segments is not None:
            if segments and segments[-1][2] == int(above) and abs(segments[-1][1] - a) < 1e-6:
                segments[-1][1] = b
            else:
                segments.append([a, b, int(above)])
            if len(segments) > MAX_SEGMENTS:
                _compact(hrow)
        start = step_end


def _bin(bins: dict[str, list[Any]], a: float, b: float, above: bool, events: int = 0) -> None:
    """Add the stretch [a, b) seconds of an hour (and ``events`` exceedances at ``a``) to its minute bins
    [minute, observed s, above s, exceedances]."""
    rows = {row[0]: row for row in bins["m"]}
    while True:
        minute = min(int(a // 60), 59)
        row = rows.get(minute)
        if row is None:
            row = rows[minute] = [minute, 0.0, 0.0, 0]
            bins["m"] = sorted([*bins["m"], row])
        end = min(b, (minute + 1) * 60.0)
        row[1] += max(end - a, 0.0)
        row[2] += max(end - a, 0.0) if above else 0.0
        row[3] += events
        events, a = 0, end
        if a >= b:
            return


def _compacted(stored: dict[str, Any]) -> dict[str, Any]:
    """A compacted hour as read back: minute bins, and – stored since this build – the observed spans [from s, to s,
    observed s], the spans above the target [from s, to s, above s] and the exact exceedance times. Bins stored without
    them stay bins only."""
    out: dict[str, Any] = {"m": [[int(x[0]), float(x[1]), float(x[2]), int(x[3])] for x in stored.get("m") or []]}
    for part in ("s", "a"):
        if isinstance(stored.get(part), list):
            out[part] = [[float(x[0]), float(x[1]), float(x[2])] for x in stored[part]]
    if isinstance(stored.get("e"), list):
        out["e"] = [float(t) for t in stored["e"]]
    return out


def _span(spans: list[list[float]], a: float, b: float, seen: float) -> None:
    """Add observed time to the spans of a compacted hour; a span continues the previous one without a gap. Beyond
    ``MAX_SEGMENTS`` the two spans with the shortest gap are joined (their observed seconds stay exact)."""
    if spans and abs(spans[-1][1] - a) < 1e-6:
        spans[-1][1], spans[-1][2] = b, spans[-1][2] + seen
    else:
        spans.append([a, b, seen])
    if len(spans) > MAX_SEGMENTS:
        i = min(range(len(spans) - 1), key=lambda k: spans[k + 1][0] - spans[k][1])
        spans[i:i + 2] = [[spans[i][0], spans[i + 1][1], spans[i][2] + spans[i + 1][2]]]


def _seen(spans: list[list[float]], lo: float, hi: float) -> float:
    """Observed seconds of the spans within [lo, hi); inside a joined span spread evenly over it."""
    return sum(max(0.0, min(b, hi) - max(a, lo)) * (seen / (b - a)) for a, b, seen in spans if b > a)


def _within(spans: list[list[float]], lo: float, hi: float) -> float:
    """Seconds of the spans that surely lie within [lo, hi): all of an unjoined span's overlap; of a joined span only
    what cannot lie outside the range (time of it before ``lo`` is never moved into the range)."""
    return sum(max(0.0, seen - (max(a, lo) - a) - (b - min(b, hi))) for a, b, seen in spans if b > lo and a < hi)


def _compact(hrow: list[Any]) -> None:
    """A flapping hour: its stretches go into at most 60 minute bins and bounded lists of observed spans and spans above
    the target, its exceedance times stay exact up to ``MAX_EVENTS`` (bounded, the time kept)."""
    bins: dict[str, Any] = {"m": [], "s": [], "a": []}
    for a, b, up in hrow[3]:
        _bin(bins, a, b, bool(up))
        _span(bins["s"], a, b, b - a)
        if up:
            _span(bins["a"], a, b, b - a)
    for t in hrow[4] or []:
        _bin(bins, t, t, False, 1)
    complete = hrow[4] is not None and len(hrow[4]) == hrow[2] and len(hrow[4]) <= MAX_EVENTS
    bins["e"] = [float(t) for t in hrow[4]] if complete else None
    hrow[3], hrow[4] = bins, None


def _binned(row: list[Any], cut: float) -> tuple[float, float, int]:
    """(above s, observed s, exceedances) of a compacted hour from ``cut`` on. Whole minutes after the cut count fully;
    in the cut minute the observed time and the time above after the cut count by their spans. Without spans above the
    target (stored before) only the time above that cannot lie before the cut counts. Exceedances count by their exact
    times when all of them are kept; otherwise – and for bins stored without spans – only whole minutes count."""
    bins, spans, exact, ups = row[3]["m"], row[3].get("s"), row[3].get("e"), row[3].get("a")
    whole = [x for x in bins if x[0] * 60.0 >= cut]
    above, observed, events = sum(x[2] for x in whole), sum(x[1] for x in whole), sum(x[3] for x in whole)
    if spans is None:
        return above, observed, events
    lo = (cut // 60.0) * 60.0
    split = next((x for x in bins if x[0] * 60.0 == lo), None) if lo < cut else None
    rest = _seen(spans, cut, lo + 60.0) if split is not None else 0.0
    if rest > 0:
        observed += rest
        part = _within(ups, cut, lo + 60.0) if ups is not None else split[2] - _seen(spans, lo, cut)
        above += min(max(part, 0.0), rest)
    if exact is not None and len(exact) >= row[2]:
        events = sum(1 for t in exact if t >= cut)
    return above, observed, events


def exposure_step(state: dict[str, Any], now: datetime, above: bool | None) -> dict[str, Any]:
    """Count the time above the protection target and the separate exceedances (in place, compact and bounded).

    ``above`` is None for a sample without a usable surface value. The time between two valid samples close to each other
    (``MAX_GAP_S``) is observed time and credited, unrounded, to the state of the earlier one and to the hours and days it
    falls in; an invalid sample, an outage or a longer pause (restart) is no observed time – a long pause counts as a gap.
    An exceedance is counted when the state turns from below to above; an outage of the value in between continues the
    same exceedance when it returns in time. Hours run on UTC (a clock change neither drops nor doubles an hour), days on
    the local calendar."""
    tz, now_utc = now.tzinfo, _utc(now)
    last, last_valid = _when(state.get("last")), _when(state.get("last_valid"))
    first_day = (now - timedelta(days=KEEP_DAYS - 1)).date().isoformat()
    days, hours = _rows(state.get("days"), 4, first_day), _hours(state.get("hours"), now_utc - timedelta(hours=KEEP_HOURS), tz)
    dt = (now_utc - _utc(last)).total_seconds() if last is not None else None
    if dt is not None and dt > MAX_GAP_S:
        days.setdefault(now.date().isoformat(), [0.0, 0.0, 0, 0])[3] += 1
        state["since"] = None
    elif dt is not None and dt > 0 and above is not None and state.get("above") is not None:
        _credit(days, hours, last, now, bool(state.get("above")), tz)
    drow = days.setdefault(now.date().isoformat(), [0.0, 0.0, 0, 0])
    hrow = hours.setdefault(now_utc.strftime("%Y-%m-%dT%HZ"), [0.0, 0.0, 0, [], []])
    if above is not None:
        recent = last_valid is not None and 0 <= (now_utc - _utc(last_valid)).total_seconds() <= MAX_GAP_S
        if above and not (recent and state.get("above_valid")):
            drow[2] += 1; hrow[2] += 1
            offset = (now_utc - _hour_start(now_utc)).total_seconds()
            if isinstance(hrow[3], dict):
                _bin(hrow[3], offset, offset, False, 1)
                if isinstance(hrow[3].get("e"), list) and len(hrow[3]["e"]) < MAX_EVENTS:
                    hrow[3]["e"].append(offset)
            else:
                hrow[4].append(offset)
            state["since"] = now.isoformat()
        elif not above:
            state["since"] = None
        state["last_valid"], state["above_valid"] = now.isoformat(), above
    state["above"], state["last"] = above, now.isoformat()
    state["days"] = {k: v for k, v in days.items() if k >= first_day}
    state["hours"] = hours
    return state


def _last_24h(hours: dict[str, list[Any]], now: datetime) -> tuple[float, float, int]:
    """(above min, observed min, exceedances) in the rolling 24 hours of elapsed time: the first hour is cut at the
    window's real start."""
    start = _utc(now) - timedelta(hours=KEEP_HOURS)
    above = observed = 0.0
    events = 0
    for key, row in hours.items():
        hour = _hour_moment(str(key), now.tzinfo)
        if hour is None:
            continue
        cut = (start - hour).total_seconds()
        if cut >= 3600:
            continue
        if cut <= 0:
            above, observed, events = above + row[0], observed + row[1], events + row[2]
        elif isinstance(row[3], dict):   # a compacted hour
            part_above, part_observed, part_events = _binned(row, cut)
            above, observed, events = above + part_above / 60.0, observed + part_observed / 60.0, events + part_events
        elif row[3] is not None:
            for a, b, up in row[3]:
                part = max(0.0, b - max(a, cut)) / 60.0
                observed += part
                above += part if up else 0.0
            events += sum(1 for t in row[4] if t >= cut)
        else:   # a row stored without its stretches: its share of the window; complete exceedance times stay exact
            share = 1.0 - cut / 3600.0
            above, observed = above + row[0] * share, observed + row[1] * share
            events += sum(1 for t in row[4] if t >= cut) if row[4] and len(row[4]) >= row[2] else round(row[2] * share)
    return above, observed, events


def exposure_summary(state: dict[str, Any], now: datetime) -> dict[str, Any]:
    """The last 24 hours and the trend over the 14 days kept: time above the target, exceedances, coverage, trend.

    Minutes are rounded only here. ``observed_24h_min`` / ``observed_14d_min`` of 0 mean no measured history (not "0
    minutes above the target"). The trend compares the share of the observed time above the target in the last 7 days
    with the 7 before – only with at least a day of observation in each half, else ``insufficient_history``."""
    above_24h, observed_24h, events_24h = _last_24h(_hours(state.get("hours"), None, now.tzinfo), now)
    days = _rows(state.get("days"), 4, (now - timedelta(days=KEEP_DAYS - 1)).date().isoformat())
    recent_from = (now - timedelta(days=6)).date().isoformat()
    recent = [v for k, v in days.items() if k >= recent_from]
    older = [v for k, v in days.items() if k < recent_from]
    share = lambda rows: sum(r[0] for r in rows) / sum(r[1] for r in rows) if sum(r[1] for r in rows) >= 1440 else None
    a, b = share(recent), share(older)
    trend = "insufficient_history" if a is None or b is None else "rising" if a - b > 0.05 else "falling" if b - a > 0.05 else "steady"
    rows = list(days.values())
    return {
        "above_24h_min": round(above_24h), "observed_24h_min": round(observed_24h), "events_24h": events_24h,
        "above_14d_min": round(sum(r[0] for r in rows)), "observed_14d_min": round(sum(r[1] for r in rows)), "events_14d": sum(r[2] for r in rows),
        "days_above_14d": sum(1 for r in rows if r[0] >= 60), "gaps_14d": sum(r[3] for r in rows),
        "coverage_14d": round(min(1.0, sum(r[1] for r in rows) / (KEEP_DAYS * 1440)), 2), "trend": trend, "above_since": state.get("since"),
    }


def cold_points_step(state: dict[str, Any], now: datetime, points: list[dict[str, Any]], temp_c: float | None, outdoor_c: float | None,
                     reported: dict[str, Any] | None = None) -> list[str]:
    """Repeatedly remarkably cold measuring points (temperature factor below 0.70 for half an hour on at least 3 days).

    The temperature factor (T_surface − T_out) / (T_room − T_out) is only judged at a clear indoor/outdoor difference.
    ``reported`` holds the time each sensor last reported (Home Assistant's ``last_reported``): reading the same report
    again is the same sample, a newly reported value – also an identical one – is a fresh sample at its own time. Without
    it every call is a sample. A cold spell needs valid cold samples close to each other (``COLD_STEP_S``); a gap, an
    invalid or a warm sample ends it, so isolated cold readings never count. A day counts with 30 minutes of such a spell
    on that day. Returns the entities that may point to a thermal bridge."""
    first_day, seen = (now - timedelta(days=KEEP_DAYS - 1)).date().isoformat(), set()
    judged = temp_c is not None and outdoor_c is not None and temp_c - outdoor_c >= MIN_INDOOR_OUTDOOR_K
    for point in points:
        entity = str(point["entity"]); seen.add(entity)
        row = state.setdefault(entity, {"cold_since": None, "days": []})
        value = point.get("temperature_c")
        frsi = (value - outdoor_c) / (temp_c - outdoor_c) if judged and value is not None else None
        stamp = (reported or {}).get(entity)
        if stamp is None or row.get("sample") != str(stamp):   # a fresh sample (the same report read again is not)
            at = _when(stamp) or now
            day, midnight = at.date().isoformat(), at.replace(hour=0, minute=0, second=0, microsecond=0)
            last, since = _when(row.get("last")), _when(row.get("cold_since"))
            if frsi is not None and frsi < FRSI_LIMIT:
                if since is None or last is None or not 0 < (at - last).total_seconds() <= COLD_STEP_S:
                    row["cold_since"] = at.isoformat()   # a new spell – a gap or an invalid sample ended the old one
                elif (at - max(since, midnight)).total_seconds() >= COLD_MIN_S and day not in row["days"]:
                    row["days"].append(day)
            else:
                row["cold_since"] = None
            row["last"], row["sample"] = at.isoformat(), None if stamp is None else str(stamp)
        row["days"] = [d for d in row["days"] if d >= first_day]
        point["temperature_factor"] = None if frsi is None else round(frsi, 2)
        point["cold_days_14d"] = len(row["days"])
    for entity in [k for k in state if k not in seen]:
        del state[entity]
    return sorted(e for e, row in state.items() if len(row["days"]) >= BRIDGE_DAYS)


AIRING_ACTIONS = frozenset({"ventilate", "continue_ventilating", "open_fully", "ventilate_indirectly", "ventilate_for_cooling", "monitor_open"})


REFERENCE_KINDS = frozenset({"outdoor", "neighbour", "reference"})
AIRING_PATHS = frozenset({"window", "fan", "connection"})


CLOSE_HOLDS = {"temperature_limit": "temperature_limit", "goals_reached": "goals_reached", "goals_held": "goals_reached", "summer_warming": "summer_warming"}


HOLD_CAUSES = {"air_quality": "outdoor_blocked", "reference_humid": "outdoor_humid"}


def _hold(action: str, reason: str, close_kind: str, *, cause: Any = None) -> str | None:
    """Why the final action does not dry the wall by airing (None: it does, or nothing holds it).

    ``cause``: the branch that really chose "Do not ventilate" (the room's ``hold_cause``); without it the hint stays neutral."""
    if action == "close":
        return CLOSE_HOLDS.get(close_kind) or ("too_dry" if reason == ROOM_TOO_DRY_CLOSE_REASON else "closing")
    if action == "do_not_ventilate":
        return HOLD_CAUSES.get(str(cause))
    return {"wait": "wait", "ventilate_later": "house_wait", "check_sensor": "check_sensor"}.get(action, "no_demand")


def advice(info: dict[str, Any], *, action: Any, reason: Any, room_ah: float | None, reference_ah: float | None, dehumidifier: bool,
           close_kind: Any = None, cause: Any = None, reference: str = "reference", path: str = "window") -> dict[str, Any]:
    """An advice that fits the cause and the final action of the room – never a device action.

    ``action`` is the room's final, house-aligned action code (``close_kind``: the released close cause of the room,
    ``cause``: the room's ``hold_cause`` behind "Do not ventilate", ``reference``: origin of the reference air used, ``path``: how
    the room is aired – window, exhaust fan or a connected room). Airing out is advised only when that action airs and the
    reference air is drier; otherwise the wall risk stays visible with what holds the airing back and the remedy for the
    cause: a possible thermal bridge or a very cold surface first (check the spot / temper moderately), else dehumidify."""
    surface, target, action = info.get("surface_rh"), info.get("target_rh"), str(action or "unknown")
    if surface is None:
        return {"code": "unknown", "action": action, "hold": None, "reason": "no_surface_value", "extra": []}
    condensation = bool(info.get("condensation"))
    above = info.get("above_target")   # the unrounded value against the target, as the exposure history counts it
    if not (surface >= PROTECTION_RH if above is None else above) and not condensation:
        return {"code": "ok", "action": action, "hold": None, "reason": "below_target", "extra": [], "target_rh": target}
    drier = room_ah is not None and reference_ah is not None and room_ah - reference_ah >= 0.5
    airing = action in AIRING_ACTIONS
    cold = info.get("surface_temperature_c")
    frsi = min((p["temperature_factor"] for p in info.get("points") or [] if p.get("temperature_factor") is not None), default=None)
    remedies = ["check_cold_spot"] if info.get("thermal_bridge_entities") else []
    if (cold is not None and cold < 12.0) or (frsi is not None and frsi < FRSI_LIMIT):
        remedies.append("warm")
    if airing and drier:
        code, hold = "air_out", None
    else:
        remedies.append("dehumidify")
        code, hold = remedies.pop(0), "no_benefit" if airing else _hold(
            action, str(reason or ""), str(close_kind or ""), cause=cause)
    return {"code": code, "action": action, "hold": hold, "reason": "condensation" if condensation else "above_target", "extra": remedies,
            "target_rh": target, "airing_blocked": bool(drier and not airing), "dehumidifier_configured": bool(dehumidifier),
            "reference": reference if reference in REFERENCE_KINDS else "reference", "path": path if path in AIRING_PATHS else "window"}


def used_mould(room: Any) -> tuple[Any, float | None, str]:
    """Level, surface humidity and source of the mould result really used; a room without it keeps its own figures."""
    if not isinstance(room, dict):
        return None, None, "unknown"
    info = room.get("mould_protection")
    if isinstance(info, dict):
        value, source = info.get("surface_rh"), info.get("source") or "unknown"
        level = info.get("mould_level")
    else:
        value, source, level = room.get("surface_rh"), room.get("surface_rh_source") or "internal_estimate", room.get("mould_level")
    try:
        number = float(value) if value is not None and not isinstance(value, bool) else None
    except (TypeError, ValueError):
        number = None
    return level, number if number is not None and isfinite(number) else None, str(source)


def diagnostic_summary(info: Any) -> dict[str, Any]:
    """The mould protection result as diagnostics carry it – the value, level and source really used, no entity ids."""
    if not isinstance(info, dict):
        return {"source": "unknown", "surface_rh": None, "mould_level": None, "data_quality": "unknown"}
    fallback = info.get("fallback") if isinstance(info.get("fallback"), dict) else {}
    exposure = info.get("exposure") if isinstance(info.get("exposure"), dict) else {}
    return {
        "source": info.get("source") or "unknown", "surface_rh": info.get("surface_rh"), "mould_level": info.get("mould_level"),
        "data_quality": info.get("data_quality") or "unknown", "surface_temperature_c": info.get("surface_temperature_c"),
        "surface_temperature_kind": info.get("surface_temperature_kind"), "target_rh": info.get("target_rh"),
        "target_kind": info.get("target_kind"), "condensation": info.get("condensation"),
        "fallback": fallback.get("reason"), "fallback_issue": fallback.get("issue"),
        "wall_points": len(info.get("points") or []), "valid_wall_points": sum(1 for p in info.get("points") or [] if p.get("temperature_c") is not None),
        "observed_24h_min": exposure.get("observed_24h_min"), "above_24h_min": exposure.get("above_24h_min"),
        "thermal_bridge_hint": bool(info.get("thermal_bridge_hint")), "advice": (info.get("advice") or {}).get("code"),
    }


def compact_summary(info: Any) -> dict[str, Any] | None:
    """The smallest mould record for the compact diagnostics history: source, value, risk level and a fallback reason.
    Takes the published result or its diagnostics summary; nothing for a room without one."""
    if not isinstance(info, dict):
        return None
    fallback = info.get("fallback")
    return {"source": info.get("source") or "unknown", "surface_rh": info.get("surface_rh"), "mould_level": info.get("mould_level"),
            "fallback": fallback.get("reason") if isinstance(fallback, dict) else fallback}
