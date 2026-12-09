"""Behaviour tests for the transport-agnostic service layer.

Each test compares the service against a direct call into the frozen core, so a
service bug cannot hide behind the service's own arithmetic.
"""

from __future__ import annotations

import typing
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from bondengine import pricing as core_pricing
from bondengine import risk as core_risk
from bondengine import schedule as core_schedule
from bondengine import service
from bondengine import yield_solver as core_yield
from bondengine.calendar import WeekendCalendar
from bondengine.dto import (
    BatchItem,
    BondRequest,
    CurveRequest,
    ErrorDetail,
    PriceRequest,
    RiskRequest,
    ScheduleRequest,
    ServiceError,
    YieldRequest,
    service_error_from_exception,
)
from bondengine.errors import (
    NoConvergenceError,
    SettlementOutOfRangeError,
    UnsupportedConventionError,
)
from bondengine.models import Bond, DayCount

SETTLEMENT = date(2025, 6, 16)

BOND_PAYLOAD = {
    "bond_id": "GEC-2030-30E",
    "face": "100",
    "coupon_rate": "0.065",
    "frequency": 2,
    "issue_date": "2020-07-15",
    "maturity_date": "2030-07-15",
    "day_count": "THIRTY_E_360",
    "coupon_bdc": "FOLLOWING",
    "maturity_bdc": "PRECEDING",
    "end_of_month": False,
    "redemption": "100",
}


def _bond_request(**overrides: object) -> BondRequest:
    """Build a valid bond request with optional field overrides."""
    return BondRequest.model_validate({**BOND_PAYLOAD, **overrides})


def _core_bond() -> Bond:
    """Return the frozen core bond matching the default payload."""
    return _bond_request().to_bond()


def _json(model) -> dict:
    """Dump a DTO exactly as it goes over the wire."""
    return model.model_dump(mode="json", by_alias=True)


def test_price_matches_core_exactly() -> None:
    """The price response carries the core Decimals unchanged, as text."""
    request = PriceRequest.model_validate(
        {"bond": BOND_PAYLOAD, "settlement": SETTLEMENT, "yield": "0.071"}
    )
    response = service.price_bond(request)
    core = core_pricing.price_from_yield(
        _core_bond(), SETTLEMENT, Decimal("0.071")
    )

    assert _json(response) == {
        "bond_id": "GEC-2030-30E",
        "settlement": "2025-06-16",
        "yield": format(core.yield_rate, "f"),
        "clean_price": format(core.clean_price, "f"),
        "accrued_interest": format(core.accrued_interest, "f"),
        "dirty_price": format(core.dirty_price, "f"),
        "day_count_used": "THIRTY_E_360",
        "compounding": 2,
    }


def test_yield_matches_core_exactly() -> None:
    """The solved yield is the core solver's Decimal, unchanged."""
    clean_price = "97.4701887461"
    request = YieldRequest.model_validate(
        {"bond": BOND_PAYLOAD, "settlement": SETTLEMENT, "clean_price": clean_price}
    )
    response = service.yield_from_price(request)
    core = core_yield.yield_from_price(
        _core_bond(), SETTLEMENT, Decimal(clean_price)
    )

    assert response.yield_rate == core
    assert _json(response)["yield"] == format(core, "f")
    assert _json(response)["clean_price"] == clean_price


def test_risk_matches_core_exactly() -> None:
    """Every risk figure equals the core result exactly."""
    request = RiskRequest.model_validate(
        {"bond": BOND_PAYLOAD, "settlement": SETTLEMENT, "yield": "0.071"}
    )
    response = service.bond_risk(request)
    core = core_risk.risk_measures(_core_bond(), SETTLEMENT, Decimal("0.071"))

    assert response.macaulay_duration == core.macaulay_duration
    assert response.modified_duration == core.modified_duration
    assert response.convexity == core.convexity
    assert response.dv01 == core.dv01
    assert response.yield_elasticity == core.yield_elasticity


