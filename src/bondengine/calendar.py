"""Business-day calendars and date-adjustment conventions."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Protocol, runtime_checkable

from bondengine.errors import UnsupportedConventionError
from bondengine.models import BDC

__all__ = [
    "BusinessDayCalendar",
    "ExplicitHolidayCalendar",
    "WeekendCalendar",
    "adjust_date",
]


@runtime_checkable
class BusinessDayCalendar(Protocol):
    """Protocol for calendars that can identify business days."""

    def is_business_day(self, day: date) -> bool:
        """Return True when ``day`` is a business day."""
        ...


class WeekendCalendar:
    """Saturday/Sunday weekend calendar with no holidays."""

    def is_business_day(self, day: date) -> bool:
        """Return True Monday through Friday."""
        return day.weekday() < 5


class ExplicitHolidayCalendar(WeekendCalendar):
    """Weekend calendar plus an explicit set of holiday dates."""

    def __init__(self, holidays: Iterable[date]) -> None:
        """Store the holiday dates as an immutable set."""
        self._holidays = frozenset(holidays)

    @property
    def holidays(self) -> frozenset[date]:
        """Return the explicit holidays for tracing and tests."""
        return self._holidays

    def is_business_day(self, day: date) -> bool:
        """Return True only for weekdays that are not explicit holidays."""
        return super().is_business_day(day) and day not in self._holidays


def _coerce_convention(convention: BDC | str) -> BDC:
    """Normalize a business-day convention, raising a typed error otherwise."""
    try:
        return BDC(convention)
    except (TypeError, ValueError) as exc:
        raise UnsupportedConventionError(
            f"unsupported business-day convention: {convention!r}"
        ) from exc


def _following(day: date, calendar: BusinessDayCalendar) -> date:
    """Move forward to the first business day on or after ``day``."""
    adjusted = day
    while not calendar.is_business_day(adjusted):
        adjusted += timedelta(days=1)
    return adjusted


def _preceding(day: date, calendar: BusinessDayCalendar) -> date:
    """Move backward to the first business day on or before ``day``."""
    adjusted = day
    while not calendar.is_business_day(adjusted):
        adjusted -= timedelta(days=1)
    return adjusted


def adjust_date(
    day: date,
    convention: BDC | str,
    calendar: BusinessDayCalendar,
) -> date:
    """Adjust ``day`` to a business day under ``convention``.

    ``MODIFIED_FOLLOWING`` follows forward unless that crosses into the next
    month, in which case it moves backward instead.
    """
    bdc = _coerce_convention(convention)

    if bdc is BDC.UNADJUSTED:
        return day
    if bdc is BDC.FOLLOWING:
        return _following(day, calendar)
    if bdc is BDC.PRECEDING:
        return _preceding(day, calendar)
    if bdc is BDC.MODIFIED_FOLLOWING:
        adjusted = _following(day, calendar)
        if (adjusted.year, adjusted.month) != (day.year, day.month):
            return _preceding(day, calendar)
        return adjusted

    raise UnsupportedConventionError(f"unsupported business-day convention: {bdc!r}")
