"""Regression and property tests for the SEBI ACT/ACT coupon-year rule."""

from __future__ import annotations

from calendar import isleap, monthrange
from datetime import date, timedelta
from decimal import Decimal, localcontext

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from bondengine.daycount import year_fraction
from bondengine.errors import UnsupportedConventionError
from bondengine.models import DayCount

PRECISION = 40
SEBI = DayCount.ACT_ACT_SEBI

START = date(1900, 1, 1)
END = date(2100, 12, 31)
LEAP_DAY_ANCHORS = [
    date(year, 2, 29) for year in range(1900, 2101) if isleap(year)
]


def anniversary(anchor: date, k: int) -> date:
    """Independent anchor + k years with month-end clamping."""
    year = anchor.year + k
    day = min(anchor.day, monthrange(year, anchor.month)[1])
    return date(year, anchor.month, day)


def fraction(numerator: int, denominator: int) -> Decimal:
    """Compute an expected fraction at the engine precision."""
    with localcontext() as context:
        context.prec = PRECISION
        return Decimal(numerator) / Decimal(denominator)


def contains_leap_day(start: date, end: date) -> bool:
    """Return True when 29 February lies in [start, end)."""
    for year in range(start.year, end.year + 1):
        if isleap(year):
            leap_day = date(year, 2, 29)
            if start <= leap_day < end:
                return True
    return False


def coupon_year_days(anchor: date, k: int) -> int:
    """Return the actual length of coupon year k."""
    return (anniversary(anchor, k + 1) - anniversary(anchor, k)).days


def test_sebi_2016_example_uses_366_for_both_halves() -> None:
    """The circular's 2016 example is 182/366 plus 184/366, summing to one."""
    anchor = date(2016, 1, 1)
    first_half = year_fraction(
        date(2016, 1, 1), date(2016, 7, 1), SEBI, anchor=anchor
    )
    second_half = year_fraction(
        date(2016, 7, 1), date(2017, 1, 1), SEBI, anchor=anchor
    )

    assert first_half == fraction(182, 366)
    assert second_half == fraction(184, 366)
    with localcontext() as context:
        context.prec = PRECISION
        assert first_half + second_half == Decimal("1")


def test_annual_coupon_year_denominators_from_2021_anchor() -> None:
    """A 2021-12-14 anchor puts the leap day in the 2023-24 coupon year."""
    anchor = date(2021, 12, 14)
    expected_denominators = [365, 365, 366, 365]

    actual = [coupon_year_days(anchor, k) for k in range(len(expected_denominators))]

    assert actual == expected_denominators
    for k, denominator in enumerate(expected_denominators):
        start = anniversary(anchor, k)
        end = anniversary(anchor, k + 1)
        assert (end - start).days == denominator
        assert year_fraction(start, end, SEBI, anchor=anchor) == Decimal("1")


def test_requested_five_year_annual_window_matches_2020_anchor() -> None:
    """SEBI master circular example: issue date 14 Dec 2020, coupons 14 Dec 2021 to 2025."""
    anchor = date(2020, 12, 14)
    expected_denominators = [365, 365, 365, 366, 365]

    actual = [coupon_year_days(anchor, k) for k in range(len(expected_denominators))]

    assert actual == expected_denominators
    for k in range(len(expected_denominators)):
        start = anniversary(anchor, k)
        end = anniversary(anchor, k + 1)
        assert year_fraction(start, end, SEBI, anchor=anchor) == Decimal("1")


def test_quarterly_coupons_in_leap_coupon_year_use_366() -> None:
    """All four quarterly periods of a leap coupon year use denominator 366."""
    anchor = date(2024, 1, 1)
    boundaries = [
        date(2024, 1, 1),
        date(2024, 4, 1),
        date(2024, 7, 1),
        date(2024, 10, 1),
        date(2025, 1, 1),
    ]
    expected_lengths = [91, 91, 92, 92]

    values = [
        year_fraction(start, end, SEBI, anchor=anchor)
        for start, end in zip(boundaries, boundaries[1:], strict=False)
    ]

    assert [
        (end - start).days
        for start, end in zip(boundaries, boundaries[1:], strict=False)
    ] == expected_lengths
    assert values == [fraction(length, 366) for length in expected_lengths]
    with localcontext() as context:
        context.prec = PRECISION
        assert sum(values, Decimal("0")) == Decimal("1")


def test_monthly_coupons_in_leap_coupon_year_use_366() -> None:
    """All twelve monthly periods of a leap coupon year use denominator 366."""
    anchor = date(2024, 1, 1)
    boundaries = [date(2024, month, 1) for month in range(1, 13)] + [
        date(2025, 1, 1)
    ]
    expected_lengths = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

    values = [
        year_fraction(start, end, SEBI, anchor=anchor)
        for start, end in zip(boundaries, boundaries[1:], strict=False)
    ]

    assert [
        (end - start).days
        for start, end in zip(boundaries, boundaries[1:], strict=False)
    ] == expected_lengths
    assert values == [fraction(length, 366) for length in expected_lengths]
    with localcontext() as context:
        context.prec = PRECISION
        assert sum(values, Decimal("0")) == Decimal("1")


