"""Validated models for bonds, quotes, cash flows, prices and risk results."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator


class DayCount(StrEnum):
    """Supported day-count conventions."""

    THIRTY_360_US = "THIRTY_360_US"
    THIRTY_E_360 = "THIRTY_E_360"
    ACT_360 = "ACT_360"
    ACT_365F = "ACT_365F"
    ACT_ACT_ICMA = "ACT_ACT_ICMA"
    ACT_ACT_ISDA = "ACT_ACT_ISDA"
    ACT_ACT_SEBI = "ACT_ACT_SEBI"


class BDC(StrEnum):
    """Business-day adjustment conventions."""

    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


def _reject_float(value: object) -> object:
    """Reject binary floats before they reach a Decimal field."""
    if isinstance(value, (float, bool)):
        raise ValueError("money and rate fields must be Decimal or string, not float or bool")
    return value


# Money and rates start as Decimal at the boundary. Strings and integers are converted
# exactly; floats are rejected so binary rounding never enters the exact path.
DecimalValue = Annotated[Decimal, BeforeValidator(_reject_float)]


class _FrozenModel(BaseModel):
    """Base for immutable, strictly validated domain objects."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)


class Bond(_FrozenModel):
    """A bond term sheet.

    ``coupon_rate`` is a decimal fraction (0.0825 means 8.25%). A frequency of zero
    means a zero-coupon bond and therefore requires a zero coupon rate and no first
    coupon date.
    """

    bond_id: str = Field(min_length=1)
    face: DecimalValue = Field(default=Decimal("100"), gt=0)
    coupon_rate: DecimalValue = Field(ge=0, lt=1)
    frequency: Literal[0, 1, 2, 4, 12]
    issue_date: date
    maturity_date: date
    day_count: DayCount
    coupon_bdc: BDC = BDC.FOLLOWING
    maturity_bdc: BDC = BDC.PRECEDING
    first_coupon_date: date | None = None
    end_of_month: bool = False
    redemption: DecimalValue = Field(default=Decimal("100"), gt=0)

    @model_validator(mode="after")
    def _validate_term_sheet(self) -> Self:
        """Reject term sheets whose dates or zero-coupon fields disagree."""
        if self.maturity_date <= self.issue_date:
            raise ValueError("maturity_date must be after issue_date")

        if self.frequency == 0:
            if self.coupon_rate != 0:
                raise ValueError("zero-coupon bonds must have coupon_rate 0")
            if self.first_coupon_date is not None:
                raise ValueError("zero-coupon bonds must not set first_coupon_date")

        if self.first_coupon_date is not None and not (
            self.issue_date < self.first_coupon_date <= self.maturity_date
        ):
            raise ValueError(
                "first_coupon_date must be after issue_date and on or before maturity_date"
            )

        return self


class Quote(_FrozenModel):
    """A market quote for one bond.

    A quote must provide a clean price, a yield, or both. Providing both is allowed
    because market-data files may carry either representation, or both.
    """

    bond_id: str = Field(min_length=1)
    clean_price: DecimalValue | None = None
    yield_rate: DecimalValue | None = None

    @model_validator(mode="after")
    def _validate_quote(self) -> Self:
        """Require at least one price measure and a yield above -100%."""
        if self.clean_price is None and self.yield_rate is None:
            raise ValueError("quote must provide clean_price and/or yield_rate")
        if self.yield_rate is not None and self.yield_rate <= -1:
            raise ValueError("yield_rate must be greater than -1")
        return self


class CashFlow(_FrozenModel):
    """One scheduled cash flow.

    ``coupon`` and ``principal`` are kept separate so schedule conservation and
    redemption handling can be tested without losing information.
    """

    accrual_start: date
    accrual_end: date
    payment_date: date
    coupon: DecimalValue = Field(ge=0)
    principal: DecimalValue = Field(default=Decimal("0"), ge=0)

    @property
    def amount(self) -> Decimal:
        """Total cash flow: coupon + principal."""
        return self.coupon + self.principal

    @model_validator(mode="after")
    def _validate_accrual_period(self) -> Self:
        """Require a positive accrual period."""
        if self.accrual_end <= self.accrual_start:
            raise ValueError("accrual_end must be after accrual_start")
        return self


class PriceResult(_FrozenModel):
    """Clean, dirty and accrued price for one bond, per 100 face.

    The clean/dirty identity is enforced exactly on the stored, unrounded values.
    Output rounding, if any, belongs at the presentation boundary.
    """

    bond_id: str = Field(min_length=1)
    settlement: date
    yield_rate: DecimalValue = Field(gt=-1)
    clean_price: DecimalValue
    dirty_price: DecimalValue = Field(gt=0)
    accrued_interest: DecimalValue = Field(ge=0)

    @model_validator(mode="after")
    def _validate_clean_dirty_identity(self) -> Self:
        """Enforce dirty price = clean price + accrued interest exactly."""
        if self.dirty_price != self.clean_price + self.accrued_interest:
            raise ValueError("dirty_price must equal clean_price + accrued_interest")
        return self


class RiskResult(_FrozenModel):
    """Risk measures per 100 face, computed from the dirty price."""

    bond_id: str = Field(min_length=1)
    settlement: date
    yield_rate: DecimalValue = Field(gt=-1)
    macaulay_duration: DecimalValue
    modified_duration: DecimalValue
    convexity: DecimalValue
    dv01: DecimalValue
    yield_elasticity: DecimalValue
