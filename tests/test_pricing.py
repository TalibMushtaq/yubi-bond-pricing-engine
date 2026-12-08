"""Behavior tests for accrued interest and yield-to-price calculations."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext

import pytest

from bondengine.errors import SettlementOutOfRangeError
from bondengine.models import Bond, DayCount
from bondengine.pricing import _decimal_power, accrued_interest, price_from_yield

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


def assert_close(actual: Decimal, expected: Decimal, tolerance: str = "1e-25") -> None:
    """Compare Decimals at a tight tolerance for exact-formula checks."""
    with localcontext() as context:
        context.prec = PRECISION
        assert abs(actual - expected) <= Decimal(tolerance)


def expected_division(numerator: Decimal, denominator: Decimal) -> Decimal:
    """Compute a division at the engine precision."""
    with localcontext() as context:
        context.prec = PRECISION
        return numerator / denominator


def test_accrued_interest_at_issue_is_zero() -> None:
    """No interest has accrued at the issue date."""
    bond = make_bond()
    assert accrued_interest(bond, date(2025, 1, 1)) == Decimal("0")


def test_accrued_interest_on_coupon_date_is_zero() -> None:
    """A coupon date starts a new accrual period with zero accrued interest."""
    bond = make_bond()
    assert accrued_interest(bond, date(2025, 7, 1)) == Decimal("0")


def test_accrued_interest_mid_period_uses_one_division() -> None:
    """90 thirty-360 days accrue exactly 2.00 on a 100 face 8% bond."""
    bond = make_bond()
    with localcontext() as context:
        context.prec = PRECISION
        expected = Decimal("100") * Decimal("0.08") * Decimal(90) / Decimal(360)

    assert accrued_interest(bond, date(2026, 10, 1)) == expected


def test_accrued_interest_just_before_coupon_is_full_coupon() -> None:
    """One day before a coupon, accrued interest is close to the coupon amount."""
    bond = make_bond()
    assert_close(
        accrued_interest(bond, date(2026, 12, 31)),
        Decimal("4"),
        tolerance="0.03",
    )


def test_accrued_interest_act_365f() -> None:
    """ACT/365F accrual uses actual elapsed days over 365."""
    bond = make_bond(day_count=DayCount.ACT_365F)
    with localcontext() as context:
        context.prec = PRECISION
        expected = Decimal("100") * Decimal("0.08") * Decimal(92) / Decimal(365)

    assert accrued_interest(bond, date(2025, 10, 1)) == expected


def test_accrued_interest_icma_uses_current_reference_period() -> None:
    """ICMA accrual is C * days_elapsed / days_in_period."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_ICMA,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2026, 1, 1),
    )
    with localcontext() as context:
        context.prec = PRECISION
        expected = Decimal("100") * Decimal("0.08") * Decimal(91) / (Decimal(182) * Decimal(2))

    assert accrued_interest(bond, date(2024, 4, 1)) == expected


def test_accrued_interest_sebi_across_29_feb() -> None:
    """Sixty days from 1 Jan to 1 Mar 2024 accrue over the 366-day coupon year."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_SEBI,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2025, 1, 1),
    )
    with localcontext() as context:
        context.prec = PRECISION
        expected = Decimal("100") * Decimal("0.08") * Decimal(60) / Decimal(366)

    assert accrued_interest(bond, date(2024, 3, 1)) == expected


def test_accrued_interest_act_act_isda_splits_at_year_boundary() -> None:
    """ISDA accrual sums money per calendar year, one division per segment."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_ISDA,
        issue_date=date(2023, 12, 1),
        maturity_date=date(2025, 12, 1),
    )
    with localcontext() as context:
        context.prec = PRECISION
        expected = (
            Decimal("100") * Decimal("0.08") * Decimal(31) / Decimal(365)
            + Decimal("100") * Decimal("0.08") * Decimal(31) / Decimal(366)
        )

    assert accrued_interest(bond, date(2024, 2, 1)) == expected