def test_period_spanning_two_coupon_years_splits_at_boundary() -> None:
    """A period across a leap/non-leap boundary sums the two denominators."""
    anchor = date(2016, 1, 1)
    actual = year_fraction(
        date(2016, 7, 1), date(2017, 7, 1), SEBI, anchor=anchor
    )
    with localcontext() as context:
        context.prec = PRECISION
        expected = fraction(184, 366) + fraction(181, 365)

    assert actual == expected


def test_accrued_interest_across_29_feb_is_hand_computed() -> None:
    """Sixty days from 1 Jan to 1 Mar 2024 accrue over a 366-day coupon year."""
    anchor = date(2024, 1, 1)
    face = Decimal("100")
    coupon_rate = Decimal("0.08")
    accrual = year_fraction(
        date(2024, 1, 1), date(2024, 3, 1), SEBI, anchor=anchor
    )

    with localcontext() as context:
        context.prec = PRECISION
        accrued = face * coupon_rate * accrual
        # Money policy: multiply first, then use one division by the denominator.
        expected = face * coupon_rate * Decimal(60) / Decimal(366)

    assert accrued == expected


def test_29_feb_anchor_uses_actual_coupon_year_lengths() -> None:
    """A 29 Feb anchor clamps non-leap anniversaries without drift."""
    anchor = date(2020, 2, 29)

    assert year_fraction(anchor, date(2021, 2, 28), SEBI, anchor=anchor) == Decimal("1")

    with localcontext() as context:
        context.prec = PRECISION
        expected_to_2024 = Decimal(3) + fraction(365, 366)
    assert (
        year_fraction(anchor, date(2024, 2, 28), SEBI, anchor=anchor)
        == expected_to_2024
    )

    assert (
        year_fraction(
            date(2024, 2, 29), date(2025, 2, 28), SEBI, anchor=anchor
        )
        == Decimal("1")
    )


def test_anchor_1_march_2023_uses_366_for_the_coupon_year_containing_leap_day() -> None:
    """A 1 Mar 2023 anchor reaches the leap day before its first anniversary."""
    anchor = date(2023, 3, 1)

    assert year_fraction(
        anchor, date(2024, 2, 29), SEBI, anchor=anchor
    ) == fraction(365, 366)
    assert year_fraction(anchor, date(2024, 3, 1), SEBI, anchor=anchor) == Decimal("1")


@pytest.mark.parametrize(
    ("anchor", "k", "expected_days"),
    [
        (date(2020, 2, 29), 0, 365),
        (date(2020, 2, 29), 1, 365),
        (date(2020, 2, 29), 2, 365),
        (date(2020, 2, 29), 3, 366),
        (date(2024, 2, 29), 0, 365),
        (date(2024, 2, 29), 1, 365),
        (date(2024, 2, 29), 2, 365),
        (date(2024, 2, 29), 3, 366),
        (date(2023, 2, 28), 0, 365),
        (date(2023, 2, 28), 1, 366),
    ],
)
def test_coupon_year_boundaries_around_29_feb(
    anchor: date,
    k: int,
    expected_days: int,
) -> None:
    """Coupon years that begin or end on 29 Feb have the expected length."""
    start = anniversary(anchor, k)
    end = anniversary(anchor, k + 1)

    assert (end - start).days == expected_days
    assert year_fraction(start, end, SEBI, anchor=anchor) == Decimal("1")


@pytest.mark.parametrize(
    ("year", "expected_days"),
    [(1900, 365), (2000, 366), (2100, 365)],
)
def test_century_year_coupon_denominators(year: int, expected_days: int) -> None:
    """1900 and 2100 are non-leap; 2000 is a leap century year."""
    anchor = date(year, 1, 1)
    end = anniversary(anchor, 1)

    assert (end - anchor).days == expected_days
    assert year_fraction(anchor, end, SEBI, anchor=anchor) == Decimal("1")


def test_missing_anchor_raises() -> None:
    """SEBI cannot know the coupon year without the issue anchor."""
    with pytest.raises(UnsupportedConventionError, match="anchor"):
        year_fraction(date(2024, 1, 1), date(2024, 7, 1), SEBI)
    with pytest.raises(UnsupportedConventionError, match="anchor"):
        year_fraction(date(2024, 1, 1), date(2024, 1, 1), SEBI)


def test_period_before_anchor_raises() -> None:
    """A period cannot start before the coupon-year anchor."""
    with pytest.raises(UnsupportedConventionError, match="before"):
        year_fraction(
            date(2024, 1, 1), date(2024, 7, 1), SEBI, anchor=date(2024, 1, 2)
        )


anchor_strategy = st.one_of(
    st.dates(min_value=START, max_value=END),
    st.sampled_from(LEAP_DAY_ANCHORS),
)


