"""Trading-day helpers shared by the daily run and backfill."""

from __future__ import annotations

import datetime as dt

from .config import HolidayCalendar


def trading_days_between(
    start: dt.date, end: dt.date, calendar: HolidayCalendar
) -> list[dt.date]:
    """Return trading days in [start, end] inclusive, honoring the calendar."""
    if start > end:
        return []
    days: list[dt.date] = []
    day = start
    one = dt.timedelta(days=1)
    while day <= end:
        if calendar.is_trading_day(day):
            days.append(day)
        day += one
    return days


def last_n_months_start(reference: dt.date, months: int) -> dt.date:
    """Approximate the date ``months`` before ``reference`` (30-day months)."""
    return reference - dt.timedelta(days=months * 30)