def test_schedule_matches_core_exactly() -> None:
    """Schedule dates and amounts match ``generate_schedule`` flow by flow."""
    request = ScheduleRequest.model_validate(
        {"bond": BOND_PAYLOAD, "settlement": SETTLEMENT}
    )
    response = service.cash_flow_schedule(request)
    core = core_schedule.generate_schedule(_core_bond(), WeekendCalendar())

    assert len(response.cash_flows) == len(core)
    for flow, expected in zip(response.cash_flows, core, strict=True):
        assert flow.accrual_start == expected.accrual_start
        assert flow.accrual_end == expected.accrual_end
        assert flow.unadjusted_date == expected.accrual_end
        assert flow.payment_date == expected.payment_date
        assert flow.amount == expected.amount
        assert flow.adjusted is (expected.payment_date != expected.accrual_end)


def test_curve_points_and_tangent_match_core_exactly() -> None:
    """Each grid point and the tangent slope come straight from the core."""
    request = CurveRequest.model_validate(
        {"bond": BOND_PAYLOAD, "settlement": SETTLEMENT, "yield": "0.071"}
    )
    response = service.price_curve(request)

    assert len(response.points) == 41
    assert response.anchor.yield_rate == Decimal("0.071")
    for point in response.points:
        core = core_pricing.price_from_yield(
            _core_bond(), SETTLEMENT, point.yield_rate
        )
        assert point.price == core.clean_price

    compounding = core_pricing.compounding_frequency(_core_bond(), None)
    _, slope = core_pricing.dirty_price_and_derivative(
        _core_bond(), SETTLEMENT, Decimal("0.071"), compounding
    )
    assert response.tangent.slope == slope
    assert response.tangent.price_start == response.anchor.price + slope * (
        response.tangent.yield_start - response.anchor.yield_rate
    )
    assert response.tangent.price_end == response.anchor.price + slope * (
        response.tangent.yield_end - response.anchor.yield_rate
    )
    assert response.par_yield == Decimal("0.065")


def test_zero_coupon_curve_has_no_par_yield() -> None:
    """A zero-coupon bond has no coupon to call par."""
    request = CurveRequest.model_validate(
        {
            "bond": {
                **BOND_PAYLOAD,
                "bond_id": "ZERO",
                "coupon_rate": "0",
                "frequency": 0,
            },
            "settlement": SETTLEMENT,
            "yield": "0.07",
        }
    )
    assert service.price_curve(request).par_yield is None


def test_curve_grid_is_clamped_above_the_yield_floor() -> None:
    """No grid point may sit at or below -100%."""
    request = CurveRequest.model_validate(
        {
            "bond": BOND_PAYLOAD,
            "settlement": SETTLEMENT,
            "yield": "-0.999",
            "span": "0.01",
            "step": "0.002",
        }
    )
    response = service.price_curve(request)

    assert response.points
    assert all(point.yield_rate > Decimal("-1") for point in response.points)


def test_curve_grid_above_limit_is_rejected() -> None:
    """A grid wider than 500 points fails as a bad request."""
    request = CurveRequest.model_validate(
        {
            "bond": BOND_PAYLOAD,
            "settlement": SETTLEMENT,
            "yield": "0.071",
            "span": "1",
            "step": "0.001",
        }
    )
    with pytest.raises(ServiceError) as caught:
        service.price_curve(request)

    assert caught.value.code == "bad_request"
    assert caught.value.http_status == 400


def test_conventions_reflect_core_enums() -> None:
    """The convention catalogue cannot drift from the core enums."""
    response = service.list_conventions()

    assert {option.value for option in response.day_counts} == {
        member.value for member in DayCount
    }
    assert len(response.business_day_conventions) == 4
    assert [option.value for option in response.frequencies] == [0, 1, 2, 4, 12]
    assert set(response.instrument_defaults) == {
        "indian_ncd",
        "g_sec",
        "t_bill",
        "zero_coupon",
    }


def test_frequency_literal_matches_the_core_annotation() -> None:
    """The mirrored frequency literal is exactly the core's Literal."""
    from bondengine.dto import Frequency

    assert set(typing.get_args(Frequency)) == set(
        typing.get_args(Bond.model_fields["frequency"].annotation)
    )


