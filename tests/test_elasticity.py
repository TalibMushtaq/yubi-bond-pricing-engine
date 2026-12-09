"""Behavior tests for demand-side price elasticity."""

from __future__ import annotations

from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from bondengine.elasticity import (
    ElasticityFit,
    arc_elasticity,
    classify_elasticity,
    fit_constant_elasticity,
)
from bondengine.market_data import load_demand

PRECISION = 40
DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def assert_close(actual: Decimal, expected: Decimal, tolerance: str = "1e-30") -> None:
    """Compare Decimals at the requested absolute tolerance."""
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(actual - expected) <= Decimal(tolerance)


def _pow(base: Decimal, exponent: Decimal) -> Decimal:
    """Independent Decimal power helper for test data."""
    if exponent == exponent.to_integral_value():
        return base ** int(exponent)
    return (exponent * base.ln()).exp()


def test_arc_elasticity_hand_computed() -> None:
    """Arc elasticity matches the midpoint formula by hand."""
    points = [
        (Decimal("100"), Decimal("100")),
        (Decimal("110"), Decimal("80")),
    ]
    with localcontext() as context:
        context.prec = PRECISION
        expected = (
            (Decimal("80") - Decimal("100"))
            / ((Decimal("100") + Decimal("80")) / Decimal(2))
        ) / (
            (Decimal("110") - Decimal("100"))
            / ((Decimal("100") + Decimal("110")) / Decimal(2))
        )

    values = arc_elasticity(points)

    assert len(values) == 1
    assert_close(values[0], expected)


def test_arc_elasticity_multiple_points_are_negative() -> None:
    """Downward demand produces negative arc elasticities."""
    points = load_demand(DATA_DIR / "sample_demand.csv")
    values = arc_elasticity(points)

    assert len(values) == len(points) - 1
    assert all(value < 0 for value in values)


def test_arc_elasticity_requires_distinct_prices() -> None:
    """A vertical price pair has no finite arc elasticity."""
    with pytest.raises(ValueError, match="distinct"):
        arc_elasticity(
            [
                (Decimal("100"), Decimal("100")),
                (Decimal("100"), Decimal("90")),
            ]
        )


def test_constant_elasticity_unit_fit_and_revenue() -> None:
    """Q = 100/P fits unit elasticity and constant revenue."""
    points = [
        (Decimal("1"), Decimal("100")),
        (Decimal("2"), Decimal("50")),
        (Decimal("4"), Decimal("25")),
    ]
    fit = fit_constant_elasticity(points)

    assert_close(fit.elasticity, Decimal("-1"), tolerance="1e-35")
    assert_close(fit.reference_quantity, Decimal("100"), tolerance="1e-25")
    assert_close(fit.r_squared, Decimal("1"), tolerance="1e-25")
    assert fit.classification == "unit elastic"
    assert fit.is_elastic is False
    assert_close(fit.quantity_at(Decimal("2")), Decimal("50"), tolerance="1e-25")
    for price in (Decimal("1"), Decimal("2"), Decimal("4")):
        assert_close(fit.revenue_at(price), Decimal("100"), tolerance="1e-20")


def test_constant_elasticity_fit_recovers_exponent() -> None:
    """Synthetic Q = 1000*(P/100)^-2 data recovers elasticity -2."""
    points = [
        (price, Decimal("1000") * (price / Decimal("100")) ** -2)
        for price in (Decimal("95"), Decimal("100"), Decimal("105"), Decimal("110"))
    ]
    fit = fit_constant_elasticity(points)

    assert_close(fit.elasticity, Decimal("-2"), tolerance="1e-25")
    assert_close(fit.r_squared, Decimal("1"), tolerance="1e-25")
    assert_close(fit.quantity_at(Decimal("100")), Decimal("1000"), tolerance="1e-20")
    assert fit.classification == "elastic"
    assert fit.is_elastic is True


def test_fitted_quantities_reproduce_exact_data() -> None:
    """The fitted curve reproduces every observation for exact power data."""
    points = [
        (price, Decimal("500") * _pow(price / Decimal("100"), Decimal("-1.5")))
        for price in (Decimal("90"), Decimal("100"), Decimal("110"), Decimal("120"))
    ]
    fit = fit_constant_elasticity(points)

    for price, quantity in points:
        assert_close(fit.quantity_at(price), quantity, tolerance="1e-25")


