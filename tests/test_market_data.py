"""Behavior tests for CSV/JSON market-data loaders."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from bondengine.errors import InvalidTermSheetError
from bondengine.market_data import load_bonds, load_demand, load_quotes
from bondengine.models import DayCount

DATA_DIR = Path(__file__).resolve().parents[1] / "data"

BOND_HEADER = (
    "bond_id,coupon_rate,frequency,issue_date,maturity_date,day_count\n"
)


def test_load_sample_bonds_covers_required_variety() -> None:
    """The sample file has at least 12 bonds across frequencies and conventions."""
    bonds = load_bonds(DATA_DIR / "sample_bonds.csv")

    assert len(bonds) >= 12
    assert len({bond.bond_id for bond in bonds}) == len(bonds)
    assert {bond.frequency for bond in bonds} >= {0, 1, 2, 4, 12}
    assert DayCount.ACT_ACT_SEBI in {bond.day_count for bond in bonds}
    assert DayCount.THIRTY_E_360 in {bond.day_count for bond in bonds}
    assert DayCount.ACT_365F in {bond.day_count for bond in bonds}
    assert DayCount.THIRTY_360_US in {bond.day_count for bond in bonds}
    assert any(bond.first_coupon_date is not None for bond in bonds)
    assert any(bond.end_of_month for bond in bonds)


def test_load_sample_quotes_includes_yield_and_clean_price_rows() -> None:
    """Sample quotes exercise both direct yields and clean-price solving."""
    bonds = load_bonds(DATA_DIR / "sample_bonds.csv")
    quotes = load_quotes(DATA_DIR / "sample_quotes.csv")
    bond_ids = {bond.bond_id for bond in bonds}

    assert quotes
    assert all(quote.bond_id in bond_ids for quote in quotes)
    assert any(quote.yield_rate is not None for quote in quotes)
    assert any(quote.clean_price is not None for quote in quotes)
    assert any(
        quote.clean_price is not None and quote.yield_rate is None for quote in quotes
    )


def test_load_sample_demand() -> None:
    """The demand file contains positive price/quantity observations."""
    observations = load_demand(DATA_DIR / "sample_demand.csv")

    assert len(observations) >= 8
    assert all(price > 0 and quantity > 0 for price, quantity in observations)


def test_csv_bond_loader_rejects_missing_required_column(tmp_path: Path) -> None:
    """A missing required column is a typed input error."""
    path = tmp_path / "bonds.csv"
    path.write_text(
        "bond_id,coupon_rate,frequency,issue_date,maturity_date\n"
        "B1,0.08,2,2025-01-01,2030-01-01\n",
        encoding="utf-8",
    )

    with pytest.raises(InvalidTermSheetError, match="day_count"):
        load_bonds(path)


def test_csv_bond_loader_rejects_invalid_dates(tmp_path: Path) -> None:
    """Bad term sheets are rejected with row context."""
    path = tmp_path / "bonds.csv"
    path.write_text(
        BOND_HEADER + "B1,0.08,2,2030-01-01,2025-01-01,ACT_ACT_SEBI\n",
        encoding="utf-8",
    )

    with pytest.raises(InvalidTermSheetError, match="row 1"):
        load_bonds(path)


def test_json_bond_loader_preserves_decimal_values(tmp_path: Path) -> None:
    """JSON floats are parsed directly into Decimal, not binary floats."""
    path = tmp_path / "bonds.json"
    path.write_text(
        json.dumps(
            [
                {
                    "bond_id": "JSON-1",
                    "coupon_rate": 0.0825,
                    "frequency": 2,
                    "issue_date": "2025-01-01",
                    "maturity_date": "2030-01-01",
                    "day_count": "ACT_ACT_SEBI",
                }
            ]
        ),
        encoding="utf-8",
    )

    bonds = load_bonds(path)

    assert len(bonds) == 1
    assert bonds[0].coupon_rate == Decimal("0.0825")
    assert bonds[0].day_count is DayCount.ACT_ACT_SEBI


def test_json_quote_loader_preserves_clean_price(tmp_path: Path) -> None:
    """JSON quotes can carry a clean price without a yield."""
    path = tmp_path / "quotes.json"
    path.write_text(
        json.dumps(
            [
                {
                    "bond_id": "JSON-1",
                    "clean_price": 99.5,
                    "yield_rate": None,
                }
            ]
        ),
        encoding="utf-8",
    )

    quotes = load_quotes(path)

    assert quotes[0].clean_price == Decimal("99.5")
    assert quotes[0].yield_rate is None


def test_quote_requires_a_price_or_yield(tmp_path: Path) -> None:
    """A quote with neither field is rejected at the boundary."""
    path = tmp_path / "quotes.csv"
    path.write_text("bond_id,clean_price,yield_rate\nB1,,\n", encoding="utf-8")

    with pytest.raises(InvalidTermSheetError, match="row 1"):
        load_quotes(path)


def test_unsupported_market_data_format_is_rejected(tmp_path: Path) -> None:
    """Only CSV and JSON are accepted."""
    path = tmp_path / "bonds.txt"
    path.write_text("not a market-data file", encoding="utf-8")

    with pytest.raises(InvalidTermSheetError, match="unsupported"):
        load_bonds(path)


def test_demand_rejects_non_positive_values(tmp_path: Path) -> None:
    """Demand observations must have positive price and quantity."""
    path = tmp_path / "demand.csv"
    path.write_text("price,quantity\n0,100\n", encoding="utf-8")

    with pytest.raises(InvalidTermSheetError, match="positive"):
        load_demand(path)
