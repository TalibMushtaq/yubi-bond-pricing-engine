"""Explicit edge-case tests for dates, stubs, yields and validation."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext

import pytest
from pydantic import ValidationError

from bondengine.calendar import WeekendCalendar
from bondengine.daycount import year_fraction
from bondengine.errors import (
    NoConvergenceError,
    SettlementOutOfRangeError,
    UnsupportedConventionError,
)
from bondengine.models import Bond, DayCount
from bondengine.pricing import accrued_interest, price_from_yield
from bondengine.risk import risk_measures
from bondengine.schedule import generate_schedule
from bondengine.yield_solver import yield_from_price

PRECISION = 40


def make_bond(**overrides: object) -> Bond:
    """Build a valid baseline bond, applying explicit overrides."""
    fields: dict[str, object] = {
        "bond_id": "EDGE-001",
        "face": Decimal("100"),
        "coupon_rate": Decimal("0.08"),
        "frequency": 2,
        "issue_date": date(2025, 1, 1),
        "maturity_date": date(2027, 1, 1),
        "day_count": DayCount.THIRTY_E_360,
    }
    fields.update(overrides)
    return Bond(**fields)


def test_leap_day_inside_accrual_period() -> None:
    """A SEBI coupon year containing 29 February uses the 366-day denominator."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_SEBI,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2025, 1, 1),
    )
    with localcontext() as context:
        context.prec = PRECISION
        expected = Decimal("100") * Decimal("0.08") * Decimal(60) / Decimal(366)

    assert accrued_interest(bond, date(2024, 3, 1)) == expected


def test_settlement_on_coupon_date() -> None:
    """Accrued interest is zero and a par coupon/yield prices at par."""
    bond = make_bond()
    result = price_from_yield(bond, date(2025, 7, 1), Decimal("0.08"))

    assert result.accrued_interest == Decimal("0")
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(result.clean_price - Decimal("100")) <= Decimal("1e-20")


def test_settlement_one_day_before_coupon() -> None:
    """Accrued interest is close to the full coupon one day before payment."""
    bond = make_bond()
    accrued = accrued_interest(bond, date(2026, 12, 31))
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(accrued - Decimal("4")) <= Decimal("0.03")


def test_settlement_on_maturity() -> None:
    """Maturity pricing returns redemption, zero accrued and zero risk."""
    bond = make_bond()
    result = price_from_yield(bond, date(2027, 1, 1), Decimal("0.08"))
    risk = risk_measures(bond, date(2027, 1, 1), Decimal("0.08"))

    assert result.clean_price == Decimal("100")
    assert result.dirty_price == Decimal("100")
    assert result.accrued_interest == Decimal("0")
    assert risk.macaulay_duration == Decimal("0")
    with pytest.raises(NoConvergenceError):
        yield_from_price(bond, date(2027, 1, 1), Decimal("100"))


def test_maturity_on_weekend_uses_preceding_payment() -> None:
    """A Sunday maturity is paid on the preceding business day."""
    bond = make_bond(
        issue_date=date(2024, 1, 1),
        maturity_date=date(2026, 1, 4),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert schedule[-1].accrual_end == date(2026, 1, 4)
    assert schedule[-1].payment_date == date(2026, 1, 2)


def test_end_of_month_schedules() -> None:
    """EOM schedules produce 30/31 month ends and 28/29 February."""
    june_december = make_bond(
        issue_date=date(2023, 6, 30),
        maturity_date=date(2027, 12, 31),
        end_of_month=True,
    )
    february = make_bond(
        issue_date=date(2024, 2, 29),
        maturity_date=date(2028, 2, 29),
        frequency=1,
        end_of_month=True,
    )

    june_dates = [flow.accrual_end for flow in generate_schedule(june_december, WeekendCalendar())]
    feb_dates = [flow.accrual_end for flow in generate_schedule(february, WeekendCalendar())]

    assert date(2024, 6, 30) in june_dates
    assert date(2024, 12, 31) in june_dates
    assert feb_dates == [
        date(2025, 2, 28),
        date(2026, 2, 28),
        date(2027, 2, 28),
        date(2028, 2, 29),
    ]


def test_short_first_coupon() -> None:
    """A short first coupon is priced and round-trips through the solver."""
    bond = make_bond(
        first_coupon_date=date(2025, 1, 15),
        issue_date=date(2024, 11, 15),
        maturity_date=date(2030, 1, 15),
    )
    schedule = generate_schedule(bond, WeekendCalendar())
    settlement = date(2025, 6, 16)
    yield_rate = Decimal("0.08")

    assert schedule[0].accrual_end == date(2025, 1, 15)
    price = price_from_yield(bond, settlement, yield_rate)
    solved = yield_from_price(bond, settlement, price.clean_price)
    assert abs(solved - yield_rate) <= Decimal("1e-10")


def test_long_first_coupon() -> None:
    """A long first coupon is priced and round-trips through the solver."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_SEBI,
        first_coupon_date=date(2025, 7, 15),
        issue_date=date(2024, 1, 15),
        maturity_date=date(2030, 1, 15),
    )
    schedule = generate_schedule(bond, WeekendCalendar())
    settlement = date(2025, 6, 16)
    yield_rate = Decimal("0.082")

    assert schedule[0].accrual_end == date(2025, 7, 15)
    assert schedule[0].coupon > Decimal("4")
    price = price_from_yield(bond, settlement, yield_rate)
    solved = yield_from_price(bond, settlement, price.clean_price)
    assert abs(solved - yield_rate) <= Decimal("1e-10")


def test_zero_coupon_price_and_yield() -> None:
    """A zero-coupon bond prices and solves without coupon accrual."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        issue_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        day_count=DayCount.ACT_365F,
    )
    settlement = date(2025, 6, 16)
    yield_rate = Decimal("0.07")

    result = price_from_yield(bond, settlement, yield_rate)
    solved = yield_from_price(bond, settlement, result.clean_price)

    assert result.accrued_interest == Decimal("0")
    assert abs(solved - yield_rate) <= Decimal("1e-10")


