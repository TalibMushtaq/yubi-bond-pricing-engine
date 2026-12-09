"""Behavior tests for deterministic batch pricing and yield solving."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from bondengine.batch import price_batch, yield_batch
from bondengine.market_data import load_bonds
from bondengine.models import Bond, PriceResult

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
SETTLEMENT = date(2025, 6, 16)
PRECISION = 40
ROUND_TRIP = Decimal("1e-10")
FAST_PATH_RELATIVE = Decimal("1e-9")


def sample_inputs() -> tuple[list[Bond], list[Decimal]]:
    """Load the sample bonds with a deterministic spread of yields."""
    bonds = load_bonds(DATA_DIR / "sample_bonds.csv")
    yields = [
        Decimal("0.05") + Decimal(index) * Decimal("0.0025")
        for index in range(len(bonds))
    ]
    return bonds, yields


@pytest.fixture(scope="module")
def exact_baseline() -> tuple[list[Bond], list[Decimal], list[PriceResult]]:
    """Price the sample batch once with one worker."""
    bonds, yields = sample_inputs()
    return bonds, yields, price_batch(bonds, SETTLEMENT, yields, workers=1, chunk=100)


def test_price_batch_preserves_input_order() -> None:
    """Output order equals input order, including duplicate bonds."""
    bonds, yields = sample_inputs()
    entries = bonds + bonds[:3]
    entry_yields = yields + yields[:3]

    results = price_batch(entries, SETTLEMENT, entry_yields, workers=1, chunk=4)

    assert [result.bond_id for result in results] == [bond.bond_id for bond in entries]


@pytest.mark.parametrize(("workers", "chunk"), [(2, 5), (4, 2), (3, 100)])
def test_price_batch_is_independent_of_workers_and_chunk(
    exact_baseline: tuple[list[Bond], list[Decimal], list[PriceResult]],
    workers: int,
    chunk: int,
) -> None:
    """Worker count and chunk size never change results or order."""
    bonds, yields, baseline = exact_baseline

    results = price_batch(bonds, SETTLEMENT, yields, workers=workers, chunk=chunk)

    assert results == baseline


def test_yield_batch_preserves_order_and_round_trips(
    exact_baseline: tuple[list[Bond], list[Decimal], list[PriceResult]],
) -> None:
    """Yields solved in batch match the original yields and input order."""
    bonds, yields, priced = exact_baseline
    prices = [result.clean_price for result in priced]

    solved = yield_batch(bonds, SETTLEMENT, prices, workers=1, chunk=4)

    assert len(solved) == len(bonds)
    with localcontext() as context:
        context.prec = PRECISION
        assert all(
            abs(actual - expected) <= ROUND_TRIP
            for actual, expected in zip(solved, yields, strict=True)
        )


@pytest.mark.parametrize("workers", [2, 4])
def test_yield_batch_is_independent_of_workers(
    exact_baseline: tuple[list[Bond], list[Decimal], list[PriceResult]],
    workers: int,
) -> None:
    """Parallel yield solving returns the same ordered Decimals."""
    bonds, _, priced = exact_baseline
    prices = [result.clean_price for result in priced]
    baseline = yield_batch(bonds, SETTLEMENT, prices, workers=1, chunk=100)

    assert yield_batch(bonds, SETTLEMENT, prices, workers=workers, chunk=3) == baseline


def test_fast_path_agrees_with_exact_path() -> None:
    """The labeled float path is within 1e-9 relative of the exact path."""
    bonds, yields = sample_inputs()
    exact = price_batch(bonds, SETTLEMENT, yields, workers=1, exact=True)
    fast = price_batch(bonds, SETTLEMENT, yields, workers=1, exact=False)

    with localcontext() as context:
        context.prec = PRECISION
        for exact_result, fast_result in zip(exact, fast, strict=True):
            relative_error = (
                abs(fast_result.clean_price - exact_result.clean_price)
                / exact_result.clean_price
            )
            assert relative_error <= FAST_PATH_RELATIVE


def test_fast_path_is_deterministic_across_workers() -> None:
    """The float path is also independent of worker count."""
    bonds, yields = sample_inputs()
    sequential = price_batch(bonds, SETTLEMENT, yields, workers=1, exact=False)

    parallel = price_batch(bonds, SETTLEMENT, yields, workers=2, chunk=3, exact=False)

    assert parallel == sequential


def test_large_duplicate_batch() -> None:
    """A large batch of the same bond returns identical ordered results."""
    bond = load_bonds(DATA_DIR / "sample_bonds.csv")[0]
    count = 1_200
    bonds = [bond] * count
    yields = [Decimal("0.07")] * count

    results = price_batch(bonds, SETTLEMENT, yields, workers=2, chunk=200)

    assert len(results) == count
    assert all(result == results[0] for result in results)


def test_empty_batches_return_empty_lists() -> None:
    """Empty input is valid and produces no tasks."""
    assert price_batch([], SETTLEMENT, []) == []
    assert yield_batch([], SETTLEMENT, []) == []


def test_mismatched_lengths_are_rejected() -> None:
    """Bonds and values must be aligned one-to-one."""
    bonds, yields = sample_inputs()

    with pytest.raises(ValueError):
        price_batch(bonds, SETTLEMENT, yields[:-1])
    with pytest.raises(ValueError):
        yield_batch(bonds, SETTLEMENT, yields[:-1])


@pytest.mark.parametrize("exact", [True, False])
@pytest.mark.parametrize("bad_yield", [0.07, True, 1])
def test_price_batch_rejects_non_decimal_yields(
    exact: bool,
    bad_yield: object,
) -> None:
    """Both exact and fast paths reject float, bool and int yields."""
    bonds, _ = sample_inputs()
    with pytest.raises(TypeError):
        price_batch(
            [bonds[0]],
            SETTLEMENT,
            [bad_yield],  # type: ignore[list-item]
            workers=1,
            exact=exact,
        )


@pytest.mark.parametrize("exact", [True, False])
@pytest.mark.parametrize("bad_yield", [Decimal("-1"), Decimal("-1.5")])
def test_price_batch_rejects_yield_at_or_below_minus_one(
    exact: bool,
    bad_yield: Decimal,
) -> None:
    """Both exact and fast paths enforce the yield domain."""
    bonds, _ = sample_inputs()
    with pytest.raises(ValueError, match="greater than -1"):
        price_batch([bonds[0]], SETTLEMENT, [bad_yield], workers=1, exact=exact)


@pytest.mark.parametrize("yield_rate", [Decimal("-0.999"), Decimal("0.5")])
def test_fast_path_accepts_valid_boundary_yields(yield_rate: Decimal) -> None:
    """Valid boundary yields still price on the fast path."""
    bonds, _ = sample_inputs()
    results = price_batch(
        [bonds[0]],
        SETTLEMENT,
        [yield_rate],
        workers=1,
        exact=False,
    )

    assert len(results) == 1
    assert results[0].dirty_price > 0


@pytest.mark.parametrize(("workers", "chunk"), [(0, 10), (-1, 10), (2, 0), (2, -5)])
def test_invalid_workers_or_chunk_are_rejected(workers: int, chunk: int) -> None:
    """Worker and chunk counts must be positive."""
    bonds, yields = sample_inputs()

    with pytest.raises(ValueError):
        price_batch(bonds, SETTLEMENT, yields, workers=workers, chunk=chunk)
