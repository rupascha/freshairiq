"""Automatic diagnostics uploads spread over the whole day (0.26.7.3, was E09: night window 00:30-06:00).

Time base: the local Home Assistant time zone (``dt_util.now()``), as before.
Acceptance limits:
* every upload time lies in [00:00:00, 24:00:00) local time, all 1,440 minutes;
* with 10 000 synthetic installations each 15-minute bucket of the day is used and
  holds at most 130 % of the uniform expectation;
* no single minute holds more than three times the expected 6.9 installations and
  no single second more than 5 (natural collisions remain possible);
* per installation: same time after a restart, one upload per day, a missed time
  is taken up after the restart (the hub's slot assignment spreads such a wave),
  DST days neither skip nor duplicate;
* outage retries run 60 minutes apart, at most two after the first attempt; the hub's Retry-After is honoured.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from custom_components.freshairiq.diagnostic_transport import (
    DAY_SECONDS,
    OUTAGE_MAX_ATTEMPTS,
    OUTAGE_RETRY_SECONDS,
    daily_upload_time,
    deterministic_upload_offset_seconds,
    deterministic_upload_slot,
    effective_reporting_mode,
    last_daily_upload_time,
    next_daily_upload_time,
    retry_after_seconds,
    retry_delay_seconds,
    upload_due,
)
from tests._source import module_source

BERLIN = ZoneInfo("Europe/Berlin")
INSTALLS = [f"faiq-synthetic-{i:05d}" for i in range(10_000)]
ROOT = Path(__file__).resolve().parents[1]


def test_day_constants_cover_all_1440_minutes():
    assert DAY_SECONDS == 1440 * 60
    assert OUTAGE_RETRY_SECONDS == 3600
    assert OUTAGE_MAX_ATTEMPTS == 3  # first attempt and at most two retries


def test_upload_times_cover_the_whole_day_evenly():
    offsets = [deterministic_upload_offset_seconds(i) for i in INSTALLS]
    assert min(offsets) >= 0
    assert max(offsets) < DAY_SECONDS
    buckets = Counter(o // 900 for o in offsets)
    expected = len(INSTALLS) / 96
    assert set(buckets) == set(range(96))  # including both ends of the day
    assert max(buckets.values()) <= expected * 1.3
    minutes = Counter(o // 60 for o in offsets)
    assert max(minutes.values()) <= 3 * len(INSTALLS) / 1440
    seconds = Counter(offsets)
    assert max(seconds.values()) <= 5
    # No shared 03:00 wave: 03:00-03:01 holds about 1/1440 of all installations.
    assert sum(1 for o in offsets if 3 * 3600 <= o < 3 * 3600 + 60) <= 3 * len(INSTALLS) / 1440


def test_slot_is_stable_per_installation_and_minute_view_is_compatible():
    for install in INSTALLS[:50]:
        offset = deterministic_upload_offset_seconds(install)
        assert deterministic_upload_offset_seconds(install) == offset  # e.g. after a restart
        assert deterministic_upload_slot(install) == (offset // 3600, (offset % 3600) // 60)
    # Different installations get different slots; rare natural collisions are allowed.
    assert len({deterministic_upload_offset_seconds(i) for i in INSTALLS[:50]}) >= 48


def _simulate(install: str, start: datetime, hours: int, *, mode: str = "daily", step_s: int = 900,
              online=lambda t: True, last: datetime | None = None):
    """Drive upload_due like telemetry.py: a 15-minute check grid plus the
    exact wake-up at the daily time (next_daily_upload_time); every due check succeeds."""
    uploads: list[datetime] = []
    utc = start.astimezone(timezone.utc)
    end = utc + timedelta(hours=hours)
    checks = {utc + timedelta(seconds=n * step_s) for n in range(hours * 3600 // step_s)}
    cursor = start
    while cursor.astimezone(timezone.utc) < end:
        slot = next_daily_upload_time(cursor, install)
        checks.add(slot.astimezone(timezone.utc))
        cursor = slot + timedelta(seconds=1)
    for point in sorted(c for c in checks if c < end):
        now = point.astimezone(start.tzinfo)
        if not online(now):
            continue
        if upload_due(mode, now, install, last_success_at=last.isoformat() if last else None):
            uploads.append(now)
            last = now
    return uploads


def test_one_upload_per_day_at_the_installation_time():
    for install in INSTALLS[:40]:
        start = datetime(2026, 10, 12, 0, 0, tzinfo=BERLIN)
        uploads = _simulate(install, start, 72, last=daily_upload_time(start - timedelta(days=1), install))
        assert len(uploads) == 3
        assert len({u.date() for u in uploads}) == 3
        for upload in uploads:
            assert upload == daily_upload_time(upload, install)  # exactly at its time


def test_dst_days_neither_skip_nor_duplicate():
    for day, hours in ((datetime(2026, 3, 29, 0, 0, tzinfo=BERLIN), 23), (datetime(2026, 10, 25, 0, 0, tzinfo=BERLIN), 25)):
        for install in INSTALLS[:300]:
            last = daily_upload_time(day - timedelta(days=1), install)
            uploads = _simulate(install, day, hours, last=last)
            assert len(uploads) == 1, (day, install, uploads)


def test_missed_upload_time_is_taken_up_after_the_restart():
    # Home Assistant offline until 07:00 (e.g. after an update).
    restart = datetime(2026, 10, 14, 7, 0, tzinfo=BERLIN)
    due = [i for i in INSTALLS if upload_due("daily", restart, i,
                                             last_success_at=daily_upload_time(restart - timedelta(days=1), i).isoformat())]
    expected = len(INSTALLS) * 7 / 24  # those whose time already passed today
    assert 0.9 * expected <= len(due) <= 1.1 * expected
    install = due[0]
    uploads = _simulate(install, datetime(2026, 10, 14, 0, 0, tzinfo=BERLIN), 48, online=lambda t: t >= restart,
                        last=daily_upload_time(restart - timedelta(days=1), install))
    assert uploads[0] == restart and len(uploads) == 2
    assert uploads[1] == daily_upload_time(restart + timedelta(days=1), install)


def test_many_clients_restarting_together_stay_spread():
    restart = datetime(2026, 10, 14, 2, 0, tzinfo=BERLIN)
    yesterday = {i: daily_upload_time(restart - timedelta(days=1), i).isoformat() for i in INSTALLS}
    due_now = sum(upload_due("daily", restart, i, last_success_at=yesterday[i]) for i in INSTALLS)
    # Only installations whose time already passed today (00:00-02:00) are due; the hub spreads them.
    expected = len(INSTALLS) * 2 / 24
    assert 0.8 * expected <= due_now <= 1.2 * expected
    nxt = Counter(next_daily_upload_time(restart, i).replace(second=0) for i in INSTALLS
                  if not upload_due("daily", restart, i, last_success_at=yesterday[i]))
    assert max(nxt.values()) <= 3 * len(INSTALLS) / 1440


def test_retry_backoff_is_individual_bounded_and_honours_retry_after():
    assert retry_delay_seconds(1) == 300  # unchanged without installation id
    delays = {retry_delay_seconds(1, i) for i in INSTALLS[:200]}
    assert min(delays) >= 300 and max(delays) <= 375
    assert len(delays) > 50
    assert retry_delay_seconds(3, "x") == retry_delay_seconds(3, "x")
    assert retry_delay_seconds(99, "x") <= 6 * 3600 * 1.25
    assert retry_delay_seconds(1, "x", retry_after="1800") == 1800
    assert retry_delay_seconds(1, None, retry_after=60) == 300  # never shorter than backoff
    assert retry_delay_seconds(1, None, retry_after="bad") == 300
    assert retry_delay_seconds(1, None, retry_after=10 ** 9) == 300  # absurd values ignored


def test_outage_retry_is_one_hour_and_retry_after_is_parsed_safely():
    assert retry_after_seconds("1800") == 1800
    assert retry_after_seconds(60) == 60
    assert retry_after_seconds("bad") is None
    assert retry_after_seconds(0) is None
    assert retry_after_seconds(10 ** 9) is None  # absurd values ignored
    install = INSTALLS[3]
    late = datetime(2026, 10, 14, 23, 59, 59, tzinfo=BERLIN)
    assert last_daily_upload_time(late, install) == daily_upload_time(late, install)
    early = datetime(2026, 10, 14, 0, 0, 0, tzinfo=BERLIN)
    assert last_daily_upload_time(early, install) == daily_upload_time(early - timedelta(days=1), install)


def test_weekly_missed_time_is_taken_up_on_the_following_day():
    install = INSTALLS[11]
    history = datetime(2026, 10, 4, 23, 59, tzinfo=BERLIN)  # last weekly upload before the run
    uploads = _simulate(install, datetime(2026, 10, 5, 0, 0, tzinfo=BERLIN), 24 * 21, mode="weekly", last=history)
    assert len(uploads) == 3 and all(u == daily_upload_time(u, install) for u in uploads)
    weekday = uploads[0].weekday()
    offline_night = [u for u in uploads if u.date() == uploads[1].date()][0]
    uploads = _simulate(install, datetime(2026, 10, 5, 0, 0, tzinfo=BERLIN), 24 * 21, mode="weekly", last=history,
                        online=lambda t: t.date() != offline_night.date())
    assert len(uploads) == 3
    assert uploads[1].date() == offline_night.date() + timedelta(days=1)
    assert uploads[2].weekday() == weekday and uploads[2] == daily_upload_time(uploads[2], install)


def test_error_mode_opt_out_and_manual_paths_are_unchanged():
    noon = datetime(2026, 10, 14, 12, 0, tzinfo=BERLIN)
    assert upload_due("errors", noon, INSTALLS[0], problem_fingerprint="a", last_problem_fingerprint="b") is True
    assert effective_reporting_mode({"diagnostics_reporting_mode": "daily"}) == "off"
    assert upload_due("off", daily_upload_time(noon, INSTALLS[0]), INSTALLS[0]) is False
    telemetry = module_source("telemetry")
    # Manual/support sends bypass the cadence (force/manual) exactly as before.
    assert "if not force and not pending and not first_sync_due and not upload_due(" in telemetry
    assert "async_track_point_in_time(self.hass, self._slot_reached, target)" in telemetry
    assert '"next_retry_at": (_utc(now) + timedelta(seconds=OUTAGE_RETRY_SECONDS)).isoformat()' in telemetry
