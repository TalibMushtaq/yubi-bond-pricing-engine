"""CSV and JSON market-data loaders with boundary validation."""

from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from bondengine.errors import InvalidTermSheetError
from bondengine.models import Bond, Quote

__all__ = ["load_bonds", "load_demand", "load_quotes"]

_ZERO = Decimal("0")
_DEFAULT_FACE = Decimal("100")
_DEFAULT_REDEMPTION = Decimal("100")


def _read_records(path: Path) -> list[dict[str, Any]]:
    """Read CSV or JSON records, preserving exact Decimal values."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise InvalidTermSheetError(f"{path}: CSV has no header row")
            return [
                dict(row)
                for row in reader
                if any(value not in (None, "") for value in row.values())
            ]
    if suffix == ".json":
        with path.open(encoding="utf-8") as handle:
            records = json.load(handle, parse_float=Decimal)
        if not isinstance(records, list) or not all(
            isinstance(record, dict) for record in records
        ):
            raise InvalidTermSheetError(f"{path}: JSON must be a list of objects")
        return [dict(record) for record in records]
    raise InvalidTermSheetError(f"{path}: unsupported market-data format")


def _required(row: dict[str, Any], column: str, path: Path, row_number: int) -> Any:
    """Return a required non-empty field with row context."""
    value = row.get(column)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise InvalidTermSheetError(f"{path}: row {row_number}: missing {column!r}")
    return value


def _decimal(
    value: Any,
    column: str,
    path: Path,
    row_number: int,
    *,
    default: Decimal | None = None,
) -> Decimal:
    """Parse an exact Decimal, optionally using a default for an empty value."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is not None:
            return default
        raise InvalidTermSheetError(f"{path}: row {row_number}: missing {column!r}")
    if isinstance(value, float):
        raise InvalidTermSheetError(
            f"{path}: row {row_number}: {column!r} must not be a binary float"
        )
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise InvalidTermSheetError(
            f"{path}: row {row_number}: invalid decimal in {column!r}"
        ) from exc


def _integer(value: Any, column: str, path: Path, row_number: int) -> int:
    """Parse an integer field."""
    decimal_value = _decimal(value, column, path, row_number)
    if decimal_value != decimal_value.to_integral_value():
        raise InvalidTermSheetError(
            f"{path}: row {row_number}: {column!r} must be an integer"
        )
    return int(decimal_value)


def _date(value: Any, column: str, path: Path, row_number: int) -> date:
    """Parse an ISO date field."""
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as exc:
        raise InvalidTermSheetError(
            f"{path}: row {row_number}: invalid date in {column!r}"
        ) from exc


def _boolean(value: Any, column: str, path: Path, row_number: int) -> bool:
    """Parse common Boolean spellings."""
    if isinstance(value, bool):
        return value
    if value is None or (isinstance(value, str) and not value.strip()):
        return False
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n"}:
        return False
    raise InvalidTermSheetError(f"{path}: row {row_number}: invalid Boolean in {column!r}")


def _bond_from_row(row: dict[str, Any], path: Path, row_number: int) -> Bond:
    """Build and validate one Bond from a parsed record."""
    fields: dict[str, Any] = {
        "bond_id": str(_required(row, "bond_id", path, row_number)).strip(),
        "face": _decimal(
            row.get("face"),
            "face",
            path,
            row_number,
            default=_DEFAULT_FACE,
        ),
        "coupon_rate": _decimal(
            _required(row, "coupon_rate", path, row_number),
            "coupon_rate",
            path,
            row_number,
        ),
        "frequency": _integer(
            _required(row, "frequency", path, row_number),
            "frequency",
            path,
            row_number,
        ),
        "issue_date": _date(
            _required(row, "issue_date", path, row_number),
            "issue_date",
            path,
            row_number,
        ),
        "maturity_date": _date(
            _required(row, "maturity_date", path, row_number),
            "maturity_date",
            path,
            row_number,
        ),
        "day_count": str(_required(row, "day_count", path, row_number)).strip(),
        "redemption": _decimal(
            row.get("redemption"),
            "redemption",
            path,
            row_number,
            default=_DEFAULT_REDEMPTION,
        ),
        "end_of_month": _boolean(
            row.get("end_of_month"),
            "end_of_month",
            path,
            row_number,
        ),
    }

    for optional in ("coupon_bdc", "maturity_bdc"):
        value = row.get(optional)
        if value is not None and str(value).strip():
            fields[optional] = str(value).strip()

    first_coupon = row.get("first_coupon_date")
    fields["first_coupon_date"] = (
        _date(first_coupon, "first_coupon_date", path, row_number)
        if first_coupon is not None and str(first_coupon).strip()
        else None
    )

    try:
        return Bond(**fields)
    except ValidationError as exc:
        raise InvalidTermSheetError(f"{path}: row {row_number}: {exc}") from exc


def _quote_from_row(row: dict[str, Any], path: Path, row_number: int) -> Quote:
    """Build and validate one Quote from a parsed record."""
    fields: dict[str, Any] = {
        "bond_id": str(_required(row, "bond_id", path, row_number)).strip(),
        "clean_price": _decimal_optional(
            row.get("clean_price"),
            "clean_price",
            path,
            row_number,
        ),
        "yield_rate": _decimal_optional(
            row.get("yield_rate"),
            "yield_rate",
            path,
            row_number,
        ),
    }

    try:
        return Quote(**fields)
    except ValidationError as exc:
        raise InvalidTermSheetError(f"{path}: row {row_number}: {exc}") from exc


def _decimal_optional(
    value: Any,
    column: str,
    path: Path,
    row_number: int,
) -> Decimal | None:
    """Parse an optional Decimal, returning None for an empty value."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _decimal(value, column, path, row_number)


def load_bonds(path: str | Path) -> list[Bond]:
    """Load and validate a list of bond term sheets from CSV or JSON."""
    source = Path(path)
    records = _read_records(source)
    return [_bond_from_row(row, source, index) for index, row in enumerate(records, start=1)]


def load_quotes(path: str | Path) -> list[Quote]:
    """Load and validate a list of bond quotes from CSV or JSON."""
    source = Path(path)
    records = _read_records(source)
    return [_quote_from_row(row, source, index) for index, row in enumerate(records, start=1)]


def load_demand(path: str | Path) -> list[tuple[Decimal, Decimal]]:
    """Load positive (price, quantity) demand observations from CSV or JSON."""
    source = Path(path)
    records = _read_records(source)
    observations: list[tuple[Decimal, Decimal]] = []
    for index, row in enumerate(records, start=1):
        price = _decimal(
            _required(row, "price", source, index),
            "price",
            source,
            index,
        )
        quantity = _decimal(
            _required(row, "quantity", source, index),
            "quantity",
            source,
            index,
        )
        if price <= _ZERO or quantity <= _ZERO:
            raise InvalidTermSheetError(
                f"{source}: row {index}: price and quantity must be positive"
            )
        observations.append((price, quantity))
    return observations