@pytest.mark.parametrize("value", [7, 7.25, True, Decimal("0.07")])
def test_request_decimals_must_be_strings(value: object) -> None:
    """JSON numbers, booleans and Decimal objects are all rejected on input."""
    with pytest.raises(ValidationError):
        PriceRequest.model_validate(
            {"bond": BOND_PAYLOAD, "settlement": SETTLEMENT, "yield": value}
        )


@pytest.mark.parametrize(
    "value",
    ["NaN", "sNaN", "Infinity", "-Infinity", "", "   ", "1" + "0" * 60],
)
def test_request_decimals_must_be_finite_and_bounded(value: str) -> None:
    """Non-finite, empty and over-long decimal text is rejected."""
    with pytest.raises(ValidationError):
        PriceRequest.model_validate(
            {"bond": BOND_PAYLOAD, "settlement": SETTLEMENT, "yield": value}
        )


@pytest.mark.parametrize(
    "bond_id",
    ["", "bad/id", "with space ok", "x" * 65, "semi;colon", "quote\"mark"],
)
def test_bond_id_pattern_is_enforced(bond_id: str) -> None:
    """Bond ids must match the public pattern; only allowed characters pass."""
    payload = {**BOND_PAYLOAD, "bond_id": bond_id}
    allowed = bond_id and len(bond_id) <= 64 and ";" not in bond_id and '"' not in bond_id
    if allowed:
        assert BondRequest.model_validate(payload).bond_id == bond_id
    else:
        with pytest.raises(ValidationError):
            BondRequest.model_validate(payload)


def test_unknown_fields_are_rejected() -> None:
    """A typo in a request field fails instead of being ignored."""
    with pytest.raises(ValidationError):
        PriceRequest.model_validate(
            {
                "bond": BOND_PAYLOAD,
                "settlement": SETTLEMENT,
                "yield": "0.07",
                "discount_rate": "0.07",
            }
        )


def test_settlement_outside_bond_life_is_mapped() -> None:
    """Settlement before issue maps to the settlement error code."""
    request = PriceRequest.model_validate(
        {
            "bond": {**BOND_PAYLOAD, "issue_date": "2026-01-15"},
            "settlement": SETTLEMENT,
            "yield": "0.07",
        }
    )
    with pytest.raises(ServiceError) as caught:
        service.price_bond(request)

    assert caught.value.code == "settlement_out_of_range"
    assert caught.value.http_status == 422


def test_yield_at_maturity_is_mapped_to_no_convergence() -> None:
    """The core refuses a yield at maturity; the service reports it as 400."""
    request = YieldRequest.model_validate(
        {
            "bond": BOND_PAYLOAD,
            "settlement": "2030-07-15",
            "clean_price": "100",
        }
    )
    with pytest.raises(ServiceError) as caught:
        service.yield_from_price(request)

    assert caught.value.code == "no_convergence"
    assert caught.value.http_status == 400


def test_invalid_term_sheet_is_mapped_with_a_field() -> None:
    """A cross-field domain failure keeps a dotted field path."""
    request = PriceRequest.model_validate(
        {
            "bond": {
                **BOND_PAYLOAD,
                "issue_date": "2031-01-15",
                "maturity_date": "2030-01-15",
            },
            "settlement": SETTLEMENT,
            "yield": "0.07",
        }
    )
    with pytest.raises(ServiceError) as caught:
        service.price_bond(request)

    assert caught.value.code == "invalid_term_sheet"
    assert caught.value.http_status == 422
    assert caught.value.field == "bond"


@pytest.mark.parametrize(
    ("exception", "code", "status"),
    [
        (SettlementOutOfRangeError("outside"), "settlement_out_of_range", 422),
        (UnsupportedConventionError("nope"), "unsupported_convention", 422),
        (NoConvergenceError("nope"), "no_convergence", 400),
    ],
)
def test_exception_mapping_table(
    exception: Exception,
    code: str,
    status: int,
) -> None:
    """Every typed core exception maps to its documented code and status."""
    mapped = service_error_from_exception(exception)

    assert (mapped.code, mapped.http_status) == (code, status)
    assert mapped.envelope()["error"]["code"] == code


