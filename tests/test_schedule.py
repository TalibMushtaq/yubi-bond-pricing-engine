"""Behavior tests for schedule generation and coupon-date lookup."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext

import pytest

from bondengine.calendar import ExplicitHolidayCalendar, WeekendCalendar
from bondengine.errors import SettlementOutOfRangeError
from bondengine.models import Bond, CashFlow, DayCount
from bondengine.schedule import generate_schedule, previous_next_coupon

PRECISION = 40


def make_bond(**overrides: object) -> Bond:
    """Build a valid baseline bond, applying explicit overrides."""
    fields: dict[str, object] = {
        "bond_id": "BOND-001",
        "face": Decimal("100"),
        "coupon_rate": Decimal("0.08"),
        "frequency": 2,
        "issue_date": date(2025, 1, 1),
        "maturity_date": date(2027, 1, 1),
        "day_count": DayCount.THIRTY_E_360,
    }
    fields.update(overrides)
    return Bond(**fields)


def accrual_ends(schedule: list[CashFlow]) -> list[date]:
    """Return the unadjusted accrual end dates."""
    return [flow.accrual_end for flow in schedule]


def expected_coupon(days: int, denominator: int) -> Decimal:
    """Compute 100 * 8% * days/denominator at the engine precision."""
    with localcontext() as context:
        context.prec = PRECISION
        fraction = Decimal(days) / Decimal(denominator)
        return Decimal("100") * Decimal("0.08") * fraction


def expected_icma_coupon(days: int, reference_days: int, frequency: int) -> Decimal:
    """Compute an ICMA coupon at the engine precision."""
    with localcontext() as context:
        context.prec = PRECISION
        fraction = Decimal(days) / (Decimal(reference_days) * Decimal(frequency))
        return Decimal("100") * Decimal("0.08") * fraction


def test_regular_semiannual_schedule_dates_and_amounts() -> None:
    """A regular bond pays equal half-year coupons and redeems at maturity."""
    bond = make_bond()
    schedule = generate_schedule(bond, WeekendCalendar())

    assert accrual_ends(schedule) == [
        date(2025, 7, 1),
        date(2026, 1, 1),
        date(2026, 7, 1),
        date(2027, 1, 1),
    ]
    assert schedule[0].accrual_start == bond.issue_date
    assert all(
        left.accrual_end == right.accrual_start
        for left, right in zip(schedule, schedule[1:], strict=False)
    )
    assert [flow.coupon for flow in schedule] == [Decimal("4")] * 4
    assert [flow.principal for flow in schedule] == [
        Decimal("0"),
        Decimal("0"),
        Decimal("0"),
        Decimal("100"),
    ]
    assert all(flow.payment_date == flow.accrual_end for flow in schedule)


def test_regular_schedule_conserves_cash_flows() -> None:
    """Coupons plus redemption equal the term-sheet obligations."""
    bond = make_bond()
    schedule = generate_schedule(bond, WeekendCalendar())

    assert sum(flow.coupon for flow in schedule) == Decimal("16")
    assert sum(flow.principal for flow in schedule) == bond.redemption


def test_zero_coupon_schedule_is_a_single_redemption_flow() -> None:
    """A zero-coupon bond has one flow: redemption at maturity."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 4),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert len(schedule) == 1
    flow = schedule[0]
    assert flow.accrual_start == bond.issue_date
    assert flow.accrual_end == bond.maturity_date
    assert flow.payment_date == date(2026, 1, 2)
    assert flow.coupon == Decimal("0")
    assert flow.principal == bond.redemption


