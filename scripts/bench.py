"""Benchmark harness for the bond pricing engine."""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import random
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal, localcontext
from pathlib import Path
from time import perf_counter_ns

from dateutil.relativedelta import relativedelta

from bondengine.batch import price_batch
from bondengine.models import Bond, DayCount
from bondengine.pricing import price_from_yield
from bondengine.yield_solver import yield_from_price

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "bench_results.json"
SEED = 20261208
SETTLEMENT = date(2025, 6, 16)
PRECISION = 40


def synthetic_bonds(count: int, seed: int = SEED) -> list[Bond]:
    """Generate varied synthetic bonds: conventions, frequencies and stubs."""
    rng = random.Random(seed)
    frequencies = [0, 1, 2, 4, 12]
    conventions = list(DayCount)
    bonds: list[Bond] = []
    for index in range(count):
        frequency = frequencies[index % len(frequencies)]
        issue = date(2015, 1, 1) + timedelta(days=rng.randrange(0, 365 * 4))
        maturity = issue + relativedelta(years=rng.randint(12, 30))
        # ACT/ACT ICMA needs a coupon reference period, so zero-coupon bonds
        # use a money-market convention in the benchmark generator.
        convention = (
            DayCount.ACT_365F
            if frequency == 0
            else conventions[index % len(conventions)]
        )
        if frequency == 0:
            coupon_rate = Decimal("0")
            first_coupon = None
        else:
            coupon_rate = Decimal(rng.randrange(1, 1200)) / Decimal("10000")
            first_coupon = None
            if index % 5 == 0:
                candidate = issue + relativedelta(months=(12 // frequency) * 3)
                if candidate < maturity:
                    first_coupon = candidate
        bonds.append(
            Bond(
                bond_id=f"BENCH-{index:04d}",
                coupon_rate=coupon_rate,
                frequency=frequency,
                issue_date=issue,
                maturity_date=maturity,
                day_count=convention,
                first_coupon_date=first_coupon,
                end_of_month=index % 7 == 0,
            )
        )
    return bonds


def synthetic_yields(count: int, seed: int = SEED) -> list[Decimal]:
    """Generate fixed-seed yields between 0.1% and 15%."""
    rng = random.Random(seed + 1)
    return [Decimal(rng.randrange(1, 151)) / Decimal("1000") for _ in range(count)]


def _percentile(sorted_samples: list[int], quantile: float) -> int:
    """Return the nearest-rank percentile of sorted nanosecond samples."""
    if not sorted_samples:
        return 0
    index = max(0, min(len(sorted_samples) - 1, math.ceil(quantile * len(sorted_samples)) - 1))
    return sorted_samples[index]


def _latency_samples(func: Callable[[], object], iterations: int) -> list[int]:
    """Time individual calls in nanoseconds after a short warmup."""
    for _ in range(min(50, iterations)):
        func()
    samples = []
    for _ in range(iterations):
        started = perf_counter_ns()
        func()
        samples.append(perf_counter_ns() - started)
    return sorted(samples)


def _latency_report(samples_ns: list[int]) -> dict[str, float | int]:
    """Summarize p50/p95/p99 latency in milliseconds and calls per second."""
    mean_ns = sum(samples_ns) / len(samples_ns) if samples_ns else 0
    return {
        "calls": len(samples_ns),
        "p50_ms": _percentile(samples_ns, 0.50) / 1_000_000,
        "p95_ms": _percentile(samples_ns, 0.95) / 1_000_000,
        "p99_ms": _percentile(samples_ns, 0.99) / 1_000_000,
        "calls_per_second": (1_000_000_000 / mean_ns) if mean_ns else 0,
    }


def _throughput(
    bonds: list[Bond],
    yields: list[Decimal],
    workers: int,
    exact: bool,
) -> float:
    """Return batch bonds per second, including pool startup."""
    started = perf_counter_ns()
    price_batch(bonds, SETTLEMENT, yields, workers=workers, exact=exact)
    elapsed_ns = perf_counter_ns() - started
    return len(bonds) / (elapsed_ns / 1_000_000_000)


def _environment(workers: int) -> dict[str, object]:
    """Collect the machine and run settings reported with every benchmark."""
    cpu = platform.processor() or "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {
        "cpu": cpu,
        "core_count": os.cpu_count(),
        "python": platform.python_version(),
        "os": platform.platform(),
        "workers": workers,
        "seed": SEED,
    }


def _print_environment(environment: dict[str, object], quick: bool) -> None:
    print(f"Mode: {'quick' if quick else 'full'}")
    for key, value in environment.items():
        print(f"  {key}: {value}")


def _print_latency(name: str, report: dict[str, float | int]) -> None:
    print(
        f"  {name:<26} n={report['calls']:<6} "
        f"p50={report['p50_ms']:.4f} ms  "
        f"p95={report['p95_ms']:.4f} ms  "
        f"p99={report['p99_ms']:.4f} ms  "
        f"{report['calls_per_second']:.0f} calls/s"
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the benchmark argument parser."""
    parser = argparse.ArgumentParser(prog="bench", description="Benchmark the pricing engine.")
    parser.add_argument("--quick", action="store_true", help="Use smaller workload sizes.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="JSON output path (default: bench_results.json).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the benchmark and write the JSON report."""
    args = build_parser().parse_args(argv)
    quick = args.quick
    workers = min(os.cpu_count() or 1, 8)

    if quick:
        price_latency_calls = 2_000
        yield_latency_calls = 200
        batch_size = 200
        worker_counts = [1, 2]
        scaling_sizes = [100, 500, 1_000]
        scaling_workers = 2
        error_bonds = 100
    else:
        price_latency_calls = 10_000
        yield_latency_calls = 10_000
        batch_size = 2_000
        worker_counts = [1, 2, 4, workers]
        scaling_sizes = [1_000, 10_000, 100_000]
        scaling_workers = min(4, workers)
        error_bonds = 1_000

    environment = _environment(workers)
    bonds = synthetic_bonds(max(20, batch_size))
    yields = synthetic_yields(len(bonds))
    latency_bond = bonds[0]
    latency_yield = yields[0]
    latency_price = price_from_yield(latency_bond, SETTLEMENT, latency_yield).clean_price

    print("Bond pricing benchmark")
    _print_environment(environment, quick)

    print("\nSingle-bond latency")
    price_report = _latency_report(
        _latency_samples(
            lambda: price_from_yield(latency_bond, SETTLEMENT, latency_yield),
            price_latency_calls,
        )
    )
    _print_latency("price_from_yield", price_report)

    yield_report = _latency_report(
        _latency_samples(
            lambda: yield_from_price(latency_bond, SETTLEMENT, latency_price),
            yield_latency_calls,
        )
    )
    _print_latency("yield_from_price", yield_report)

    print("\nBatch throughput (bonds/sec)")
    batch_bonds = bonds[:batch_size]
    batch_yields = yields[:batch_size]
    batch_rows = []
    for exact in (True, False):
        for count in worker_counts:
            rate = _throughput(batch_bonds, batch_yields, count, exact)
            label = "exact" if exact else "fast"
            print(f"  {label:<6} workers={count:<2} {rate:10.1f} bonds/sec")
            batch_rows.append(
                {
                    "path": label,
                    "workers": count,
                    "bonds": len(batch_bonds),
                    "bonds_per_second": rate,
                }
            )

    print("\nScaling (exact path)")
    scaling_rows = []
    for size in scaling_sizes:
        repeated_bonds = [bonds[index % len(bonds)] for index in range(size)]
        repeated_yields = [yields[index % len(yields)] for index in range(size)]
        rate = _throughput(repeated_bonds, repeated_yields, scaling_workers, True)
        print(f"  size={size:<8} workers={scaling_workers:<2} {rate:10.1f} bonds/sec")
        scaling_rows.append(
            {
                "bonds": size,
                "workers": scaling_workers,
                "bonds_per_second": rate,
            }
        )

    print("\nExact vs fast path error")
    error_bonds_list = bonds[:error_bonds]
    error_yields = yields[:error_bonds]
    exact_results = price_batch(error_bonds_list, SETTLEMENT, error_yields, workers=1)
    fast_results = price_batch(
        error_bonds_list,
        SETTLEMENT,
        error_yields,
        workers=1,
        exact=False,
    )
    with localcontext() as context:
        context.prec = PRECISION
        absolute_errors = [
            abs(fast.clean_price - exact.clean_price)
            for exact, fast in zip(exact_results, fast_results, strict=True)
        ]
        relative_errors = [
            abs(fast.clean_price - exact.clean_price) / exact.clean_price
            for exact, fast in zip(exact_results, fast_results, strict=True)
        ]
    error_report = {
        "cases": len(absolute_errors),
        "max_absolute": str(max(absolute_errors)),
        "mean_absolute": str(sum(absolute_errors) / len(absolute_errors)),
        "max_relative": str(max(relative_errors)),
    }
    print(f"  cases={error_report['cases']}")
    print(f"  max absolute={error_report['max_absolute']}")
    print(f"  mean absolute={error_report['mean_absolute']}")
    print(f"  max relative={error_report['max_relative']}")

    payload = {
        "mode": "quick" if quick else "full",
        "environment": environment,
        "latency": {
            "price_from_yield": price_report,
            "yield_from_price": yield_report,
        },
        "batch": batch_rows,
        "scaling": scaling_rows,
        "exact_vs_fast": error_report,
    }
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
