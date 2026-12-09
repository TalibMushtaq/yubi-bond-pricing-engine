"""Strict transport DTOs and the canonical service error envelope.

Money and rate values are ``Decimal`` inside the engine. Over any transport they
travel as fixed-point strings, because JSON numbers are IEEE-754 doubles and would
lose precision before the engine ever sees them.

Every request model forbids unknown keys, so a typo fails loudly instead of being
silently ignored.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    ValidationError,
    WithJsonSchema,
)

from bondengine.errors import (
    BondEngineError,
    InvalidTermSheetError,
    NoConvergenceError,
    SettlementOutOfRangeError,
    UnsupportedConventionError,
)
from bondengine.models import BDC, Bond, DayCount

__all__ = [
    "BOND_ID_PATTERN",
    "MAX_DECIMAL_TEXT",
    "BatchItem",
    "BatchResponse",
    "BatchRowResult",
    "BatchRow",
    "BatchTotals",
    "BondRequest",
    "ConventionOption",
    "ConventionsResponse",
    "CurvePoint",
    "CurveRequest",
    "CurveResponse",
    "DecOut",
    "DecStr",
    "ErrorDetail",
    "FrequencyOption",
    "InstrumentDefault",
    "PriceRequest",
    "PriceResponse",
    "RiskRequest",
    "RiskResponse",
    "ScheduleFlow",
    "ScheduleRequest",
    "ScheduleResponse",
    "ServiceError",
    "TangentSegment",
    "YieldRequest",
    "YieldResponse",
    "service_error_from_exception",
    "service_error_from_validation_errors",
]

# The engine emits up to 40 significant digits, so a fixed-point price can be about
# 42 characters. The cap must accept the service's own output so that a price can be
# fed straight back into /yield; 60 leaves room for a sign and a large integer part.
MAX_DECIMAL_TEXT = 60
BOND_ID_PATTERN = r"^[A-Za-z0-9 _./-]{1,64}$"

# Frequency is a Literal in the frozen core, not an enum. Mirror it exactly and let
# ``tests/test_service.py`` prove the two definitions cannot drift.
Frequency = Literal[0, 1, 2, 4, 12]

_DECIMAL_SCHEMA = {
    "type": "string",
    "minLength": 1,
    "maxLength": MAX_DECIMAL_TEXT,
    "description": "Decimal value as fixed-point text, e.g. \"0.0825\" for 8.25%.",
}


def _decimal_from_text(value: object) -> Decimal:
    """Parse a decimal string, rejecting JSON numbers and non-finite text."""
    if not isinstance(value, str):
        raise ValueError("decimal values must be strings, not JSON numbers")
    text = value.strip()
    if not text:
        raise ValueError("decimal value must not be empty")
    if len(text) > MAX_DECIMAL_TEXT:
        raise ValueError(f"decimal value must be at most {MAX_DECIMAL_TEXT} characters")
    try:
        parsed = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"invalid decimal value {text!r}") from exc
    if not parsed.is_finite():
        raise ValueError("decimal value must be finite")
    return parsed


def _decimal_to_text(value: Decimal) -> str:
    """Serialize a decimal as fixed-point text; negative zero becomes ``"0"``."""
    if value == 0:
        return "0"
    return format(value, "f")


DecStr = Annotated[
    Decimal,
    BeforeValidator(_decimal_from_text),
    PlainSerializer(_decimal_to_text, return_type=str, when_used="json"),
    WithJsonSchema(_DECIMAL_SCHEMA),
]
"""A request decimal that only ever arrives as fixed-point text."""

DecOut = Annotated[
    Decimal,
    PlainSerializer(_decimal_to_text, return_type=str, when_used="json"),
    WithJsonSchema(_DECIMAL_SCHEMA),
]
"""A response decimal built from an exact ``Decimal`` and serialized as text."""


class _RequestModel(BaseModel):
    """Base for request DTOs: unknown keys are errors, strings are stripped."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        populate_by_name=True,
    )


