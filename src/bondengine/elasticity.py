"""Demand-side price elasticity from observed price and quantity pairs."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

__all__ = [
    "ElasticityFit",
    "arc_elasticity",
    "classify_elasticity",
    "fit_constant_elasticity",
]

_PRECISION = 40
_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")


def _validate_points(points: Sequence[tuple[Decimal, Decimal]]) -> None:
    """Require at least two positive Decimal observations."""
    if len(points) < 2:
        raise ValueError("at least two demand observations are required")
    for price, quantity in points:
        if not isinstance(price, Decimal) or not isinstance(quantity, Decimal):
            raise TypeError("price and quantity must be Decimal values")
        if price <= 0 or quantity <= 0:
            raise ValueError("price and quantity must be positive")


def _decimal_power(base: Decimal, exponent: Decimal) -> Decimal:
    """Raise a positive Decimal to a possibly fractional exponent."""
    if base <= 0:
        raise ValueError("base must be positive")
    if exponent == exponent.to_integral_value():
        return base ** int(exponent)
    return (exponent * base.ln()).exp()


def classify_elasticity(elasticity: Decimal) -> str:
    """Classify demand by the absolute elasticity magnitude."""
    magnitude = abs(elasticity)
    if magnitude > _ONE:
        return "elastic"
    if magnitude < _ONE:
        return "inelastic"
    return "unit elastic"


def arc_elasticity(points: Sequence[tuple[Decimal, Decimal]]) -> list[Decimal]:
    """Return arc elasticity for each consecutive pair of observations.

    Formula: ((Q2-Q1) / ((Q1+Q2)/2)) / ((P2-P1) / ((P1+P2)/2)).
    """
    _validate_points(points)
    with localcontext() as context:
        context.prec = _PRECISION
        context.rounding = ROUND_HALF_EVEN
        values: list[Decimal] = []
        for (price1, quantity1), (price2, quantity2) in zip(
            points, points[1:], strict=False
        ):
            if price1 == price2:
                raise ValueError("arc elasticity requires distinct consecutive prices")
            average_price = (price1 + price2) / _TWO
            average_quantity = (quantity1 + quantity2) / _TWO
            values.append(
                ((quantity2 - quantity1) / average_quantity)
                / ((price2 - price1) / average_price)
            )
        return values


@dataclass(frozen=True)
class ElasticityFit:
    """Constant-elasticity demand fit: Q = Q0 * (P/P0)^elasticity."""

    elasticity: Decimal
    reference_price: Decimal
    reference_quantity: Decimal
    r_squared: Decimal

    def quantity_at(self, price: Decimal) -> Decimal:
        """Return fitted quantity at a positive price."""
        if not isinstance(price, Decimal):
            raise TypeError("price must be a Decimal")
        if price <= 0:
            raise ValueError("price must be positive")
        with localcontext() as context:
            context.prec = _PRECISION
            context.rounding = ROUND_HALF_EVEN
            return self.reference_quantity * _decimal_power(
                price / self.reference_price,
                self.elasticity,
            )

    def revenue_at(self, price: Decimal) -> Decimal:
        """Return P * fitted Q(P) at the module's 40-digit precision."""
        if not isinstance(price, Decimal):
            raise TypeError("price must be a Decimal")
        if price <= 0:
            raise ValueError("price must be positive")
        quantity = self.quantity_at(price)
        with localcontext() as context:
            context.prec = _PRECISION
            context.rounding = ROUND_HALF_EVEN
            return price * quantity

    @property
    def classification(self) -> str:
        """Elastic, inelastic or unit elastic."""
        return classify_elasticity(self.elasticity)

    @property
    def is_elastic(self) -> bool:
        """True when |elasticity| > 1."""
        return abs(self.elasticity) > _ONE


def fit_constant_elasticity(
    points: Sequence[tuple[Decimal, Decimal]],
) -> ElasticityFit:
    """Fit Q = Q0*(P/P0)^elasticity by log-log least squares.

    P0 is the first observed price; Q0 is the fitted quantity at P0.
    """
    _validate_points(points)
    with localcontext() as context:
        context.prec = _PRECISION
        context.rounding = ROUND_HALF_EVEN
        logs = [(price.ln(), quantity.ln()) for price, quantity in points]
        if len({x_value for x_value, _ in logs}) == 1:
            raise ValueError("constant-elasticity fit requires varying prices")
        count = Decimal(len(logs))
        sum_x = sum((value for value, _ in logs), _ZERO)
        sum_y = sum((value for _, value in logs), _ZERO)
        sum_xx = sum((value * value for value, _ in logs), _ZERO)
        sum_xy = sum((x_value * y_value for x_value, y_value in logs), _ZERO)
        denominator = count * sum_xx - sum_x * sum_x
        if denominator == 0:
            raise ValueError("constant-elasticity fit requires varying prices")

        elasticity = (count * sum_xy - sum_x * sum_y) / denominator
        intercept = (sum_y - elasticity * sum_x) / count
        mean_y = sum_y / count
        total_sum_squares = sum(
            ((value - mean_y) ** 2 for _, value in logs),
            _ZERO,
        )
        residual_sum_squares = sum(
            ((value - (intercept + elasticity * x_value)) ** 2 for x_value, value in logs),
            _ZERO,
        )
        r_squared = (
            _ONE
            if total_sum_squares == 0
            else _ONE - residual_sum_squares / total_sum_squares
        )

        reference_price = points[0][0]
        reference_quantity = (intercept + elasticity * reference_price.ln()).exp()
        return ElasticityFit(
            elasticity=elasticity,
            reference_price=reference_price,
            reference_quantity=reference_quantity,
            r_squared=r_squared,
        )
