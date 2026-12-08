"""Behavior tests for duration, convexity, DV01 and yield elasticity."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext

import pytest

from bondengine.errors import SettlementOutOfRangeError
from bondengine.models import Bond, DayCount
from bondengine.pricing import price_from_yield
from bondengine.risk import risk_measures

PRECISION = 40


def make_bond(**overrides: object) -> Bond:
    """Build a valid baseline bond, applying explicit overrides."""
    fields: dict[str, object] = {
        "bond_id": "BOND-001",
        "face": Decimal("100"),
        "coupon_rate": Decimal("0.08"),
        "frequency": 2,
        "issue_date": date(2025, 1, 1),
        "maturity_date": date(2027, 1, 1),
        "day_count": DayCount.THIRTY_E_360,
    }
    fields.update(overrides)
    return Bond(**fields)


def assert_close(
    actual: Decimal,
    expected: Decimal,
    tolerance: str = "1e-20",
) -> None:
    """Compare Decimals at the requested absolute tolerance."""
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(actual - expected) <= Decimal(tolerance)


def test_par_bond_hand_computed_risk() -> None:
    """Par-bond duration, convexity, DV01 and elasticity match hand formulas."""
    bond = make_bond()
    settlement = date(2025, 7, 1)
    yield_rate = Decimal("0.08")

    with localcontext() as context:
        context.prec = PRECISION
        base = Decimal("1.04")
        flows = [
            (Decimal("4"), 1),
            (Decimal("4"), 2),
            (Decimal("104"), 3),
        ]
        pvs = [(amount / base**exponent, exponent) for amount, exponent in flows]
        price = sum(pv for pv, _ in pvs)
        macaulay = sum(
            (Decimal(exponent) / Decimal(2)) * pv for pv, exponent in pvs
        ) / price
        modified = macaulay / base
        convexity = sum(
            amount
            * Decimal(exponent)
            * Decimal(exponent + 1)
            / (base ** (exponent + 2) * Decimal(4))
            for amount, exponent in flows
        ) / price
        dv01 = price * modified * Decimal("0.0001")
        elasticity = -modified * yield_rate

    result = risk_measures(bond, settlement, yield_rate)

    assert_close(result.macaulay_duration, macaulay)
    assert_close(result.modified_duration, modified)
    assert_close(result.convexity, convexity)
    assert_close(result.dv01, dv01)
    assert_close(result.yield_elasticity, elasticity)


def test_modified_duration_matches_1bp_bump() -> None:
    """Analytic modified duration matches a central +/-1 bp repricing."""
    bond = make_bond(maturity_date=date(2035, 1, 1))
    settlement = date(2025, 3, 1)
    yield_rate = Decimal("0.07")
    bump = Decimal("0.0001")

    result = risk_measures(bond, settlement, yield_rate)
    with localcontext() as context:
        context.prec = PRECISION
        price = price_from_yield(bond, settlement, yield_rate).dirty_price
        plus = price_from_yield(bond, settlement, yield_rate + bump).dirty_price
        minus = price_from_yield(bond, settlement, yield_rate - bump).dirty_price
        finite_difference = (minus - plus) / (Decimal(2) * bump * price)

    assert_close(result.modified_duration, finite_difference, tolerance="1e-6")


def test_modified_duration_matches_10bp_bump() -> None:
    """Analytic modified duration matches a central +/-10 bp repricing."""
    bond = make_bond(maturity_date=date(2035, 1, 1))
    settlement = date(2025, 3, 1)
    yield_rate = Decimal("0.07")
    bump = Decimal("0.001")

    result = risk_measures(bond, settlement, yield_rate)
    with localcontext() as context:
        context.prec = PRECISION
        price = price_from_yield(bond, settlement, yield_rate).dirty_price
        plus = price_from_yield(bond, settlement, yield_rate + bump).dirty_price
        minus = price_from_yield(bond, settlement, yield_rate - bump).dirty_price
        finite_difference = (minus - plus) / (Decimal(2) * bump * price)

    assert_close(result.modified_duration, finite_difference, tolerance="2e-4")


def test_convexity_matches_1bp_bump() -> None:
    """Analytic convexity matches a central +/-1 bp repricing."""
    bond = make_bond(maturity_date=date(2035, 1, 1))
    settlement = date(2025, 3, 1)
    yield_rate = Decimal("0.07")
    bump = Decimal("0.0001")

    result = risk_measures(bond, settlement, yield_rate)
    with localcontext() as context:
        context.prec = PRECISION
        price = price_from_yield(bond, settlement, yield_rate).dirty_price
        plus = price_from_yield(bond, settlement, yield_rate + bump).dirty_price
        minus = price_from_yield(bond, settlement, yield_rate - bump).dirty_price
        finite_difference = (plus + minus - Decimal(2) * price) / (bump * bump * price)

    assert_close(result.convexity, finite_difference, tolerance="1e-5")


def test_convexity_matches_10bp_bump() -> None:
    """Analytic convexity matches a central +/-10 bp repricing."""
    bond = make_bond(maturity_date=date(2035, 1, 1))
    settlement = date(2025, 3, 1)
    yield_rate = Decimal("0.07")
    bump = Decimal("0.001")

    result = risk_measures(bond, settlement, yield_rate)
    with localcontext() as context:
        context.prec = PRECISION
        price = price_from_yield(bond, settlement, yield_rate).dirty_price
        plus = price_from_yield(bond, settlement, yield_rate + bump).dirty_price
        minus = price_from_yield(bond, settlement, yield_rate - bump).dirty_price
        finite_difference = (plus + minus - Decimal(2) * price) / (bump * bump * price)

    assert_close(result.convexity, finite_difference, tolerance="1e-3")


@pytest.mark.parametrize(("bump", "tolerance"), [("0.0001", "1e-7"), ("0.001", "1e-5")])
def test_dv01_matches_bump_and_reprice(bump: str, tolerance: str) -> None:
    """DV01 matches a central repricing at 1 bp and 10 bp."""
    bond = make_bond(maturity_date=date(2035, 1, 1))
    settlement = date(2025, 3, 1)
    yield_rate = Decimal("0.07")
    shift = Decimal(bump)

    result = risk_measures(bond, settlement, yield_rate)
    with localcontext() as context:
        context.prec = PRECISION
        plus = price_from_yield(bond, settlement, yield_rate + shift).dirty_price
        minus = price_from_yield(bond, settlement, yield_rate - shift).dirty_price
        finite_difference = (minus - plus) * Decimal("0.0001") / (Decimal(2) * shift)

    assert_close(result.dv01, finite_difference, tolerance=tolerance)


def test_zero_coupon_risk_closed_form() -> None:
    """A one-year zero has duration 1 and the closed-form convexity."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    settlement = date(2025, 1, 1)
    yield_rate = Decimal("0.08")

    result = risk_measures(bond, settlement, yield_rate)
    with localcontext() as context:
        context.prec = PRECISION
        base = Decimal("1.08")
        price = Decimal("100") / base
        modified = Decimal("1") / base
        convexity = Decimal("2") / (base * base)
        dv01 = price * modified * Decimal("0.0001")
        elasticity = -modified * yield_rate

    assert_close(result.macaulay_duration, Decimal("1"))
    assert_close(result.modified_duration, modified)
    assert_close(result.convexity, convexity)
    assert_close(result.dv01, dv01)
    assert_close(result.yield_elasticity, elasticity)


