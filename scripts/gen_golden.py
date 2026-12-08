"""Generate independent golden fixtures (requires QuantLib, not a runtime dependency)."""

from __future__ import annotations

import json
from calendar import monthrange
from collections.abc import Callable
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from pathlib import Path

import QuantLib as ql

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "fixtures" / "golden.json"
PRECISION = 40
ZERO = Decimal("0")
ONE = Decimal("1")
TWO = Decimal("2")
BASIS_POINT = Decimal("0.0001")

DC = {
    "THIRTY_360_US": ql.Thirty360(ql.Thirty360.USA),
    "THIRTY_E_360": ql.Thirty360(ql.Thirty360.European),
    "ACT_360": ql.Actual360(),
    "ACT_365F": ql.Actual365Fixed(),
    "ACT_ACT_ISDA": ql.ActualActual(ql.ActualActual.ISDA),
    "ACT_ACT_ICMA": ql.ActualActual(ql.ActualActual.ISMA),
}
TENOR = {
    1: ql.Period(ql.Annual),
    2: ql.Period(ql.Semiannual),
    4: ql.Period(ql.Quarterly),
    12: ql.Period(ql.Monthly),
}


def _qdate(value: date) -> ql.Date:
    return ql.Date(value.day, value.month, value.year)


def _pydate(value: ql.Date) -> date:
    return date(value.year(), value.month(), value.dayOfMonth())


def _decimal_power(base: Decimal, exponent: Decimal) -> Decimal:
    if exponent == exponent.to_integral_value():
        return base ** int(exponent)
    return (exponent * base.ln()).exp()


def _reference_metrics(
    amount_exponents: list[tuple[Decimal, Decimal]],
    yield_rate: Decimal,
    compounding: int,
    accrued: Decimal,
) -> dict[str, Decimal]:
    """Price and risk from explicit (amount, exponent) cash flows."""
    with localcontext() as context:
        context.prec = PRECISION
        context.rounding = ROUND_HALF_EVEN
        base = ONE + yield_rate / Decimal(compounding)
        dirty = ZERO
        first = ZERO
        second = ZERO
        macaulay_numerator = ZERO
        for amount, exponent in amount_exponents:
            discount = _decimal_power(base, exponent)
            pv = amount / discount
            dirty += pv
            first -= amount * exponent / (
                Decimal(compounding) * _decimal_power(base, exponent + ONE)
            )
            second += amount * exponent * (exponent + ONE) / (
                Decimal(compounding)
                * Decimal(compounding)
                * _decimal_power(base, exponent + TWO)
            )
            macaulay_numerator += (exponent / Decimal(compounding)) * pv

        macaulay = macaulay_numerator / dirty
        modified = macaulay / base
        convexity = second / dirty
        return {
            "clean_price": dirty - accrued,
            "dirty_price": dirty,
            "accrued_interest": accrued,
            "macaulay_duration": macaulay,
            "modified_duration": modified,
            "convexity": convexity,
            "dv01": dirty * modified * BASIS_POINT,
            "yield_elasticity": -modified * yield_rate,
        }


def _actual_days(start: date, end: date) -> int:
    return (end - start).days


def _thirty_e_days(start: date, end: date) -> int:
    d1 = 30 if start.day == 31 else start.day
    d2 = 30 if end.day == 31 else end.day
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def _anniversary(anchor: date, k: int) -> date:
    year = anchor.year + k
    day = min(anchor.day, monthrange(year, anchor.month)[1])
    return date(year, anchor.month, day)


def _sebi_yf(start: date, end: date, anchor: date) -> Decimal:
    """Reference SEBI coupon-year year fraction, independent of the engine."""
    k = start.year - anchor.year
    while _anniversary(anchor, k) > start:
        k -= 1
    while _anniversary(anchor, k + 1) <= start:
        k += 1
    with localcontext() as context:
        context.prec = PRECISION
        total = ZERO
        cursor = start
        while cursor < end:
            year_start = _anniversary(anchor, k)
            year_end = _anniversary(anchor, k + 1)
            segment_end = min(end, year_end)
            total += Decimal((segment_end - cursor).days) / Decimal(
                (year_end - year_start).days
            )
            cursor = segment_end
            k += 1
        return total


def _simple_yf(days: int, denominator: int) -> Decimal:
    with localcontext() as context:
        context.prec = PRECISION
        return Decimal(days) / Decimal(denominator)


