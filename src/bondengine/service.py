"""Stateless application service over the frozen pricing engine.

Every function here is pure: it validates a DTO, calls the core library, and maps
the result onto a response DTO. No clock reads, no file writes, no business logic
that the core does not already own.

The one bounded piece of state is the schedule memo below. It is keyed on an
immutable ``(Bond, date)`` pair and can be cleared or bypassed by callers.
"""

from __future__ import annotations

import csv
import io
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Decimal, localcontext
from functools import lru_cache
from time import perf_counter_ns
from typing import Any

from pydantic import ValidationError

from bondengine import batch as core_batch
from bondengine import pricing as core_pricing
from bondengine import risk as core_risk
from bondengine import schedule as core_schedule
from bondengine import yield_solver as core_yield
from bondengine.calendar import WeekendCalendar
from bondengine.dto import (
    BOND_ID_PATTERN,
    BatchItem,
    BatchResponse,
    BatchRow,
    BatchRowResult,
    BatchTotals,
    BondRequest,
    ConventionOption,
    ConventionsResponse,
    CurvePoint,
    CurveRequest,
    CurveResponse,
    FrequencyOption,
    InstrumentDefault,
    PriceRequest,
    PriceResponse,
    RiskRequest,
    RiskResponse,
    ScheduleFlow,
    ScheduleRequest,
    ScheduleResponse,
    ServiceError,
    TangentSegment,
    YieldRequest,
    YieldResponse,
    service_error_from_exception,
)
from bondengine.errors import BondEngineError
from bondengine.models import BDC, Bond, CashFlow, DayCount, PriceResult, RiskResult

__all__ = [
    "DEFAULT_MAX_BATCH",
    "MAX_BATCH_BYTES",
    "MAX_CURVE_POINTS",
    "bond_risk",
    "cash_flow_schedule",
    "clear_schedule_cache",
    "list_conventions",
    "price_batch",
    "price_bond",
    "price_curve",
    "yield_from_price",
]

DEFAULT_MAX_BATCH = 5000
MAX_BATCH_BYTES = 5_242_880
MAX_CURVE_POINTS = 500
YIELD_FLOOR = Decimal("-1")
_PRECISION = 40
_ONE_MILLISECOND = Decimal("0.001")
_NANOSECONDS_PER_MILLISECOND = Decimal(1_000_000)
_BOND_ID_RE = re.compile(BOND_ID_PATTERN)


@dataclass(frozen=True)
class _BatchEntry:
    """One parsed batch row: a valid item or a row-local error plus its echoed id."""

    bond_id: str | None
    item: BatchItem | ServiceError

# Column names accepted by the batch CSV path: the bond term-sheet columns from
# ``data/sample_bonds.csv`` plus the quote and settlement columns.
BOND_COLUMNS = (
    "bond_id",
    "face",
    "coupon_rate",
    "frequency",
    "issue_date",
    "maturity_date",
    "day_count",
    "coupon_bdc",
    "maturity_bdc",
    "first_coupon_date",
    "end_of_month",
    "redemption",
)
BATCH_COLUMNS = (*BOND_COLUMNS, "yield_rate", "settlement")

_DAY_COUNT_SUMMARIES: tuple[tuple[DayCount, str], ...] = (
    (DayCount.THIRTY_360_US, "US 30/360 bond basis, including the February rules."),
    (DayCount.THIRTY_E_360, "European 30/360, used for Indian G-Secs."),
    (DayCount.ACT_360, "Actual days over a 360-day year."),
    (DayCount.ACT_365F, "Actual days over a fixed 365-day year."),
    (DayCount.ACT_ACT_ICMA, "Actual over actual, split by coupon reference periods."),
    (DayCount.ACT_ACT_ISDA, "Actual over actual, split by calendar year."),
    (DayCount.ACT_ACT_SEBI, "Actual over actual, split by SEBI coupon year."),
)

_BDC_SUMMARIES: tuple[tuple[BDC, str], ...] = (
    (BDC.UNADJUSTED, "Use the scheduled date even if it is a weekend."),
    (BDC.FOLLOWING, "Roll forward to the next business day."),
    (BDC.MODIFIED_FOLLOWING, "Roll forward, but stay inside the month."),
    (BDC.PRECEDING, "Roll back to the previous business day."),
)

