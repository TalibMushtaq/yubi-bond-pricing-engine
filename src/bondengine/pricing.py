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

__all__ = ["accrued_interest", "price_from_yield"]

_DECIMAL_PRECISION = 40
_ZERO = Decimal("0")
_ONE = Decimal("1")
_SIMPLE_DAY_COUNTS = {
    DayCount.THIRTY_360_US: 360,
    DayCount.THIRTY_E_360: 360,
    DayCount.ACT_360: 360,
    DayCount.ACT_365F: 365,
}


def _validate_settlement(bond: Bond, settlement: date) -> None:
    """Reject settlement outside the bond's life."""
    if settlement < bond.issue_date or settlement > bond.maturity_date:
        raise SettlementOutOfRangeError(
            f"settlement {settlement} is outside [{bond.issue_date}, {bond.maturity_date}]"
        )


def _compounding_frequency(bond: Bond, compounding: int | None) -> int:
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
    _validate_settlement(bond, settlement)
    if bond.frequency == 0:
        return _ZERO

    previous, next_coupon = previous_next_coupon(bond, settlement)
    if settlement == previous:
        return _ZERO

    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        context.rounding = ROUND_HALF_EVEN
        return _accrued_interest(bond, previous, next_coupon, settlement)


def _zero_coupon_price(
    bond: Bond,
    settlement: date,
    yield_rate: Decimal,
    compounding: int,
) -> PriceResult:
    """Return the zero-coupon closed form F / (1 + y/m)^(t*m)."""
    time_to_maturity = year_fraction(
        settlement,
        bond.maturity_date,
        bond.day_count,
        anchor=bond.issue_date,
    )
    base = _ONE + yield_rate / Decimal(compounding)
    dirty = bond.redemption / _decimal_power(base, time_to_maturity * Decimal(compounding))
    return PriceResult(
        bond_id=bond.bond_id,
        settlement=settlement,
        yield_rate=yield_rate,
        clean_price=dirty,
        dirty_price=dirty,
        accrued_interest=_ZERO,
    )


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
    use P = F / (1 + y/m)^(t*m). No output rounding is applied here.
    """
    if not isinstance(y, Decimal):
        raise TypeError("yield must be a Decimal")
    if y <= -1:
        raise ValueError("yield must be greater than -1")

    _validate_settlement(bond, settlement)
    m = _compounding_frequency(bond, compounding)

    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        context.rounding = ROUND_HALF_EVEN

        if bond.frequency == 0:
            return _zero_coupon_price(bond, settlement, y, m)

        if settlement == bond.maturity_date:
            # The final coupon belongs to the seller; only redemption remains.
            return PriceResult(
                bond_id=bond.bond_id,
                settlement=settlement,
                yield_rate=y,
                clean_price=bond.redemption,
                dirty_price=bond.redemption,
                accrued_interest=_ZERO,
            )

        schedule = generate_schedule(bond, WeekendCalendar())
        previous, next_coupon = previous_next_coupon(bond, settlement)
        period_days = day_count_days(previous, next_coupon, bond.day_count)
        stub_days = day_count_days(settlement, next_coupon, bond.day_count)
        if period_days <= 0:
            raise ValueError("coupon period length must be positive")

        w = Decimal(stub_days) / Decimal(period_days)
        base = _ONE + y / Decimal(m)
        dirty = _ZERO
        remaining = [flow for flow in schedule if flow.accrual_end > settlement]
        if not remaining:
            raise ValueError("no remaining cash flows")

        for index, flow in enumerate(remaining):
            exponent = (w + Decimal(index)) * Decimal(m) / Decimal(bond.frequency)
            dirty += flow.amount / _decimal_power(base, exponent)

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
