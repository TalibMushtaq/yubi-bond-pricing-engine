"""Duration, convexity, DV01 and yield elasticity."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from bondengine.models import Bond, RiskResult
from bondengine.pricing import (
    cash_flow_ladder,
    compounding_frequency,
    dirty_price_derivatives_from_ladder,
    validate_settlement,
)

__all__ = ["risk_measures"]

_DECIMAL_PRECISION = 40
_ZERO = Decimal("0")
_ONE = Decimal("1")
_BASIS_POINT = Decimal("0.0001")


def risk_measures(bond: Bond, settlement: date, y: Decimal) -> RiskResult:
    """Return risk measures per 100 face with respect to the dirty price.

    Macaulay duration = -(1 + y/m) * (dP/dy) / P.
    Modified duration = -(dP/dy) / P.
    Convexity = (d2P/dy2) / P.
    DV01 = P * modified duration * 0.0001.
    Yield elasticity = -modified duration * y.
    """
    if not isinstance(y, Decimal):
        raise TypeError("yield must be a Decimal")
    if y <= -1:
        raise ValueError("yield must be greater than -1")

    validate_settlement(bond, settlement)
    m = compounding_frequency(bond, None)

    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        context.rounding = ROUND_HALF_EVEN

        ladder = cash_flow_ladder(bond, settlement, m)
        price, derivative, second_derivative = dirty_price_derivatives_from_ladder(
            ladder, y, m
        )
        if price <= 0:
            raise ValueError("dirty price must be positive")

        modified_duration = -derivative / price
        macaulay_duration = modified_duration * (_ONE + y / Decimal(m))
        convexity = second_derivative / price
        dv01 = price * modified_duration * _BASIS_POINT
        yield_elasticity = -modified_duration * y

        return RiskResult(
            bond_id=bond.bond_id,
            settlement=settlement,
            yield_rate=y,
            macaulay_duration=macaulay_duration,
            modified_duration=modified_duration,
            convexity=convexity,
            dv01=dv01,
            yield_elasticity=yield_elasticity,
        )