@st.composite
def anchor_and_year_index(draw: st.DrawFn) -> tuple[date, int]:
    """Draw an anchor and a coupon-year index in the supported range."""
    anchor = draw(anchor_strategy)
    max_k = END.year - anchor.year
    k = draw(st.integers(min_value=0, max_value=max_k))
    return anchor, k


@st.composite
def anchor_year_and_period(draw: st.DrawFn) -> tuple[date, date, date, date, date]:
    """Draw an anchor, a coupon year, and a period inside that year."""
    anchor, k = draw(anchor_and_year_index())
    year_start = anniversary(anchor, k)
    year_end = anniversary(anchor, k + 1)
    start = draw(st.dates(min_value=year_start, max_value=year_end))
    end = draw(st.dates(min_value=start, max_value=year_end))
    return anchor, year_start, year_end, start, end


@st.composite
def anchor_start_and_ends(draw: st.DrawFn) -> tuple[date, date, date, date]:
    """Draw an anchor, a start date, and two ordered end dates."""
    anchor = draw(anchor_strategy)
    start = draw(st.dates(min_value=anchor, max_value=END))
    first_end = draw(st.dates(min_value=start, max_value=END))
    second_end = draw(st.dates(min_value=first_end, max_value=END))
    return anchor, start, first_end, second_end


@st.composite
def anchor_year_frequency_and_splits(draw: st.DrawFn) -> tuple[date, list[date]]:
    """Draw an anchor, a coupon year, and non-uniform split dates inside it."""
    anchor, k = draw(anchor_and_year_index())
    frequency = draw(st.sampled_from([1, 2, 4, 12]))
    start = anniversary(anchor, k)
    end = anniversary(anchor, k + 1)
    total_days = (end - start).days

    offsets: list[int]
    if frequency == 1:
        offsets = []
    else:
        offsets = draw(
            st.lists(
                st.integers(min_value=1, max_value=total_days - 1),
                min_size=frequency - 1,
                max_size=frequency - 1,
                unique=True,
            )
        )

    boundaries = [start]
    boundaries.extend(start + timedelta(days=offset) for offset in sorted(offsets))
    boundaries.append(end)
    if frequency > 1:
        gaps = [
            (right - left).days
            for left, right in zip(boundaries, boundaries[1:], strict=False)
        ]
        assume(len(set(gaps)) > 1)
    return anchor, boundaries


@given(anchor_and_year_index())
@settings(max_examples=100, deadline=None)
def test_property_full_coupon_year_is_exactly_one(data: tuple[date, int]) -> None:
    """Every complete coupon year contributes exactly one year."""
    anchor, k = data
    start = anniversary(anchor, k)
    end = anniversary(anchor, k + 1)

    assert year_fraction(start, end, SEBI, anchor=anchor) == Decimal("1")


@given(anchor_year_frequency_and_splits())
@settings(max_examples=100, deadline=None)
def test_property_coupons_in_coupon_year_sum_to_one(
    data: tuple[date, list[date]],
) -> None:
    """Non-uniform coupon periods inside one coupon year sum to one within 1e-35."""
    anchor, boundaries = data

    with localcontext() as context:
        context.prec = PRECISION
        total = sum(
            (
                year_fraction(left, right, SEBI, anchor=anchor)
                for left, right in zip(boundaries, boundaries[1:], strict=False)
            ),
            Decimal("0"),
        )
        difference = abs(total - Decimal("1"))

    assert difference <= Decimal("1e-35")


@given(anchor_year_and_period())
@settings(max_examples=100, deadline=None)
def test_property_period_in_coupon_year_uses_one_denominator(
    data: tuple[date, date, date, date, date],
) -> None:
    """A period inside a coupon year uses that year's single denominator."""
    anchor, year_start, year_end, start, end = data
    denominator = (year_end - year_start).days
    expected = fraction((end - start).days, denominator)

    assert year_fraction(start, end, SEBI, anchor=anchor) == expected


@given(anchor_and_year_index())
@settings(max_examples=100, deadline=None)
def test_property_non_29_feb_anchor_matches_literal_leap_rule(
    data: tuple[date, int],
) -> None:
    """For non-29-Feb anchors, the year length is the literal 365/366 rule."""
    anchor, k = data
    assume(not (anchor.month == 2 and anchor.day == 29))
    start = anniversary(anchor, k)
    end = anniversary(anchor, k + 1)
    expected = 366 if contains_leap_day(start, end) else 365

    assert (end - start).days == expected


@given(anchor_start_and_ends())
@settings(max_examples=100, deadline=None)
def test_property_results_are_non_negative_and_monotonic(
    data: tuple[date, date, date, date],
) -> None:
    """Extending the end date never decreases a non-negative year fraction."""
    anchor, start, first_end, second_end = data
    first = year_fraction(start, first_end, SEBI, anchor=anchor)
    second = year_fraction(start, second_end, SEBI, anchor=anchor)

    assert first >= Decimal("0")
    assert first <= second