def _bond_dict(
    bond_id: str,
    coupon_rate: str,
    frequency: int,
    issue_date: str,
    maturity_date: str,
    day_count: str,
    *,
    first_coupon_date: str | None = None,
    end_of_month: bool = False,
    face: str = "100",
    redemption: str = "100",
) -> dict[str, object]:
    return {
        "bond_id": bond_id,
        "face": face,
        "coupon_rate": coupon_rate,
        "frequency": frequency,
        "issue_date": issue_date,
        "maturity_date": maturity_date,
        "day_count": day_count,
        "coupon_bdc": "FOLLOWING",
        "maturity_bdc": "PRECEDING",
        "first_coupon_date": first_coupon_date,
        "end_of_month": end_of_month,
        "redemption": redemption,
    }


def _case(
    bond: dict[str, object],
    settlement: date,
    yield_rate: Decimal,
    compounding: int,
    metrics: dict[str, Decimal],
    source: str,
) -> dict[str, object]:
    return {
        "case_id": f"{bond['bond_id']}",
        "source": source,
        "bond": bond,
        "settlement": settlement.isoformat(),
        "yield": str(yield_rate),
        "compounding": compounding,
        "clean_price": str(metrics["clean_price"]),
        "dirty_price": str(metrics["dirty_price"]),
        "accrued_interest": str(metrics["accrued_interest"]),
        "macaulay_duration": str(metrics["macaulay_duration"]),
        "modified_duration": str(metrics["modified_duration"]),
        "convexity": str(metrics["convexity"]),
        "dv01": str(metrics["dv01"]),
        "yield_elasticity": str(metrics["yield_elasticity"]),
    }


def _quantlib_case(
    bond: dict[str, object],
    settlement: date,
    yield_rate: Decimal,
    compounding: int,
) -> dict[str, object]:
    """Build a reference case from QuantLib schedule and cash flows."""
    issue = date.fromisoformat(str(bond["issue_date"]))
    maturity = date.fromisoformat(str(bond["maturity_date"]))
    frequency = int(bond["frequency"])
    day_count = str(bond["day_count"])
    day_counter = DC[day_count]
    end_of_month = bool(bond["end_of_month"])

    schedule = ql.Schedule(
        _qdate(issue),
        _qdate(maturity),
        TENOR[frequency],
        ql.NullCalendar(),
        ql.Unadjusted,
        ql.Unadjusted,
        ql.DateGeneration.Backward,
        end_of_month,
    )
    fixed = ql.FixedRateBond(
        0,
        100.0,
        schedule,
        [float(Decimal(str(bond["coupon_rate"])))],
        day_counter,
        ql.Unadjusted,
        100.0,
        _qdate(issue),
    )

    schedule_dates = [_pydate(value) for value in schedule]
    previous = max(value for value in schedule_dates if value <= settlement)
    next_coupon = min(value for value in schedule_dates if value > settlement)
    period_days = day_counter.dayCount(_qdate(previous), _qdate(next_coupon))
    stub_days = day_counter.dayCount(_qdate(settlement), _qdate(next_coupon))
    w = Decimal(stub_days) / Decimal(period_days)

    flows: dict[date, float] = {}
    for cashflow in fixed.cashflows():
        flow_date = _pydate(cashflow.date())
        if flow_date > settlement:
            flows[flow_date] = flows.get(flow_date, 0.0) + cashflow.amount()

    amount_exponents = [
        (
            Decimal(str(flows[flow_date])),
            (w + Decimal(index)) * Decimal(compounding) / Decimal(frequency),
        )
        for index, flow_date in enumerate(sorted(flows))
    ]
    accrued = Decimal(str(fixed.accruedAmount(_qdate(settlement))))
    metrics = _reference_metrics(amount_exponents, yield_rate, compounding, accrued)

    source = "quantlib-cashflows"
    return _case(bond, settlement, yield_rate, compounding, metrics, source)


def _coupon_hand_case(
    bond: dict[str, object],
    coupon_dates: list[date],
    coupon_amounts: list[Decimal],
    settlement: date,
    yield_rate: Decimal,
    compounding: int,
    day_count_days: Callable[[date, date], int],
    accrued_yf: Callable[[date, date], Decimal],
) -> dict[str, object]:
    """Build a hand case from explicit coupon dates and amounts."""
    issue = date.fromisoformat(str(bond["issue_date"]))
    maturity = date.fromisoformat(str(bond["maturity_date"]))
    frequency = int(bond["frequency"])
    coupon_rate = Decimal(str(bond["coupon_rate"]))
    face = Decimal(str(bond["face"]))
    redemption = Decimal(str(bond["redemption"]))

    previous = issue
    if settlement >= coupon_dates[0]:
        previous = max(value for value in coupon_dates if value <= settlement)
    next_coupon = min(value for value in coupon_dates if value > settlement)
    period_days = day_count_days(previous, next_coupon)
    stub_days = day_count_days(settlement, next_coupon)
    w = Decimal(stub_days) / Decimal(period_days)

    remaining = [
        (value, amount)
        for value, amount in zip(coupon_dates, coupon_amounts, strict=False)
        if value > settlement
    ]
    amount_exponents: list[tuple[Decimal, Decimal]] = []
    for index, (flow_date, amount) in enumerate(remaining):
        cash = amount + (redemption if flow_date == maturity else ZERO)
        amount_exponents.append(
            (cash, (w + Decimal(index)) * Decimal(compounding) / Decimal(frequency))
        )

    accrued = face * coupon_rate * accrued_yf(previous, settlement)
    metrics = _reference_metrics(amount_exponents, yield_rate, compounding, accrued)
    return _case(bond, settlement, yield_rate, compounding, metrics, "hand")


