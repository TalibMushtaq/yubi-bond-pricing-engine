"""Command-line entry point for the bond pricing engine."""

from __future__ import annotations

import argparse
import csv
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from pathlib import Path
from time import perf_counter_ns
from typing import TextIO

from bondengine import __version__
from bondengine.batch import price_batch
from bondengine.elasticity import (
    arc_elasticity,
    classify_elasticity,
    fit_constant_elasticity,
)
from bondengine.errors import BondEngineError, InvalidTermSheetError
from bondengine.market_data import (
    _bond_from_row,
    _quote_from_row,
    _read_records,
    load_bonds,
    load_demand,
    load_quotes,
)
from bondengine.models import Bond, PriceResult, Quote, RiskResult
from bondengine.pricing import price_from_yield
from bondengine.risk import risk_measures
from bondengine.yield_solver import yield_from_price

_DEMO_SETTLEMENT = date(2025, 6, 16)
_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_PRECISION = 40
_LOWER = Decimal("1e-10")
_BATCH_PRICE_PLACES = 10
_BATCH_YIELD_PLACES = 12
_BATCH_COLUMNS = [
    "row",
    "bond_id",
    "status",
    "clean_price",
    "dirty_price",
    "accrued_interest",
    "yield_rate",
    "error",
]


@dataclass(frozen=True)
class _DemoRow:
    """One priced and risk-measured demo bond."""

    bond: Bond
    quote: Quote
    yield_rate: Decimal
    price: PriceResult
    risk: RiskResult


@dataclass(frozen=True)
class _BatchOutput:
    """One output row from the batch command."""

    row: int
    bond_id: str
    status: str
    price: PriceResult | None
    yield_rate: Decimal | None
    error: str


def _fmt(value: Decimal, places: int) -> str:
    """Round for display only, at the output boundary."""
    quantum = Decimal(1).scaleb(-places)
    return str(value.quantize(quantum, rounding=ROUND_HALF_EVEN))


def _pct(value: Decimal, places: int = 4) -> str:
    """Format a decimal rate as a percentage for display."""
    return f"{_fmt(value * Decimal('100'), places)}%"


def _build_rows(bonds: list[Bond], quotes: list[Quote], settlement: date) -> list[_DemoRow]:
    """Price and measure each bond that has a quote."""
    quote_by_bond = {quote.bond_id: quote for quote in quotes}
    rows: list[_DemoRow] = []
    for bond in bonds:
        quote = quote_by_bond.get(bond.bond_id)
        if quote is None:
            print(f"SKIP: no quote for {bond.bond_id}")
            continue
        if quote.yield_rate is not None:
            yield_rate = quote.yield_rate
        elif quote.clean_price is not None:
            yield_rate = yield_from_price(bond, settlement, quote.clean_price)
        else:
            raise InvalidTermSheetError(f"quote for {bond.bond_id} has no price or yield")

        price = price_from_yield(bond, settlement, yield_rate)
        risk = risk_measures(bond, settlement, yield_rate)
        rows.append(
            _DemoRow(
                bond=bond,
                quote=quote,
                yield_rate=yield_rate,
                price=price,
                risk=risk,
            )
        )
    return rows


def _print_prices(rows: list[_DemoRow]) -> None:
    """Print the clean/dirty/accrued/YTM table."""
    print()
    print("PRICES")
    print(
        f"{'Bond':<18} {'Coupon':>8} {'Maturity':<10} "
        f"{'Clean':>11} {'Dirty':>11} {'Accrued':>10} {'YTM':>9}"
    )
    for row in rows:
        print(
            f"{row.bond.bond_id:<18} {_pct(row.bond.coupon_rate):>8} "
            f"{row.bond.maturity_date.isoformat():<10} "
            f"{_fmt(row.price.clean_price, 4):>11} "
            f"{_fmt(row.price.dirty_price, 4):>11} "
            f"{_fmt(row.price.accrued_interest, 4):>10} "
            f"{_pct(row.yield_rate, 3):>9}"
        )


