"""Golden-fixture parity tests against QuantLib-derived and hand references."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from bondengine.models import Bond
from bondengine.pricing import price_from_yield
from bondengine.risk import risk_measures

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "golden.json"
PAYLOAD = json.loads(FIXTURE.read_text(encoding="utf-8"))
CASES = PAYLOAD["cases"]
CASE_IDS = [case["case_id"] for case in CASES]


def _tolerance(case: dict[str, object]) -> Decimal:
    """QuantLib floats allow a looser tolerance than exact hand references."""
    return Decimal("1e-8") if case["source"] == "quantlib-cashflows" else Decimal("1e-18")


def _assert_close(actual: Decimal, expected: str, tolerance: Decimal, label: str) -> None:
    difference = abs(actual - Decimal(expected))
    assert difference <= tolerance, f"{label}: {actual} vs {expected} (diff {difference})"


def test_fixture_metadata_and_coverage() -> None:
    """The fixture has the required size, conventions, stubs and EOM cases."""
    assert PAYLOAD["case_count"] == len(CASES) >= 40
    assert PAYLOAD["quantlib_version"] == "1.44"
    assert {case["bond"]["day_count"] for case in CASES} == {
        "THIRTY_360_US",
        "THIRTY_E_360",
        "ACT_360",
        "ACT_365F",
        "ACT_ACT_ICMA",
        "ACT_ACT_ISDA",
        "ACT_ACT_SEBI",
    }
    assert {case["source"] for case in CASES} == {"quantlib-cashflows", "hand"}
    assert any(case["bond"]["first_coupon_date"] is not None for case in CASES)
    assert any(case["bond"]["end_of_month"] for case in CASES)


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_golden_parity(case: dict[str, object]) -> None:
    """Engine prices and risk measures match the independent fixture."""
    bond = Bond(**case["bond"])
    settlement = date.fromisoformat(str(case["settlement"]))
    yield_rate = Decimal(str(case["yield"]))
    compounding = int(case["compounding"])
    tolerance = _tolerance(case)

    price = price_from_yield(
        bond,
        settlement,
        yield_rate,
        compounding=compounding,
    )
    risk = risk_measures(bond, settlement, yield_rate)

    _assert_close(price.clean_price, str(case["clean_price"]), tolerance, "clean")
    _assert_close(price.dirty_price, str(case["dirty_price"]), tolerance, "dirty")
    _assert_close(
        price.accrued_interest,
        str(case["accrued_interest"]),
        tolerance,
        "accrued",
    )
    _assert_close(
        risk.macaulay_duration,
        str(case["macaulay_duration"]),
        tolerance,
        "macaulay",
    )
    _assert_close(
        risk.modified_duration,
        str(case["modified_duration"]),
        tolerance,
        "modified",
    )
    _assert_close(risk.convexity, str(case["convexity"]), tolerance, "convexity")
    _assert_close(risk.dv01, str(case["dv01"]), tolerance, "dv01")
    _assert_close(
        risk.yield_elasticity,
        str(case["yield_elasticity"]),
        tolerance,
        "elasticity",
    )