def _zero_hand_case(
    bond: dict[str, object],
    settlement: date,
    yield_rate: Decimal,
    compounding: int,
    yf: Decimal,
) -> dict[str, object]:
    redemption = Decimal(str(bond["redemption"]))
    exponent = yf * Decimal(compounding)
    metrics = _reference_metrics(
        [(redemption, exponent)],
        yield_rate,
        compounding,
        ZERO,
    )
    return _case(bond, settlement, yield_rate, compounding, metrics, "hand")


def _quantlib_cases() -> list[dict[str, object]]:
    specs = [
        (
            _bond_dict("QL-A", "0.07", 1, "2020-01-15", "2030-01-15", "THIRTY_E_360"),
            date(2025, 6, 16),
            Decimal("0.071"),
        ),
        (
            _bond_dict("QL-B", "0.0825", 2, "2020-01-15", "2030-01-15", "THIRTY_E_360"),
            date(2025, 9, 1),
            Decimal("0.055"),
        ),
        (
            _bond_dict("QL-C", "0.078", 4, "2020-01-15", "2030-01-15", "THIRTY_E_360"),
            date(2026, 2, 15),
            Decimal("0.09"),
        ),
        (
            _bond_dict("QL-D", "0.07", 12, "2024-01-15", "2027-01-15", "THIRTY_E_360"),
            date(2025, 12, 1),
            Decimal("0.03"),
        ),
        (
            _bond_dict(
                "QL-E",
                "0.074",
                2,
                "2020-02-29",
                "2030-02-28",
                "THIRTY_E_360",
                end_of_month=True,
            ),
            date(2026, 6, 16),
            Decimal("0.12"),
        ),
        (
            _bond_dict("QL-F", "0.0675", 1, "2015-01-08", "2045-01-08", "THIRTY_E_360"),
            date(2025, 6, 16),
            Decimal("0.065"),
        ),
    ]
    conventions = [
        "THIRTY_360_US",
        "THIRTY_E_360",
        "ACT_360",
        "ACT_365F",
        "ACT_ACT_ISDA",
        "ACT_ACT_ICMA",
    ]
    cases: list[dict[str, object]] = []
    for bond, settlement, yield_rate in specs:
        for convention in conventions:
            variant = dict(bond)
            variant["bond_id"] = f"{bond['bond_id']}-{convention}"
            variant["day_count"] = convention
            cases.append(
                _quantlib_case(
                    variant,
                    settlement,
                    yield_rate,
                    int(variant["frequency"]),
                )
            )
    return cases


def _sebi_regular_cases() -> list[dict[str, object]]:
    issue = date(2016, 1, 1)
    maturity = date(2020, 1, 1)
    coupon_dates = [
        date(2016, 7, 1),
        date(2017, 1, 1),
        date(2017, 7, 1),
        date(2018, 1, 1),
        date(2018, 7, 1),
        date(2019, 1, 1),
        date(2019, 7, 1),
        date(2020, 1, 1),
    ]
    coupon_rate = Decimal("0.08")
    amounts: list[Decimal] = []
    previous = issue
    for coupon_date in coupon_dates:
        amounts.append(
            Decimal("100") * coupon_rate * _sebi_yf(previous, coupon_date, issue)
        )
        previous = coupon_date
    bond = _bond_dict(
        "HAND-SEBI-2016",
        "0.08",
        2,
        issue.isoformat(),
        maturity.isoformat(),
        "ACT_ACT_SEBI",
    )
    return [
        _coupon_hand_case(
            bond,
            coupon_dates,
            amounts,
            date(2016, 4, 1),
            Decimal("0.08"),
            2,
            _actual_days,
            lambda start, end: _sebi_yf(start, end, issue),
        )
    ]


