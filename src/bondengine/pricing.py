"""Yield-to-price, accrued-interest and clean/dirty price calculations."""

from __future__ import annotations

from calendar import isleap
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from bondengine.calendar import WeekendCalendar
from bondengine.daycount import _anniversary, day_count_days, year_fraction
from bondengine.errors import SettlementOutOfRangeError
from bondengine.models import Bond, DayCount, PriceResult
from bondengine.schedule import generate_schedule, previous_next_coupon

__all__ = [
    "accrued_interest",
    "cash_flow_ladder",
    "compounding_frequency",
    "dirty_price_and_derivative",
    "dirty_price_and_derivative_from_ladder",
    "dirty_price_derivatives_from_ladder",
    "price_from_yield",
    "validate_settlement",
]

_DECIMAL_PRECISION = 40
_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")
CashFlowLadder = tuple[tuple[Decimal, Decimal], ...]
_SIMPLE_DAY_COUNTS = {
    DayCount.THIRTY_360_US: 360,
    DayCount.THIRTY_E_360: 360,
    DayCount.ACT_360: 360,
    DayCount.ACT_365F: 365,
}


def validate_settlement(bond: Bond, settlement: date) -> None:
    """Reject settlement outside the bond's life."""
    if settlement < bond.issue_date or settlement > bond.maturity_date:
        raise SettlementOutOfRangeError(
            f"settlement {settlement} is outside [{bond.issue_date}, {bond.maturity_date}]"
        )


def compounding_frequency(bond: Bond, compounding: int | None) -> int:
    """Return the requested compounding, defaulting to coupon frequency."""
    if compounding is not None:
        if not isinstance(compounding, int) or isinstance(compounding, bool) or compounding <= 0:
            raise ValueError("compounding must be a positive integer")
        return compounding
    return bond.frequency if bond.frequency > 0 else 1


def _money(face: Decimal, rate: Decimal, days: int, denominator: int) -> Decimal:
    """Return face * rate * days / denominator with one division."""
    if denominator <= 0:
        raise ValueError("money denominator must be positive")
    return face * rate * Decimal(days) / Decimal(denominator)


def _decimal_power(base: Decimal, exponent: Decimal) -> Decimal:
    """Raise base to exponent, using exp/ln for non-integral exponents."""
    if base <= 0:
        raise ValueError("discount base must be positive")
    if exponent == exponent.to_integral_value():
        return base ** int(exponent)
    return (exponent * base.ln()).exp()


def cash_flow_ladder(
    bond: Bond,
    settlement: date,
    compounding: int,
) -> CashFlowLadder:
    """Return (amount, exponent) pairs for all remaining cash flows.

    The ladder is independent of yield, so callers can precompute it once and
    repeatedly apply ``dirty_price_and_derivative_from_ladder`` while solving.
    """
    if compounding <= 0:
        raise ValueError("compounding must be positive")

    if bond.frequency == 0:
        time_to_maturity = year_fraction(
            settlement,
            bond.maturity_date,
            bond.day_count,
            anchor=bond.issue_date,
        )
        return ((bond.redemption, time_to_maturity * Decimal(compounding)),)

    if settlement == bond.maturity_date:
        return ((bond.redemption, _ZERO),)

    schedule = generate_schedule(bond, WeekendCalendar())
    previous, next_coupon = previous_next_coupon(bond, settlement)
    period_days = day_count_days(previous, next_coupon, bond.day_count)
    stub_days = day_count_days(settlement, next_coupon, bond.day_count)
    if period_days <= 0:
        raise ValueError("coupon period length must be positive")

    w = Decimal(stub_days) / Decimal(period_days)
    remaining = [flow for flow in schedule if flow.accrual_end > settlement]
    if not remaining:
        raise ValueError("no remaining cash flows")

    return tuple(
        (
            flow.amount,
            (w + Decimal(index)) * Decimal(compounding) / Decimal(bond.frequency),
        )
        for index, flow in enumerate(remaining)
    )


def _evaluate_ladder(
    ladder: CashFlowLadder,
    yield_rate: Decimal,
    compounding: int,
    *,
    include_second: bool,
) -> tuple[Decimal, Decimal, Decimal]:
    """Evaluate price, first derivative and optionally second derivative."""
    if compounding <= 0:
        raise ValueError("compounding must be positive")

    base = _ONE + yield_rate / Decimal(compounding)
    dirty = _ZERO
    derivative = _ZERO
    second_derivative = _ZERO
    for amount, exponent in ladder:
        discount = _decimal_power(base, exponent)
        dirty += amount / discount
        derivative -= amount * exponent / (
            Decimal(compounding) * _decimal_power(base, exponent + _ONE)
        )
        if include_second:
            second_derivative += amount * exponent * (exponent + _ONE) / (
                Decimal(compounding) * Decimal(compounding) * _decimal_power(base, exponent + _TWO)
            )

    return dirty, derivative, second_derivative


def dirty_price_and_derivative_from_ladder(
    ladder: CashFlowLadder,
    yield_rate: Decimal,
    compounding: int,
) -> tuple[Decimal, Decimal]:
    """Return dirty price and dP/dy for a precomputed cash-flow ladder.

    P = sum(CF_i / base^e_i), with base = 1 + y/m.
    dP/dy = -sum(CF_i * e_i / (m * base^(e_i + 1))).
    """
    dirty, derivative, _ = _evaluate_ladder(
        ladder,
        yield_rate,
        compounding,
        include_second=False,
    )
    return dirty, derivative


