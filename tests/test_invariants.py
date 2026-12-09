"""Hypothesis property tests for the engine invariants."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, localcontext

from dateutil.relativedelta import relativedelta
from hypothesis import given, settings
from hypothesis import strategies as st

from bondengine.calendar import WeekendCalendar
from bondengine.daycount import day_count_days, year_fraction
from bondengine.models import Bond, DayCount
from bondengine.pricing import accrued_interest, price_from_yield
from bondengine.risk import risk_measures
from bondengine.schedule import generate_schedule
from bondengine.yield_solver import yield_from_price

PRECISION = 40
ONE_DAY = timedelta(days=1)
DATES = st.dates(min_value=date(1990, 1, 1), max_value=date(2050, 12, 31))
FREQUENCIES = st.sampled_from([1, 2, 4, 12])
COUPONS = st.decimals(min_value=Decimal("0"), max_value=Decimal("0.25"), places=4)
YIELDS = st.decimals(min_value=Decimal("0.0001"), max_value=Decimal("0.5"), places=6)
DAY_COUNTS = st.sampled_from(list(DayCount))
ZERO_DAY_COUNTS = st.sampled_from(
    [
        DayCount.ACT_360,
        DayCount.ACT_365F,
        DayCount.THIRTY_E_360,
        DayCount.THIRTY_360_US,
        DayCount.ACT_ACT_SEBI,
    ]
)
SETTINGS = settings(max_examples=30, deadline=None, derandomize=True)


def _pow(base: Decimal, exponent: Decimal) -> Decimal:
    """Independent Decimal power helper for closed-form checks."""
    if exponent == exponent.to_integral_value():
        return base ** int(exponent)
    return (exponent * base.ln()).exp()


def _month_gap(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + (end.month - start.month)


@st.composite
def bond_and_settlement(draw: st.DrawFn) -> tuple[Bond, date]:
    """Draw a valid coupon bond and a settlement before maturity."""
    issue = draw(DATES)
    months = draw(st.integers(min_value=1, max_value=360))
    maturity = issue + relativedelta(months=months)
    bond = Bond(
        bond_id="PROP",
        face=Decimal("100"),
        coupon_rate=draw(COUPONS),
        frequency=draw(FREQUENCIES),
        issue_date=issue,
        maturity_date=maturity,
        day_count=draw(DAY_COUNTS),
        end_of_month=draw(st.booleans()),
    )
    settlement = draw(st.dates(min_value=issue, max_value=maturity - ONE_DAY))
    return bond, settlement


@st.composite
def bond_strategy(draw: st.DrawFn) -> Bond:
    """Draw a valid coupon bond for schedule-only properties."""
    issue = draw(DATES)
    months = draw(st.integers(min_value=1, max_value=360))
    return Bond(
        bond_id="PROP",
        face=Decimal("100"),
        coupon_rate=draw(COUPONS),
        frequency=draw(FREQUENCIES),
        issue_date=issue,
        maturity_date=issue + relativedelta(months=months),
        day_count=draw(DAY_COUNTS),
        end_of_month=draw(st.booleans()),
    )


@st.composite
def zero_bond_and_settlement(draw: st.DrawFn) -> tuple[Bond, date]:
    """Draw a valid zero-coupon bond and settlement."""
    issue = draw(DATES)
    months = draw(st.integers(min_value=1, max_value=360))
    maturity = issue + relativedelta(months=months)
    bond = Bond(
        bond_id="ZERO",
        face=Decimal("100"),
        coupon_rate=Decimal("0"),
        frequency=0,
        issue_date=issue,
        maturity_date=maturity,
        day_count=draw(ZERO_DAY_COUNTS),
    )
    settlement = draw(st.dates(min_value=issue, max_value=maturity - ONE_DAY))
    return bond, settlement


@st.composite
def par_bond_and_coupon_date(draw: st.DrawFn) -> tuple[Bond, date, Decimal]:
    """Draw a regular 30E/360 bond priced at par on its first coupon date.

    Day 15 keeps every regular coupon period exactly 1/f under 30E/360,
    avoiding day-of-month clamping artifacts unrelated to the par identity.
    """
    issue = date(2020, 1, 15)
    years = draw(st.integers(min_value=2, max_value=10))
    frequency = draw(FREQUENCIES)
    yield_rate = draw(
        st.decimals(min_value=Decimal("0.0001"), max_value=Decimal("0.2"), places=4)
    )
    bond = Bond(
        bond_id="PAR",
        face=Decimal("100"),
        coupon_rate=yield_rate,
        frequency=frequency,
        issue_date=issue,
        maturity_date=issue + relativedelta(years=years),
        day_count=DayCount.THIRTY_E_360,
    )
    schedule = generate_schedule(bond, WeekendCalendar())
    settlement = schedule[0].accrual_end
    return bond, settlement, yield_rate


@st.composite
def bond_settlement_yield(draw: st.DrawFn) -> tuple[Bond, date, Decimal]:
    """Draw a valid bond, settlement and yield."""
    bond, settlement = draw(bond_and_settlement())
    return bond, settlement, draw(YIELDS)


@SETTINGS
@given(bond_settlement_yield())
def test_round_trip_yield_price(data: tuple[Bond, date, Decimal]) -> None:
    """Invariant 1: yield -> price -> yield is within 1e-10."""
    bond, settlement, yield_rate = data
    price = price_from_yield(bond, settlement, yield_rate)
    solved = yield_from_price(bond, settlement, price.clean_price)
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(solved - yield_rate) <= Decimal("1e-10")


@SETTINGS
@given(bond_and_settlement(), YIELDS)
def test_price_strictly_decreases_with_yield(
    data: tuple[Bond, date],
    yield_rate: Decimal,
) -> None:
    """Invariant 2: price is strictly decreasing in yield."""
    bond, settlement = data
    lower = yield_rate
    upper = min(yield_rate + Decimal("0.001"), Decimal("0.5"))
    if lower == upper:
        lower = upper - Decimal("0.001")

    price_lower = price_from_yield(bond, settlement, lower)
    price_upper = price_from_yield(bond, settlement, upper)

    assert price_lower.dirty_price > price_upper.dirty_price


@SETTINGS
@given(par_bond_and_coupon_date())
def test_par_identity_on_coupon_date(data: tuple[Bond, date, Decimal]) -> None:
    """Invariant 3: coupon equals yield on a coupon date prices at par."""
    bond, settlement, yield_rate = data
    result = price_from_yield(bond, settlement, yield_rate)
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(result.clean_price - Decimal("100")) <= Decimal("1e-20")
        assert result.accrued_interest == Decimal("0")


@SETTINGS
@given(zero_bond_and_settlement(), YIELDS)
def test_zero_coupon_closed_form(
    data: tuple[Bond, date],
    yield_rate: Decimal,
) -> None:
    """Invariant 4: zero-coupon price matches the closed form."""
    bond, settlement = data
    compounding = 1
    time = year_fraction(
        settlement,
        bond.maturity_date,
        bond.day_count,
        anchor=bond.issue_date,
    )
    with localcontext() as context:
        context.prec = PRECISION
        base = Decimal(1) + yield_rate / Decimal(compounding)
        expected = bond.redemption / _pow(base, time * Decimal(compounding))

    result = price_from_yield(bond, settlement, yield_rate, compounding=compounding)
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(result.dirty_price - expected) <= Decimal("1e-20")


@SETTINGS
@given(bond_settlement_yield())
def test_clean_dirty_identity_and_accrued_bound(
    data: tuple[Bond, date, Decimal],
) -> None:
    """Invariant 5: dirty = clean + accrued, and accrued is bounded."""
    bond, settlement, yield_rate = data
    result = price_from_yield(bond, settlement, yield_rate)
    schedule = generate_schedule(bond, WeekendCalendar())
    next_flow = next(flow for flow in schedule if flow.accrual_end > settlement)

    with localcontext() as context:
        context.prec = PRECISION
        assert result.dirty_price == result.clean_price + result.accrued_interest
        assert result.accrued_interest >= 0
        assert result.accrued_interest <= next_flow.coupon + Decimal("1e-20")


def test_accrued_zero_on_coupon_date_and_near_coupon_before() -> None:
    """Invariant 6: accrued is zero on coupons and near the coupon just before."""
    bond = Bond(
        bond_id="ACCR",
        face=Decimal("100"),
        coupon_rate=Decimal("0.08"),
        frequency=2,
        issue_date=date(2025, 1, 1),
        maturity_date=date(2027, 1, 1),
        day_count=DayCount.THIRTY_E_360,
    )
    schedule = generate_schedule(bond, WeekendCalendar())
    coupon_date = schedule[1].accrual_end

    assert accrued_interest(bond, coupon_date) == Decimal("0")
    before = accrued_interest(bond, coupon_date - ONE_DAY)
    with localcontext() as context:
        context.prec = PRECISION
        assert before > 0
        assert abs(before - Decimal("4")) <= Decimal("0.03")


@SETTINGS
@given(bond_settlement_yield())
def test_convexity_positive_and_price_above_tangent(
    data: tuple[Bond, date, Decimal],
) -> None:
    """Invariant 7: positive convexity and price above the duration tangent."""
    bond, settlement, yield_rate = data
    risk = risk_measures(bond, settlement, yield_rate)
    delta = Decimal("0.0001")
    center = price_from_yield(bond, settlement, yield_rate).dirty_price
    plus = price_from_yield(bond, settlement, yield_rate + delta).dirty_price
    minus = price_from_yield(bond, settlement, yield_rate - delta).dirty_price

    with localcontext() as context:
        context.prec = PRECISION
        assert risk.convexity > 0
        linear_plus = center - risk.modified_duration * center * delta
        linear_minus = center + risk.modified_duration * center * delta
        assert plus >= linear_plus - Decimal("1e-20")
        assert minus >= linear_minus - Decimal("1e-20")


@SETTINGS
@given(bond_settlement_yield())
def test_modified_duration_matches_1bp_bump(
    data: tuple[Bond, date, Decimal],
) -> None:
    """Invariant 8: analytic modified duration matches a 1 bp repricing."""
    bond, settlement, yield_rate = data
    risk = risk_measures(bond, settlement, yield_rate)
    bump = Decimal("0.0001")
    center = price_from_yield(bond, settlement, yield_rate).dirty_price
    plus = price_from_yield(bond, settlement, yield_rate + bump).dirty_price
    minus = price_from_yield(bond, settlement, yield_rate - bump).dirty_price
    with localcontext() as context:
        context.prec = PRECISION
        finite_difference = (minus - plus) / (Decimal(2) * bump * center)
        assert abs(risk.modified_duration - finite_difference) <= Decimal("5e-5")


@SETTINGS
@given(bond_settlement_yield())
def test_dv01_sign_and_price_change(data: tuple[Bond, date, Decimal]) -> None:
    """Invariant 9: DV01 is positive and matches a +1 bp price change."""
    bond, settlement, yield_rate = data
    risk = risk_measures(bond, settlement, yield_rate)
    bump = Decimal("0.0001")
    center = price_from_yield(bond, settlement, yield_rate).dirty_price
    plus = price_from_yield(bond, settlement, yield_rate + bump).dirty_price
    with localcontext() as context:
        context.prec = PRECISION
        assert risk.dv01 > 0
        # The 1 bp price change includes a convexity term; allow 1% relative.
        tolerance = max(Decimal("1e-8"), abs(risk.dv01) * Decimal("0.01"))
        assert abs((center - plus) - risk.dv01) <= tolerance


def test_cash_flow_conservation_regular_bond() -> None:
    """Invariant 10: regular coupons plus redemption equal the term-sheet cash."""
    bond = Bond(
        bond_id="CONSERVE",
        face=Decimal("100"),
        coupon_rate=Decimal("0.08"),
        frequency=2,
        issue_date=date(2020, 1, 15),
        maturity_date=date(2025, 1, 15),
        day_count=DayCount.THIRTY_E_360,
    )
    schedule = generate_schedule(bond, WeekendCalendar())
    total_coupons = sum((flow.coupon for flow in schedule), Decimal("0"))
    total_principal = sum((flow.principal for flow in schedule), Decimal("0"))

    with localcontext() as context:
        context.prec = PRECISION
        expected_coupons = bond.face * bond.coupon_rate * Decimal("5")
        assert total_coupons == expected_coupons
        assert total_principal == bond.redemption


@SETTINGS
@given(bond_strategy())
def test_schedule_properties(bond: Bond) -> None:
    """Invariant 11: schedules are ordered, end at maturity and are regular."""
    schedule = generate_schedule(bond, WeekendCalendar())
    dates = [flow.accrual_end for flow in schedule]
    step_months = 12 // bond.frequency

    assert schedule[0].accrual_start == bond.issue_date
    assert dates[-1] == bond.maturity_date
    assert all(left < right for left, right in zip(dates, dates[1:], strict=False))
    assert all(flow.payment_date.weekday() < 5 for flow in schedule)
    for left, right in zip(dates[:-1], dates[1:], strict=False):
        if left != dates[0]:
            assert _month_gap(left, right) == step_months


@SETTINGS
@given(bond_and_settlement())
def test_accrued_interest_is_deterministic(data: tuple[Bond, date]) -> None:
    """Accrued interest is pure and repeatable for the same inputs."""
    bond, settlement = data
    assert accrued_interest(bond, settlement) == accrued_interest(bond, settlement)


@SETTINGS
@given(DATES, st.sampled_from(list(DayCount)))
def test_year_fraction_same_date_is_zero(value: date, convention: DayCount) -> None:
    """Invariant 13a: year_fraction(d, d) == 0."""
    anchor = value if convention is DayCount.ACT_ACT_SEBI else None
    assert year_fraction(value, value, convention, anchor=anchor) == Decimal("0")


@SETTINGS
@given(
    DATES,
    DATES,
    DATES,
    st.sampled_from(
        [DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ISDA]
    ),
)
def test_act_conventions_are_additive(
    first: date,
    second: date,
    third: date,
    convention: DayCount,
) -> None:
    """Invariant 13b: additive ACT conventions preserve year fractions."""
    left, middle, right = sorted((first, second, third))
    if left == right:
        return
    with localcontext() as context:
        context.prec = PRECISION
        whole = year_fraction(left, right, convention)
        split = year_fraction(left, middle, convention) + year_fraction(
            middle, right, convention
        )
        assert abs(whole - split) <= Decimal("1e-30")


@SETTINGS
@given(DATES)
def test_thirty_360_us_never_exceeds_360_for_a_year(value: date) -> None:
    """Invariant 13c: 30/360 US is at most 360 days over a 12-month period."""
    end = value + relativedelta(years=1)
    assert 0 <= day_count_days(value, end, DayCount.THIRTY_360_US) <= 360