def test_revenue_direction_depends_on_elasticity() -> None:
    """Elastic demand loses revenue on a price rise; inelastic gains."""
    elastic = ElasticityFit(
        elasticity=Decimal("-2"),
        reference_price=Decimal("100"),
        reference_quantity=Decimal("1000"),
        r_squared=Decimal("1"),
    )
    inelastic = ElasticityFit(
        elasticity=Decimal("-0.5"),
        reference_price=Decimal("100"),
        reference_quantity=Decimal("1000"),
        r_squared=Decimal("1"),
    )

    assert elastic.revenue_at(Decimal("110")) < elastic.revenue_at(Decimal("100"))
    assert inelastic.revenue_at(Decimal("110")) > inelastic.revenue_at(Decimal("100"))


def test_revenue_at_uses_engine_precision_and_validates() -> None:
    """Revenue multiplies inside 40 digits and rejects bad prices."""
    fit = ElasticityFit(
        elasticity=Decimal("-0.5"),
        reference_price=Decimal("100"),
        reference_quantity=Decimal("1234567890123456789012345678901234567890"),
        r_squared=Decimal("1"),
    )
    price = Decimal("123.456789012345678901234567890123456789")

    with localcontext() as context:
        context.prec = PRECISION
        expected = price * fit.quantity_at(price)
    with localcontext() as context:
        context.prec = 28
        rounded = price * fit.quantity_at(price)

    actual = fit.revenue_at(price)

    assert actual == expected
    assert actual != rounded
    with pytest.raises(TypeError):
        fit.revenue_at(0.0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        fit.revenue_at(True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        fit.revenue_at(Decimal("0"))
    with pytest.raises(ValueError):
        fit.revenue_at(Decimal("-1"))


@pytest.mark.parametrize(
    ("elasticity", "label"),
    [
        (Decimal("-2"), "elastic"),
        (Decimal("2"), "elastic"),
        (Decimal("-0.5"), "inelastic"),
        (Decimal("0.5"), "inelastic"),
        (Decimal("-1"), "unit elastic"),
        (Decimal("1"), "unit elastic"),
    ],
)
def test_classification(elasticity: Decimal, label: str) -> None:
    """Classification uses the absolute elasticity magnitude."""
    assert classify_elasticity(elasticity) == label


def test_fit_noisy_data_is_bounded() -> None:
    """Noisy demand gives a negative fit and an R-squared in [0, 1]."""
    points = [
        (Decimal("100"), Decimal("1000")),
        (Decimal("101"), Decimal("980")),
        (Decimal("102"), Decimal("940")),
        (Decimal("103"), Decimal("880")),
    ]
    fit = fit_constant_elasticity(points)

    assert fit.elasticity < 0
    assert Decimal("0") <= fit.r_squared <= Decimal("1")
    assert fit.quantity_at(Decimal("100.5")) > 0
    assert fit.revenue_at(Decimal("100.5")) > 0


def test_invalid_points_are_rejected() -> None:
    """Bad demand inputs are rejected at the function boundary."""
    with pytest.raises(ValueError):
        arc_elasticity([])
    with pytest.raises(ValueError):
        arc_elasticity([(Decimal("100"), Decimal("100"))])
    with pytest.raises(ValueError):
        arc_elasticity(
            [
                (Decimal("0"), Decimal("100")),
                (Decimal("100"), Decimal("90")),
            ]
        )
    with pytest.raises(ValueError):
        arc_elasticity(
            [
                (Decimal("100"), Decimal("0")),
                (Decimal("101"), Decimal("90")),
            ]
        )
    with pytest.raises(TypeError):
        arc_elasticity([(100.0, 100), (101, 90)])  # type: ignore[list-item]
    with pytest.raises(ValueError, match="varying prices"):
        fit_constant_elasticity(
            [
                (Decimal("100"), Decimal("100")),
                (Decimal("100"), Decimal("90")),
            ]
        )