def test_unexpected_errors_never_leak_details() -> None:
    """A programming error becomes a generic 500 without the raw message."""
    mapped = service_error_from_exception(RuntimeError("secret internal detail"))

    assert mapped.code == "internal_error"
    assert mapped.http_status == 500
    assert "secret" not in mapped.message
    assert mapped.envelope() == {
        "error": {
            "code": "internal_error",
            "message": "Unexpected server error.",
            "field": None,
        }
    }


def test_error_detail_model_shape() -> None:
    """The canonical error envelope has exactly three keys."""
    detail = ErrorDetail(code="bad_request", message="Bad.", field=None)

    assert detail.model_dump(mode="json") == {
        "code": "bad_request",
        "message": "Bad.",
        "field": None,
    }


def test_schedule_cache_on_and_off_are_identical() -> None:
    """Memoization cannot change the schedule."""
    request = ScheduleRequest.model_validate(
        {"bond": BOND_PAYLOAD, "settlement": SETTLEMENT}
    )
    service.clear_schedule_cache()
    cached = service.cash_flow_schedule(request, use_cache=True)
    uncached = service.cash_flow_schedule(request, use_cache=False)
    again = service.cash_flow_schedule(request, use_cache=True)

    assert _json(cached) == _json(uncached) == _json(again)


def test_batch_row_limit_is_enforced() -> None:
    """More rows than the cap raises ``batch_too_large`` with 413."""
    rows = [{"bond": BOND_PAYLOAD, "yield": "0.07"} for _ in range(3)]
    with pytest.raises(ServiceError) as caught:
        service.price_batch(rows, settlement=SETTLEMENT, max_rows=2)

    assert caught.value.code == "batch_too_large"
    assert caught.value.http_status == 413


def test_batch_byte_limit_is_enforced() -> None:
    """A payload over 1 MB raises ``batch_too_large`` before parsing."""
    oversized = b"bond_id\n" + b"x" * (service.MAX_BATCH_BYTES + 1)
    with pytest.raises(ServiceError) as caught:
        service.price_batch(oversized, settlement=SETTLEMENT)

    assert caught.value.code == "batch_too_large"


def test_batch_mixed_rows_are_isolated_and_deterministic() -> None:
    """Bad rows are reported; good rows price in input order on every run."""
    rows: list[dict] = []
    for index in range(30):
        rows.append({"bond": {**BOND_PAYLOAD, "bond_id": f"OK-{index:03d}"}, "yield": "0.071"})
    rows.insert(
        4,
        {
            "bond": {**BOND_PAYLOAD, "bond_id": "BAD-COUPON", "coupon_rate": "1.5"},
            "yield": "0.07",
        },
    )
    rows.insert(9, {"bond": BOND_PAYLOAD, "yield": "not-a-number"})
    rows.append(
        {
            "bond": {
                **BOND_PAYLOAD,
                "bond_id": "BAD-DATE",
                "maturity_date": "2019-01-15",
            },
            "yield": "0.07",
        }
    )

    first = service.price_batch(rows, settlement=SETTLEMENT)
    second = service.price_batch(rows, settlement=SETTLEMENT)

    assert [_json(row) for row in first.rows] == [_json(row) for row in second.rows]
    assert first.totals.rows == 33
    assert first.totals.ok == 30
    assert first.totals.errors == 3
    assert [row.bond_id for row in first.rows if row.ok] == [
        f"OK-{index:03d}" for index in range(30)
    ]
    failed = [row for row in first.rows if not row.ok]
    assert [row.index for row in failed] == [5, 10, 33]
    assert all(row.error is not None for row in failed)
    assert failed[0].bond_id == "BAD-COUPON"