def test_zero_coupon_icma_is_unsupported() -> None:
    """Zero-coupon ICMA is explicitly unsupported: it needs a coupon reference."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        issue_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        day_count=DayCount.ACT_ACT_ICMA,
    )

    with pytest.raises(UnsupportedConventionError, match="ICMA"):
        price_from_yield(bond, date(2025, 6, 16), Decimal("0.07"))


def test_high_near_zero_and_negative_yields() -> None:
    """Extreme valid yields remain positive, measurable and solvable."""
    bond = make_bond()
    settlement = date(2025, 3, 1)

    for yield_rate in (Decimal("0.000001"), Decimal("0.5"), Decimal("-0.5")):
        result = price_from_yield(bond, settlement, yield_rate)
        risk = risk_measures(bond, settlement, yield_rate)
        solved = yield_from_price(bond, settlement, result.clean_price)
        assert result.dirty_price > 0
        assert risk.convexity > 0
        assert abs(solved - yield_rate) <= Decimal("1e-10")


def test_one_day_bond() -> None:
    """A one-day zero-coupon bond prices, measures and solves."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        issue_date=date(2025, 1, 1),
        maturity_date=date(2025, 1, 2),
        day_count=DayCount.ACT_365F,
    )
    settlement = date(2025, 1, 1)
    yield_rate = Decimal("0.08")

    result = price_from_yield(bond, settlement, yield_rate)
    solved = yield_from_price(bond, settlement, result.clean_price)
    risk = risk_measures(bond, settlement, yield_rate)

    assert abs(solved - yield_rate) <= Decimal("1e-10")
    assert 0 < risk.macaulay_duration < Decimal("0.01")


def test_forty_year_bond() -> None:
    """A 40-year bond prices, measures and solves."""
    bond = make_bond(
        issue_date=date(2025, 1, 1),
        maturity_date=date(2065, 1, 1),
    )
    settlement = date(2025, 3, 1)
    yield_rate = Decimal("0.08")

    price = price_from_yield(bond, settlement, yield_rate)
    solved = yield_from_price(bond, settlement, price.clean_price)
    risk = risk_measures(bond, settlement, yield_rate)

    assert abs(solved - yield_rate) <= Decimal("1e-10")
    assert risk.macaulay_duration > Decimal("10")


def test_frequency_twelve_schedule() -> None:
    """A monthly bond has twelve coupons per year."""
    bond = make_bond(
        issue_date=date(2024, 1, 1),
        maturity_date=date(2026, 1, 1),
        frequency=12,
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert len(schedule) == 24
    assert all(
        (right.year - left.year) * 12 + (right.month - left.month) == 1
        for left, right in zip(
            [flow.accrual_end for flow in schedule[:-1]],
            [flow.accrual_end for flow in schedule[1:]],
            strict=False,
        )
    )


def test_cash_flow_conservation_with_stubs() -> None:
    """Stub coupons plus redemption preserve schedule cash conservation."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_SEBI,
        first_coupon_date=date(2025, 7, 15),
        issue_date=date(2024, 1, 15),
        maturity_date=date(2030, 1, 15),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    with localcontext() as context:
        context.prec = PRECISION
        expected_coupons = sum(
            (
                bond.face
                * bond.coupon_rate
                * year_fraction(
                    flow.accrual_start,
                    flow.accrual_end,
                    bond.day_count,
                    anchor=bond.issue_date,
                )
                for flow in schedule
            ),
            Decimal("0"),
        )
        actual_coupons = sum((flow.coupon for flow in schedule), Decimal("0"))
        actual_principal = sum((flow.principal for flow in schedule), Decimal("0"))

    assert actual_coupons == expected_coupons
    assert actual_principal == bond.redemption


def test_invalid_term_sheets() -> None:
    """Bad coupon and date combinations are rejected at the model boundary."""
    with pytest.raises(ValidationError):
        make_bond(coupon_rate=Decimal("-0.01"))
    with pytest.raises(ValidationError):
        make_bond(maturity_date=date(2024, 12, 31))
    with pytest.raises(ValidationError):
        make_bond(coupon_rate=Decimal("1"))


def test_settlement_after_maturity_raises() -> None:
    """All public calculations reject settlement after maturity."""
    bond = make_bond()
    settlement = date(2027, 1, 2)

    with pytest.raises(SettlementOutOfRangeError):
        price_from_yield(bond, settlement, Decimal("0.08"))
    with pytest.raises(SettlementOutOfRangeError):
        accrued_interest(bond, settlement)
    with pytest.raises(SettlementOutOfRangeError):
        risk_measures(bond, settlement, Decimal("0.08"))


def test_non_convergent_negative_price() -> None:
    """A negative dirty price target raises NoConvergenceError."""
    bond = make_bond()
    with pytest.raises(NoConvergenceError):
        yield_from_price(bond, date(2025, 3, 1), Decimal("-100"))