class _ResponseModel(BaseModel):
    """Base for response DTOs; ``populate_by_name`` lets us build with field names."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class BondRequest(_RequestModel):
    """A bond term sheet as transported over HTTP or MCP.

    Field names and ranges mirror ``bondengine.models.Bond``. Domain rules that span
    several fields (maturity after issue, zero-coupon consistency) stay in the frozen
    core; ``to_bond()`` hands the values over unchanged.
    """

    bond_id: str = Field(min_length=1, max_length=64, pattern=BOND_ID_PATTERN)
    face: DecStr = Field(default=Decimal("100"), gt=0)
    coupon_rate: DecStr = Field(ge=0, lt=1)
    frequency: Frequency
    issue_date: date
    maturity_date: date
    day_count: DayCount
    coupon_bdc: BDC = BDC.FOLLOWING
    maturity_bdc: BDC = BDC.PRECEDING
    first_coupon_date: date | None = None
    end_of_month: bool = False
    redemption: DecStr = Field(default=Decimal("100"), gt=0)

    def to_bond(self) -> Bond:
        """Build the frozen core ``Bond``, which owns the cross-field domain rules."""
        return Bond(**self.model_dump())


class PriceRequest(_RequestModel):
    """Price a bond from a nominal annual yield."""

    bond: BondRequest
    settlement: date
    yield_rate: DecStr = Field(alias="yield")
    compounding: int | None = Field(default=None, gt=0, le=365)


class YieldRequest(_RequestModel):
    """Solve the nominal annual yield that reproduces a clean price."""

    bond: BondRequest
    settlement: date
    clean_price: DecStr
    compounding: int | None = Field(default=None, gt=0, le=365)


class RiskRequest(_RequestModel):
    """Risk measures from a nominal annual yield.

    The frozen core always compounds risk measures at the coupon frequency, so this
    request deliberately carries no ``compounding`` field rather than accepting one
    and ignoring it.
    """

    bond: BondRequest
    settlement: date
    yield_rate: DecStr = Field(alias="yield")


class ScheduleRequest(_RequestModel):
    """Cash-flow schedule for one bond."""

    bond: BondRequest
    settlement: date


class CurveRequest(_RequestModel):
    """Price-yield curve around an anchor yield."""

    bond: BondRequest
    settlement: date
    yield_rate: DecStr = Field(alias="yield")
    span: DecStr = Field(default=Decimal("0.04"))
    step: DecStr = Field(default=Decimal("0.002"))
    compounding: int | None = Field(default=None, gt=0, le=365)


class BatchItem(_RequestModel):
    """One priced row inside a batch."""

    bond: BondRequest
    yield_rate: DecStr = Field(alias="yield")
    settlement: date | None = None


class BatchRequest(_RequestModel):
    """JSON batch body. Rows stay raw so one bad row cannot fail the request."""

    rows: list[dict[str, Any]]
    settlement: date | None = None
    include_risk: bool = False
    mode: Literal["exact", "fast"] = "exact"


class PriceResponse(_ResponseModel):
    """Clean, accrued and dirty price per 100 face."""

    bond_id: str
    settlement: date
    yield_rate: DecOut = Field(alias="yield")
    clean_price: DecOut
    accrued_interest: DecOut
    dirty_price: DecOut
    day_count_used: DayCount
    compounding: int


class YieldResponse(_ResponseModel):
    """Solved yield for a clean price."""

    bond_id: str
    settlement: date
    clean_price: DecOut
    yield_rate: DecOut = Field(alias="yield")
    day_count_used: DayCount


class RiskResponse(_ResponseModel):
    """Duration, convexity, DV01 and yield elasticity per 100 face."""

    bond_id: str
    settlement: date
    yield_rate: DecOut = Field(alias="yield")
    macaulay_duration: DecOut
    modified_duration: DecOut
    convexity: DecOut
    dv01: DecOut
    yield_elasticity: DecOut
    day_count_used: DayCount


class ScheduleFlow(_ResponseModel):
    """One cash flow. ``unadjusted_date`` is the scheduled coupon date."""

    accrual_start: date
    accrual_end: date
    unadjusted_date: date
    payment_date: date
    amount: DecOut
    adjusted: bool


class ScheduleResponse(_ResponseModel):
    """The full remaining schedule for one bond."""

    bond_id: str
    settlement: date
    cash_flows: list[ScheduleFlow]
    day_count_used: DayCount


class CurvePoint(_ResponseModel):
    """One exact clean price on the yield grid."""

    yield_rate: DecOut = Field(alias="yield")
    price: DecOut


class TangentSegment(_ResponseModel):
    """First-order tangent line at the anchor, evaluated at the grid edges."""

    yield_start: DecOut
    price_start: DecOut
    yield_end: DecOut
    price_end: DecOut
    slope: DecOut


class CurveResponse(_ResponseModel):
    """Price-yield grid, exact anchor and its duration tangent."""

    bond_id: str
    settlement: date
    points: list[CurvePoint]
    anchor: CurvePoint
    tangent: TangentSegment
    par_yield: DecOut | None
    day_count_used: DayCount


class ErrorDetail(_ResponseModel):
    """Canonical machine-readable error payload."""

    code: str
    message: str
    field: str | None = None


class BatchRowResult(_ResponseModel):
    """One priced batch row, self-sufficient for sorting, filtering and comparison.

    The flat term-sheet fields let the client rebuild the bond for a curve request
    without a second round trip.
    """

    bond_id: str
    settlement: date
    coupon_rate: DecOut
    maturity_date: date
    day_count: DayCount
    yield_rate: DecOut = Field(alias="yield")
    clean_price: DecOut
    accrued_interest: DecOut
    dirty_price: DecOut
    face: DecOut
    frequency: int
    issue_date: date
    coupon_bdc: BDC
    maturity_bdc: BDC
    first_coupon_date: date | None = None
    end_of_month: bool
    redemption: DecOut
    modified_duration: DecOut | None = None
    convexity: DecOut | None = None
    dv01: DecOut | None = None


class BatchRow(_ResponseModel):
    """One batch outcome; failed rows keep their input position and reason."""

    index: int
    bond_id: str | None
    ok: bool
    result: BatchRowResult | None = None
    error: ErrorDetail | None = None


class BatchTotals(_ResponseModel):
    """Batch counts, measured engine time and the portfolio price summary."""

    rows: int
    ok: int
    errors: int
    engine_ms: DecOut
    min_clean_price: DecOut | None = None
    max_clean_price: DecOut | None = None
    avg_clean_price: DecOut | None = None
    avg_yield: DecOut | None = None
    discount_count: int
    par_count: int
    premium_count: int


class BatchResponse(_ResponseModel):
    """All batch rows in input order plus totals."""

    rows: list[BatchRow]
    totals: BatchTotals


class ConventionOption(_ResponseModel):
    """One supported convention and its plain-language summary."""

    value: str
    summary: str


class FrequencyOption(_ResponseModel):
    """One supported coupon frequency."""

    value: int
    label: str
    summary: str


class InstrumentDefault(_ResponseModel):
    """The default term sheet shape for one Indian instrument type."""

    day_count: DayCount
    frequency: int
    coupon_bdc: BDC
    maturity_bdc: BDC
    summary: str


class ConventionsResponse(_ResponseModel):
    """Everything a client needs to build a valid request."""

    day_counts: list[ConventionOption]
    business_day_conventions: list[ConventionOption]
    frequencies: list[FrequencyOption]
    instrument_defaults: dict[str, InstrumentDefault]


ERROR_STATUS: dict[str, int] = {
    "invalid_term_sheet": 422,
    "settlement_out_of_range": 422,
    "unsupported_convention": 422,
    "no_convergence": 400,
    "batch_too_large": 413,
    "bad_request": 400,
    "internal_error": 500,
}


class ServiceError(Exception):
    """A typed service failure carrying its canonical code, field and HTTP status."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        field: str | None = None,
        http_status: int | None = None,
    ) -> None:
        """Store the error detail; ``code`` must come from the canonical table."""
        if code not in ERROR_STATUS:
            raise ValueError(f"unknown service error code: {code!r}")
        self.code = code
        self.message = message
        self.field = field
        self.http_status = ERROR_STATUS[code] if http_status is None else http_status
        super().__init__(message)

    def detail(self) -> ErrorDetail:
        """Return the canonical error payload."""
        return ErrorDetail(code=self.code, message=self.message, field=self.field)

    def envelope(self) -> dict[str, Any]:
        """Return ``{"error": {...}}`` ready for a JSON response body."""
        return {"error": self.detail().model_dump(mode="json")}