def test_batch_csv_matches_json_rows() -> None:
    """The CSV path produces the same priced rows as the JSON path."""
    csv_text = (
        "bond_id,coupon_rate,frequency,issue_date,maturity_date,day_count,yield_rate\n"
        "GEC-2030-30E,0.065,2,2020-07-15,2030-07-15,THIRTY_E_360,0.071\n"
    )
    from_csv = service.price_batch(csv_text.encode("utf-8"), settlement=SETTLEMENT)
    from_json = service.price_batch(
        [BatchItem.model_validate({"bond": BOND_PAYLOAD, "yield": "0.071"})],
        settlement=SETTLEMENT,
    )

    assert _json(from_csv.rows[0].result) == _json(from_json.rows[0].result)


def test_batch_csv_rejects_unknown_columns() -> None:
    """An unexpected CSV column is a file-level bad request."""
    with pytest.raises(ServiceError) as caught:
        service.price_batch(b"bond_id,mystery\nX,1\n", settlement=SETTLEMENT)

    assert caught.value.code == "bad_request"
    assert "mystery" in caught.value.message


def test_batch_requires_a_settlement_date() -> None:
    """Without a request or column settlement, the batch cannot be priced."""
    with pytest.raises(ServiceError) as caught:
        service.price_batch([{"bond": BOND_PAYLOAD, "yield": "0.07"}])

    assert caught.value.code == "bad_request"
    assert "settlement" in caught.value.message


def test_batch_rejects_mixed_settlements() -> None:
    """Rows in one batch must share a settlement date."""
    rows = [
        BatchItem.model_validate(
            {"bond": BOND_PAYLOAD, "yield": "0.07", "settlement": "2025-06-16"}
        ),
        BatchItem.model_validate(
            {"bond": BOND_PAYLOAD, "yield": "0.07", "settlement": "2025-06-17"}
        ),
    ]
    with pytest.raises(ServiceError) as caught:
        service.price_batch(rows)

    assert caught.value.code == "bad_request"


def test_batch_settlement_column_is_honoured() -> None:
    """A settlement column supplies the date when the request does not."""
    csv_text = (
        "bond_id,coupon_rate,frequency,issue_date,maturity_date,day_count,yield_rate,settlement\n"
        "GEC-2030-30E,0.065,2,2020-07-15,2030-07-15,THIRTY_E_360,0.071,2025-06-16\n"
    )
    response = service.price_batch(csv_text.encode("utf-8"))

    assert response.rows[0].ok
    assert response.rows[0].result.settlement == SETTLEMENT


SAMPLE_PORTFOLIO = Path(__file__).resolve().parents[1] / "data" / "sample_portfolio.csv"


def test_batch_default_limits_are_raised() -> None:
    """The defaults match the portfolio-review contract."""
    assert service.DEFAULT_MAX_BATCH == 5000
    assert service.MAX_BATCH_BYTES == 5_242_880


def test_batch_row_limit_reads_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """``BONDENGINE_MAX_BATCH`` still overrides the row cap."""
    monkeypatch.setenv("BONDENGINE_MAX_BATCH", "2")
    rows = [{"bond": BOND_PAYLOAD, "yield": "0.071"} for _ in range(3)]

    with pytest.raises(ServiceError) as caught:
        service.price_batch(rows, settlement=SETTLEMENT)

    assert caught.value.code == "batch_too_large"


def test_batch_byte_limit_reads_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """``BONDENGINE_MAX_BATCH_BYTES`` still overrides the upload cap."""
    monkeypatch.setenv("BONDENGINE_MAX_BATCH_BYTES", "16")
    payload = b"bond_id,coupon_rate,frequency,issue_date,maturity_date,day_count,yield_rate\n"

    with pytest.raises(ServiceError) as caught:
        service.price_batch(payload, settlement=SETTLEMENT)

    assert caught.value.code == "batch_too_large"


def test_batch_include_risk_matches_core_exactly() -> None:
    """Risk metrics are the core values, unchanged."""
    response = service.price_batch(
        [{"bond": BOND_PAYLOAD, "yield": "0.071"}],
        settlement=SETTLEMENT,
        include_risk=True,
    )
    row = response.rows[0].result
    expected = core_risk.risk_measures(_core_bond(), SETTLEMENT, Decimal("0.071"))

    assert row is not None
    assert row.modified_duration == expected.modified_duration
    assert row.convexity == expected.convexity
    assert row.dv01 == expected.dv01


