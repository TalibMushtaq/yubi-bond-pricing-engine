"""Behavior tests for business-day calendars and date adjustments."""

from __future__ import annotations

from datetime import date

import pytest

from bondengine.calendar import (
    BusinessDayCalendar,
    ExplicitHolidayCalendar,
    WeekendCalendar,
    adjust_date,
)
from bondengine.errors import UnsupportedConventionError
from bondengine.models import BDC


def test_weekend_calendar_classifies_weekdays_and_weekends() -> None:
    """Saturday and Sunday are non-business days; weekdays are business days."""
    calendar = WeekendCalendar()

    assert calendar.is_business_day(date(2024, 9, 6))
    assert not calendar.is_business_day(date(2024, 9, 7))
    assert not calendar.is_business_day(date(2024, 9, 8))
    assert calendar.is_business_day(date(2024, 9, 9))


def test_weekend_calendar_satisfies_protocol() -> None:
    """The concrete calendar implements the pluggable protocol."""
    assert isinstance(WeekendCalendar(), BusinessDayCalendar)


def test_explicit_holiday_calendar_excludes_holidays_and_weekends() -> None:
    """Explicit holidays are removed on top of the weekend rule."""
    holiday = date(2024, 9, 9)
    calendar = ExplicitHolidayCalendar({holiday})

    assert calendar.holidays == frozenset({holiday})
    assert not calendar.is_business_day(holiday)
    assert not calendar.is_business_day(date(2024, 9, 7))
    assert calendar.is_business_day(date(2024, 9, 10))
    assert isinstance(calendar, WeekendCalendar)


@pytest.mark.parametrize(
    ("day", "convention", "expected"),
    [
        (date(2024, 8, 31), BDC.UNADJUSTED, date(2024, 8, 31)),
        (date(2024, 8, 31), BDC.FOLLOWING, date(2024, 9, 2)),
        (date(2024, 8, 31), BDC.MODIFIED_FOLLOWING, date(2024, 8, 30)),
        (date(2024, 8, 31), BDC.PRECEDING, date(2024, 8, 30)),
        (date(2024, 9, 1), BDC.FOLLOWING, date(2024, 9, 2)),
        (date(2024, 9, 1), BDC.MODIFIED_FOLLOWING, date(2024, 9, 2)),
        (date(2024, 9, 1), BDC.PRECEDING, date(2024, 8, 30)),
        (date(2024, 9, 2), BDC.UNADJUSTED, date(2024, 9, 2)),
    ],
)
def test_adjust_date_on_a_weekend(
    day: date,
    convention: BDC,
    expected: date,
) -> None:
    """Following, preceding and modified-following move around a weekend."""
    assert adjust_date(day, convention, WeekendCalendar()) == expected


def test_following_skips_explicit_holiday() -> None:
    """An explicit holiday is skipped by the business-day search."""
    calendar = ExplicitHolidayCalendar({date(2024, 9, 2)})

    assert adjust_date(date(2024, 8, 31), BDC.FOLLOWING, calendar) == date(2024, 9, 3)
    assert adjust_date(date(2024, 8, 31), BDC.MODIFIED_FOLLOWING, calendar) == date(
        2024, 8, 30
    )
    assert adjust_date(date(2024, 9, 1), BDC.PRECEDING, calendar) == date(2024, 8, 30)


def test_modified_following_stays_in_month_when_possible() -> None:
    """A mid-month holiday does not trigger the month-end rollback."""
    calendar = ExplicitHolidayCalendar({date(2024, 9, 16)})

    assert adjust_date(date(2024, 9, 15), BDC.FOLLOWING, calendar) == date(2024, 9, 17)
    assert adjust_date(date(2024, 9, 15), BDC.MODIFIED_FOLLOWING, calendar) == date(
        2024, 9, 17
    )


@pytest.mark.parametrize("convention", list(BDC))
def test_adjusting_a_business_day_is_an_identity(convention: BDC) -> None:
    """Every convention leaves an existing business day unchanged."""
    day = date(2024, 9, 3)
    assert adjust_date(day, convention, WeekendCalendar()) == day


def test_unknown_convention_raises_typed_error() -> None:
    """Unknown business-day conventions do not silently fall through."""
    with pytest.raises(UnsupportedConventionError):
        adjust_date(date(2024, 9, 2), "NOT_A_CONVENTION", WeekendCalendar())
