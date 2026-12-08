"""Behavior tests for the validated domain models and typed errors."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from bondengine.errors import (
    BondEngineError,
    InvalidTermSheetError,
    NoConvergenceError,
    SettlementOutOfRangeError,
    UnsupportedConventionError,
)
from bondengine.models import BDC, Bond, CashFlow, DayCount, PriceResult, Quote, RiskResult


def make_bond(**overrides: object) -> Bond:
    """Build a valid baseline bond, applying explicit overrides."""
    fields: dict[str, object] = {
        "bond_id": "BOND-001",
        "face": Decimal("100"),
        "coupon_rate": Decimal("0.0825"),
        "frequency": 2,
        "issue_date": date(2025, 1, 1),
        "maturity_date": date(2030, 1, 1),
        "day_count": DayCount.ACT_ACT_SEBI,
    }
    fields.update(overrides)
    return Bond(**fields)


def test_bond_defaults_and_enums() -> None:
    """Defaults and enum values match the documented term-sheet defaults."""
    bond = make_bond()

    assert bond.face == Decimal("100")
    assert bond.redemption == Decimal("100")
    assert bond.coupon_bdc is BDC.FOLLOWING
    assert bond.maturity_bdc is BDC.PRECEDING
    assert bond.first_coupon_date is None
    assert bond.end_of_month is False
    assert bond.day_count is DayCount.ACT_ACT_SEBI
    assert DayCount.ACT_365F.value == "ACT_365F"
    assert BDC.MODIFIED_FOLLOWING.value == "MODIFIED_FOLLOWING"


def test_bond_is_frozen() -> None:
    """A constructed bond cannot be mutated."""
    bond = make_bond()

    with pytest.raises(ValidationError):
        bond.coupon_rate = Decimal("0.09")


def test_bond_rejects_unknown_fields() -> None:
    """Unknown term-sheet fields are a boundary error, not silently ignored."""
    with pytest.raises(ValidationError):
        make_bond(not_a_term_sheet_field=Decimal("1"))


def test_bond_id_must_be_non_empty() -> None:
    """Whitespace-only and empty identifiers are rejected."""
    with pytest.raises(ValidationError):
        make_bond(bond_id="")
    with pytest.raises(ValidationError):
        make_bond(bond_id="   ")


@pytest.mark.parametrize("face", [Decimal("0"), Decimal("-1")])
def test_face_must_be_positive(face: Decimal) -> None:
    """Face value must be strictly positive."""
    with pytest.raises(ValidationError):
        make_bond(face=face)


@pytest.mark.parametrize("value", [100.0, True])
def test_money_fields_reject_float_and_bool(value: object) -> None:
    """Money fields accept Decimal or strings, never binary floats or booleans."""
    with pytest.raises(ValidationError):
        make_bond(face=value)


def test_money_fields_accept_strings_and_integers() -> None:
    """Strings and integers convert exactly to Decimal."""
    bond = make_bond(face="100", redemption=100)

    assert bond.face == Decimal("100")
    assert bond.redemption == Decimal("100")


@pytest.mark.parametrize("coupon_rate", [Decimal("-0.01"), Decimal("1"), Decimal("1.5")])
def test_coupon_rate_must_be_in_half_open_unit_interval(coupon_rate: Decimal) -> None:
    """Coupon rates must satisfy 0 <= coupon_rate < 1."""
    with pytest.raises(ValidationError):
        make_bond(coupon_rate=coupon_rate)


@pytest.mark.parametrize("coupon_rate", [Decimal("0"), Decimal("0.25")])
def test_coupon_rate_accepts_bounds(coupon_rate: Decimal) -> None:
    """Both ends of the allowed coupon range are accepted."""
    assert make_bond(coupon_rate=coupon_rate).coupon_rate == coupon_rate


def test_maturity_must_be_strictly_after_issue() -> None:
    """Equal or earlier maturity dates are rejected."""
    with pytest.raises(ValidationError):
        make_bond(maturity_date=date(2025, 1, 1))
    with pytest.raises(ValidationError):
        make_bond(maturity_date=date(2024, 12, 31))


def test_zero_coupon_bond_validates_consistent_fields() -> None:
    """A zero-coupon bond must have zero coupon and no first coupon date."""
    bond = make_bond(frequency=0, coupon_rate=Decimal("0"))

    assert bond.frequency == 0
    assert bond.coupon_rate == Decimal("0")

    with pytest.raises(ValidationError):
        make_bond(frequency=0, coupon_rate=Decimal("0.01"))
    with pytest.raises(ValidationError):
        make_bond(frequency=0, coupon_rate=Decimal("0"), first_coupon_date=date(2026, 1, 1))


def test_first_coupon_date_must_be_inside_bond_life() -> None:
    """The first coupon date must be after issue and no later than maturity."""
    bond = make_bond(first_coupon_date=date(2025, 7, 1))
    assert bond.first_coupon_date == date(2025, 7, 1)

    assert make_bond(first_coupon_date=date(2030, 1, 1)).first_coupon_date == date(2030, 1, 1)

    with pytest.raises(ValidationError):
        make_bond(first_coupon_date=date(2025, 1, 1))
    with pytest.raises(ValidationError):
        make_bond(first_coupon_date=date(2030, 1, 2))


@pytest.mark.parametrize("frequency", [3, 6, -1])
def test_frequency_must_be_supported(frequency: int) -> None:
    """Only 0, 1, 2, 4 and 12 coupons per year are supported."""
    with pytest.raises(ValidationError):
        make_bond(frequency=frequency)


def test_unknown_day_count_is_rejected() -> None:
    """Day-count values are closed to the supported enum."""
    with pytest.raises(ValidationError):
        make_bond(day_count="NOT_A_CONVENTION")


def test_quote_requires_price_or_yield() -> None:
    """A quote with neither a clean price nor a yield is meaningless."""
    with pytest.raises(ValidationError):
        Quote(bond_id="BOND-001")

    price_quote = Quote(bond_id="BOND-001", clean_price=Decimal("99.5"))
    yield_quote = Quote(bond_id="BOND-001", yield_rate=Decimal("0.0825"))
    both_quote = Quote(
        bond_id="BOND-001",
        clean_price=Decimal("99.5"),
        yield_rate=Decimal("0.0825"),
    )

    assert price_quote.yield_rate is None
    assert yield_quote.clean_price is None
    assert both_quote.clean_price == Decimal("99.5")


@pytest.mark.parametrize("yield_rate", [Decimal("-1"), Decimal("-1.5")])
def test_quote_yield_must_be_above_minus_one(yield_rate: Decimal) -> None:
    """A yield of -100% or lower is outside the supported domain."""
    with pytest.raises(ValidationError):
        Quote(bond_id="BOND-001", yield_rate=yield_rate)


def test_quote_rejects_float_yield() -> None:
    """Quotes also protect the exact path from binary floats."""
    with pytest.raises(ValidationError):
        Quote(bond_id="BOND-001", yield_rate=0.0825)


def test_cash_flow_amount_is_coupon_plus_principal() -> None:
    """Cash-flow amount is the exact sum of its components."""
    flow = CashFlow(
        accrual_start=date(2025, 1, 1),
        accrual_end=date(2025, 7, 1),
        payment_date=date(2025, 7, 1),
        coupon=Decimal("4.125"),
        principal=Decimal("100"),
    )

    assert flow.amount == Decimal("104.125")


def test_cash_flow_rejects_reversed_or_empty_period() -> None:
    """Accrual periods must have a positive length."""
    with pytest.raises(ValidationError):
        CashFlow(
            accrual_start=date(2025, 7, 1),
            accrual_end=date(2025, 1, 1),
            payment_date=date(2025, 7, 1),
            coupon=Decimal("4.125"),
        )
    with pytest.raises(ValidationError):
        CashFlow(
            accrual_start=date(2025, 1, 1),
            accrual_end=date(2025, 1, 1),
            payment_date=date(2025, 1, 1),
            coupon=Decimal("4.125"),
        )


@pytest.mark.parametrize("field", ["coupon", "principal"])
def test_cash_flow_rejects_negative_components(field: str) -> None:
    """Coupon and principal components cannot be negative."""
    fields: dict[str, object] = {
        "accrual_start": date(2025, 1, 1),
        "accrual_end": date(2025, 7, 1),
        "payment_date": date(2025, 7, 1),
        "coupon": Decimal("4.125"),
        "principal": Decimal("100"),
    }
    fields[field] = Decimal("-0.01")

    with pytest.raises(ValidationError):
        CashFlow(**fields)


def test_price_result_enforces_clean_dirty_identity() -> None:
    """A price result is internally consistent or it is rejected."""
    result = PriceResult(
        bond_id="BOND-001",
        settlement=date(2025, 4, 1),
        yield_rate=Decimal("0.08"),
        clean_price=Decimal("99.5"),
        dirty_price=Decimal("100.75"),
        accrued_interest=Decimal("1.25"),
    )

    assert result.dirty_price == result.clean_price + result.accrued_interest

    with pytest.raises(ValidationError):
        PriceResult(
            bond_id="BOND-001",
            settlement=date(2025, 4, 1),
            yield_rate=Decimal("0.08"),
            clean_price=Decimal("99.5"),
            dirty_price=Decimal("100.70"),
            accrued_interest=Decimal("1.25"),
        )


def test_price_result_rejects_yield_at_minus_one() -> None:
    """The price result uses the same yield domain as the engine."""
    with pytest.raises(ValidationError):
        PriceResult(
            bond_id="BOND-001",
            settlement=date(2025, 4, 1),
            yield_rate=Decimal("-1"),
            clean_price=Decimal("99.5"),
            dirty_price=Decimal("100.75"),
            accrued_interest=Decimal("1.25"),
        )


def test_risk_result_holds_all_risk_measures() -> None:
    """Risk results carry the five documented measures plus traceable context."""
    result = RiskResult(
        bond_id="BOND-001",
        settlement=date(2025, 4, 1),
        yield_rate=Decimal("0.08"),
        macaulay_duration=Decimal("4.2"),
        modified_duration=Decimal("4.0385"),
        convexity=Decimal("21.5"),
        dv01=Decimal("0.0404"),
        yield_elasticity=Decimal("-0.3231"),
    )

    assert result.modified_duration == Decimal("4.0385")
    assert result.dv01 == Decimal("0.0404")


def test_typed_error_hierarchy() -> None:
    """Typed errors can be caught as engine errors and by standard categories."""
    assert issubclass(InvalidTermSheetError, BondEngineError)
    assert issubclass(InvalidTermSheetError, ValueError)
    assert issubclass(SettlementOutOfRangeError, BondEngineError)
    assert issubclass(SettlementOutOfRangeError, ValueError)
    assert issubclass(NoConvergenceError, BondEngineError)
    assert issubclass(NoConvergenceError, RuntimeError)
    assert issubclass(UnsupportedConventionError, BondEngineError)
    assert issubclass(UnsupportedConventionError, ValueError)