_FREQUENCY_SUMMARIES: tuple[tuple[int, str, str], ...] = (
    (0, "none", "Zero-coupon; a single redemption cash flow."),
    (1, "yearly", "One coupon per year."),
    (2, "half-yearly", "Two coupons per year."),
    (4, "quarterly", "Four coupons per year."),
    (12, "monthly", "Twelve coupons per year."),
)

_INSTRUMENT_DEFAULTS: tuple[tuple[str, dict[str, object]], ...] = (
    (
        "indian_ncd",
        {
            "day_count": DayCount.ACT_ACT_SEBI,
            "frequency": 2,
            "coupon_bdc": BDC.FOLLOWING,
            "maturity_bdc": BDC.PRECEDING,
            "summary": "Corporate bond or NCD: half-yearly coupons, ACT/ACT SEBI.",
        },
    ),
    (
        "g_sec",
        {
            "day_count": DayCount.THIRTY_E_360,
            "frequency": 2,
            "coupon_bdc": BDC.FOLLOWING,
            "maturity_bdc": BDC.PRECEDING,
            "summary": "Government security: half-yearly coupons, 30E/360.",
        },
    ),
    (
        "t_bill",
        {
            "day_count": DayCount.ACT_365F,
            "frequency": 0,
            "coupon_bdc": BDC.FOLLOWING,
            "maturity_bdc": BDC.PRECEDING,
            "summary": "Treasury bill: discount instrument, ACT/365F, no coupons.",
        },
    ),
    (
        "zero_coupon",
        {
            "day_count": DayCount.ACT_365F,
            "frequency": 0,
            "coupon_bdc": BDC.FOLLOWING,
            "maturity_bdc": BDC.PRECEDING,
            "summary": "Zero-coupon bond: single redemption, ACT/365F.",
        },
    ),
)


def _to_bond(request: BondRequest, *, field: str = "bond") -> Bond:
    """Build the core ``Bond`` and map any domain failure to a service error."""
    try:
        return request.to_bond()
    except ValidationError as exc:
        raise service_error_from_exception(exc, field=field) from exc


def _guarded(call, *args, **kwargs):
    """Call the core, translating any engine exception into a service error."""
    try:
        return call(*args, **kwargs)
    except (BondEngineError, ArithmeticError, TypeError, ValueError) as exc:
        raise service_error_from_exception(exc) from exc


def list_conventions() -> ConventionsResponse:
    """Return the supported conventions, straight from the core enums."""
    return ConventionsResponse(
        day_counts=[
            ConventionOption(value=member.value, summary=summary)
            for member, summary in _DAY_COUNT_SUMMARIES
        ],
        business_day_conventions=[
            ConventionOption(value=member.value, summary=summary)
            for member, summary in _BDC_SUMMARIES
        ],
        frequencies=[
            FrequencyOption(value=value, label=label, summary=summary)
            for value, label, summary in _FREQUENCY_SUMMARIES
        ],
        instrument_defaults={
            name: InstrumentDefault(**spec) for name, spec in _INSTRUMENT_DEFAULTS
        },
    )


def _price_response(result: PriceResult, bond: Bond) -> PriceResponse:
    """Map a core ``PriceResult`` onto the wire response."""
    return PriceResponse(
        bond_id=result.bond_id,
        settlement=result.settlement,
        yield_rate=result.yield_rate,
        clean_price=result.clean_price,
        accrued_interest=result.accrued_interest,
        dirty_price=result.dirty_price,
        day_count_used=bond.day_count,
        compounding=core_pricing.compounding_frequency(bond, None),
    )


def price_bond(request: PriceRequest) -> PriceResponse:
    """Price a bond from a nominal annual yield."""
    bond = _to_bond(request.bond)
    result = _guarded(
        core_pricing.price_from_yield,
        bond,
        request.settlement,
        request.yield_rate,
        request.compounding,
    )
    return _price_response(result, bond)


def yield_from_price(request: YieldRequest) -> YieldResponse:
    """Solve the nominal annual yield that reproduces a clean price."""
    bond = _to_bond(request.bond)
    solved = _guarded(
        core_yield.yield_from_price,
        bond,
        request.settlement,
        request.clean_price,
        request.compounding,
    )
    return YieldResponse(
        bond_id=bond.bond_id,
        settlement=request.settlement,
        clean_price=request.clean_price,
        yield_rate=solved,
        day_count_used=bond.day_count,
    )


