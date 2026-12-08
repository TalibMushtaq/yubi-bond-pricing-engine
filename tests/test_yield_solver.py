"""Behavior tests for price-to-yield solving."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext

import pytest

import bondengine.yield_solver as yield_solver_module
from bondengine.errors import NoConvergenceError, SettlementOutOfRangeError
from bondengine.models import Bond, DayCount
from bondengine.pricing import (
    cash_flow_ladder,
    compounding_frequency,
    dirty_price_and_derivative,
    dirty_price_and_derivative_from_ladder,
    price_from_yield,
)
from bondengine.yield_solver import yield_from_price

PRECISION = 40
YIELD_TOLERANCE = Decimal("1e-10")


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


def assert_yield_close(actual: Decimal, expected: Decimal) -> None:
    """Compare yields at the documented round-trip tolerance."""
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(actual - expected) <= YIELD_TOLERANCE


def test_round_trip_coupon_bond() -> None:
    """Price then yield reproduces the original coupon-bond yield."""
    bond = make_bond()
    settlement = date(2025, 3, 1)
    expected = Decimal("0.07")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_round_trip_zero_coupon() -> None:
    """Price then yield reproduces the original zero-coupon yield."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    settlement = date(2025, 7, 1)
    expected = Decimal("0.08")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_round_trip_with_alternate_compounding() -> None:
    """Round trip holds when compounding differs from coupon frequency."""
    bond = make_bond()
    settlement = date(2025, 3, 1)
    expected = Decimal("0.07")

    price = price_from_yield(bond, settlement, expected, compounding=1)
    actual = yield_from_price(
        bond,
        settlement,
        price.clean_price,
        compounding=1,
    )

    assert_yield_close(actual, expected)


def test_round_trip_short_first_coupon() -> None:
    """Round trip works with a prorated first coupon."""
    bond = make_bond(
        first_coupon_date=date(2025, 4, 15),
        maturity_date=date(2026, 1, 1),
    )
    settlement = date(2025, 2, 1)
    expected = Decimal("0.09")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_round_trip_sebi_coupon_year() -> None:
    """Round trip works through the SEBI coupon-year pricing path."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_SEBI,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2025, 1, 1),
    )
    settlement = date(2024, 3, 1)
    expected = Decimal("0.08")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_round_trip_icma_coupon() -> None:
    """Round trip works through the ICMA accrued-interest path."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_ICMA,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2026, 1, 1),
    )
    settlement = date(2024, 4, 1)
    expected = Decimal("0.08")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_par_price_solves_to_coupon_rate() -> None:
    """A par clean price on a coupon date solves to the coupon rate."""
    bond = make_bond()
    actual = yield_from_price(bond, date(2025, 7, 1), Decimal("100"))

    assert_yield_close(actual, Decimal("0.08"))


def test_zero_coupon_closed_form_yield() -> None:
    """A one-year zero at 92.592... solves back to 8%."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    with localcontext() as context:
        context.prec = PRECISION
        clean_price = Decimal("100") / Decimal("1.08")

    actual = yield_from_price(bond, date(2025, 1, 1), clean_price)
    assert_yield_close(actual, Decimal("0.08"))


def test_round_trip_high_yield() -> None:
    """A high-yield target remains solvable inside the bracket."""
    bond = make_bond()
    settlement = date(2025, 3, 1)
    expected = Decimal("0.5")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_round_trip_negative_yield() -> None:
    """A negative-but-valid yield remains solvable inside the bracket."""
    bond = make_bond()
    settlement = date(2025, 3, 1)
    expected = Decimal("-0.5")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_target_below_positive_fails_with_context() -> None:
    """A non-positive dirty target cannot be solved."""
    bond = make_bond()
    with pytest.raises(NoConvergenceError, match="BOND-001"):
        yield_from_price(bond, date(2025, 3, 1), Decimal("-10"))


def test_target_above_lower_bound_fails_with_context() -> None:
    """A target above the price at the lower bound is unreachable."""
    bond = make_bond()
    with pytest.raises(NoConvergenceError, match="lower-bound"):
        yield_from_price(bond, date(2025, 3, 1), Decimal("10000"))


def test_target_below_upper_cap_fails_with_context() -> None:
    """A target below the price at the 1000% cap is unreachable."""
    bond = make_bond()
    with pytest.raises(NoConvergenceError, match="cap"):
        yield_from_price(bond, date(2025, 7, 1), Decimal("0.0001"))


def test_one_day_two_percent_below_par_exceeds_cap() -> None:
    """A 1-day zero at 98 implies about 1593%, above the 1000% cap."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2025, 1, 2),
        day_count=DayCount.ACT_365F,
    )
    with pytest.raises(NoConvergenceError, match="cap"):
        yield_from_price(bond, date(2025, 1, 1), Decimal("98"))


def test_geometric_expansion_solves_high_yield() -> None:
    """A 1-day zero at 7.3 uses the geometric expansion beyond the 5% seed.

    Under compounded annual yield, 7.3 corresponds to a price near 99.4219;
    the 2%-below-par price in the cap test is a different case.
    """
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2025, 1, 2),
        day_count=DayCount.ACT_365F,
    )
    settlement = date(2025, 1, 1)
    expected = Decimal("7.3")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_round_trip_one_day_bond() -> None:
    """A 1-day zero round-trips within 1e-10."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2025, 1, 2),
        day_count=DayCount.ACT_365F,
    )
    settlement = date(2025, 1, 1)
    expected = Decimal("0.08")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_round_trip_one_month_bond() -> None:
    """A 1-month zero round-trips within 1e-10."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2025, 2, 1),
        day_count=DayCount.ACT_365F,
    )
    settlement = date(2025, 1, 1)
    expected = Decimal("0.08")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_round_trip_forty_year_bond() -> None:
    """A 40-year coupon bond round-trips within 1e-10."""
    bond = make_bond(maturity_date=date(2065, 1, 1))
    settlement = date(2025, 3, 1)
    expected = Decimal("0.08")

    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert_yield_close(actual, expected)