def test_accrued_interest_sebi_splits_at_coupon_year_boundary() -> None:
    """SEBI accrual sums money per coupon year, one division per segment."""
    bond = make_bond(
        day_count=DayCount.ACT_ACT_SEBI,
        issue_date=date(2023, 1, 1),
        first_coupon_date=date(2024, 7, 1),
        maturity_date=date(2026, 1, 1),
    )
    with localcontext() as context:
        context.prec = PRECISION
        expected = (
            Decimal("100") * Decimal("0.08") * Decimal(365) / Decimal(365)
            + Decimal("100") * Decimal("0.08") * Decimal(31) / Decimal(366)
        )

    assert accrued_interest(bond, date(2024, 2, 1)) == expected


def test_zero_coupon_accrued_interest_is_zero() -> None:
    """Zero-coupon bonds accrue no coupon interest."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    assert accrued_interest(bond, date(2025, 6, 1)) == Decimal("0")


def test_accrued_interest_rejects_out_of_range_settlement() -> None:
    """Settlement before issue or after maturity is a typed error."""
    bond = make_bond()

    with pytest.raises(SettlementOutOfRangeError):
        accrued_interest(bond, date(2024, 12, 31))
    with pytest.raises(SettlementOutOfRangeError):
        accrued_interest(bond, date(2027, 1, 2))


def test_zero_coupon_price_matches_closed_form() -> None:
    """A one-year zero-coupon bond prices as F / (1 + y)."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    result = price_from_yield(bond, date(2025, 1, 1), Decimal("0.08"))
    expected = expected_division(Decimal("100"), Decimal("1.08"))

    assert result.clean_price == expected
    assert result.dirty_price == expected
    assert result.accrued_interest == Decimal("0")


def test_zero_coupon_price_with_semiannual_compounding() -> None:
    """The compounding frequency changes the zero-coupon discount base."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    result = price_from_yield(bond, date(2025, 1, 1), Decimal("0.08"), compounding=2)
    expected = expected_division(Decimal("100"), Decimal("1.04") ** 2)

    assert result.clean_price == expected


def test_zero_coupon_uses_redemption_not_face() -> None:
    """The terminal cash flow is the redemption amount."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        redemption=Decimal("105"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    result = price_from_yield(bond, date(2025, 1, 1), Decimal("0.08"))
    expected = expected_division(Decimal("105"), Decimal("1.08"))

    assert result.clean_price == expected


def test_zero_coupon_price_uses_fractional_time() -> None:
    """A mid-year zero-coupon price uses the actual time to maturity."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    result = price_from_yield(bond, date(2025, 7, 1), Decimal("0.08"))
    with localcontext() as context:
        context.prec = PRECISION
        time = Decimal(184) / Decimal(365)
        expected = Decimal("100") / ((time * Decimal("1.08").ln()).exp())

    assert result.clean_price == expected


def test_zero_coupon_at_maturity_returns_redemption() -> None:
    """At maturity the zero-coupon discount factor is one."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    result = price_from_yield(bond, date(2026, 1, 1), Decimal("0.08"))

    assert result.clean_price == Decimal("100")
    assert result.dirty_price == Decimal("100")
    assert result.accrued_interest == Decimal("0")


def test_par_identity_on_coupon_date() -> None:
    """Coupon equal to yield prices at par when settlement is a coupon date."""
    bond = make_bond()
    result = price_from_yield(bond, date(2025, 7, 1), Decimal("0.08"))

    assert result.accrued_interest == Decimal("0")
    assert_close(result.clean_price, Decimal("100"))
    assert_close(result.dirty_price, Decimal("100"))


def test_par_identity_at_issue() -> None:
    """A par bond also prices at par at issue."""
    bond = make_bond()
    result = price_from_yield(bond, date(2025, 1, 1), Decimal("0.08"))

    assert result.accrued_interest == Decimal("0")
    assert_close(result.clean_price, Decimal("100"))


def test_manual_single_coupon_price() -> None:
    """A remaining coupon plus redemption discounts exactly one period."""
    bond = make_bond(maturity_date=date(2026, 1, 1))
    result = price_from_yield(bond, date(2025, 7, 1), Decimal("0.10"))

    expected = expected_division(Decimal("104"), Decimal("1.05"))
    assert result.clean_price == expected
    assert result.dirty_price == expected
    assert result.accrued_interest == Decimal("0")


