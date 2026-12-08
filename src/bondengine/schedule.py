"""Cash-flow schedule generation and coupon-date lookup."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from dateutil.relativedelta import relativedelta

from bondengine.calendar import BusinessDayCalendar, adjust_date
from bondengine.daycount import year_fraction
from bondengine.errors import InvalidTermSheetError, SettlementOutOfRangeError
from bondengine.models import Bond, CashFlow, DayCount

__all__ = ["generate_schedule", "previous_next_coupon"]

_DECIMAL_PRECISION = 40


def _add_months(anchor: date, months: int, end_of_month: bool) -> date:
    """Add calendar months, optionally forcing the result to month-end."""
    if end_of_month:
        return anchor + relativedelta(months=months, day=31)
    return anchor + relativedelta(months=months)


def _regular_dates(bond: Bond, *, include_before_issue: bool = False) -> list[date]:
    """Generate regular coupon dates backward from maturity.

    The result is sorted and includes maturity. Dates after issue are included;
    one date on or before issue is included only when ``include_before_issue``
    is true, which is needed to define ACT/ACT ICMA reference periods.
    """
    if bond.frequency == 0:
        raise InvalidTermSheetError("zero-coupon bonds do not have a coupon schedule")

    step_months = 12 // bond.frequency
    dates = [bond.maturity_date]
    offset = 1
    while True:
        candidate = _add_months(bond.maturity_date, -offset * step_months, bond.end_of_month)
        if candidate > bond.issue_date:
            dates.append(candidate)
        else:
            if include_before_issue:
                dates.append(candidate)
            break
        offset += 1

    return sorted(dates)


def _coupon_dates(bond: Bond) -> list[date]:
    """Return the actual unadjusted coupon dates, including maturity."""
    if bond.frequency == 0:
        return [bond.maturity_date]

    regular = [value for value in _regular_dates(bond) if value > bond.issue_date]
    if bond.first_coupon_date is None:
        dates = regular
    else:
        first = bond.first_coupon_date
        dates = [value for value in regular if value >= first]
        if not dates or dates[0] != first:
            dates.insert(0, first)
        dates = sorted(set(dates))

    if not dates or dates[-1] != bond.maturity_date:
        raise InvalidTermSheetError("coupon schedule must end on maturity_date")
    if dates[0] <= bond.issue_date:
        raise InvalidTermSheetError("coupon schedule must start after issue_date")
    if any(right <= left for left, right in zip(dates, dates[1:], strict=False)):
        raise InvalidTermSheetError("coupon schedule dates must be strictly increasing")
    return dates


def _quasi_coupon_dates(bond: Bond) -> list[date]:
    """Return regular coupon dates including one on or before issue.

    ACT/ACT ICMA needs the full quasi-coupon period that contains a short stub.
    """
    return _regular_dates(bond, include_before_issue=True)


def _icma_fraction(
    start: date,
    end: date,
    quasi_dates: list[date],
    frequency: int,
    anchor: date,
) -> Decimal:
    """Sum ACT/ACT ICMA fractions across quasi-coupon periods.

    Each segment is measured against the quasi-coupon period that contains it;
    a long first stub can therefore span more than one reference period. The
    anchor is passed through for consistency but is ignored by ACT_ACT_ICMA.
    """
    split_dates = [start]
    split_dates.extend(value for value in quasi_dates if start < value < end)
    split_dates.append(end)

    total = Decimal("0")
    for segment_start, segment_end in zip(split_dates, split_dates[1:], strict=False):
        for reference_start, reference_end in zip(
            quasi_dates, quasi_dates[1:], strict=False
        ):
            if reference_start <= segment_start < reference_end:
                if segment_end > reference_end:
                    raise InvalidTermSheetError("ICMA segment exceeds its reference period")
                total += year_fraction(
                    segment_start,
                    segment_end,
                    DayCount.ACT_ACT_ICMA,
                    ref_start=reference_start,
                    ref_end=reference_end,
                    freq=frequency,
                    anchor=anchor,
                )
                break
        else:
            raise InvalidTermSheetError("could not locate an ICMA reference period")

    return total


def _coupon_fraction(
    bond: Bond,
    start: date,
    end: date,
    quasi_dates: list[date],
) -> Decimal:
    """Return the year fraction used to size one coupon payment."""
    if bond.day_count is DayCount.ACT_ACT_ICMA:
        return _icma_fraction(start, end, quasi_dates, bond.frequency, bond.issue_date)
    return year_fraction(
        start,
        end,
        bond.day_count,
        freq=bond.frequency,
        anchor=bond.issue_date,
    )


def _coupon_amount(
    bond: Bond,
    start: date,
    end: date,
    quasi_dates: list[date],
) -> Decimal:
    """Return F * c * year_fraction for one period, without intermediate rounding."""
    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        context.rounding = ROUND_HALF_EVEN
        fraction = _coupon_fraction(bond, start, end, quasi_dates)
        return bond.face * bond.coupon_rate * fraction


def generate_schedule(bond: Bond, calendar: BusinessDayCalendar) -> list[CashFlow]:
    """Generate the bond's cash-flow schedule.

    Accrual dates are unadjusted. Payment dates are adjusted with the bond's
    coupon convention, except the final flow, which uses the maturity
    convention. Coupon amounts are computed on the unadjusted periods, so a
    payment-date adjustment never changes the coupon amount.
    """
    if bond.frequency == 0:
        payment_date = adjust_date(bond.maturity_date, bond.maturity_bdc, calendar)
        return [
            CashFlow(
                accrual_start=bond.issue_date,
                accrual_end=bond.maturity_date,
                payment_date=payment_date,
                coupon=Decimal("0"),
                principal=bond.redemption,
            )
        ]

    coupon_dates = _coupon_dates(bond)
    quasi_dates = _quasi_coupon_dates(bond) if bond.day_count is DayCount.ACT_ACT_ICMA else []

    schedule: list[CashFlow] = []
    previous = bond.issue_date
    for coupon_date in coupon_dates:
        is_maturity = coupon_date == bond.maturity_date
        payment_convention = bond.maturity_bdc if is_maturity else bond.coupon_bdc
        schedule.append(
            CashFlow(
                accrual_start=previous,
                accrual_end=coupon_date,
                payment_date=adjust_date(coupon_date, payment_convention, calendar),
                coupon=_coupon_amount(bond, previous, coupon_date, quasi_dates),
                principal=bond.redemption if is_maturity else Decimal("0"),
            )
        )
        previous = coupon_date

    return schedule


def previous_next_coupon(bond: Bond, settlement: date) -> tuple[date, date]:
    """Return the previous and next unadjusted coupon dates around settlement.

    At issue, the previous date is the issue date. On a coupon date, that date
    is both the previous coupon and the start of the next accrual period. At
    maturity, both dates are maturity.
    """
    if settlement < bond.issue_date or settlement > bond.maturity_date:
        raise SettlementOutOfRangeError(
            f"settlement {settlement} is outside [{bond.issue_date}, {bond.maturity_date}]"
        )

    if bond.frequency == 0:
        if settlement == bond.maturity_date:
            return bond.maturity_date, bond.maturity_date
        return bond.issue_date, bond.maturity_date

    coupon_dates = _coupon_dates(bond)
    if settlement < coupon_dates[0]:
        return bond.issue_date, coupon_dates[0]
    if settlement in coupon_dates:
        index = coupon_dates.index(settlement)
        next_date = coupon_dates[index + 1] if index + 1 < len(coupon_dates) else settlement
        return settlement, next_date

    previous = max(value for value in coupon_dates if value < settlement)
    next_date = min(value for value in coupon_dates if value > settlement)
    return previous, next_date
