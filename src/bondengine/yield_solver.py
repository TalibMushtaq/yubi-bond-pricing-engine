"""Price-to-yield solving with Newton-Raphson and a bisection fallback."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from bondengine.errors import NoConvergenceError
from bondengine.models import Bond
from bondengine.pricing import (
    _compounding_frequency,
    _dirty_price_and_derivative,
    accrued_interest,
)

__all__ = ["yield_from_price"]

_DECIMAL_PRECISION = 40
_PRICE_TOLERANCE = Decimal("1e-10")
_YIELD_TOLERANCE = Decimal("1e-14")
_LOWER_BOUND = Decimal("-0.99") + Decimal("1e-12")
_UPPER_BOUND = Decimal("5.0")
_MAX_ITERATIONS = 100
_ZERO = Decimal("0")


def _no_convergence(
    bond: Bond,
    settlement: date,
    target: Decimal,
    reason: str,
    iterations: int,
    residual: Decimal,
) -> NoConvergenceError:
    """Build a typed solver error with enough context to diagnose it."""
    return NoConvergenceError(
        f"yield solve failed for {bond.bond_id} at {settlement} ({reason}); "
        f"target_dirty={target}, bracket=[{_LOWER_BOUND}, {_UPPER_BOUND}], "
        f"iterations={iterations}, residual={residual}"
    )


def _initial_guess(bond: Bond, clean_price: Decimal) -> Decimal:
    """Use current yield for coupon bonds and coupon rate otherwise."""
    guess = bond.coupon_rate
    if bond.frequency > 0 and clean_price > 0:
        guess = bond.face * bond.coupon_rate / clean_price
    if guess <= _LOWER_BOUND or guess >= _UPPER_BOUND:
        return (_LOWER_BOUND + _UPPER_BOUND) / 2
    return guess


def yield_from_price(
    bond: Bond,
    settlement: date,
    clean_price: Decimal,
    compounding: int | None = None,
) -> Decimal:
    """Return the nominal annual yield that reproduces a clean price.

    Solve P_dirty(y) - target = 0, where target = clean price + accrued
    interest. Newton-Raphson uses the analytic derivative dP/dy. It falls back
    to bisection whenever Newton leaves the bracket or fails to reduce the
    residual. The bracket is [-0.99+eps, 5.0], tolerance is |P - target| <
    1e-10 or |delta y| < 1e-14, and the maximum is 100 iterations.
    """
    if not isinstance(clean_price, Decimal):
        raise TypeError("clean_price must be a Decimal")

    m = _compounding_frequency(bond, compounding)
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

        lower_price, _ = _dirty_price_and_derivative(
            bond, settlement, _LOWER_BOUND, m
        )
        upper_price, _ = _dirty_price_and_derivative(
            bond, settlement, _UPPER_BOUND, m
        )
        lower_residual = lower_price - target
        upper_residual = upper_price - target

        if lower_residual < 0 or upper_residual > 0:
            raise _no_convergence(
                bond,
                settlement,
                target,
                "target dirty price is outside the yield bracket",
                0,
                lower_residual if lower_residual < 0 else upper_residual,
            )
        if abs(lower_residual) <= _PRICE_TOLERANCE:
            return _LOWER_BOUND
        if abs(upper_residual) <= _PRICE_TOLERANCE:
            return _UPPER_BOUND

        y = _initial_guess(bond, clean_price)
        last_residual = lower_residual

        for _ in range(1, _MAX_ITERATIONS + 1):
            price, derivative = _dirty_price_and_derivative(bond, settlement, y, m)
            residual = price - target
            last_residual = residual
            if abs(residual) <= _PRICE_TOLERANCE:
                return y
            if derivative >= 0:
                break

            candidate = y - residual / derivative
            if candidate <= _LOWER_BOUND or candidate >= _UPPER_BOUND:
                break

            candidate_price, _ = _dirty_price_and_derivative(
                bond, settlement, candidate, m
            )
            candidate_residual = candidate_price - target
            if abs(candidate_residual) >= abs(residual):
                break

            previous = y
            y = candidate
            if abs(y - previous) <= _YIELD_TOLERANCE:
                return y

        low = _LOWER_BOUND
        high = _UPPER_BOUND
        for _ in range(1, _MAX_ITERATIONS + 1):
            mid = (low + high) / 2
            mid_price, _ = _dirty_price_and_derivative(bond, settlement, mid, m)
            mid_residual = mid_price - target
            last_residual = mid_residual
            if abs(mid_residual) <= _PRICE_TOLERANCE or (high - low) / 2 <= _YIELD_TOLERANCE:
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
        )