def dirty_price_derivatives_from_ladder(
    ladder: CashFlowLadder,
    yield_rate: Decimal,
    compounding: int,
) -> tuple[Decimal, Decimal, Decimal]:
    """Return dirty price, dP/dy and d2P/dy2 for a precomputed ladder.

    d2P/dy2 = sum(CF_i * e_i(e_i + 1) / (m^2 * base^(e_i + 2))).
    """
    return _evaluate_ladder(
        ladder,
        yield_rate,
        compounding,
        include_second=True,
    )


def dirty_price_and_derivative(
    bond: Bond,
    settlement: date,
    yield_rate: Decimal,
    compounding: int,
) -> tuple[Decimal, Decimal]:
    """Return dirty price and dP/dy, building the cash-flow ladder once."""
    ladder = cash_flow_ladder(bond, settlement, compounding)
    return dirty_price_and_derivative_from_ladder(ladder, yield_rate, compounding)


def _act_act_isda_money(bond: Bond, start: date, end: date) -> Decimal:
    """Accrue money per calendar year, one division per segment."""
    total = _ZERO
    for year in range(start.year, end.year + 1):
        segment_start = max(start, date(year, 1, 1))
        segment_end = min(end, date(year + 1, 1, 1))
        if segment_end <= segment_start:
            continue
        days = (segment_end - segment_start).days
        denominator = 366 if isleap(year) else 365
        total += _money(bond.face, bond.coupon_rate, days, denominator)
    return total


def _act_act_sebi_money(bond: Bond, start: date, end: date) -> Decimal:
    """Accrue money per coupon year, one division per segment."""
    anchor = bond.issue_date
    k = start.year - anchor.year
    while _anniversary(anchor, k) > start:
        k -= 1
    while _anniversary(anchor, k + 1) <= start:
        k += 1

    total = _ZERO
    cursor = start
    while cursor < end:
        year_start = _anniversary(anchor, k)
        year_end = _anniversary(anchor, k + 1)
        segment_end = min(end, year_end)
        denominator = (year_end - year_start).days
        total += _money(bond.face, bond.coupon_rate, (segment_end - cursor).days, denominator)
        cursor = segment_end
        k += 1
    return total


def _accrued_interest(bond: Bond, previous: date, next_coupon: date, settlement: date) -> Decimal:
    """Accrue on the unadjusted current coupon period."""
    if bond.day_count is DayCount.ACT_ACT_ICMA:
        elapsed_days = (settlement - previous).days
        period_days = (next_coupon - previous).days
        return _money(
            bond.face,
            bond.coupon_rate,
            elapsed_days,
            period_days * bond.frequency,
        )

    denominator = _SIMPLE_DAY_COUNTS.get(bond.day_count)
    if denominator is not None:
        days = day_count_days(previous, settlement, bond.day_count)
        return _money(bond.face, bond.coupon_rate, days, denominator)

    if bond.day_count is DayCount.ACT_ACT_ISDA:
        return _act_act_isda_money(bond, previous, settlement)
    if bond.day_count is DayCount.ACT_ACT_SEBI:
        return _act_act_sebi_money(bond, previous, settlement)

    fraction = year_fraction(
        previous,
        settlement,
        bond.day_count,
        anchor=bond.issue_date,
    )
    return bond.face * bond.coupon_rate * fraction


def accrued_interest(bond: Bond, settlement: date) -> Decimal:
    """Return accrued interest per 100 face on the unadjusted schedule.

    Formula: AI = F * c * year_fraction(previous_coupon, settlement).
    For ACT/ACT ICMA the equivalent form is C * days_elapsed / days_in_period.
    Accrued interest is zero on a coupon date, at issue and at maturity.
    """
    validate_settlement(bond, settlement)
    if bond.frequency == 0:
        return _ZERO

    previous, next_coupon = previous_next_coupon(bond, settlement)
    if settlement == previous:
        return _ZERO

    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        context.rounding = ROUND_HALF_EVEN
        return _accrued_interest(bond, previous, next_coupon, settlement)


def price_from_yield(
    bond: Bond,
    settlement: date,
    y: Decimal,
    compounding: int | None = None,
) -> PriceResult:
    """Return clean, dirty and accrued prices from a nominal annual yield.

    Coupon bonds use the street convention:
    P_dirty = sum(CF_i / (1 + y/m)^(k_i * m/f)), where k_i = w + i and w is
    the remaining fraction of the current coupon period. Zero-coupon bonds
    use P = redemption / (1 + y/m)^(t*m). No output rounding is applied here.
    """
    if not isinstance(y, Decimal):
        raise TypeError("yield must be a Decimal")
    if y <= -1:
        raise ValueError("yield must be greater than -1")

    validate_settlement(bond, settlement)
    m = compounding_frequency(bond, compounding)

    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        context.rounding = ROUND_HALF_EVEN
        dirty, _ = dirty_price_and_derivative(bond, settlement, y, m)
        accrued = accrued_interest(bond, settlement)
        clean = dirty - accrued
        dirty = clean + accrued

        return PriceResult(
            bond_id=bond.bond_id,
            settlement=settlement,
            yield_rate=y,
            clean_price=clean,
            dirty_price=dirty,
            accrued_interest=accrued,
        )
