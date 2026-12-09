"""Deterministic high-throughput batch pricing."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date
from decimal import Decimal, localcontext
from multiprocessing import get_all_start_methods, get_context
from typing import Any, cast

from bondengine.models import Bond, PriceResult
from bondengine.pricing import (
    accrued_interest,
    cash_flow_ladder,
    compounding_frequency,
    price_from_yield,
)
from bondengine.yield_solver import yield_from_price

__all__ = ["price_batch", "yield_batch"]

_MAX_DEFAULT_WORKERS = 8
_PRECISION = 40


def _validate_batch_args(workers: int | None, chunk: int) -> None:
    """Reject invalid worker and chunk counts."""
    if chunk < 1:
        raise ValueError("chunk must be positive")
    if workers is not None and workers < 1:
        raise ValueError("workers must be positive or None")


def _validate_yields(yields: Sequence[Decimal]) -> None:
    """Validate every yield once at the public batch boundary."""
    for yield_rate in yields:
        if not isinstance(yield_rate, Decimal):
            raise TypeError("yields must be Decimal values")
        if yield_rate <= -1:
            raise ValueError("yield must be greater than -1")


def _resolve_workers(workers: int | None, task_count: int) -> int:
    """Clamp the worker count to the available chunks."""
    if workers is None:
        workers = min(os.cpu_count() or 1, _MAX_DEFAULT_WORKERS)
    return max(1, min(workers, task_count))


def _chunk_entries[T](
    entries: Sequence[T],
    chunk: int,
) -> list[tuple[int, Sequence[T]]]:
    """Split entries into (start_index, chunk) tasks."""
    return [
        (start, entries[start : start + chunk])
        for start in range(0, len(entries), chunk)
    ]


def _price_from_yield_fast(
    bond: Bond,
    settlement: date,
    y: Decimal,
) -> PriceResult:
    """Non-exact float discounting for throughput only.

    The cash-flow ladder is exact, but discounting uses binary floats and is
    therefore clearly non-exact. Callers must pass a Decimal yield greater than
    -1; ``price_batch`` validates the batch once at its public boundary.
    """
    m = compounding_frequency(bond, None)
    ladder = cash_flow_ladder(bond, settlement, m)
    base = 1.0 + float(y) / m
    dirty = 0.0
    for amount, exponent in ladder:
        dirty += float(amount) / base ** float(exponent)

    accrued = accrued_interest(bond, settlement)
    with localcontext() as context:
        context.prec = _PRECISION
        dirty_decimal = Decimal(repr(dirty))
        clean = dirty_decimal - accrued
        dirty_decimal = clean + accrued
        return PriceResult(
            bond_id=bond.bond_id,
            settlement=settlement,
            yield_rate=y,
            clean_price=clean,
            dirty_price=dirty_decimal,
            accrued_interest=accrued,
        )


def _price_chunk(
    task: tuple[int, Sequence[tuple[Bond, Decimal]], date, bool],
) -> tuple[int, list[PriceResult]]:
    """Price one chunk, returning its original start index."""
    start, entries, settlement, exact = task
    if exact:
        results = [price_from_yield(bond, settlement, y) for bond, y in entries]
    else:
        results = [_price_from_yield_fast(bond, settlement, y) for bond, y in entries]
    return start, results


def _yield_chunk(
    task: tuple[int, Sequence[tuple[Bond, Decimal]], date],
) -> tuple[int, list[Decimal]]:
    """Solve one chunk, returning its original start index."""
    start, entries, settlement = task
    return start, [yield_from_price(bond, settlement, price) for bond, price in entries]


def _executor(workers: int) -> ProcessPoolExecutor:
    """Build a process pool, preferring fork on Linux."""
    context = get_context("fork") if "fork" in get_all_start_methods() else None
    return ProcessPoolExecutor(max_workers=workers, mp_context=context)


def _run_chunked[T](
    worker: Callable[[Any], tuple[int, list[T]]],
    tasks: Sequence[Any],
    workers: int,
    total: int,
) -> list[T]:
    """Run chunk tasks and reassemble results in input order."""
    if workers <= 1:
        chunk_results = [worker(task) for task in tasks]
    else:
        chunk_results = []
        with _executor(workers) as pool:
            futures = [pool.submit(worker, task) for task in tasks]
            for future in as_completed(futures):
                chunk_results.append(future.result())

    output: list[T | None] = [None] * total
    for start, items in chunk_results:
        output[start : start + len(items)] = items
    if any(item is None for item in output):
        raise RuntimeError("batch output is incomplete")
    return cast(list[T], output)


def price_batch(
    bonds: Sequence[Bond],
    settlement: date,
    yields: Sequence[Decimal],
    *,
    workers: int | None = None,
    chunk: int = 500,
    exact: bool = True,
) -> list[PriceResult]:
    """Price a batch of bonds, preserving input order.

    ``workers=None`` uses up to 8 CPUs; ``chunk`` controls task size.
    ``exact=True`` uses Decimal money math. ``exact=False`` selects the
    clearly-labeled float fast path for throughput comparisons only. Both
    paths validate yields once at this public boundary; the fast path's only
    deliberate difference is binary-float discounting.
    """
    _validate_batch_args(workers, chunk)
    if len(bonds) != len(yields):
        raise ValueError("bonds and yields must have the same length")
    if not bonds:
        return []
    _validate_yields(yields)

    entries = list(zip(bonds, yields, strict=True))
    tasks = [
        (start, chunk_entries, settlement, exact)
        for start, chunk_entries in _chunk_entries(entries, chunk)
    ]
    resolved_workers = _resolve_workers(workers, len(tasks))
    return _run_chunked(
        _price_chunk,
        tasks,
        resolved_workers,
        len(entries),
    )


def yield_batch(
    bonds: Sequence[Bond],
    settlement: date,
    prices: Sequence[Decimal],
    *,
    workers: int | None = None,
    chunk: int = 200,
) -> list[Decimal]:
    """Solve yields for a batch of clean prices, preserving input order."""
    _validate_batch_args(workers, chunk)
    if len(bonds) != len(prices):
        raise ValueError("bonds and prices must have the same length")
    if not bonds:
        return []

    entries = list(zip(bonds, prices, strict=True))
    tasks = [
        (start, chunk_entries, settlement)
        for start, chunk_entries in _chunk_entries(entries, chunk)
    ]
    resolved_workers = _resolve_workers(workers, len(tasks))
    return _run_chunked(
        _yield_chunk,
        tasks,
        resolved_workers,
        len(entries),
    )