def test_batch_without_risk_leaves_metrics_null() -> None:
    """Risk is opt-in."""
    response = service.price_batch(
        [{"bond": BOND_PAYLOAD, "yield": "0.071"}],
        settlement=SETTLEMENT,
    )
    row = response.rows[0].result

    assert row is not None
    assert row.modified_duration is None
    assert row.convexity is None
    assert row.dv01 is None


def test_batch_row_carries_the_full_term_sheet() -> None:
    """Rows are self-sufficient for a later curve request."""
    response = service.price_batch(
        [{"bond": BOND_PAYLOAD, "yield": "0.071"}],
        settlement=SETTLEMENT,
    )
    row = response.rows[0].result

    assert row is not None
    assert row.issue_date == date(2020, 7, 15)
    assert row.maturity_date == date(2030, 7, 15)
    assert row.frequency == 2
    assert row.face == Decimal("100")
    assert row.redemption == Decimal("100")
    assert row.day_count is DayCount.THIRTY_E_360
    assert row.settlement == SETTLEMENT


def test_batch_summary_matches_decimal_arithmetic() -> None:
    """Min, max, average and the price buckets are exact Decimal values."""
    response = service.price_batch(
        [
            {"bond": {**BOND_PAYLOAD, "bond_id": "A"}, "yield": "0.071"},
            {"bond": {**BOND_PAYLOAD, "bond_id": "B"}, "yield": "0.080"},
        ],
        settlement=SETTLEMENT,
    )
    totals = response.totals
    prices = [row.result.clean_price for row in response.rows if row.result is not None]

    assert totals.ok == 2
    assert totals.min_clean_price == min(prices)
    assert totals.max_clean_price == max(prices)
    assert abs(totals.avg_clean_price - sum(prices) / Decimal(2)) <= Decimal("1e-25")
    assert totals.avg_yield == (Decimal("0.071") + Decimal("0.080")) / Decimal(2)
    assert totals.discount_count + totals.par_count + totals.premium_count == 2


def test_batch_summary_is_null_when_every_row_fails() -> None:
    """An all-failure batch reports null price statistics and zero buckets."""
    response = service.price_batch(
        [
            {
                "bond": {**BOND_PAYLOAD, "coupon_rate": "1.5"},
                "yield": "0.071",
            }
        ],
        settlement=SETTLEMENT,
    )

    assert response.totals.ok == 0
    assert response.totals.min_clean_price is None
    assert response.totals.max_clean_price is None
    assert response.totals.avg_clean_price is None
    assert response.totals.avg_yield is None
    assert response.totals.discount_count == 0
    assert response.totals.par_count == 0
    assert response.totals.premium_count == 0


def test_batch_fast_mode_uses_the_float_path() -> None:
    """The fast mode stays close to exact but is a different computation."""
    exact = service.price_batch(
        [{"bond": BOND_PAYLOAD, "yield": "0.071"}],
        settlement=SETTLEMENT,
        exact=True,
    )
    fast = service.price_batch(
        [{"bond": BOND_PAYLOAD, "yield": "0.071"}],
        settlement=SETTLEMENT,
        exact=False,
    )
    exact_price = exact.rows[0].result.clean_price
    fast_price = fast.rows[0].result.clean_price

    assert abs(exact_price - fast_price) < Decimal("1e-6")
    assert exact_price != fast_price


def test_sample_portfolio_loads_and_isolates_two_bad_rows() -> None:
    """The bundled portfolio prices 20 bonds and reports two malformed rows."""
    response = service.price_batch(
        SAMPLE_PORTFOLIO.read_bytes(),
        settlement=SETTLEMENT,
        include_risk=True,
    )

    assert response.totals.rows == 22
    assert response.totals.ok == 20
    assert response.totals.errors == 2
    assert [row.bond_id for row in response.rows if not row.ok] == [
        "BAD-COUPON-RANGE",
        "BAD-DATE-ORDER",
    ]
    assert all(
        row.result.dv01 is not None for row in response.rows if row.ok
    )
    assert response.totals.discount_count > 0
    assert response.totals.premium_count > 0
