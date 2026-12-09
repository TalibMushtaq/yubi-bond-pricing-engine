"""Command-line entry point for the bond pricing engine."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from pathlib import Path
from time import perf_counter_ns

from bondengine import __version__
from bondengine.elasticity import (
    arc_elasticity,
    classify_elasticity,
    fit_constant_elasticity,
)
from bondengine.errors import BondEngineError, InvalidTermSheetError
from bondengine.market_data import load_bonds, load_demand, load_quotes
from bondengine.models import Bond, PriceResult, Quote, RiskResult
from bondengine.pricing import price_from_yield
from bondengine.risk import risk_measures
from bondengine.yield_solver import yield_from_price

_DEMO_SETTLEMENT = date(2025, 6, 16)
_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_PRECISION = 40
_LOWER = Decimal("1e-10")


@dataclass(frozen=True)
class _DemoRow:
    """One priced and risk-measured demo bond."""

    bond: Bond
    quote: Quote
    yield_rate: Decimal
    price: PriceResult
    risk: RiskResult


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


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog="bondengine",
        description="Deterministic high-precision bond pricing engine.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="command")
    subparsers.add_parser("demo", help="Run the end-to-end demo.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run the selected command."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "demo":
        return _run_demo()
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