def bond_risk(request: RiskRequest) -> RiskResponse:
    """Return duration, convexity, DV01 and yield elasticity per 100 face."""
    bond = _to_bond(request.bond)
    result = _guarded(
        core_risk.risk_measures,
        bond,
        request.settlement,
        request.yield_rate,
    )
    return RiskResponse(
        bond_id=result.bond_id,
        settlement=result.settlement,
        yield_rate=result.yield_rate,
        macaulay_duration=result.macaulay_duration,
        modified_duration=result.modified_duration,
        convexity=result.convexity,
        dv01=result.dv01,
        yield_elasticity=result.yield_elasticity,
        day_count_used=bond.day_count,
    )


def _schedule(bond: Bond, settlement: date) -> tuple[CashFlow, ...]:
    """Build the immutable cash-flow schedule for one bond."""
    return tuple(core_schedule.generate_schedule(bond, WeekendCalendar()))


@lru_cache(maxsize=1024)
def _cached_schedule(bond: Bond, settlement: date) -> tuple[CashFlow, ...]:
    """Memoized schedule; the key is the frozen bond plus its settlement date."""
    return _schedule(bond, settlement)


def clear_schedule_cache() -> None:
    """Drop every memoized schedule."""
    _cached_schedule.cache_clear()


def cash_flow_schedule(
    request: ScheduleRequest,
    *,
    use_cache: bool = True,
) -> ScheduleResponse:
    """Return the bond's cash-flow schedule.

    ``use_cache=False`` recomputes from scratch; both paths must be identical.
    """
    bond = _to_bond(request.bond)
    flows = _guarded(
        _cached_schedule if use_cache else _schedule,
        bond,
        request.settlement,
    )
    return ScheduleResponse(
        bond_id=bond.bond_id,
        settlement=request.settlement,
        cash_flows=[
            ScheduleFlow(
                accrual_start=flow.accrual_start,
                accrual_end=flow.accrual_end,
                unadjusted_date=flow.accrual_end,
                payment_date=flow.payment_date,
                amount=flow.amount,
                adjusted=flow.payment_date != flow.accrual_end,
            )
            for flow in flows
        ],
        day_count_used=bond.day_count,
    )


def _curve_grid(anchor: Decimal, span: Decimal, step: Decimal) -> list[Decimal]:
    """Build the symmetric yield grid, clamping every point above the floor."""
    if span < 0:
        raise ServiceError("bad_request", "span must not be negative.", field="span")
    if step <= 0:
        raise ServiceError("bad_request", "step must be positive.", field="step")
    steps = int((span / step).to_integral_value(rounding=ROUND_FLOOR))
    if 2 * steps + 1 > MAX_CURVE_POINTS:
        raise ServiceError(
            "bad_request",
            f"The curve grid exceeds {MAX_CURVE_POINTS} points; increase step or reduce span.",
            field="step",
        )
    grid = [anchor + Decimal(offset) * step for offset in range(-steps, steps + 1)]
    clamped = [value for value in grid if value > YIELD_FLOOR]
    if not clamped:
        raise ServiceError(
            "invalid_term_sheet",
            "yield must be greater than -1.",
            field="yield",
        )
    return clamped


def price_curve(request: CurveRequest) -> CurveResponse:
    """Return the exact price-yield grid and its first-order tangent at the anchor."""
    bond = _to_bond(request.bond)
    if request.yield_rate <= YIELD_FLOOR:
        raise ServiceError(
            "invalid_term_sheet",
            "yield must be greater than -1.",
            field="yield",
        )

    grid = _curve_grid(request.yield_rate, request.span, request.step)
    points = [
        CurvePoint(
            yield_rate=value,
            price=_guarded(
                core_pricing.price_from_yield,
                bond,
                request.settlement,
                value,
                request.compounding,
            ).clean_price,
        )
        for value in grid
    ]
    anchor_price = _guarded(
        core_pricing.price_from_yield,
        bond,
        request.settlement,
        request.yield_rate,
        request.compounding,
    ).clean_price

    compounding = core_pricing.compounding_frequency(bond, request.compounding)
    _, slope = _guarded(
        core_pricing.dirty_price_and_derivative,
        bond,
        request.settlement,
        request.yield_rate,
        compounding,
    )
    yield_start, yield_end = grid[0], grid[-1]
    tangent = TangentSegment(
        yield_start=yield_start,
        price_start=anchor_price + slope * (yield_start - request.yield_rate),
        yield_end=yield_end,
        price_end=anchor_price + slope * (yield_end - request.yield_rate),
        slope=slope,
    )

    return CurveResponse(
        bond_id=bond.bond_id,
        settlement=request.settlement,
        points=points,
        anchor=CurvePoint(yield_rate=request.yield_rate, price=anchor_price),
        tangent=tangent,
        par_yield=bond.coupon_rate if bond.frequency > 0 else None,
        day_count_used=bond.day_count,
    )