def test_zero_coupon_uses_redemption_amount() -> None:
    """The redemption field, not face, drives the final principal."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        redemption=Decimal("105"),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert schedule[0].principal == Decimal("105")


def test_short_first_coupon_is_prorated() -> None:
    """A short first coupon uses its actual accrual fraction."""
    bond = make_bond(
        first_coupon_date=date(2025, 4, 15),
        maturity_date=date(2026, 1, 1),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert accrual_ends(schedule) == [
        date(2025, 4, 15),
        date(2025, 7, 1),
        date(2026, 1, 1),
    ]
    assert schedule[0].coupon == expected_coupon(104, 360)
    assert schedule[1].coupon == expected_coupon(76, 360)
    assert schedule[2].coupon == Decimal("4")
    assert sum(flow.coupon for flow in schedule) == Decimal("8")


def test_long_first_coupon_is_prorated() -> None:
    """A long first coupon covers the whole stub accrual period."""
    bond = make_bond(
        first_coupon_date=date(2026, 1, 1),
        maturity_date=date(2027, 1, 1),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert accrual_ends(schedule) == [
        date(2026, 1, 1),
        date(2026, 7, 1),
        date(2027, 1, 1),
    ]
    assert schedule[0].coupon == Decimal("8")
    assert schedule[1].coupon == Decimal("4")
    assert schedule[2].coupon == Decimal("4")


def test_end_of_month_schedule_uses_month_ends() -> None:
    """EOM schedules stay on month-end dates."""
    bond = make_bond(
        issue_date=date(2025, 1, 31),
        maturity_date=date(2027, 1, 31),
        end_of_month=True,
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert accrual_ends(schedule) == [
        date(2025, 7, 31),
        date(2026, 1, 31),
        date(2026, 7, 31),
        date(2027, 1, 31),
    ]


def test_end_of_month_schedule_handles_february() -> None:
    """EOM schedules use 28 or 29 February as appropriate."""
    bond = make_bond(
        issue_date=date(2024, 2, 29),
        maturity_date=date(2028, 2, 29),
        frequency=1,
        end_of_month=True,
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert accrual_ends(schedule) == [
        date(2025, 2, 28),
        date(2026, 2, 28),
        date(2027, 2, 28),
        date(2028, 2, 29),
    ]


def test_payment_dates_use_coupon_and_maturity_conventions() -> None:
    """Coupons follow the coupon BDC; the final flow follows maturity BDC."""
    bond = make_bond(
        issue_date=date(2024, 1, 4),
        maturity_date=date(2026, 1, 4),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert accrual_ends(schedule) == [
        date(2024, 7, 4),
        date(2025, 1, 4),
        date(2025, 7, 4),
        date(2026, 1, 4),
    ]
    assert [flow.payment_date for flow in schedule] == [
        date(2024, 7, 4),
        date(2025, 1, 6),
        date(2025, 7, 4),
        date(2026, 1, 2),
    ]


def test_payment_adjustment_does_not_change_coupon_amount() -> None:
    """Coupon amounts are based on unadjusted accrual periods."""
    bond = make_bond(maturity_date=date(2026, 1, 1))
    weekend_schedule = generate_schedule(bond, WeekendCalendar())
    holiday_schedule = generate_schedule(
        bond,
        ExplicitHolidayCalendar({date(2025, 7, 1)}),
    )

    assert holiday_schedule[0].payment_date == date(2025, 7, 2)
    assert [flow.coupon for flow in holiday_schedule] == [
        flow.coupon for flow in weekend_schedule
    ]


def test_schedule_invariants() -> None:
    """A normal schedule is contiguous, ordered and ends at maturity."""
    bond = make_bond()
    schedule = generate_schedule(bond, WeekendCalendar())

    assert schedule[0].accrual_start == bond.issue_date
    assert schedule[-1].accrual_end == bond.maturity_date
    assert all(flow.accrual_start < flow.accrual_end for flow in schedule)
    assert all(flow.accrual_end <= bond.maturity_date for flow in schedule)
    assert all(
        left.accrual_end == right.accrual_start
        for left, right in zip(schedule, schedule[1:], strict=False)
    )
    assert all(flow.payment_date.weekday() < 5 for flow in schedule)


def test_previous_next_coupon_around_the_schedule() -> None:
    """Coupon lookup handles before, on and between coupon dates."""
    bond = make_bond()

    assert previous_next_coupon(bond, date(2025, 1, 1)) == (
        date(2025, 1, 1),
        date(2025, 7, 1),
    )
    assert previous_next_coupon(bond, date(2025, 3, 1)) == (
        date(2025, 1, 1),
        date(2025, 7, 1),
    )
    assert previous_next_coupon(bond, date(2025, 7, 1)) == (
        date(2025, 7, 1),
        date(2026, 1, 1),
    )
    assert previous_next_coupon(bond, date(2025, 10, 1)) == (
        date(2025, 7, 1),
        date(2026, 1, 1),
    )
    assert previous_next_coupon(bond, date(2027, 1, 1)) == (
        date(2027, 1, 1),
        date(2027, 1, 1),
    )


def test_previous_next_coupon_rejects_out_of_range_settlement() -> None:
    """Settlement must lie inside the bond's life."""
    bond = make_bond()

    with pytest.raises(SettlementOutOfRangeError):
        previous_next_coupon(bond, date(2024, 12, 31))
    with pytest.raises(SettlementOutOfRangeError):
        previous_next_coupon(bond, date(2027, 1, 2))


