"""Measured 7-day retention (D7) of an active installation, kept as minimal local evidence.

Activity is a diagnostics record of the running integration (an analysis
cycle); an upload or a dashboard visit is none. The evidence holds the start of
the measuring cohort and the first activity inside the D7 window (168 to under
192 hours after that start). No activity seen is no proof of absence: only a
recorded unload of the integration before the window and its next activity
after it show that FreshAirIQ did not run in the window. Otherwise an expired
window without activity stays unknown (``insufficient_observation``).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

RETENTION_CONTRACT_VERSION = 2
D7_WINDOW_START = timedelta(hours=168)
D7_WINDOW_END = timedelta(hours=192)
NEW_INSTALLATION_WINDOW = timedelta(hours=24)


def _instant(value: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except (TypeError, ValueError, OverflowError):
        return None
    if moment is None or moment.tzinfo is None:
        return None
    return moment.astimezone(timezone.utc)


def _utc(now: datetime) -> datetime:
    return (now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def advance_retention(evidence: Any, *, now: datetime, identity_created_at: Any = None, fresh: bool = False) -> dict[str, Any] | None:
    """Evidence after one activity at ``now``; ``None`` when nothing changes (nothing to write).

    A new installation (identity created within the last 24 hours, or no
    identity and no earlier history: ``fresh``) measures from its creation; an
    existing installation starts a new cohort with this activity.
    """
    current = _utc(now)
    rows = dict(evidence) if isinstance(evidence, Mapping) else {}
    start = _instant(rows.get("cohort_started_at"))
    if start is None:
        created = _instant(identity_created_at)
        new = fresh or (created is not None and timedelta(0) <= current - created < NEW_INSTALLATION_WINDOW)
        begin = created if new and created is not None and created <= current else current
        return {"contract_version": RETENTION_CONTRACT_VERSION, "cohort_kind": "new_installation" if new else "existing_installation",
                "cohort_started_at": begin.isoformat()}
    if rows.get("d7_activity_at") or rows.get("d7_absence"):
        return None
    stopped = _instant(rows.pop("stopped_at", None))
    if D7_WINDOW_START <= current - start < D7_WINDOW_END:
        return {**rows, "d7_activity_at": current.isoformat()}
    if stopped is None:
        return None
    if current - start >= D7_WINDOW_END and stopped <= start + D7_WINDOW_START:
        # unloaded before the window and running again only after it: FreshAirIQ did not run in the window
        rows["d7_absence"] = {"stopped_at": stopped.isoformat(), "resumed_at": current.isoformat()}
    return rows


def note_retention_stop(evidence: Any, *, now: datetime) -> dict[str, Any] | None:
    """Evidence after an unload of the integration at ``now`` (kept only before an undecided window)."""
    rows = dict(evidence) if isinstance(evidence, Mapping) else {}
    start = _instant(rows.get("cohort_started_at"))
    if start is None or rows.get("d7_activity_at") or rows.get("d7_absence") or not _utc(now) - start < D7_WINDOW_START:
        return None
    return {**rows, "stopped_at": _utc(now).isoformat()}


def _overlaps(begin: datetime, end: datetime, ranges: Any) -> bool:
    for span in ranges or ():
        low, high = _instant(span.get("from")) if isinstance(span, Mapping) else None, _instant(span.get("until")) if isinstance(span, Mapping) else None
        if low is not None and high is not None and low < end and begin < high:
            return True
    return False


def retention_contract(evidence: Any, *, now: datetime, excluded: Any = ()) -> dict[str, Any]:
    """The ``retention_7d`` contract (version 2).

    ``not_measured``, ``not_measurable_yet``, ``in_window``, ``retained``
    (activity in the window), ``not_retained`` (shown absence for the whole
    window) or ``insufficient_observation`` (no reliable basis: the window
    expired without activity seen, or lay in a period without consent given in
    ``excluded``); only the last two but one are observations.
    """
    rows = evidence if isinstance(evidence, Mapping) else {}
    start = _instant(rows.get("cohort_started_at"))
    if start is None:
        return {"contract_version": RETENTION_CONTRACT_VERSION, "eligible": False, "observed": False,
                "observation_complete": False, "status": "not_measured"}
    elapsed = _utc(now) - start
    begin, end = start + D7_WINDOW_START, start + D7_WINDOW_END
    out: dict[str, Any] = {
        "contract_version": RETENTION_CONTRACT_VERSION,
        "cohort_kind": rows.get("cohort_kind") if rows.get("cohort_kind") in ("new_installation", "existing_installation") else "existing_installation",
        "cohort_started_at": start.isoformat(),
        "window_start_at": begin.isoformat(),
        "window_end_at": end.isoformat(),
        "eligible": True,
    }
    activity = _instant(rows.get("d7_activity_at"))
    absence = rows.get("d7_absence") if isinstance(rows.get("d7_absence"), Mapping) else {}
    stopped, resumed = _instant(absence.get("stopped_at")), _instant(absence.get("resumed_at"))
    unconsented = _overlaps(begin, end, excluded)
    if activity is not None and begin <= activity < end and not _overlaps(activity, activity + timedelta(microseconds=1), excluded):
        out.update(observed=True, observation_complete=True, retained=True, status="retained")
    elif stopped is not None and resumed is not None and stopped <= begin and resumed >= end and not unconsented:
        out.update(observed=True, observation_complete=True, retained=False, status="not_retained", observation_basis="unloaded_through_window")
    elif activity is None and not unconsented and elapsed < D7_WINDOW_END:
        out.update(observed=False, observation_complete=False, status="in_window" if elapsed >= D7_WINDOW_START else "not_measurable_yet")
    else:
        out.update(observed=False, observation_complete=False, status="insufficient_observation",
                   reason="no_consent" if unconsented else "no_observation_basis")
    return out
