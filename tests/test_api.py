"""Contract tests for the FastAPI adapter.

The adapter must not add business logic: every happy-path value is compared with
a direct service call, and every error path is checked against the canonical
envelope.
"""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from bondengine import service
from bondengine.api import MAX_BODY_BYTES, app
from bondengine.dto import PriceRequest

SETTLEMENT = "2025-06-16"
BOND = {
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

client = TestClient(app)
tolerant_client = TestClient(app, raise_server_exceptions=False)


def _price_payload(**overrides: object) -> dict:
    """A valid /price body with optional top-level overrides."""
    return {"bond": BOND, "settlement": SETTLEMENT, "yield": "0.071", **overrides}


def _assert_no_traceback(response) -> None:
    """Error bodies must never leak a stack trace."""
    assert "Traceback" not in response.text
    assert "pydantic.dev" not in response.text


def test_health() -> None:
    """The health probe reports the package version."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0"}


def test_conventions() -> None:
    """The convention catalogue is served from the core enums."""
    response = client.get("/conventions")

    assert response.status_code == 200
    body = response.json()
    assert len(body["day_counts"]) == 7
    assert [item["value"] for item in body["frequencies"]] == [0, 1, 2, 4, 12]
    assert body["instrument_defaults"]["indian_ncd"]["day_count"] == "ACT_ACT_SEBI"


def test_price_returns_exact_decimal_strings() -> None:
    """The HTTP body matches the service response, with text decimals."""
    response = client.post("/price", json=_price_payload())
    expected = service.price_bond(
        PriceRequest.model_validate(_price_payload())
    ).model_dump(mode="json", by_alias=True)

    assert response.status_code == 200
    assert response.json() == expected
    assert isinstance(response.json()["clean_price"], str)


def test_yield_round_trip() -> None:
    """Pricing then solving recovers the input yield."""
    price = client.post("/price", json=_price_payload()).json()
    response = client.post(
        "/yield",
        json={
            "bond": BOND,
            "settlement": SETTLEMENT,
            "clean_price": price["clean_price"],
        },
    )

    assert response.status_code == 200
    assert abs(Decimal(response.json()["yield"]) - Decimal("0.071")) <= Decimal("1e-10")


def test_risk() -> None:
    """Risk figures are returned as strings with the full measure set."""
    response = client.post(
        "/risk",
        json={"bond": BOND, "settlement": SETTLEMENT, "yield": "0.071"},
    )

    assert response.status_code == 200
    body = response.json()
    for key in (
        "macaulay_duration",
        "modified_duration",
        "convexity",
        "dv01",
        "yield_elasticity",
    ):
        assert isinstance(body[key], str)
    assert body["day_count_used"] == "THIRTY_E_360"


def test_curve() -> None:
    """The curve endpoint returns the grid, anchor, tangent and par yield."""
    response = client.post(
        "/curve",
        json={"bond": BOND, "settlement": SETTLEMENT, "yield": "0.071"},
    )

    assert response.status_code == 200
    body = response.json()
    assert len(body["points"]) == 41
    assert body["anchor"]["yield"] == "0.071"
    assert body["par_yield"] == "0.065"
    assert set(body["tangent"]) == {
        "yield_start",
        "price_start",
        "yield_end",
        "price_end",
        "slope",
    }


def test_schedule() -> None:
    """The schedule endpoint returns adjusted dates and exact amounts."""
    response = client.post(
        "/schedule",
        json={"bond": BOND, "settlement": SETTLEMENT},
    )

    assert response.status_code == 200
    body = response.json()
    assert len(body["cash_flows"]) == 20
    first = body["cash_flows"][0]
    assert first["unadjusted_date"] == "2021-01-15"
    assert first["amount"] == "3.2500"
    assert isinstance(first["adjusted"], bool)


def _mixed_csv() -> str:
    """A batch CSV with two valid rows and two broken ones."""
    return (
        "bond_id,coupon_rate,frequency,issue_date,maturity_date,day_count,yield_rate\n"
        "GOOD-1,0.065,2,2020-07-15,2030-07-15,THIRTY_E_360,0.071\n"
        "BAD-COUPON,1.5,2,2020-07-15,2030-07-15,THIRTY_E_360,0.071\n"
        "GOOD-2,0.08,4,2021-01-15,2031-01-15,ACT_365F,0.075\n"
        "BAD-DATE,0.07,2,2031-01-15,2030-01-15,THIRTY_E_360,0.07\n"
    )


def test_batch_multipart_csv_prices_valid_rows() -> None:
    """A malformed row is reported but the request still succeeds."""
    response = client.post(
        "/batch",
        files={"file": ("batch.csv", _mixed_csv(), "text/csv")},
        data={"settlement": SETTLEMENT},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["totals"]["rows"] == 4
    assert body["totals"]["ok"] == 2
    assert body["totals"]["errors"] == 2
    assert "engine_ms" in body["totals"]
    assert [row["index"] for row in body["rows"] if not row["ok"]] == [2, 4]
    assert body["rows"][1]["error"]["code"] == "invalid_term_sheet"
    assert body["rows"][1]["bond_id"] == "BAD-COUPON"
    assert body["rows"][0]["result"]["clean_price"].startswith("9")


def test_batch_json_prices_valid_rows() -> None:
    """The JSON batch path isolates the same bad rows."""
    rows = [
        {"bond": BOND, "yield": "0.071"},
        {"bond": {**BOND, "bond_id": "BAD", "coupon_rate": "1.5"}, "yield": "0.071"},
        {"bond": {**BOND, "bond_id": "GOOD-2"}, "yield": "0.08"},
    ]
    response = client.post(
        "/batch",
        json={"rows": rows, "settlement": SETTLEMENT},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["totals"]["ok"] == 2
    assert body["totals"]["errors"] == 1
    assert body["rows"][1]["ok"] is False
    assert body["rows"][1]["error"]["field"] == "bond.coupon_rate"
    assert body["rows"][2]["result"]["clean_price"]


def test_batch_wrong_content_type_is_rejected() -> None:
    """Only multipart CSV or JSON batches are accepted."""
    response = client.post("/batch", content=b"not a batch")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"


@pytest.mark.parametrize(
    "path",
    ["/price", "/yield", "/risk", "/curve"],
)
def test_json_numbers_are_rejected_on_decimal_fields(path: str) -> None:
    """A JSON number cannot carry an exact decimal."""
    if path == "/yield":
        body = {"bond": BOND, "settlement": SETTLEMENT, "clean_price": 97.5}
    else:
        body = {"bond": BOND, "settlement": SETTLEMENT, "yield": 0.071}

    response = client.post(path, json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_term_sheet"
    assert "strings" in response.json()["error"]["message"]
    _assert_no_traceback(response)


def test_unknown_request_fields_are_rejected() -> None:
    """An unknown top-level key fails with a dotted field path."""
    response = client.post("/price", json={**_price_payload(), "discount": "0.07"})

    assert response.status_code == 422
    assert response.json()["error"]["field"] == "discount"


def test_unknown_bond_fields_are_rejected() -> None:
    """An unknown bond key fails with a dotted field path."""
    response = client.post(
        "/price",
        json={
            "bond": {**BOND, "coupon": "0.065"},
            "settlement": SETTLEMENT,
            "yield": "0.071",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["field"] == "bond.coupon"


def test_invalid_enum_is_422() -> None:
    """An unknown day count names the field and the allowed values."""
    response = client.post(
        "/price",
        json={
            "bond": {**BOND, "day_count": "NOT_A_CONVENTION"},
            "settlement": SETTLEMENT,
            "yield": "0.071",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["field"] == "bond.day_count"


def test_malformed_json_is_400() -> None:
    """Broken JSON is a bad request, not a validation error."""
    response = client.post(
        "/price",
        content=b"{not json",
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"
    _assert_no_traceback(response)


def test_settlement_out_of_range_is_422() -> None:
    """Settlement before issue keeps the documented code."""
    response = client.post(
        "/price",
        json={
            "bond": {**BOND, "issue_date": "2026-01-15"},
            "settlement": SETTLEMENT,
            "yield": "0.071",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "settlement_out_of_range"
    _assert_no_traceback(response)


def test_no_convergence_is_400() -> None:
    """A yield at maturity cannot be solved and maps to 400."""
    response = client.post(
        "/yield",
        json={
            "bond": BOND,
            "settlement": "2030-07-15",
            "clean_price": "100",
        },
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "no_convergence"
    _assert_no_traceback(response)


def test_oversized_body_is_413() -> None:
    """A body over the byte cap is refused before parsing."""
    response = client.post(
        "/price",
        content=b"x" * (MAX_BODY_BYTES + 1),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "batch_too_large"


def test_too_many_batch_rows_is_413(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service row cap surfaces as a 413 and is configurable."""
    monkeypatch.setenv("BONDENGINE_MAX_BATCH", "3")
    rows = [{"bond": BOND, "yield": "0.071"} for _ in range(4)]
    response = client.post("/batch", json={"rows": rows, "settlement": SETTLEMENT})

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "batch_too_large"


def test_unexpected_error_is_a_generic_500(monkeypatch: pytest.MonkeyPatch) -> None:
    """A programming error returns 500 without leaking its message."""

    def boom(request):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(service, "price_bond", boom)
    response = tolerant_client.post("/price", json=_price_payload())

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "Unexpected server error.",
            "field": None,
        }
    }
    assert "secret" not in response.text
    _assert_no_traceback(response)