def _validation_detail(
    errors: Sequence[Mapping[str, Any]],
    prefix: str | None,
) -> tuple[str | None, str]:
    """Turn the first Pydantic error into a dotted field path and one-line message."""
    if not errors:
        return prefix, "invalid value"

    first = errors[0]
    parts = [str(part) for part in first.get("loc", ()) if str(part) != "body"]
    if prefix is not None:
        parts = [prefix, *parts]
    field = ".".join(parts) or None

    message = str(first.get("msg", "invalid value"))
    prefix_text = "Value error, "
    if message.startswith(prefix_text):
        message = message[len(prefix_text) :]
    if field is not None:
        message = f"{field}: {message}"
    return field, " ".join(message.split())


def service_error_from_validation_errors(
    errors: Sequence[Mapping[str, Any]],
    *,
    field: str | None = None,
) -> ServiceError:
    """Build a 422 service error from raw validation error dictionaries.

    FastAPI's ``RequestValidationError`` is not a Pydantic ``ValidationError`` in
    every version, so the API layer passes ``exc.errors()`` through this helper.
    """
    detail_field, message = _validation_detail(errors, field)
    return ServiceError("invalid_term_sheet", message, field=detail_field)


def service_error_from_exception(
    exc: BaseException,
    *,
    field: str | None = None,
) -> ServiceError:
    """Map any engine or validation exception onto the canonical error table."""
    if isinstance(exc, ServiceError):
        return exc
    if isinstance(exc, SettlementOutOfRangeError):
        return ServiceError(
            "settlement_out_of_range",
            " ".join(str(exc).split()),
            field=field,
        )
    if isinstance(exc, UnsupportedConventionError):
        return ServiceError(
            "unsupported_convention",
            " ".join(str(exc).split()),
            field=field,
        )
    if isinstance(exc, NoConvergenceError):
        return ServiceError(
            "no_convergence",
            "No yield matches that price. Check the price and the dates.",
            field=field,
        )
    if isinstance(exc, ValidationError):
        detail_field, message = _validation_detail(exc.errors(), field)
        return ServiceError("invalid_term_sheet", message, field=detail_field)
    if isinstance(exc, InvalidTermSheetError):
        return ServiceError(
            "invalid_term_sheet",
            " ".join(str(exc).split()),
            field=field,
        )
    if isinstance(exc, (BondEngineError, ValueError, TypeError, ArithmeticError)):
        return ServiceError(
            "invalid_term_sheet",
            " ".join(str(exc).split()) or "invalid value",
            field=field,
        )
    return ServiceError(
        "internal_error",
        "Unexpected server error.",
        field=field,
    )