def test_settlement_on_maturity_raises_no_convergence() -> None:
    """At maturity the price is independent of yield, so the solve is undefined."""
    bond = make_bond()
    with pytest.raises(NoConvergenceError, match="maturity"):
        yield_from_price(bond, date(2027, 1, 1), Decimal("100"))


def test_float_clean_price_is_rejected() -> None:
    """The solver does not accept binary floats."""
    bond = make_bond()
    with pytest.raises(TypeError):
        yield_from_price(bond, date(2025, 3, 1), 100.0)  # type: ignore[arg-type]


@pytest.mark.parametrize("compounding", [0, -1])
def test_invalid_compounding_is_rejected(compounding: int) -> None:
    """Compounding must be a positive integer."""
    bond = make_bond()
    with pytest.raises(ValueError):
        yield_from_price(
            bond,
            date(2025, 3, 1),
            Decimal("100"),
            compounding=compounding,
        )


def test_out_of_range_settlement_is_rejected() -> None:
    """Settlement must lie inside the bond's life."""
    bond = make_bond()
    with pytest.raises(SettlementOutOfRangeError):
        yield_from_price(bond, date(2024, 12, 31), Decimal("100"))


def test_newton_falls_back_to_bisection(monkeypatch: pytest.MonkeyPatch) -> None:
    """A distressed 40-year bond forces Newton out and bisection solves."""
    calls: list[tuple[Decimal, Decimal]] = []
    original = yield_solver_module._bisection_phase

    def spy(*args: object, **kwargs: object) -> Decimal:
        low, high = args[4], args[5]
        assert isinstance(low, Decimal)
        assert isinstance(high, Decimal)
        calls.append((low, high))
        return original(*args, **kwargs)

    monkeypatch.setattr(yield_solver_module, "_bisection_phase", spy)

    bond = make_bond(maturity_date=date(2065, 1, 1))
    settlement = date(2025, 3, 1)
    expected = Decimal("-0.5")
    price = price_from_yield(bond, settlement, expected)
    actual = yield_from_price(bond, settlement, price.clean_price)

    assert calls
    low, high = calls[0]
    assert (high - low) < (Decimal("5.0") - yield_solver_module._LOWER_BOUND)
    assert_yield_close(actual, expected)


def test_newton_success_skips_bisection(monkeypatch: pytest.MonkeyPatch) -> None:
    """A par bond converges in Newton without entering bisection."""
    calls: list[int] = []
    original = yield_solver_module._bisection_phase

    def spy(*args: object, **kwargs: object) -> Decimal:
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(yield_solver_module, "_bisection_phase", spy)

    bond = make_bond()
    actual = yield_from_price(bond, date(2025, 7, 1), Decimal("100"))

    assert not calls
    assert_yield_close(actual, Decimal("0.08"))


def test_analytic_derivative_matches_central_difference() -> None:
    """Analytic dP/dy matches a +/-1e-6 central difference within 1e-8.

    The 1e-6 bump keeps third-derivative truncation error well below the
    comparison tolerance; a 1 bp bump has larger truncation error.
    """
    bond = make_bond(maturity_date=date(2055, 1, 1))
    settlement = date(2025, 3, 1)
    yield_rate = Decimal("0.07")
    bump = Decimal("1e-6")
    compounding = 2

    with localcontext() as context:
        context.prec = PRECISION
        _, analytic = dirty_price_and_derivative(
            bond, settlement, yield_rate, compounding
        )
        plus, _ = dirty_price_and_derivative(
            bond, settlement, yield_rate + bump, compounding
        )
        minus, _ = dirty_price_and_derivative(
            bond, settlement, yield_rate - bump, compounding
        )
        finite_difference = (plus - minus) / (Decimal(2) * bump)
        relative_error = abs(analytic - finite_difference) / abs(analytic)

    assert relative_error < Decimal("1e-8")


def test_ladder_matches_wrapper_price_and_derivative() -> None:
    """Precomputing the cash-flow ladder does not change price or derivative."""
    bond = make_bond(maturity_date=date(2055, 1, 1))
    settlement = date(2025, 3, 1)
    yield_rate = Decimal("0.07")
    compounding = compounding_frequency(bond, None)

    ladder = cash_flow_ladder(bond, settlement, compounding)
    ladder_price, ladder_derivative = dirty_price_and_derivative_from_ladder(
        ladder, yield_rate, compounding
    )
    wrapper_price, wrapper_derivative = dirty_price_and_derivative(
        bond, settlement, yield_rate, compounding
    )

    assert ladder_price == wrapper_price
    assert ladder_derivative == wrapper_derivative


def test_solved_yield_reproduces_target_price() -> None:
    """Pricing at the solved yield reproduces the requested clean price."""
    bond = make_bond()
    settlement = date(2025, 3, 1)
    expected = Decimal("0.11")

    original = price_from_yield(bond, settlement, expected)
    solved = yield_from_price(bond, settlement, original.clean_price)
    repriced = price_from_yield(bond, settlement, solved)

    with localcontext() as context:
        context.prec = PRECISION
        assert abs(repriced.clean_price - original.clean_price) <= YIELD_TOLERANCE