def _max_batch_rows() -> int:
    """Read the row cap from ``BONDENGINE_MAX_BATCH``, defaulting to 5000."""
    raw = os.environ.get("BONDENGINE_MAX_BATCH", "").strip()
    if not raw:
        return DEFAULT_MAX_BATCH
    try:
        value = int(raw)
    except ValueError as exc:
        raise ServiceError(
            "internal_error",
            "BONDENGINE_MAX_BATCH must be an integer.",
        ) from exc
    if value < 1:
        raise ServiceError("internal_error", "BONDENGINE_MAX_BATCH must be positive.")
    return value


def _max_batch_bytes() -> int:
    """Read the byte cap from ``BONDENGINE_MAX_BATCH_BYTES``, defaulting to 5 MB."""
    raw = os.environ.get("BONDENGINE_MAX_BATCH_BYTES", "").strip()
    if not raw:
        return MAX_BATCH_BYTES
    try:
        value = int(raw)
    except ValueError as exc:
        raise ServiceError(
            "internal_error",
            "BONDENGINE_MAX_BATCH_BYTES must be an integer.",
        ) from exc
    if value < 1:
        raise ServiceError(
            "internal_error",
            "BONDENGINE_MAX_BATCH_BYTES must be positive.",
        )
    return value


def _echo_bond_id(value: str | None) -> str | None:
    """Echo a raw bond id only when it already satisfies the public pattern."""
    text = (value or "").strip()
    return text if _BOND_ID_RE.fullmatch(text) else None


def _echo_bond_id_from_payload(entry: object) -> str | None:
    """Best-effort bond id for a mapping that failed validation."""
    if not isinstance(entry, Mapping):
        return None
    bond = entry.get("bond")
    if not isinstance(bond, Mapping):
        return None
    value = bond.get("bond_id")
    return _echo_bond_id(value if isinstance(value, str) else None)


def _batch_item_from_row(row: dict[str, str | None]) -> _BatchEntry:
    """Build one batch item from a CSV row, keeping the failure local to the row."""
    cells = {
        (key or "").strip(): ("" if value is None else str(value).strip())
        for key, value in row.items()
    }
    bond_id = _echo_bond_id(cells.get("bond_id"))
    bond_fields: dict[str, object] = {
        name: cells[name] for name in BOND_COLUMNS if cells.get(name)
    }
    # CSV cells are text, but ``frequency`` is a Literal[int] in the core and Pydantic
    # will not coerce "2" for a literal. Convert the one numeric column explicitly.
    frequency = cells.get("frequency")
    if frequency:
        try:
            bond_fields["frequency"] = int(frequency)
        except ValueError:
            return _BatchEntry(
                bond_id=bond_id,
                item=ServiceError(
                    "invalid_term_sheet",
                    f"bond.frequency: {frequency!r} is not an integer frequency.",
                    field="bond.frequency",
                ),
            )
    payload: dict[str, object] = {
        "bond": bond_fields,
        "yield": cells.get("yield_rate", ""),
        "settlement": cells.get("settlement") or None,
    }
    try:
        return _BatchEntry(bond_id=bond_id, item=BatchItem.model_validate(payload))
    except ValidationError as exc:
        return _BatchEntry(
            bond_id=bond_id,
            item=service_error_from_exception(exc),
        )


