"""Price-to-yield solving with Newton-Raphson and a bisection fallback."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from bondengine.errors import NoConvergenceError
from bondengine.models import Bond
from bondengine.pricing import (
    CashFlowLadder,
    accrued_interest,
    cash_flow_ladder,
    compounding_frequency,
    dirty_price_and_derivative_from_ladder,
)

__all__ = ["yield_from_price"]

_DECIMAL_PRECISION = 40
_PRICE_TOLERANCE_REL = Decimal("1e-22")
_PRICE_FLOOR = Decimal("1e-12")
_YIELD_TOLERANCE = Decimal("1e-14")
_LOWER_BOUND = Decimal("-0.99") + Decimal("1e-12")
_UPPER_SEED = Decimal("5.0")
_UPPER_CAP = Decimal("1000")
_MAX_ITERATIONS = 100
_ZERO = Decimal("0")
_TWO = Decimal("2")


def _no_convergence(
    bond: Bond,
    settlement: date,
    target: Decimal,
    reason: str,
    iterations: int,
    residual: Decimal,
    low: Decimal | None = None,
    high: Decimal | None = None,
) -> NoConvergenceError:
    """Build a typed solver error with enough context to diagnose it."""
    bracket = f"[{low}, {high}]" if low is not None and high is not None else "unavailable"
    return NoConvergenceError(
        f"yield solve failed for {bond.bond_id} at {settlement} ({reason}); "
        f"target_dirty={target}, bracket={bracket}, "
        f"iterations={iterations}, residual={residual}"
    )


def _price_tolerance(target: Decimal) -> Decimal:
    """Return a relative price tolerance with a small absolute floor."""
    return _PRICE_TOLERANCE_REL * max(target, _PRICE_FLOOR)


def _is_converged(
    residual: Decimal,
    derivative: Decimal,
    price_tolerance: Decimal,
) -> bool:
    """Require both price residual and estimated yield accuracy."""
    if abs(residual) > price_tolerance:
        return False
    if derivative == 0:
        return False
    return abs(residual / derivative) <= _YIELD_TOLERANCE


def _initial_guess(
    bond: Bond,
    clean_price: Decimal,
    low: Decimal,
    high: Decimal,
) -> Decimal:
    """Use current yield for coupon bonds and coupon rate otherwise."""
    guess = bond.coupon_rate
    if bond.frequency > 0 and clean_price > 0:
        guess = bond.face * bond.coupon_rate / clean_price
    if guess <= low or guess >= high:
        return (low + high) / _TWO
    return guess


def _expand_upper_bound(
    bond: Bond,
    settlement: date,
    ladder: CashFlowLadder,
    target: Decimal,
    compounding: int,
) -> tuple[Decimal, Decimal]:
    """Expand the upper yield bound geometrically until the residual changes sign."""
    high = _UPPER_SEED
    while True:
        high_price, _ = dirty_price_and_derivative_from_ladder(ladder, high, compounding)
        high_residual = high_price - target
        if high_residual <= 0:
            return high, high_residual
        if high >= _UPPER_CAP:
            raise _no_convergence(
                bond,
                settlement,
                target,
                "target dirty price is below the upper cap",
                0,
                high_residual,
                _LOWER_BOUND,
                high,
            )
        high = min(high * _TWO, _UPPER_CAP)


def _newton_phase(
    ladder: CashFlowLadder,
    target: Decimal,
    low: Decimal,
    high: Decimal,
    guess: Decimal,
    compounding: int,
    price_tolerance: Decimal,
) -> tuple[Decimal | None, Decimal, Decimal]:
    """Run Newton with a shrinking bracket; return None when bisection is needed."""
    y = guess
    price, derivative = dirty_price_and_derivative_from_ladder(ladder, y, compounding)

    for _ in range(_MAX_ITERATIONS):
        residual = price - target
        if residual > 0:
            low = max(low, y)
        elif residual < 0:
            high = min(high, y)
        else:
            return y, low, high

        if _is_converged(residual, derivative, price_tolerance):
            return y, low, high
        if derivative >= 0:
            break

        candidate = y - residual / derivative
        if candidate <= low or candidate >= high:
            break

        candidate_price, candidate_derivative = dirty_price_and_derivative_from_ladder(
            ladder, candidate, compounding
        )
        candidate_residual = candidate_price - target
        if candidate_residual > 0:
            low = max(low, candidate)
        elif candidate_residual < 0:
            high = min(high, candidate)
        else:
            return candidate, low, high

        if _is_converged(candidate_residual, candidate_derivative, price_tolerance):
            return candidate, low, high
        if abs(candidate_residual) >= abs(residual):
            break
        if abs(candidate - y) <= _YIELD_TOLERANCE:
            return candidate, low, high

        y = candidate
        price = candidate_price
        derivative = candidate_derivative

    return None, low, high


def _bisection_phase(
    bond: Bond,
    settlement: date,
    ladder: CashFlowLadder,
    target: Decimal,
    low: Decimal,
    high: Decimal,
    compounding: int,
    price_tolerance: Decimal,
) -> Decimal:
    """Bisect the remaining bracket after Newton fails."""
    last_residual = high - low
    for _ in range(_MAX_ITERATIONS):
        mid = (low + high) / _TWO
        mid_price, mid_derivative = dirty_price_and_derivative_from_ladder(
            ladder, mid, compounding
        )
        mid_residual = mid_price - target
        last_residual = mid_residual
        if (high - low) / _TWO <= _YIELD_TOLERANCE or _is_converged(
            mid_residual, mid_derivative, price_tolerance
        ):
            return mid
        if mid_residual > 0:
            low = mid
        else:
            high = mid

    raise _no_convergence(
        bond,
        settlement,
        target,
        "bisection exhausted iterations",
        _MAX_ITERATIONS,
        last_residual,
        low,
        high,
    )


def yield_from_price(
    bond: Bond,
    settlement: date,
    clean_price: Decimal,
    compounding: int | None = None,
) -> Decimal:
    """Return the nominal annual yield that reproduces a clean price.

    Solve P_dirty(y) - target = 0, where target = clean price + accrued
    interest. Newton-Raphson uses the analytic derivative dP/dy and a
    yield-accuracy check, not only a price residual. The upper bound expands
    geometrically from 5 to a cap of 1000 until the residual changes sign.
    Newton updates a shrinking bracket and falls back to bisection whenever
    it leaves the bracket or fails to reduce the residual.
    """
    if not isinstance(clean_price, Decimal):
        raise TypeError("clean_price must be a Decimal")

    m = compounding_frequency(bond, compounding)
    accrued = accrued_interest(bond, settlement)
    target = clean_price + accrued

    if settlement == bond.maturity_date:
        raise _no_convergence(
            bond,
            settlement,
            target,
            "yield is indeterminate at maturity",
            0,
            _ZERO,
        )
    if target <= 0:
        raise _no_convergence(
            bond,
            settlement,
            target,
            "target dirty price must be positive",
            0,
            target,
        )

    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        context.rounding = ROUND_HALF_EVEN

        ladder = cash_flow_ladder(bond, settlement, m)
        price_tolerance = _price_tolerance(target)

        lower_price, _ = dirty_price_and_derivative_from_ladder(ladder, _LOWER_BOUND, m)
        lower_residual = lower_price - target
        if lower_residual < 0:
            raise _no_convergence(
                bond,
                settlement,
                target,
                "target dirty price is above the lower-bound price",
                0,
                lower_residual,
                _LOWER_BOUND,
                _UPPER_CAP,
            )
        if abs(lower_residual) <= price_tolerance:
            return _LOWER_BOUND

        high, high_residual = _expand_upper_bound(
            bond,
            settlement,
            ladder,
            target,
            m,
        )
        if abs(high_residual) <= price_tolerance:
            return high

        guess = _initial_guess(bond, clean_price, _LOWER_BOUND, high)
        solution, low, high = _newton_phase(
            ladder,
            target,
            _LOWER_BOUND,
            high,
            guess,
            m,
            price_tolerance,
        )
        if solution is not None:
            return solution

        return _bisection_phase(
            bond,
            settlement,
            ladder,
            target,
            low,
            high,
            m,
            price_tolerance,
        )