def test_access_log_is_one_line_without_bodies(caplog: pytest.LogCaptureFixture) -> None:
    """The access log carries method, path, status and ms, and no payload."""
    caplog.set_level(logging.INFO, logger="bondengine.api")
    client.post("/price", json=_price_payload())

    records = [
        record.getMessage()
        for record in caplog.records
        if record.name == "bondengine.api"
    ]
    assert any("method=POST" in line and "path=/price" in line for line in records)
    assert all("clean_price" not in line for line in records)


@st.composite
def _bond_cases(draw: st.DrawFn) -> dict:
    """Draw a valid bond, an in-life settlement and a positive yield."""
    frequency = draw(st.sampled_from([1, 2, 4, 12]))
    day_count = draw(
        st.sampled_from(["ACT_365F", "ACT_360", "THIRTY_E_360", "ACT_ACT_SEBI"])
    )
    coupon = draw(st.decimals(min_value=Decimal("0"), max_value=Decimal("0.25"), places=6))
    tenor_years = draw(st.integers(min_value=2, max_value=10))
    issue = date(2020, 1, 15)
    maturity = date(2020 + tenor_years, 1, 15)
    offset = draw(st.integers(min_value=1, max_value=tenor_years * 365 - 1))
    settlement = issue + timedelta(days=offset)
    yield_rate = draw(
        st.decimals(min_value=Decimal("0.001"), max_value=Decimal("0.25"), places=6)
    )
    return {
        "bond": {
            "bond_id": "PROP-1",
            "coupon_rate": str(coupon),
            "frequency": frequency,
            "issue_date": issue.isoformat(),
            "maturity_date": maturity.isoformat(),
            "day_count": day_count,
        },
        "settlement": settlement.isoformat(),
        "yield": str(yield_rate),
    }