def _batch_items_from_csv(raw: bytes) -> list[_BatchEntry]:
    """Parse the batch CSV, rejecting only file-level problems."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ServiceError(
            "bad_request",
            "The batch file must be UTF-8 encoded CSV.",
        ) from exc

    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ServiceError("bad_request", "The batch CSV has no header row.")
    headers = [name.strip() for name in reader.fieldnames if name is not None]
    unknown = sorted({name for name in headers if name not in BATCH_COLUMNS})
    if unknown:
        raise ServiceError(
            "bad_request",
            f"Unknown batch columns: {', '.join(unknown)}.",
        )

    entries: list[_BatchEntry] = []
    for row in reader:
        if not any(value not in (None, "") for value in row.values()):
            continue
        entries.append(_batch_item_from_row(row))
    return entries


def _price_rows(
    bonds: Sequence[Bond],
    settlement: date,
    yields: Sequence[Decimal],
    *,
    exact: bool,
) -> list[PriceResult | ServiceError]:
    """Price valid rows, falling back to one-at-a-time when the pool fails."""
    workers = min(4, os.cpu_count() or 1)
    try:
        return list(
            core_batch.price_batch(
                bonds,
                settlement,
                yields,
                workers=workers,
                exact=exact,
            )
        )
    except (BondEngineError, ArithmeticError, TypeError, ValueError):
        results: list[PriceResult | ServiceError] = []
        for bond, yield_rate in zip(bonds, yields, strict=True):
            try:
                priced = core_batch.price_batch(
                    [bond],
                    settlement,
                    [yield_rate],
                    workers=1,
                    exact=exact,
                )
            except (BondEngineError, ArithmeticError, TypeError, ValueError) as exc:
                results.append(service_error_from_exception(exc))
            else:
                results.append(priced[0])
        return results


def _batch_row_result(
    bond: Bond,
    result: PriceResult,
    risk: RiskResult | None,
) -> BatchRowResult:
    """Flatten one priced row, including risk measures only when requested."""
    return BatchRowResult(
        bond_id=result.bond_id,
        settlement=result.settlement,
        coupon_rate=bond.coupon_rate,
        maturity_date=bond.maturity_date,
        day_count=bond.day_count,
        yield_rate=result.yield_rate,
        clean_price=result.clean_price,
        accrued_interest=result.accrued_interest,
        dirty_price=result.dirty_price,
        face=bond.face,
        frequency=bond.frequency,
        issue_date=bond.issue_date,
        coupon_bdc=bond.coupon_bdc,
        maturity_bdc=bond.maturity_bdc,
        first_coupon_date=bond.first_coupon_date,
        end_of_month=bond.end_of_month,
        redemption=bond.redemption,
        modified_duration=None if risk is None else risk.modified_duration,
        convexity=None if risk is None else risk.convexity,
        dv01=None if risk is None else risk.dv01,
    )


def _portfolio_summary(rows: Sequence[BatchRow]) -> dict[str, Any]:
    """Summarise priced rows with Decimal arithmetic; prices compare against face."""
    priced = [row.result for row in rows if row.result is not None]
    if not priced:
        return {
            "min_clean_price": None,
            "max_clean_price": None,
            "avg_clean_price": None,
            "avg_yield": None,
            "discount_count": 0,
            "par_count": 0,
            "premium_count": 0,
        }

    with localcontext() as context:
        context.prec = _PRECISION
        count = Decimal(len(priced))
        clean_total = sum((row.clean_price for row in priced), Decimal("0"))
        yield_total = sum((row.yield_rate for row in priced), Decimal("0"))
        average_clean = clean_total / count
        average_yield = yield_total / count

    discount = sum(1 for row in priced if row.clean_price < row.face)
    premium = sum(1 for row in priced if row.clean_price > row.face)
    return {
        "min_clean_price": min(row.clean_price for row in priced),
        "max_clean_price": max(row.clean_price for row in priced),
        "avg_clean_price": average_clean,
        "avg_yield": average_yield,
        "discount_count": discount,
        "par_count": len(priced) - discount - premium,
        "premium_count": premium,
    }


def _milliseconds(nanoseconds: int) -> Decimal:
    """Convert measured nanoseconds to milliseconds with millisecond resolution."""
    return (Decimal(nanoseconds) / _NANOSECONDS_PER_MILLISECOND).quantize(
        _ONE_MILLISECOND,
        rounding=ROUND_HALF_EVEN,
    )


def price_batch(
    items_or_csv: Sequence[BatchItem | Mapping[str, Any]] | bytes | str,
    *,
    settlement: date | None = None,
    max_rows: int | None = None,
    include_risk: bool = False,
    exact: bool = True,
) -> BatchResponse:
    """Price a batch, isolating bad rows and preserving input order.

    ``settlement`` applies to every row that does not carry its own; the batch
    must resolve to exactly one settlement date because the core batch helper
    prices one settlement at a time. ``include_risk`` adds modified duration,
    convexity and DV01 per priced row. ``exact=False`` selects the labeled float
    throughput path.
    """
    started = perf_counter_ns()
    limit = _max_batch_rows() if max_rows is None else max_rows
    byte_limit = _max_batch_bytes()

    if isinstance(items_or_csv, (bytes, bytearray)):
        raw = bytes(items_or_csv)
        if len(raw) > byte_limit:
            raise ServiceError(
                "batch_too_large",
                f"Batch payload is {len(raw)} bytes; the limit is {byte_limit}.",
            )
        entries = _batch_items_from_csv(raw)
    elif isinstance(items_or_csv, str):
        raw = items_or_csv.encode("utf-8")
        if len(raw) > byte_limit:
            raise ServiceError(
                "batch_too_large",
                f"Batch payload is {len(raw)} bytes; the limit is {byte_limit}.",
            )
        entries = _batch_items_from_csv(raw)
    else:
        entries = []
        for raw_entry in items_or_csv:
            if isinstance(raw_entry, _BatchEntry):
                entries.append(raw_entry)
                continue
            try:
                item = (
                    raw_entry
                    if isinstance(raw_entry, BatchItem)
                    else BatchItem.model_validate(raw_entry)
                )
            except ValidationError as exc:
                entries.append(
                    _BatchEntry(
                        bond_id=_echo_bond_id_from_payload(raw_entry),
                        item=service_error_from_exception(exc),
                    )
                )
            else:
                entries.append(_BatchEntry(bond_id=item.bond.bond_id, item=item))

    if len(entries) > limit:
        raise ServiceError(
            "batch_too_large",
            f"Batch has {len(entries)} rows; the limit is {limit}.",
            field="rows",
        )

    settlements = {
        entry.item.settlement or settlement
        for entry in entries
        if isinstance(entry.item, BatchItem)
    }
    settlements.discard(None)
    if len(settlements) > 1:
        raise ServiceError(
            "bad_request",
            "All batch rows must share one settlement date.",
        )
    batch_settlement = next(iter(settlements), None)
    # A batch made only of invalid rows still returns its row errors; settlement
    # is only needed when there is at least one row to price.
    if any(isinstance(entry.item, BatchItem) for entry in entries):
        if batch_settlement is None:
            raise ServiceError(
                "bad_request",
                "settlement is required: pass it with the request or add a settlement column.",
            )

    rows: list[BatchRow] = []
    bonds: list[Bond] = []
    yields: list[Decimal] = []
    positions: list[int] = []
    for index, entry in enumerate(entries, start=1):
        if isinstance(entry.item, ServiceError):
            rows.append(
                BatchRow(
                    index=index,
                    bond_id=entry.bond_id,
                    ok=False,
                    error=entry.item.detail(),
                )
            )
            continue
        try:
            bond = entry.item.bond.to_bond()
        except ValidationError as exc:
            error = service_error_from_exception(exc, field="bond")
            rows.append(
                BatchRow(
                    index=index,
                    bond_id=entry.bond_id,
                    ok=False,
                    error=error.detail(),
                )
            )
            continue
        positions.append(len(rows))
        bonds.append(bond)
        yields.append(entry.item.yield_rate)
        rows.append(BatchRow(index=index, bond_id=bond.bond_id, ok=True))

    if bonds and batch_settlement is not None:
        results = _price_rows(
            bonds,
            batch_settlement,
            yields,
            exact=exact,
        )
        for position, bond, yield_rate, result in zip(
            positions,
            bonds,
            yields,
            results,
            strict=True,
        ):
            if isinstance(result, ServiceError):
                rows[position] = BatchRow(
                    index=rows[position].index,
                    bond_id=bond.bond_id,
                    ok=False,
                    error=result.detail(),
                )
                continue

            risk: RiskResult | None = None
            if include_risk:
                try:
                    risk = core_risk.risk_measures(bond, batch_settlement, yield_rate)
                except (BondEngineError, ArithmeticError, TypeError, ValueError) as exc:
                    error = service_error_from_exception(exc)
                    rows[position] = BatchRow(
                        index=rows[position].index,
                        bond_id=bond.bond_id,
                        ok=False,
                        error=error.detail(),
                    )
                    continue

            rows[position] = BatchRow(
                index=rows[position].index,
                bond_id=bond.bond_id,
                ok=True,
                result=_batch_row_result(bond, result, risk),
            )

    ok_count = sum(1 for row in rows if row.ok)
    return BatchResponse(
        rows=rows,
        totals=BatchTotals(
            rows=len(rows),
            ok=ok_count,
            errors=len(rows) - ok_count,
            engine_ms=_milliseconds(perf_counter_ns() - started),
            **_portfolio_summary(rows),
        ),
    )