def _sebi_stub_cases() -> list[dict[str, object]]:
    cases: list[dict[str, object]] = []

    issue = date(2024, 1, 15)
    maturity = date(2030, 1, 15)
    coupon_dates = []
    cursor = date(2025, 7, 15)
    while cursor <= maturity:
        coupon_dates.append(cursor)
        month = cursor.month + 6
        year = cursor.year + (month - 1) // 12
        month = (month - 1) % 12 + 1
        cursor = date(year, month, 15)
    amounts: list[Decimal] = []
    previous = issue
    for coupon_date in coupon_dates:
        amounts.append(
            Decimal("100") * Decimal("0.08") * _sebi_yf(previous, coupon_date, issue)
        )
        previous = coupon_date
    bond = _bond_dict(
        "HAND-SEBI-LONG-STUB",
        "0.08",
        2,
        issue.isoformat(),
        maturity.isoformat(),
        "ACT_ACT_SEBI",
        first_coupon_date=coupon_dates[0].isoformat(),
    )
    cases.append(
        _coupon_hand_case(
            bond,
            coupon_dates,
            amounts,
            date(2025, 6, 16),
            Decimal("0.082"),
            2,
            _actual_days,
            lambda start, end: _sebi_yf(start, end, issue),
        )
    )

    issue = date(2024, 2, 29)
    maturity = date(2030, 2, 28)
    coupon_dates = [
        date(2025, 2, 28),
        date(2026, 2, 28),
        date(2027, 2, 28),
        date(2028, 2, 29),
        date(2029, 2, 28),
        date(2030, 2, 28),
    ]
    amounts = []
    previous = issue
    for coupon_date in coupon_dates:
        amounts.append(
            Decimal("100") * Decimal("0.074") * _sebi_yf(previous, coupon_date, issue)
        )
        previous = coupon_date
    bond = _bond_dict(
        "HAND-SEBI-EOM-LEAP",
        "0.074",
        1,
        issue.isoformat(),
        maturity.isoformat(),
        "ACT_ACT_SEBI",
        end_of_month=True,
    )
    cases.append(
        _coupon_hand_case(
            bond,
            coupon_dates,
            amounts,
            date(2025, 6, 16),
            Decimal("0.0755"),
            1,
            _actual_days,
            lambda start, end: _sebi_yf(start, end, issue),
        )
    )
    return cases


def _thirty_stub_case() -> dict[str, object]:
    issue = date(2024, 11, 15)
    maturity = date(2030, 1, 15)
    coupon_dates = [
        date(2025, 1, 15),
        date(2025, 7, 15),
        date(2026, 1, 15),
        date(2026, 7, 15),
        date(2027, 1, 15),
        date(2027, 7, 15),
        date(2028, 1, 15),
        date(2028, 7, 15),
        date(2029, 1, 15),
        date(2029, 7, 15),
        date(2030, 1, 15),
    ]
    amounts: list[Decimal] = []
    previous = issue
    for coupon_date in coupon_dates:
        amounts.append(
            Decimal("100")
            * Decimal("0.08")
            * _simple_yf(_thirty_e_days(previous, coupon_date), 360)
        )
        previous = coupon_date
    bond = _bond_dict(
        "HAND-30E-SHORT-STUB",
        "0.08",
        2,
        issue.isoformat(),
        maturity.isoformat(),
        "THIRTY_E_360",
        first_coupon_date=coupon_dates[0].isoformat(),
    )
    return _coupon_hand_case(
        bond,
        coupon_dates,
        amounts,
        date(2025, 6, 16),
        Decimal("0.0805"),
        2,
        _thirty_e_days,
        lambda start, end: _simple_yf(_thirty_e_days(start, end), 360),
    )


def _zero_cases() -> list[dict[str, object]]:
    cases: list[dict[str, object]] = []
    settlement = date(2025, 6, 16)
    specs = [
        ("HAND-ZERO-ACT365", "ACT_365F", 365),
        ("HAND-ZERO-ACT360", "ACT_360", 360),
        ("HAND-ZERO-30E", "THIRTY_E_360", 360),
    ]
    for bond_id, day_count, denominator in specs:
        issue = date(2024, 1, 15)
        maturity = date(2026, 1, 15)
        bond = _bond_dict(
            bond_id,
            "0",
            0,
            issue.isoformat(),
            maturity.isoformat(),
            day_count,
        )
        if day_count == "THIRTY_E_360":
            yf = _simple_yf(_thirty_e_days(settlement, maturity), denominator)
        else:
            yf = _simple_yf(_actual_days(settlement, maturity), denominator)
        cases.append(_zero_hand_case(bond, settlement, Decimal("0.07"), 1, yf))
    return cases


def main() -> int:
    cases = _quantlib_cases()
    cases.extend(_sebi_regular_cases())
    cases.extend(_sebi_stub_cases())
    cases.append(_thirty_stub_case())
    cases.extend(_zero_cases())

    if len(cases) < 40:
        raise RuntimeError(f"expected at least 40 cases, got {len(cases)}")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_by": "scripts/gen_golden.py",
        "quantlib_version": ql.__version__,
        "case_count": len(cases),
        "cases": cases,
    }
    OUTPUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(cases)} golden cases to {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