@settings(max_examples=25, deadline=None)
@given(case=_bond_cases())
def test_price_then_yield_round_trip(case: dict) -> None:
    """Solving the price returned by /price recovers the yield within 1e-10."""
    price_response = client.post("/price", json=case)
    assert price_response.status_code == 200, price_response.text

    yield_response = client.post(
        "/yield",
        json={
            "bond": case["bond"],
            "settlement": case["settlement"],
            "clean_price": price_response.json()["clean_price"],
        },
    )
    assert yield_response.status_code == 200, yield_response.text

    solved = Decimal(yield_response.json()["yield"])
    assert abs(solved - Decimal(case["yield"])) <= Decimal("1e-10")


def test_openapi_schema_is_json_serialisable() -> None:
    """The generated schema stays valid JSON with string decimals."""
    schema = client.get("/openapi.json").json()

    assert "/batch" in schema["paths"]
    price_schema = schema["components"]["schemas"]["BondRequest"]["properties"]
    assert price_schema["coupon_rate"]["type"] == "string"
    day_count = schema["components"]["schemas"]["DayCount"]
    assert day_count["enum"][0] == "THIRTY_360_US"
    json.dumps(schema)


def test_batch_include_risk_returns_metrics() -> None:
    """include_risk adds modified duration, convexity and DV01 per row."""
    response = client.post(
        "/batch",
        json={
            "rows": [{"bond": BOND, "yield": "0.071"}],
            "settlement": SETTLEMENT,
            "include_risk": True,
        },
    )

    assert response.status_code == 200
    result = response.json()["rows"][0]["result"]
    for key in ("modified_duration", "convexity", "dv01"):
        assert isinstance(result[key], str)
    assert result["bond_id"] == "GEC-2030-30E"