def _print_risk(rows: list[_DemoRow]) -> None:
    """Print the duration/convexity/DV01/elasticity table."""
    print()
    print("RISK (per 100 face, dirty-price basis)")
    print(
        f"{'Bond':<18} {'Macaulay':>10} {'Modified':>10} "
        f"{'Convexity':>10} {'DV01':>10} {'Elasticity':>12}"
    )
    for row in rows:
        print(
            f"{row.bond.bond_id:<18} "
            f"{_fmt(row.risk.macaulay_duration, 4):>10} "
            f"{_fmt(row.risk.modified_duration, 4):>10} "
            f"{_fmt(row.risk.convexity, 4):>10} "
            f"{_fmt(row.risk.dv01, 6):>10} "
            f"{_fmt(row.risk.yield_elasticity, 4):>12}"
        )


def _run_invariants(rows: list[_DemoRow], settlement: date) -> bool:
    """Print PASS/FAIL checks for the demo data."""
    if not rows:
        print("FAIL: no priced rows")
        return False

    with localcontext() as context:
        context.prec = _PRECISION
        identity_ok = all(
            row.price.dirty_price == row.price.clean_price + row.price.accrued_interest
            for row in rows
        )
    signs_ok = all(
        row.price.accrued_interest >= 0
        and row.price.dirty_price > 0
        and row.risk.convexity >= 0
        and row.risk.dv01 >= 0
        for row in rows
    )
    quote_ok = all(
        abs(row.price.clean_price - row.quote.clean_price) <= _LOWER
        for row in rows
        if row.quote.clean_price is not None
    )
    round_trip_ok = True
    for row in rows:
        solved = yield_from_price(row.bond, settlement, row.price.clean_price)
        if abs(solved - row.yield_rate) > _LOWER:
            round_trip_ok = False
            print(
                f"FAIL: yield round-trip {row.bond.bond_id}: "
                f"{row.yield_rate} vs {solved}"
            )

    checks = [
        ("clean/dirty identity", identity_ok),
        ("accrued and risk signs", signs_ok),
        ("quote price consistency", quote_ok),
        ("yield round-trip", round_trip_ok),
    ]
    print()
    for name, passed in checks:
        print(f"{'PASS' if passed else 'FAIL'}: {name}")
    return all(passed for _, passed in checks)


def _mini_benchmark(rows: list[_DemoRow], settlement: date) -> None:
    """Time a small deterministic pricing loop."""
    if not rows:
        return
    row = rows[0]
    iterations = 2_000
    for _ in range(100):
        price_from_yield(row.bond, settlement, row.yield_rate)

    started = perf_counter_ns()
    for _ in range(iterations):
        price_from_yield(row.bond, settlement, row.yield_rate)
    elapsed_ns = perf_counter_ns() - started
    per_second = iterations / (elapsed_ns / 1_000_000_000)
    print()
    print(
        f"Benchmark: {iterations} price_from_yield calls in "
        f"{elapsed_ns / 1_000_000:.2f} ms ({per_second:.0f} prices/sec)"
    )


def _print_elasticity_demo(
    demand: list[tuple[Decimal, Decimal]],
) -> bool:
    """Print the secondary demand-elasticity demonstration."""
    print()
    print("DEMAND ELASTICITY (secondary market-demand model)")
    if len(demand) < 2:
        print("FAIL: at least two demand observations are required")
        return False

    arcs = arc_elasticity(demand)
    fit = fit_constant_elasticity(demand)
    print("Arc elasticity between consecutive observations:")
    for (price1, _), (price2, _), value in zip(
        demand, demand[1:], arcs, strict=False
    ):
        print(
            f"  P {_fmt(price1, 2)} -> {_fmt(price2, 2)}: "
            f"{_fmt(value, 4)} ({classify_elasticity(value)})"
        )

    print("Constant-elasticity fit Q = Q0 * (P/P0)^epsilon:")
    print(
        f"  P0={_fmt(fit.reference_price, 2)} "
        f"Q0={_fmt(fit.reference_quantity, 2)} "
        f"epsilon={_fmt(fit.elasticity, 4)} "
        f"R^2={_fmt(fit.r_squared, 4)}"
    )
    print(f"  classification: {fit.classification}")
    print(f"  revenue at P0: {_fmt(fit.revenue_at(fit.reference_price), 2)}")
    print(
        f"  revenue at last price: "
        f"{_fmt(fit.revenue_at(demand[-1][0]), 2)}"
    )

    passed = all(value < 0 for value in arcs) and fit.elasticity < 0
    print(f"{'PASS' if passed else 'FAIL'}: demand elasticity signs")
    return passed