def test_clean_dirty_identity_and_accrued_interest() -> None:
    """Stored dirty price is exactly clean price plus accrued interest."""
    bond = make_bond()
    result = price_from_yield(bond, date(2026, 10, 1), Decimal("0.07"))

    assert result.accrued_interest == Decimal("2")
    with localcontext() as context:
        context.prec = PRECISION
        assert result.dirty_price == result.clean_price + result.accrued_interest


def test_default_compounding_is_coupon_frequency() -> None:
    """Omitting compounding uses the coupon frequency."""
    bond = make_bond()
    default = price_from_yield(bond, date(2025, 7, 1), Decimal("0.08"))
    explicit = price_from_yield(
        bond,
        date(2025, 7, 1),
        Decimal("0.08"),
        compounding=2,
    )

    assert default.clean_price == explicit.clean_price


def test_zero_coupon_default_compounding_is_annual() -> None:
    """A zero-coupon bond defaults to annual compounding."""
    bond = make_bond(
        frequency=0,
        coupon_rate=Decimal("0"),
        maturity_date=date(2026, 1, 1),
        day_count=DayCount.ACT_365F,
    )
    default = price_from_yield(bond, date(2025, 1, 1), Decimal("0.08"))
    annual = price_from_yield(
        bond,
        date(2025, 1, 1),
        Decimal("0.08"),
        compounding=1,
    )

    assert default.clean_price == annual.clean_price


def test_settlement_on_maturity_returns_redemption() -> None:
    """At maturity only redemption remains and accrued interest is zero."""
    bond = make_bond()
    result = price_from_yield(bond, date(2027, 1, 1), Decimal("0.08"))

    assert result.clean_price == Decimal("100")
    assert result.dirty_price == Decimal("100")
    assert result.accrued_interest == Decimal("0")


def test_price_result_carries_traceable_context() -> None:
    """The result identifies the bond, settlement and yield used."""
    bond = make_bond()
    settlement = date(2026, 10, 1)
    result = price_from_yield(bond, settlement, Decimal("0.07"))

    assert result.bond_id == bond.bond_id
    assert result.settlement == settlement
    assert result.yield_rate == Decimal("0.07")


@pytest.mark.parametrize("yield_rate", [Decimal("-1"), Decimal("-1.5")])
def test_yield_must_be_above_minus_one(yield_rate: Decimal) -> None:
    """A yield of -100% or lower is outside the supported domain."""
    bond = make_bond()
    with pytest.raises(ValueError):
        price_from_yield(bond, date(2026, 10, 1), yield_rate)


def test_float_yield_is_rejected() -> None:
    """The pricing path does not accept binary floats."""
    bond = make_bond()
    with pytest.raises(TypeError):
        price_from_yield(bond, date(2026, 10, 1), 0.07)  # type: ignore[arg-type]


@pytest.mark.parametrize("compounding", [0, -1])
def test_compounding_must_be_positive(compounding: int) -> None:
    """Compounding frequency must be a positive integer."""
    bond = make_bond()
    with pytest.raises(ValueError):
        price_from_yield(bond, date(2026, 10, 1), Decimal("0.07"), compounding=compounding)


def test_price_rejects_out_of_range_settlement() -> None:
    """Settlement must lie inside the bond's life."""
    bond = make_bond()

    with pytest.raises(SettlementOutOfRangeError):
        price_from_yield(bond, date(2024, 12, 31), Decimal("0.08"))
    with pytest.raises(SettlementOutOfRangeError):
        price_from_yield(bond, date(2027, 1, 2), Decimal("0.08"))


def test_decimal_power_integer_path() -> None:
    """Integral exponents use the integer power path."""
    with localcontext() as context:
        context.prec = PRECISION
        actual = _decimal_power(Decimal("1.04"), Decimal("2"))
        expected = Decimal("1.04") ** 2

    assert actual == expected


def test_decimal_power_fractional_path() -> None:
    """Fractional exponents use exp/ln and agree with sqrt at one half."""
    with localcontext() as context:
        context.prec = PRECISION
        actual = _decimal_power(Decimal("1.04"), Decimal("0.5"))
        expected = (Decimal("0.5") * Decimal("1.04").ln()).exp()
        square_root = Decimal("1.04").sqrt()

    assert actual == expected
    assert_close(actual, square_root, tolerance="1e-35")