def test_maturity_risk_is_zero() -> None:
    """No remaining cash flows means zero risk at maturity."""
    bond = make_bond()
    result = risk_measures(bond, date(2027, 1, 1), Decimal("0.08"))

    assert result.macaulay_duration == Decimal("0")
    assert result.modified_duration == Decimal("0")
    assert result.convexity == Decimal("0")
    assert result.dv01 == Decimal("0")
    assert result.yield_elasticity == Decimal("0")


def test_dv01_and_convexity_are_positive() -> None:
    """Plain positive-coupon bonds have positive DV01 and convexity."""
    bond = make_bond()
    result = risk_measures(bond, date(2025, 3, 1), Decimal("0.07"))

    assert result.dv01 > 0
    assert result.convexity > 0


def test_yield_elasticity_sign_follows_yield_sign() -> None:
    """Elasticity is negative for positive yields and positive for negative yields."""
    bond = make_bond()
    settlement = date(2025, 3, 1)

    positive = risk_measures(bond, settlement, Decimal("0.08"))
    negative = risk_measures(bond, settlement, Decimal("-0.5"))

    assert positive.yield_elasticity < 0
    assert negative.yield_elasticity > 0


def test_sebi_risk_matches_bump_and_reprice() -> None:
    """Risk on a SEBI coupon-year bond still matches a 1 bp repricing."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_SEBI,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2025, 1, 1),
    )
    settlement = date(2024, 3, 1)
    yield_rate = Decimal("0.08")
    bump = Decimal("0.0001")

    result = risk_measures(bond, settlement, yield_rate)
    with localcontext() as context:
        context.prec = PRECISION
        price = price_from_yield(bond, settlement, yield_rate).dirty_price
        plus = price_from_yield(bond, settlement, yield_rate + bump).dirty_price
        minus = price_from_yield(bond, settlement, yield_rate - bump).dirty_price
        finite_difference = (minus - plus) / (Decimal(2) * bump * price)

    assert_close(result.modified_duration, finite_difference, tolerance="1e-6")


def test_risk_result_carries_context() -> None:
    """The result identifies the bond, settlement and yield used."""
    bond = make_bond()
    settlement = date(2025, 3, 1)
    result = risk_measures(bond, settlement, Decimal("0.07"))

    assert result.bond_id == bond.bond_id
    assert result.settlement == settlement
    assert result.yield_rate == Decimal("0.07")


def test_risk_rejects_out_of_range_settlement() -> None:
    """Settlement must lie inside the bond's life."""
    bond = make_bond()

    with pytest.raises(SettlementOutOfRangeError):
        risk_measures(bond, date(2024, 12, 31), Decimal("0.08"))
    with pytest.raises(SettlementOutOfRangeError):
        risk_measures(bond, date(2027, 1, 2), Decimal("0.08"))


@pytest.mark.parametrize("yield_rate", [Decimal("-1"), Decimal("-1.5")])
def test_risk_rejects_yield_at_or_below_minus_one(yield_rate: Decimal) -> None:
    """A yield of -100% or lower is outside the supported domain."""
    bond = make_bond()
    with pytest.raises(ValueError):
        risk_measures(bond, date(2025, 3, 1), yield_rate)


def test_risk_rejects_float_yield() -> None:
    """The risk path does not accept binary floats."""
    bond = make_bond()
    with pytest.raises(TypeError):
        risk_measures(bond, date(2025, 3, 1), 0.08)  # type: ignore[arg-type]