def _run_demo(data_dir: Path = _DATA_DIR) -> int:
    """Run the end-to-end sample-data demo."""
    try:
        bonds = load_bonds(data_dir / "sample_bonds.csv")
        quotes = load_quotes(data_dir / "sample_quotes.csv")
        demand = load_demand(data_dir / "sample_demand.csv")
    except (OSError, InvalidTermSheetError, ValueError, TypeError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if not bonds or not quotes:
        print("ERROR: sample bonds and quotes must both be non-empty")
        return 1

    print("Yubi Bond Pricing Demo")
    print(
        f"Settlement: {_DEMO_SETTLEMENT.isoformat()} | "
        f"bonds: {len(bonds)} | quotes: {len(quotes)} | data: synthetic"
    )

    try:
        rows = _build_rows(bonds, quotes, _DEMO_SETTLEMENT)
    except (BondEngineError, ValueError, TypeError) as exc:
        print(f"ERROR: {exc}")
        return 1

    _print_prices(rows)
    _print_risk(rows)
    passed = _run_invariants(rows, _DEMO_SETTLEMENT)
    _mini_benchmark(rows, _DEMO_SETTLEMENT)
    try:
        elasticity_ok = _print_elasticity_demo(demand)
    except (TypeError, ValueError) as exc:
        print()
        print(f"FAIL: demand elasticity: {exc}")
        elasticity_ok = False
    return 0 if passed and elasticity_ok else 1


def _positive_int(value: str) -> int:
    """Parse a strictly positive worker count for argparse."""
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid integer: {value!r}") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("workers must be positive")
    return parsed


def _iso_date(value: str) -> date:
    """Parse an ISO settlement date for argparse."""
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date: {value!r}") from exc


def _one_line(message: str) -> str:
    """Collapse a multi-line validation message into one report line."""
    return " ".join(message.split())


def _resolve_quote_yield(bond: Bond, settlement: date, quote: Quote) -> Decimal:
    """Return the quote yield, or solve it from the quote clean price."""
    if quote.yield_rate is not None:
        return quote.yield_rate
    if quote.clean_price is not None:
        return yield_from_price(bond, settlement, quote.clean_price)
    raise InvalidTermSheetError(f"quote for {bond.bond_id} has no price or yield")


def _price_batch_with_fallback(
    bonds: Sequence[Bond],
    settlement: date,
    yields: Sequence[Decimal],
    *,
    exact: bool,
    workers: int | None,
) -> list[PriceResult | str]:
    """Price valid rows, isolating per-row failures instead of aborting the batch.

    A single bad row can make the whole pooled call fail, so on failure each row
    is retried alone. That keeps the fast pooled path for normal input while
    still reporting every bad row separately.
    """
    try:
        return list(
            price_batch(bonds, settlement, yields, workers=workers, exact=exact)
        )
    except (BondEngineError, ArithmeticError, ValueError, TypeError):
        results: list[PriceResult | str] = []
        for bond, yield_rate in zip(bonds, yields, strict=True):
            try:
                priced = price_batch(
                    [bond], settlement, [yield_rate], workers=1, exact=exact
                )
            except (BondEngineError, ArithmeticError, ValueError, TypeError) as exc:
                results.append(_one_line(str(exc)))
            else:
                results.append(priced[0])
        return results


def _batch_decimal(value: Decimal, places: int) -> str:
    """Format an output decimal without scientific notation."""
    quantum = Decimal(1).scaleb(-places)
    return format(value.quantize(quantum, rounding=ROUND_HALF_EVEN), "f")


def _write_batch_rows(rows: Sequence[_BatchOutput], handle: TextIO) -> None:
    """Write the structured batch result table as CSV."""
    writer = csv.writer(handle, lineterminator="\n")
    writer.writerow(_BATCH_COLUMNS)
    for entry in rows:
        price = entry.price
        writer.writerow(
            [
                entry.row,
                entry.bond_id,
                entry.status,
                ""
                if price is None
                else _batch_decimal(price.clean_price, _BATCH_PRICE_PLACES),
                ""
                if price is None
                else _batch_decimal(price.dirty_price, _BATCH_PRICE_PLACES),
                ""
                if price is None
                else _batch_decimal(price.accrued_interest, _BATCH_PRICE_PLACES),
                ""
                if entry.yield_rate is None
                else _batch_decimal(entry.yield_rate, _BATCH_YIELD_PLACES),
                entry.error,
            ]
        )


def _load_quotes_by_bond(path: Path) -> dict[str, Quote] | None:
    """Parse a quote file row by row, skipping bad rows.

    Returns ``None`` only when the file itself cannot be read, which is fatal;
    malformed individual rows are reported and skipped so the batch can finish.
    """
    try:
        records = _read_records(path)
    except (OSError, InvalidTermSheetError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return None

    quotes: dict[str, Quote] = {}
    for index, row in enumerate(records, start=1):
        try:
            quote = _quote_from_row(row, path, index)
        except InvalidTermSheetError as exc:
            print(f"ERROR: {_one_line(str(exc))}", file=sys.stderr)
            continue
        quotes[quote.bond_id] = quote
    return quotes


def _run_batch(args: argparse.Namespace) -> int:
    """Price a batch, reporting bad rows and continuing with the rest."""
    source = Path(args.input)
    try:
        records = _read_records(source)
    except (OSError, InvalidTermSheetError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    quote_map: dict[str, Quote] = {}
    if args.quotes is not None:
        loaded = _load_quotes_by_bond(Path(args.quotes))
        if loaded is None:
            return 2
        quote_map = loaded

    outputs: list[_BatchOutput] = []
    valid_bonds: list[Bond] = []
    valid_yields: list[Decimal] = []
    valid_positions: list[int] = []
    for index, row in enumerate(records, start=1):
        bond_id = str(row.get("bond_id") or "").strip() or "?"
        try:
            bond = _bond_from_row(row, source, index)
            quote = quote_map.get(bond.bond_id)
            if quote is None:
                quote = _quote_from_row(row, source, index)
            yield_rate = _resolve_quote_yield(bond, args.settlement, quote)
        except (
            BondEngineError,
            ArithmeticError,
            ValueError,
            TypeError,
        ) as exc:
            outputs.append(
                _BatchOutput(index, bond_id, "failed", None, None, _one_line(str(exc)))
            )
            continue
        valid_positions.append(len(outputs))
        valid_bonds.append(bond)
        valid_yields.append(yield_rate)
        outputs.append(_BatchOutput(index, bond.bond_id, "ok", None, yield_rate, ""))

    if valid_bonds:
        results = _price_batch_with_fallback(
            valid_bonds,
            args.settlement,
            valid_yields,
            exact=args.mode == "exact",
            workers=args.workers,
        )
        for position, result in zip(valid_positions, results, strict=True):
            if isinstance(result, str):
                outputs[position] = replace(
                    outputs[position], status="failed", yield_rate=None, error=result
                )
            else:
                outputs[position] = replace(outputs[position], price=result)

    for entry in outputs:
        if entry.status != "ok":
            print(
                f"ERROR: row {entry.row} ({entry.bond_id}): {entry.error}",
                file=sys.stderr,
            )

    try:
        if args.output is None:
            _write_batch_rows(outputs, sys.stdout)
        else:
            with Path(args.output).open("w", newline="", encoding="utf-8") as handle:
                _write_batch_rows(outputs, handle)
    except OSError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog="bondengine",
        description="Deterministic high-precision bond pricing engine.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="command")
    subparsers.add_parser("demo", help="Run the end-to-end demo.")
    batch = subparsers.add_parser(
        "batch", help="Price a CSV/JSON batch with per-row error reporting."
    )
    batch.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Bond term-sheet CSV or JSON; rows may also carry quote fields.",
    )
    batch.add_argument(
        "--quotes",
        type=Path,
        default=None,
        help="Optional quote CSV or JSON keyed by bond_id.",
    )
    batch.add_argument(
        "--settlement",
        type=_iso_date,
        default=_DEMO_SETTLEMENT,
        help="Settlement date in YYYY-MM-DD form (default: 2025-06-16).",
    )
    batch.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output CSV path; defaults to stdout.",
    )
    batch.add_argument(
        "--mode",
        choices=("exact", "fast"),
        default="exact",
        help="Pricing path: exact Decimal math (default) or float throughput.",
    )
    batch.add_argument(
        "--workers",
        type=_positive_int,
        default=None,
        help="Worker processes; defaults to the CPU count capped at 8.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run the selected command."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "demo":
        return _run_demo()
    if args.command == "batch":
        return _run_batch(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