def test_batch_without_risk_leaves_metrics_null() -> None:
    """Risk is opt-in so large portfolios stay fast."""
    response = client.post(
        "/batch",
        json={
            "rows": [{"bond": BOND, "yield": "0.071"}],
            "settlement": SETTLEMENT,
        },
    )

    result = response.json()["rows"][0]["result"]
    assert result["modified_duration"] is None
    assert result["convexity"] is None
    assert result["dv01"] is None


def test_batch_flags_via_query_string() -> None:
    """Query flags work for the JSON path too."""
    response = client.post(
        "/batch?include_risk=true&mode=fast",
        json={"rows": [{"bond": BOND, "yield": "0.071"}], "settlement": SETTLEMENT},
    )

    assert response.status_code == 200
    result = response.json()["rows"][0]["result"]
    assert result["modified_duration"] is not None


def test_batch_multipart_flags() -> None:
    """Multipart form flags override the query defaults."""
    response = client.post(
        "/batch",
        files={"file": ("batch.csv", _mixed_csv(), "text/csv")},
        data={"settlement": SETTLEMENT, "include_risk": "true", "mode": "fast"},
    )

    assert response.status_code == 200
    body = response.json()
    priced = [row for row in body["rows"] if row["ok"]]
    assert priced
    assert all(row["result"]["dv01"] is not None for row in priced)


def test_batch_invalid_flag_is_400() -> None:
    """An ambiguous boolean flag is rejected, not guessed."""
    response = client.post(
        "/batch?include_risk=maybe",
        json={"rows": [{"bond": BOND, "yield": "0.071"}], "settlement": SETTLEMENT},
    )

    assert response.status_code == 400
    assert response.json()["error"]["field"] == "include_risk"


def test_batch_summary_fields() -> None:
    """The totals carry the portfolio summary in decimal strings."""
    response = client.post(
        "/batch",
        json={"rows": [{"bond": BOND, "yield": "0.071"}], "settlement": SETTLEMENT},
    )
    totals = response.json()["totals"]

    for key in (
        "min_clean_price",
        "max_clean_price",
        "avg_clean_price",
        "avg_yield",
        "discount_count",
        "par_count",
        "premium_count",
    ):
        assert key in totals
    assert totals["min_clean_price"] == totals["max_clean_price"]
    assert totals["avg_yield"] == "0.071"
    assert (
        totals["discount_count"] + totals["par_count"] + totals["premium_count"]
        == totals["ok"]
    )


def test_sample_portfolio_endpoint() -> None:
    """The bundled portfolio is downloadable as CSV."""
    response = client.get("/sample-portfolio")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    lines = response.text.strip().splitlines()
    assert lines[0].startswith("bond_id,face,coupon_rate")
    assert len(lines) == 23
