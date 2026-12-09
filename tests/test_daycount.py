"""Behavior tests for day-count conventions and year fractions."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext

import pytest

from bondengine.daycount import day_count_days, year_fraction
from bondengine.errors import UnsupportedConventionError
from bondengine.models import DayCount

PRECISION = 40
TOLERANCE = Decimal("1e-30")


def expected_fraction(numerator: int, denominator: int) -> Decimal:
    """Compute an expected repeating fraction at the engine precision."""
    with localcontext() as context:
        context.prec = PRECISION
        return Decimal(numerator) / Decimal(denominator)


def assert_decimal_close(actual: Decimal, expected: Decimal) -> None:
    """Compare Decimal results at the engine precision."""
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(actual - expected) <= TOLERANCE


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2024, 1, 31), date(2024, 7, 31), 180),
        (date(2024, 2, 29), date(2024, 8, 31), 180),
        (date(2023, 8, 31), date(2024, 2, 29), 179),
        (date(2024, 2, 28), date(2024, 3, 31), 33),
        (date(2023, 2, 28), date(2023, 3, 31), 30),
        (date(2024, 1, 30), date(2024, 1, 31), 0),
    ],
)
def test_thirty_360_us_days(start: date, end: date, expected: int) -> None:
    """The US convention applies 31st and end-of-February adjustments."""
    assert day_count_days(start, end, DayCount.THIRTY_360_US) == expected


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2024, 1, 31), date(2024, 7, 31), 180),
        (date(2024, 2, 29), date(2024, 8, 31), 181),
        (date(2024, 2, 28), date(2024, 3, 31), 32),
        (date(2024, 1, 30), date(2024, 1, 31), 0),
    ],
)
def test_thirty_e_360_days(start: date, end: date, expected: int) -> None:
    """The European convention caps day 31 at 30 and has no February rule."""
    assert day_count_days(start, end, DayCount.THIRTY_E_360) == expected


def test_thirty_360_variants_differ_on_a_february_month_end() -> None:
    """The US February rule is visible against the European convention."""
    start = date(2024, 2, 29)
    end = date(2024, 8, 31)

    assert day_count_days(start, end, DayCount.THIRTY_360_US) == 180
    assert day_count_days(start, end, DayCount.THIRTY_E_360) == 181


def test_thirty_e_360_does_not_cap_leap_february() -> None:
    """Unlike 30/360 US, 30E/360 has no February adjustment and can exceed 360."""
    start = date(2023, 2, 28)
    end = date(2024, 2, 29)

    assert day_count_days(start, end, DayCount.THIRTY_E_360) == 361
    assert year_fraction(start, end, DayCount.THIRTY_E_360) == expected_fraction(361, 360)


@pytest.mark.parametrize(
    "convention",
    [
        DayCount.ACT_360,
        DayCount.ACT_365F,
        DayCount.ACT_ACT_ICMA,
        DayCount.ACT_ACT_ISDA,
        DayCount.ACT_ACT_SEBI,
    ],
)
def test_actual_conventions_use_calendar_days(convention: DayCount) -> None:
    """Every actual convention uses the same calendar-day numerator."""
    assert day_count_days(date(2024, 2, 28), date(2024, 3, 1), convention) == 2


def test_thirty_360_year_fraction() -> None:
    """A 180-day 30/360 period is exactly half a year."""
    assert year_fraction(date(2024, 1, 31), date(2024, 7, 31), DayCount.THIRTY_360_US) == (
        Decimal("0.5")
    )
    assert year_fraction(date(2024, 1, 31), date(2024, 7, 31), DayCount.THIRTY_E_360) == (
        Decimal("0.5")
    )


def test_act_360_year_fraction() -> None:
    """ACT/360 uses a fixed 360-day denominator."""
    assert year_fraction(
        date(2024, 1, 1), date(2024, 1, 31), DayCount.ACT_360
    ) == expected_fraction(30, 360)


def test_act_365f_year_fraction() -> None:
    """ACT/365F uses a fixed 365-day denominator even in leap years."""
    assert year_fraction(
        date(2024, 2, 1), date(2024, 3, 1), DayCount.ACT_365F
    ) == expected_fraction(29, 365)


def test_act_act_isda_same_leap_year() -> None:
    """ACT/ACT ISDA uses the actual length of the leap year."""
    assert year_fraction(
        date(2024, 2, 28), date(2024, 3, 1), DayCount.ACT_ACT_ISDA
    ) == expected_fraction(2, 366)


def test_act_act_isda_splits_at_year_boundary() -> None:
    """ACT/ACT ISDA splits the numerator between calendar years."""
    actual = year_fraction(date(2023, 12, 31), date(2024, 1, 2), DayCount.ACT_ACT_ISDA)
    with localcontext() as context:
        context.prec = PRECISION
        expected = Decimal(1) / Decimal(365) + Decimal(1) / Decimal(366)

    assert_decimal_close(actual, expected)


def test_act_act_icma_full_reference_period() -> None:
    """A full reference coupon period contributes one coupon period."""
    actual = year_fraction(
        date(2024, 1, 1),
        date(2024, 7, 1),
        DayCount.ACT_ACT_ICMA,
        ref_start=date(2024, 1, 1),
        ref_end=date(2024, 7, 1),
        freq=2,
    )

    assert actual == Decimal("0.5")


def test_act_act_icma_partial_period() -> None:
    """A short period is scaled by the reference period and frequency."""
    actual = year_fraction(
        date(2024, 1, 1),
        date(2024, 4, 1),
        DayCount.ACT_ACT_ICMA,
        ref_start=date(2024, 1, 1),
        ref_end=date(2024, 7, 1),
        freq=2,
    )

    assert actual == Decimal("0.25")


def test_act_act_icma_requires_reference_inputs() -> None:
    """ICMA cannot be computed without a reference period and frequency."""
    with pytest.raises(UnsupportedConventionError, match="ref_start"):
        year_fraction(
            date(2024, 1, 1),
            date(2024, 4, 1),
            DayCount.ACT_ACT_ICMA,
        )


@pytest.mark.parametrize("freq", [0, -1])
def test_act_act_icma_requires_positive_frequency(freq: int) -> None:
    """Frequency must be positive."""
    with pytest.raises(UnsupportedConventionError, match="frequency"):
        year_fraction(
            date(2024, 1, 1),
            date(2024, 4, 1),
            DayCount.ACT_ACT_ICMA,
            ref_start=date(2024, 1, 1),
            ref_end=date(2024, 7, 1),
            freq=freq,
        )


def test_act_act_icma_rejects_reversed_reference_period() -> None:
    """The reference period must have positive length."""
    with pytest.raises(UnsupportedConventionError, match="reference period"):
        year_fraction(
            date(2024, 1, 1),
            date(2024, 4, 1),
            DayCount.ACT_ACT_ICMA,
            ref_start=date(2024, 7, 1),
            ref_end=date(2024, 1, 1),
            freq=2,
        )


def test_act_act_icma_rejects_period_outside_reference() -> None:
    """The calculation period must lie inside the reference period."""
    with pytest.raises(UnsupportedConventionError, match="inside"):
        year_fraction(
            date(2023, 12, 1),
            date(2024, 4, 1),
            DayCount.ACT_ACT_ICMA,
            ref_start=date(2024, 1, 1),
            ref_end=date(2024, 7, 1),
            freq=2,
        )


def test_act_act_sebi_normal_year() -> None:
    """Outside a leap day, ACT/ACT SEBI uses a 365-day denominator."""
    anchor = date(2023, 1, 1)
    assert year_fraction(
        date(2023, 1, 1), date(2023, 7, 1), DayCount.ACT_ACT_SEBI, anchor=anchor
    ) == expected_fraction(181, 365)


def test_act_act_sebi_period_with_leap_day() -> None:
    """A coupon year containing 29 February uses a 366-day denominator."""
    anchor = date(2024, 1, 1)
    assert year_fraction(
        date(2024, 1, 1), date(2024, 7, 1), DayCount.ACT_ACT_SEBI, anchor=anchor
    ) == expected_fraction(182, 366)


def test_act_act_sebi_period_ending_on_leap_day() -> None:
    """The coupon-year denominator applies to a period ending on 29 February."""
    anchor = date(2024, 1, 1)
    assert year_fraction(
        date(2024, 2, 28), date(2024, 2, 29), DayCount.ACT_ACT_SEBI, anchor=anchor
    ) == expected_fraction(1, 366)


def test_act_act_sebi_2016_circular_example() -> None:
    """Both half-year periods of the 2016 example use 366 as denominator."""
    anchor = date(2016, 1, 1)
    first_half = year_fraction(
        date(2016, 1, 1), date(2016, 7, 1), DayCount.ACT_ACT_SEBI, anchor=anchor
    )
    second_half = year_fraction(
        date(2016, 7, 1), date(2017, 1, 1), DayCount.ACT_ACT_SEBI, anchor=anchor
    )

    assert first_half == expected_fraction(182, 366)
    assert second_half == expected_fraction(184, 366)
    assert first_half + second_half == Decimal("1")


def test_public_api_accepts_documented_keyword_names() -> None:
    """The public signatures use the documented d1, d2 and dc names."""
    d1 = date(2024, 1, 1)
    d2 = date(2024, 1, 31)

    assert day_count_days(d1=d1, d2=d2, dc=DayCount.ACT_365F) == 30
    assert year_fraction(d1=d1, d2=d2, dc=DayCount.ACT_365F) == expected_fraction(30, 365)


@pytest.mark.parametrize("convention", list(DayCount))
def test_same_date_has_zero_days_and_zero_fraction(convention: DayCount) -> None:
    """The identity year_fraction(d, d) == 0 holds for every convention."""
    value = date(2024, 2, 29)
    kwargs = {"anchor": value} if convention is DayCount.ACT_ACT_SEBI else {}

    assert day_count_days(value, value, convention) == 0
    assert year_fraction(value, value, convention, **kwargs) == Decimal("0")


@pytest.mark.parametrize("convention", list(DayCount))
def test_reversed_dates_are_rejected(convention: DayCount) -> None:
    """A negative accrual period is a caller error."""
    start = date(2024, 2, 1)
    end = date(2024, 1, 1)

    with pytest.raises(ValueError):
        day_count_days(start, end, convention)
    with pytest.raises(ValueError):
        year_fraction(start, end, convention)


def test_unsupported_convention_raises_typed_error() -> None:
    """Unknown convention names do not silently fall through."""
    with pytest.raises(UnsupportedConventionError):
        day_count_days(date(2024, 1, 1), date(2024, 2, 1), "NOT_A_CONVENTION")
    with pytest.raises(UnsupportedConventionError):
        year_fraction(date(2024, 1, 1), date(2024, 2, 1), "NOT_A_CONVENTION")


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2023, 1, 31), date(2024, 1, 31)),
        (date(2023, 2, 28), date(2024, 2, 29)),
        (date(2023, 3, 31), date(2024, 3, 31)),
        (date(2023, 8, 31), date(2024, 8, 31)),
    ],
)
def test_thirty_360_us_12_month_periods_are_360_days(start: date, end: date) -> None:
    """The US convention never exceeds 360 days over a 12-month period."""
    assert day_count_days(start, end, DayCount.THIRTY_360_US) == 360


@pytest.mark.parametrize("convention", [DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ISDA])
def test_act_conventions_are_additive(convention: DayCount) -> None:
    """Additive actual conventions preserve the sum across a split date."""
    first = date(2023, 12, 15)
    split = date(2024, 2, 29)
    last = date(2024, 5, 15)

    whole = year_fraction(first, last, convention)
    with localcontext() as context:
        context.prec = PRECISION
        split_sum = year_fraction(first, split, convention) + year_fraction(
            split, last, convention
        )

    assert_decimal_close(whole, split_sum)
