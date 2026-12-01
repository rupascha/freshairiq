"""FreshAirIQ final recommendation consolidation and invariant checks.

This module intentionally adds no new intelligence. It is the final guard between
the layered intelligence pipeline and Home Assistant/UI output.
"""
from __future__ import annotations

from math import isfinite
from typing import Any

from .close_wording import airing_running, benefit_close, close_instruction, fan_only, goal_close, keep_instruction, protective_close
from .model import CO2_PLATEAU_CLOSE_KIND, min_return_volume_factor


_KINDS = {"okay", "sensor", "ventilate", "wait", "prepare", "pollen_wait", "continue", "close"}
_STATUS_BY_KIND = {
    "okay": "okay",
    "sensor": "sensor_error",
    "ventilate": "ventilate",
    "wait": "wait",
    "prepare": "wait",
    "pollen_wait": "pollen_warning",
    "continue": "ventilation_running",
    "close": "close_windows",
}

_SEVERITY_BY_KIND = {
    "okay": "neutral",
    "sensor": "danger",
    "ventilate": "good",
    "wait": "neutral",
    "prepare": "attention",
    "pollen_wait": "warning",
    "continue": "good",
    "close": "warning",
}


def _f(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
        return out if isfinite(out) else default
    except (TypeError, ValueError):
        return default


def _unique_text(values: Any, limit: int = 6) -> list[str]:
    out: list[str] = []
    if not isinstance(values, (list, tuple)):
        return out
    for value in values:
        text = str(value or "").strip()
        if text and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def aggregate_close_gate_ready(rooms: list[dict[str, Any]]) -> bool:
    """Return whether every targeted active room has released the close gate."""
    return bool(rooms) and all(bool(room.get("close_decision_ready", False)) for room in rooms)


def _reachable_open_non_humidity_goal(room: dict[str, Any]) -> bool:
    """Return whether a room still has a useful non-humidity goal right now.

    Aggregate house/floor efficiency is moisture-based. A low moisture return is
    therefore only a soft close reason and must not terminate a session while
    CO2 or thermal comfort can still benefit from the same ventilation action.
    """
    state = room.get("goal_state") if isinstance(room.get("goal_state"), dict) else {}
    if bool(state.get("hard_close")):
        return False
    for goal in state.get("goals") or []:
        if not isinstance(goal, dict) or goal.get("id") == "humidity":
            continue
        if bool(goal.get("active")) and not bool(goal.get("reached")) and bool(goal.get("achievable_now")):
            return True
    return False


def _elapsed_min(room: dict[str, Any]) -> float | None:
    """Session age of an active room; ``None`` when unknown (never blocks)."""
    raw = room.get("session_elapsed_min")
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value == value and abs(value) != float("inf") else None


SELF_STARTED_PLAN_MIN = 10.0


def session_target_min(previous_data: Any, options: dict[str, Any]) -> float | None:
    """Planned airing duration shown when the window was opened (clamped).

    A window opened while other windows are already aired joins that airing: its
    planned time is what is left of it, so every window ends at the same moment.
    """
    if not isinstance(previous_data, dict):
        return None
    rooms = previous_data.get("rooms")
    rows = rooms.values() if isinstance(rooms, dict) else rooms if isinstance(rooms, list) else []
    running = any(airing_running(r) and r.get("calculation_enabled", True) and not fan_only(r) for r in rows)
    try:
        low = float(options.get("min_duration_min", 3.0))
        high = float(options.get("max_duration_min", 20.0))
    except (TypeError, ValueError):
        return None
    # The running airing is already over (or unknown): the new window gets the
    # duration that is shown for a fresh airing.
    keys = ("remaining_duration_min", "recommended_duration_min") if running else ("recommended_duration_min",)
    for key in keys:
        try:
            value = float(previous_data.get(key))
        except (TypeError, ValueError):
            continue
        if value == value and value > 0:
            return round(min(max(value, low), max(high, low)), 1)
    # 0.26.5.3 (GitHub #15): a window opened without a FreshAirIQ duration used
    # to have no plan and was closed at the earliest legal moment, every time –
    # in a small room the absolute 5-minute threshold is never reached. It now
    # gets a default plan; moisture coming in, a humidity plateau and the
    # protection limits still end it earlier.
    return round(min(max(SELF_STARTED_PLAN_MIN, low), max(high, low)), 1)


def _timed(rooms: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rooms whose airing has a planned time – a running exhaust fan has none."""
    return [room for room in rooms if not fan_only(room)]


def moisture_coming_in(rooms: list[dict[str, Any]], net_next5_ml: float | None, close_delta: float) -> bool:
    """Same rule as the room model: no net drying, or no room's reference air drier any more.

    Despite the name this covers both reasons of the room model (``air_no_longer_helps``):
    moisture really coming in, and reference air only marginally drier (``close_delta``).
    """
    deltas = []
    for room in rooms:
        try:
            deltas.append(float(room.get("delta_g_m3")))
        except (TypeError, ValueError):
            continue
    if deltas:
        # 0.26.7.0 (F11, case B): a net 5-minute change of zero while the reference air is still clearly drier is an
        # internal moisture load in balance with the airing – no reason to close; the air itself decides.
        return all(value <= float(close_delta) for value in deltas)
    return net_next5_ml is not None and float(net_next5_ml) <= 0


def planned_target_min(rooms: list[dict[str, Any]]) -> float | None:
    """Planned duration of the earliest opened window of a running ventilation."""
    best: tuple[float, float] | None = None
    for room in _timed(rooms):
        elapsed = _elapsed_min(room)
        try:
            target = float(room.get("session_target_min"))
        except (TypeError, ValueError):
            continue
        if elapsed is not None and target == target and (best is None or elapsed > best[0]):
            best = (elapsed, target)
    return best[1] if best else None


def opening_phase_protected(rooms: list[dict[str, Any]], target_min: float | None) -> bool:
    """True while the planned airing time of this ventilation has not passed yet.

    0.26.4.10 (support case: "alle Fenster geöffnet – sofort schließen, obwohl die
    15-Minuten-Prognose noch viel Potenzial zeigt"): within the planned duration a
    close may only be recommended when moisture would come in, never merely
    because the next five minutes of one room look small.
    """
    try:
        target = float(target_min) if target_min is not None else None
    except (TypeError, ValueError):
        target = None
    if target is None or target != target or target <= 0:
        return False
    elapsed = [value for value in (_elapsed_min(room) for room in _timed(rooms)) if value is not None]
    return bool(elapsed) and max(elapsed) < target


def _younger_window_unreleased(rooms: list[dict[str, Any]], min_duration_min: float | None, net_next5_ml: float | None) -> bool:
    """F04 (0.26.5.5, GitHub #23): a window opened later has not had its minimum time yet.

    Another room's own close or every room saying "Close" must not end it early – only its
    own released close or real protection (moisture coming into that room, or no net drying
    of the whole group) may. Rooms without a known age never block.
    """
    if min_duration_min is None or (net_next5_ml is not None and float(net_next5_ml) <= 0):
        return False
    for room in _timed(rooms):
        elapsed = _elapsed_min(room)
        if elapsed is None or elapsed >= float(min_duration_min) or bool((room.get("goal_state") or {}).get("hard_close")):
            continue
        try:
            moisture_in = float(room.get("delta_g_m3")) < 0
        except (TypeError, ValueError):
            moisture_in = False
        if not moisture_in:
            return True
    return False


def aggregate_close_allowed(
    rooms: list[dict[str, Any]],
    *,
    low_return: bool,
    thermal_bad: bool,
    min_duration_min: float | None = None,
    target_min: float | None = None,
    net_next5_ml: float | None = None,
    close_delta: float = 0.4,
) -> bool:
    """Allow an aggregate close only after every affected room released its gate.

    Hard/thermal protection and unanimous room-close decisions remain dominant.
    Moisture low-return alone is suppressed while another configured goal is
    still open and achievable in any participating room.

    0.26.4.7 (support exports): a single room never closes before the configured
    minimum airing time, but the floor/house aggregate did. Opening one window
    after another therefore flipped the advice between "weiterlüften" and
    "schließen" every 10 seconds, one minute after the first window was opened.
    The aggregate now honours the same minimum duration for every participating
    room (protection limits and unanimous room decisions still close at once).
    """
    if not aggregate_close_gate_ready(rooms):
        return False
    if _younger_window_unreleased(rooms, min_duration_min, net_next5_ml):
        return False
    if any(bool((room.get("goal_state") or {}).get("hard_close")) for room in rooms):
        return True
    # 0.26.4.10: before the planned airing time has passed only moisture coming in
    # may end it – not even every room's own (small) close check, which is
    # exactly what the aggregate is there to overrule. Afterwards (or with
    # moisture coming in) the usual rules below apply, incl. minimum duration.
    if opening_phase_protected(rooms, target_min) and not moisture_coming_in(rooms, net_next5_ml, close_delta):
        return False
    if all(str(room.get("action")) == "Close" for room in rooms):
        return True
    elapsed = [_elapsed_min(room) for room in rooms]
    if min_duration_min is not None and any(
        value is not None and value < float(min_duration_min) for value in elapsed
    ):
        return False
    # 0.26.7.0 (F11): like the room model, neither a small combined return nor heat loss ends a floor/house airing
    # while the reference air still dries – only air that no longer helps (case C) does.
    if not moisture_coming_in(rooms, net_next5_ml, close_delta):
        return False
    if thermal_bad:
        return True
    if low_return and any(_reachable_open_non_humidity_goal(room) for room in rooms):
        return False
    return bool(low_return)


# F01 (2026-10-16): once the final house decision has told the user to close
# the same open rooms, a combined 5-minute return that merely wobbles around the
# threshold must not flip the published decision back to "continue" on every
# 30-second cycle (Continue -> Close -> Continue telegram floods). Re-blocking
# the close needs a clearly higher return. Hard closes are never affected.
AGGREGATE_CONTINUE_HYSTERESIS = 1.25


def stabilise_recommendation(
    recommendation: dict[str, Any],
    rooms: dict[str, dict[str, Any]],
    options: dict[str, Any],
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply final consistency and real-time safety invariants.

    ``previous`` is the last *final* recommendation of the running coordinator
    (``kind`` and ``room_keys``); it is ``None`` after a (re)start.
    """
    out = dict(recommendation or {})
    checks: list[str] = []

    valid_keys = {
        str(k) for k, room in rooms.items()
        if room.get("calculation_enabled", True) and room.get("data_quality") == "ok"
    }
    configured_keys = {str(k) for k in rooms}
    requested = [str(x) for x in (out.get("room_keys") or [])]
    filtered = [k for k in requested if k in configured_keys]
    if filtered != requested:
        checks.append("stale_room_keys_removed")
    out["room_keys"] = filtered

    calculated = [r for r in rooms.values() if r.get("calculation_enabled", True)]
    valid = [r for r in calculated if r.get("data_quality") == "ok"]
    active = [r for r in valid if airing_running(r)]  # not a room in its final measurement after closing
    closing = [r for r in active if (r.get("close_recommended") or str(r.get("action")) == "Close")
               and (not r.get("moisture_source_active") or protective_close(r))]  # R01: the limit closes beside a source
    max_duration = _f(options.get("max_duration_min"), 20.0)
    tolerated_long_open = [
        r for r in active
        if not r.get("moisture_source_active")
        and not bool(r.get("opening_state_explicit"))
        and not fan_only(r)  # 0.26.4.10: a long-running fan is no tilted window
        # F11: only a room that itself says Close – a room that still dries keeps "continue" at any time
        and (bool(r.get("close_recommended")) or str(r.get("action")) == "Close")
        and not protective_close(r)  # R09: a released temperature limit is never tolerated as a long opening
        and _f(r.get("session_elapsed_min")) >= max_duration + 10.0
        and _f(r.get("temperature_change_c")) > -1.5
        and _f(r.get("delta_g_m3")) >= -0.2
        and _f(r.get("forecast_5_min_temperature_change_c", r.get("temp_next_5_min_c"))) > -0.6
    ]
    tolerated_keys = {str(r.get("key")) for r in tolerated_long_open}
    closing = [r for r in closing if str(r.get("key")) not in tolerated_keys]
    # 0.26.5.4 (support case): a running exhaust fan alone is no window session
    # of the house; otherwise it blocked the close of a tolerated long opening
    # and turned it into "continue" for every active room.
    effective_active = [r for r in active if str(r.get("key")) not in tolerated_keys and not fan_only(r)]

    original_kind = str(out.get("kind") or "okay")
    kind = original_kind
    if kind not in _KINDS:
        kind = "okay"
        checks.append("unknown_kind_normalised")

    (kind,) = _active_session_invariant(
        active=active, checks=checks, closing=closing, effective_active=effective_active, kind=kind,
        options=options, out=out, previous=previous, tolerated_long_open=tolerated_long_open,
    )

    kind = _comfort_cooling_invariant(active=active, checks=checks, kind=kind, out=out)

    return _finalise_consolidated(
        active=active, calculated=calculated, checks=checks, kind=kind, options=options,
        original_kind=original_kind, out=out, rooms=rooms, valid=valid, valid_keys=valid_keys,
    )


def _comfort_cooling_invariant(*, active: list[dict[str, Any]], checks: list[str], kind: str, out: dict[str, Any]) -> str:
    """0.26.5.3 (community): a room still cooling towards its comfort target is not closed by the house.

    The room model already confirmed that no moisture comes in; the house-wide
    and floor aggregates or the live coach know nothing of the room's
    temperature goal. Hard protection limits still close.
    """
    if kind != "close" or any(bool((r.get("goal_state") or {}).get("hard_close")) for r in active):
        return kind
    keys = [str(k) for k in (out.get("room_keys") or [])] or [str(r.get("key")) for r in active]
    cooling = [r for r in active if r.get("comfort_cooling_active") and str(r.get("key")) in keys]
    if not cooling:
        return kind
    cooling_keys = {str(r.get("key")) for r in cooling}
    rest = [r for r in active if str(r.get("key")) in keys and str(r.get("key")) not in cooling_keys]
    checks.append("comfort_cooling_keeps_rooms_open")
    if rest:
        out["room_keys"] = [str(r.get("key")) for r in rest]
        out["instruction"] = f"{close_instruction(rest)} · {keep_instruction(cooling, None)}"
        return kind
    out["room_keys"] = sorted(cooling_keys)
    out["title"] = "Abkühlen auf die Zieltemperatur"
    out["instruction"] = keep_instruction(cooling, None)
    out["summary"] = "Die Außenluft ist deutlich kühler und bringt keine Feuchte herein; der Raum liegt noch über seiner Komfort-Zieltemperatur."
    out["duration_min"] = None
    return "continue"


def _active_session_invariant(
    *,
    active: Any, checks: Any, closing: Any, effective_active: Any, kind: Any, options: Any, out: Any,
    previous: Any, tolerated_long_open: Any,
) -> Any:
    """An already running ventilation session (or moisture source) stays the authoritative action."""
    # Final real-time invariant: an already open ventilation session must never
    # be turned into a future wait/prepare/okay action by a later prediction layer.
    source_running = [r for r in active if r.get("moisture_source_active") and _f(r.get("delta_g_m3")) > _f(options.get("close_delta"), 0.4)
                      and not protective_close(r)]  # R01: a source room whose temperature limit is released closes
    # 0.26.5.5 (audit F03): a source room never hides the close of another room; both are kept
    # (close the others, keep the source rooms open). ``closing`` holds no source room.
    if source_running and not closing:
        kind = "continue"
        out["room_keys"] = [str(r.get("key")) for r in source_running if r.get("key") is not None]
        labels = ", ".join(dict.fromkeys(str(r.get("moisture_source_label") or "Feuchtequelle") for r in source_running))
        out["title"] = f"{labels} erkannt"
        out["instruction"] = "Wirksame Lüftung weiterführen"
        out["summary"] = "Während die interne Feuchte- und Wärmequelle aktiv ist, hat die trocknere Außen-/Referenzluft Vorrang vor einer normalen Schließempfehlung."
        out["duration_min"] = None
        checks.append("active_moisture_source_overrides_close")
    elif closing:
        # v0.20.5.0: active moisture sources outrank closing, while a very
        # long, thermally stable opening is treated as a probable tilt/dauer-open
        # state instead of pinning the dashboard on "close" indefinitely.
        # Hotfix 0.19.1.1: room-level marginal thresholds must not cause a
        # premature whole-house close when the selected open rooms still have a
        # meaningful combined 5-minute drying return.  This is a final
        # consistency guard only; hard max-duration and poor thermal-efficiency
        # closes remain authoritative.
        profile = str(options.get("operating_profile", "comfort"))
        min_return = _f(options.get("min_return_next_5_min_ml"), 25.0) * min_return_volume_factor(
            sum(max(_f(r.get("volume_m3")), 0.0) for r in closing)
        )
        max_temp_loss = _f(options.get("max_temp_loss_next_5_min_c"), 0.6)
        min_efficiency = _f(options.get("min_efficiency_ml_per_01c"), 8.0)
        if profile == "dehumidify":
            min_return *= 0.60
            max_temp_loss *= 1.50
            min_efficiency *= 0.60
        elif profile == "summer_cooling":
            min_return *= 0.50

        combined_next5 = sum(
            max(_f(r.get("forecast_5_min_moisture_effect_ml", r.get("moisture_effect_next_5_min_ml"))), 0.0)
            for r in closing
        )
        # 0.26.7.0 (F11): no maximum duration – time never makes a close "hard"
        hard_closing = [
            r for r in closing
            # R09 (0.26.7.2): the user's released temperature limit is a protective close the aggregate keeps;
            # IQ2 (0.26.7.1): so is a close on reliably reached goals – a still drier air is no reason against it – and
            # the room's confirmed close on an exhausted benefit; GitHub #31: per room, the close of a CO2-only airing
            # whose CO2 hardly falls any more
            if protective_close(r) or goal_close(r) or benefit_close(r) or (r.get("close_recommended") and r.get("close_kind") == CO2_PLATEAU_CLOSE_KIND) or (
                profile != "summer_cooling"
                and _f(r.get("forecast_5_min_temperature_change_c", r.get("temp_next_5_min_c"))) <= -max_temp_loss
                and _f(r.get("efficiency_ml_per_01c"), 999.0) < min_efficiency
            )
        ]

        previous_kind = str((previous or {}).get("kind") or "") if isinstance(previous, dict) else ""
        previous_keys = {str(k) for k in ((previous or {}).get("room_keys") or [])} if isinstance(previous, dict) else set()
        closing_keys = {str(r.get("key")) for r in closing if r.get("key") is not None}
        close_already_published = previous_kind == "close" and bool(closing_keys) and closing_keys <= previous_keys
        block_threshold = min_return * (AGGREGATE_CONTINUE_HYSTERESIS if close_already_published else 1.0)
        if close_already_published and min_return <= combined_next5 < block_threshold and not hard_closing:
            checks.append("aggregate_close_hysteresis_held")
        if combined_next5 >= block_threshold and not hard_closing:
            kind = "continue"
            out["room_keys"] = [str(r.get("key")) for r in active if r.get("key") is not None]
            out["title"] = "Lüftung läuft"
            out["instruction"] = "Lüftung weiterführen"
            out["summary"] = "Der gemeinsame kurzfristige Feuchteertrag ist noch relevant; FreshAirIQ wartet mit der Schließempfehlung."
            out["duration_min"] = max(_f(out.get("duration_min"), 1.0), 1.0)
            checks.append("premature_aggregate_close_blocked")
        else:
            selected_closing = hard_closing if combined_next5 >= min_return and hard_closing else closing
            kind = "close"
            out["room_keys"] = [str(r.get("key")) for r in selected_closing if r.get("key") is not None]
            out["title"] = "Jetzt schließen"
            out["instruction"] = close_instruction(selected_closing, "Fenster der genannten Räume")
            out["summary"] = "Die laufende Lüftung hat ihren sinnvollen Endpunkt erreicht."
            checks.append("hard_close_subset_selected" if selected_closing is hard_closing else "close_state_authoritative")
            if source_running:
                out["instruction"] = f"{out['instruction']} · {keep_instruction(source_running, None)}"
                out["moisture_source_kept_open"] = [str(r.get("key")) for r in source_running if r.get("key") is not None]
                checks.append("moisture_source_kept_open_beside_close")
    elif tolerated_long_open and not effective_active:
        kind = "okay"
        out["status"] = "passive_open_monitor"
        out["room_keys"] = [str(r.get("key")) for r in tolerated_long_open if r.get("key") is not None]
        out["title"] = "Daueröffnung wird beobachtet"
        out["instruction"] = "Fenster kann vorerst gekippt/offen bleiben"
        out["summary"] = "FreshAirIQ vermutet eine bewusste Dauer- oder Kippöffnung. Solange Temperatur und Feuchtebilanz stabil bleiben, verdrängt die Schließaufforderung keine wichtigeren Empfehlungen."
        out["duration_min"] = None
        checks.append("long_open_monitor_mode")
    elif effective_active and kind == "close":
        # Hotfix 0.17.0.5 central invariant: downstream intelligence layers may
        # refine *when* to close, but only for rooms whose two-report / 15-min
        # gate has been released by the room model. A close targeting multiple
        # active rooms is allowed only when every targeted room is ready.
        target_keys = {str(k) for k in out.get("room_keys", [])}
        targeted_active = [
            r for r in effective_active
            if not target_keys or str(r.get("key")) in target_keys
        ]
        close_gate_ready = bool(targeted_active) and all(
            bool(r.get("close_decision_ready", False)) for r in targeted_active
        )
        if not close_gate_ready:
            kind = "continue"
            out["room_keys"] = [str(r.get("key")) for r in active if r.get("key") is not None]
            out["title"] = "Lüftung läuft"
            out["instruction"] = "Lüftung weiter beobachten"
            out["summary"] = "Die Schließentscheidung wartet noch auf die erforderliche Mess- oder Modellfreigabe."
            # Pipeline consistency: when a downstream close is rejected, remove
            # close-only live-coach presentation data as well. Otherwise a final
            # `continue` could still carry `live_coach_state=close` or 0 min.
            if str(out.get("live_coach_state") or "") == "close":
                out["live_coach_state"] = "awaiting_measurements"
                out["live_coach_reason"] = out["summary"]
                out["live_coach_remaining_min"] = None
                checks.append("stale_live_coach_close_cleared")
            if out.get("duration_min") in (0, 0.0):
                out["duration_min"] = None
                checks.append("blocked_close_duration_cleared")
            checks.append("unreleased_close_blocked")
        else:
            checks.append("released_downstream_close_allowed")
    elif effective_active and kind not in {"continue", "sensor"}:
        kind = "continue"
        out["room_keys"] = [str(r.get("key")) for r in effective_active if r.get("key") is not None]
        out["title"] = "Lüftung läuft"
        out["instruction"] = "Lüftung weiter beobachten"
        out["summary"] = "Eine reale Lüftung läuft; Zukunftsplanung ist bis zum Abschluss nachgeordnet."
        checks.append("active_session_authoritative")
    return (kind,)


def _finalise_consolidated(
    *,
    active: Any, calculated: Any, checks: Any, kind: Any, options: Any, original_kind: Any, out: Any,
    rooms: Any, valid: Any, valid_keys: Any,
) -> Any:
    """Sensor fallback, numeric defaults, close/selection consistency and the consolidation markers."""
    if calculated and not valid:
        kind = "sensor"
        out["room_keys"] = []
        out["title"] = "Sensordaten prüfen"
        out["instruction"] = "Mindestens einen gültigen Raumdatensatz wiederherstellen"
        out["summary"] = "FreshAirIQ kann ohne gültige Raumdaten keine belastbare Empfehlung berechnen."
        checks.append("no_valid_room_guard")

    out["kind"] = kind
    # Preserve established status subtypes (e.g. moisture_gain) unless this
    # final gate actually changed the action kind.
    if "long_open_monitor_mode" in checks:
        out["status"] = "passive_open_monitor"
    elif kind != original_kind or not out.get("status"):
        out["status"] = _STATUS_BY_KIND.get(kind, "okay")
    if kind != original_kind:
        # Keep UI emphasis aligned with the final action after a guard changed
        # the kind (e.g. rejected close -> continue).
        out["severity"] = _SEVERITY_BY_KIND.get(kind, "neutral")
        checks.append("severity_aligned_with_final_kind")

    # Numeric output normalisation prevents NaN/inf from leaking into HA state
    # attributes or JavaScript rendering.
    numeric_defaults = {
        "duration_min": None,
        "estimated_removed_ml": 0.0,
        "expected_temperature_change_c": 0.0,
        "estimated_reheat_cost": 0.0,
        "forecast_confidence": 0.0,
    }
    for key, default in numeric_defaults.items():
        value = out.get(key)
        if value is None and default is None:
            continue
        clean = _f(value, default or 0.0)
        if value is not None:
            try:
                raw = float(value)
                if not isfinite(raw):
                    checks.append(f"{key}_nonfinite_normalised")
            except (TypeError, ValueError):
                checks.append(f"{key}_invalid_normalised")
        out[key] = clean

    if kind == "close":
        # Hotfix 0.17.0.6: a final close decision is an immediate action.
        # The ventilation minimum duration applies only while ventilation is
        # still recommended and must never turn 0 min / "close now" back
        # into additional ventilation time.
        if out.get("duration_min") not in (None, 0, 0.0):
            checks.append("close_duration_forced_zero")
        out["duration_min"] = 0.0
    elif out.get("duration_min") is not None:
        configured_low = max(_f(options.get("min_duration_min"), 3.0), 1.0)
        high = max(_f(options.get("max_duration_min"), 30.0), configured_low)
        # Hotfix 0.17.0.7: the configured minimum is a start guard for a new
        # ventilation recommendation. During an already active session,
        # duration_min is a *remaining* time and must be allowed to count down
        # below that minimum (for example 0.5 min instead of being inflated
        # back to 3 min). A true close decision is still handled above as 0.0.
        low = 0.0 if (kind == "continue" and active) else configured_low
        original = _f(out.get("duration_min"), low)
        bounded = min(max(original, low), high)
        if abs(bounded-original) > 1e-9:
            checks.append("duration_bounded")
        if kind == "continue" and active and original < configured_low:
            checks.append("active_remaining_duration_preserved")
        out["duration_min"] = round(bounded, 1)

    out["estimated_removed_ml"] = max(round(_f(out.get("estimated_removed_ml"))), 0)
    out["estimated_reheat_cost"] = round(max(_f(out.get("estimated_reheat_cost")), 0.0), 4)
    out["forecast_confidence"] = round(min(max(_f(out.get("forecast_confidence")), 0.0), 100.0))
    out["expected_temperature_change_c"] = round(_f(out.get("expected_temperature_change_c")), 2)
    out["reasons"] = _unique_text(out.get("reasons"), 6)

    # Clean selected option if its referenced room set became invalid.
    if kind in {"ventilate", "continue", "close", "prepare"} and not out["room_keys"] and valid_keys:
        checks.append("action_without_room_reference")

    selected_rooms = [rooms[k] for k in out.get("room_keys", []) if k in rooms]
    selected_floors = {str(r.get("floor") or "") for r in selected_rooms}
    if len(selected_rooms) == 1:
        out["recommendation_scope"] = "room"
    elif len(selected_rooms) > 1 and len(selected_floors) == 1:
        floor = next(iter(selected_floors))
        floor_label = {"ground_floor":"Erdgeschoss","ground floor":"Erdgeschoss","Ground Floor":"Erdgeschoss","upper_floor":"Obergeschoss","upper floor":"Obergeschoss","Upper Floor":"Obergeschoss","basement":"Kellergeschoss","base_floor":"Kellergeschoss","base floor":"Kellergeschoss","Basement":"Kellergeschoss","attic":"Dachgeschoss","Attic":"Dachgeschoss"}.get(floor, floor or "Stockwerk")
        out["recommendation_scope"] = "floor"
        out["recommendation_floor"] = floor
        out["recommendation_floor_label"] = floor_label
        if kind == "ventilate":
            out["title"] = f"{floor_label} lüften"
        elif kind == "continue":
            out["title"] = f"{floor_label}-Lüftung läuft"
    elif len(selected_rooms) > 1:
        out["recommendation_scope"] = "house"

    out["consolidation_engine"] = "v1"
    out["consolidation_checks"] = checks
    out["consolidated"] = True
    return out
