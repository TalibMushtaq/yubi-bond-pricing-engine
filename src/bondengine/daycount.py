"""Day-count conventions and year-fraction calculations."""

from __future__ import annotations

from calendar import isleap, monthrange
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from bondengine.errors import UnsupportedConventionError
from bondengine.models import DayCount

__all__ = ["day_count_days", "year_fraction"]

_DECIMAL_PRECISION = 40


def _coerce_convention(convention: DayCount | str) -> DayCount:
    """Normalize a convention, raising a typed error for unknown values."""
    try:
        return DayCount(convention)
    except (TypeError, ValueError) as exc:
        raise UnsupportedConventionError(
            f"unsupported day-count convention: {convention!r}"
        ) from exc


def _require_ordered(start: date, end: date) -> None:
    """Reject a negative accrual period."""
    if end < start:
        raise ValueError("end date must not be before start date")


def _is_last_day_of_february(value: date) -> bool:
    """Return True on 28 February or 29 February, as appropriate."""
    return value.month == 2 and value.day == (29 if isleap(value.year) else 28)


def _thirty_360_us_days(start: date, end: date) -> int:
    """Return 30/360 US (SIA) days.

    Formula: 360*(Y2-Y1) + 30*(M2-M1) + (D2-D1), after these adjustments:
    - a start date on the last day of February becomes day 30;
    - if both dates are the last day of February, the end day becomes 30;
    - a start day of 31 becomes 30;
    - an end day of 31 becomes 30 when the adjusted start day is 30.
    """
    d1 = start.day
    d2 = end.day

    # The February checks must run before the 31st-day checks.
    if _is_last_day_of_february(start):
        if _is_last_day_of_february(end):
            d2 = 30
        d1 = 30

    if d1 == 31:
        d1 = 30
    if d2 == 31 and d1 == 30:
        d2 = 30

    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def _thirty_e_360_days(start: date, end: date) -> int:
    """Return 30E/360 days.

    Formula: 360*(Y2-Y1) + 30*(M2-M1) + (D2-D1), with each day 31 capped at 30.
    """
    d1 = 30 if start.day == 31 else start.day
    d2 = 30 if end.day == 31 else end.day
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def _act_act_isda_fraction(start: date, end: date) -> Decimal:
    """Return ACT/ACT ISDA: each year's days divided by that year's length."""
    total = Decimal("0")
    for year in range(start.year, end.year + 1):
        segment_start = max(start, date(year, 1, 1))
        segment_end = min(end, date(year + 1, 1, 1))
        if segment_end <= segment_start:
            continue
        days = (segment_end - segment_start).days
        year_length = 366 if isleap(year) else 365
        total += Decimal(days) / Decimal(year_length)
    return total


def _act_act_icma_fraction(
    start: date,
    end: date,
    ref_start: date | None,
    ref_end: date | None,
    freq: int | None,
) -> Decimal:
    """Return ACT/ACT ICMA for a period inside one reference coupon period.

    Formula: days(start, end) / (days(ref_start, ref_end) * frequency).
    Callers must pass a reference period that contains the calculation period.
    """
    if ref_start is None or ref_end is None or freq is None:
        raise UnsupportedConventionError("ACT_ACT_ICMA requires ref_start, ref_end and freq")
    if freq <= 0:
        raise UnsupportedConventionError("ACT_ACT_ICMA frequency must be positive")
    if ref_end <= ref_start:
        raise UnsupportedConventionError("ACT_ACT_ICMA reference period must be positive")
    if start < ref_start or end > ref_end:
        raise UnsupportedConventionError(
            "ACT_ACT_ICMA calculation period must lie inside the reference period"
        )

    reference_days = (ref_end - ref_start).days
    return Decimal((end - start).days) / (Decimal(reference_days) * Decimal(freq))


def _anniversary(anchor: date, k: int) -> date:
    """Return anchor + k years, always from the original anchor.

    The day is clamped to the last day of the target month so a 29 February
    anchor becomes 28 February in non-leap years without drift.
    """
    year = anchor.year + k
    day = min(anchor.day, monthrange(year, anchor.month)[1])
    return date(year, anchor.month, day)


