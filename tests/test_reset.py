"""Relative reset dates keep the time written in the data across a daylight-saving change."""
from datetime import datetime

from tools.reset import parse_relative_date


def test_today_keeps_the_wall_clock_across_dst() -> None:
    # Reset on 24 October 2026 (summer time), target three days later, after the change on the 25th.
    today = datetime(2026, 10, 24).astimezone()
    now = datetime(2026, 10, 24, 10, 0).astimezone()
    date = parse_relative_date("today+3 09:00", today, now)
    assert (date.day, date.hour, date.minute) == (27, 9, 0)


def test_now_offsets_are_absolute() -> None:
    now = datetime(2026, 11, 8, 12, 0).astimezone()
    today = now.replace(hour=0)
    assert parse_relative_date("now-1h30m", today, now) == now.replace(hour=10, minute=30)