def test_previous_next_coupon_for_zero_coupon() -> None:
    """Zero-coupon lookup uses issue and maturity as period boundaries."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
    )

    assert previous_next_coupon(bond, date(2025, 6, 1)) == (
        date(2025, 1, 1),
        date(2026, 1, 1),
    )
    assert previous_next_coupon(bond, date(2026, 1, 1)) == (
        date(2026, 1, 1),
        date(2026, 1, 1),
    )


def test_previous_next_coupon_for_short_first_stub() -> None:
    """Before the first coupon, the previous boundary is the issue date."""
    bond = make_bond(
        first_coupon_date=date(2025, 4, 15),
        maturity_date=date(2026, 1, 1),
    )

    assert previous_next_coupon(bond, date(2025, 2, 1)) == (
        date(2025, 1, 1),
        date(2025, 4, 15),
    )
    assert previous_next_coupon(bond, date(2025, 4, 15)) == (
        date(2025, 4, 15),
        date(2025, 7, 1),
    )


def test_schedule_passes_issue_date_as_sebi_anchor() -> None:
    """Both 2016 half-year coupons use the 366-day coupon year."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_SEBI,
        issue_date=date(2016, 1, 1),
        maturity_date=date(2017, 1, 1),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert accrual_ends(schedule) == [date(2016, 7, 1), date(2017, 1, 1)]
    assert schedule[0].coupon == expected_coupon(182, 366)
    assert schedule[1].coupon == expected_coupon(184, 366)
    assert sum(flow.coupon for flow in schedule) == Decimal("8")


def test_icma_regular_schedule_uses_half_year_coupons() -> None:
    """Regular ICMA periods contribute one coupon period each."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_ICMA,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2026, 1, 1),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert [flow.coupon for flow in schedule] == [Decimal("4")] * 4


def test_icma_long_first_coupon_spans_reference_periods() -> None:
    """A long first ICMA coupon sums its two quasi-coupon periods."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_ICMA,
        issue_date=date(2024, 1, 1),
        first_coupon_date=date(2025, 1, 1),
        maturity_date=date(2026, 1, 1),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert accrual_ends(schedule) == [
        date(2025, 1, 1),
        date(2025, 7, 1),
        date(2026, 1, 1),
    ]
    assert schedule[0].coupon == Decimal("8")
    assert schedule[1].coupon == Decimal("4")
    assert schedule[2].coupon == Decimal("4")


def test_icma_short_first_coupon_uses_reference_period() -> None:
    """A short first ICMA coupon is scaled by its quasi-coupon period."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_ICMA,
        issue_date=date(2024, 2, 1),
        first_coupon_date=date(2024, 7, 1),
        maturity_date=date(2025, 1, 1),
    )
    schedule = generate_schedule(bond, WeekendCalendar())

    assert accrual_ends(schedule) == [date(2024, 7, 1), date(2025, 1, 1)]
    assert schedule[0].coupon == expected_icma_coupon(151, 182, 2)
    assert schedule[1].coupon == Decimal("4")