def _act_act_sebi_fraction(start: date, end: date, anchor: date | None) -> Decimal:
    """Return ACT/ACT SEBI using coupon-year denominators anchored at issue.

    A coupon year is the one-year period between consecutive issue
    anniversaries. Every coupon period inside that year uses the year's actual
    length as its denominator, so all half-yearly, quarterly or monthly periods
    in a leap coupon year use 366. A period spanning multiple coupon years is
    split at the anniversary boundaries and the Decimal segments are summed.
    """
    if anchor is None:
        raise UnsupportedConventionError("ACT_ACT_SEBI requires the issue date as anchor")
    if start < anchor:
        raise UnsupportedConventionError("ACT_ACT_SEBI period starts before the issue date")

    k = start.year - anchor.year
    while _anniversary(anchor, k) > start:
        k -= 1
    while _anniversary(anchor, k + 1) <= start:
        k += 1

    total = Decimal("0")
    cursor = start
    while cursor < end:
        year_start = _anniversary(anchor, k)
        year_end = _anniversary(anchor, k + 1)
        segment_end = min(end, year_end)
        denominator = (year_end - year_start).days
        total += Decimal((segment_end - cursor).days) / Decimal(denominator)
        cursor = segment_end
        k += 1

    return total


def day_count_days(d1: date, d2: date, dc: DayCount | str) -> int:
    """Return the convention-adjusted number of days from d1 to d2.

    Actual conventions return the calendar-day difference. 30/360 conventions
    return the adjusted day count using 30-day months and a 360-day year.
    """
    _require_ordered(d1, d2)
    convention = _coerce_convention(dc)

    if convention is DayCount.THIRTY_360_US:
        return _thirty_360_us_days(d1, d2)
    if convention is DayCount.THIRTY_E_360:
        return _thirty_e_360_days(d1, d2)
    if convention in {
        DayCount.ACT_360,
        DayCount.ACT_365F,
        DayCount.ACT_ACT_ICMA,
        DayCount.ACT_ACT_ISDA,
        DayCount.ACT_ACT_SEBI,
    }:
        return (d2 - d1).days

    raise UnsupportedConventionError(f"unsupported day-count convention: {convention!r}")


def year_fraction(
    d1: date,
    d2: date,
    dc: DayCount | str,
    *,
    ref_start: date | None = None,
    ref_end: date | None = None,
    freq: int | None = None,
    anchor: date | None = None,
) -> Decimal:
    """Return the year fraction from d1 to d2 under a day-count convention.

    The result is a Decimal computed at 40 digits of precision. For
    ACT_ACT_ICMA, ``ref_start``, ``ref_end`` and ``freq`` describe the
    reference coupon period. For ACT_ACT_SEBI, ``anchor`` is the issue date
    that defines the coupon-year boundaries; it is ignored by other
    conventions.
    """
    _require_ordered(d1, d2)
    convention = _coerce_convention(dc)

    # SEBI needs the helper to validate the anchor even for a zero-length period.
    if d1 == d2 and convention is not DayCount.ACT_ACT_SEBI:
        return Decimal("0")

    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        context.rounding = ROUND_HALF_EVEN

        if convention is DayCount.THIRTY_360_US:
            return Decimal(_thirty_360_us_days(d1, d2)) / Decimal(360)
        if convention is DayCount.THIRTY_E_360:
            return Decimal(_thirty_e_360_days(d1, d2)) / Decimal(360)
        if convention is DayCount.ACT_360:
            return Decimal((d2 - d1).days) / Decimal(360)
        if convention is DayCount.ACT_365F:
            return Decimal((d2 - d1).days) / Decimal(365)
        if convention is DayCount.ACT_ACT_ISDA:
            return _act_act_isda_fraction(d1, d2)
        if convention is DayCount.ACT_ACT_ICMA:
            return _act_act_icma_fraction(d1, d2, ref_start, ref_end, freq)
        if convention is DayCount.ACT_ACT_SEBI:
            return _act_act_sebi_fraction(d1, d2, anchor)

        raise UnsupportedConventionError(f"unsupported day-count convention: {convention!r}")
