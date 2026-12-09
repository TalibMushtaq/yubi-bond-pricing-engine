"""Tests for the MCP stdio server.

Direct handler tests prove parity with the service layer; the stdio test proves
the real process speaks MCP and never raises on bad input.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import get_args

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from bondengine import service
from bondengine.dto import (
    MAX_DECIMAL_TEXT,
    PriceRequest,
    RiskRequest,
    ScheduleRequest,
    YieldRequest,
)
from bondengine.mcp_server import build_tools, call_tool_sync
from bondengine.models import BDC, Bond, DayCount

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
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

PRICE_ARGUMENTS = {**BOND, "settlement": SETTLEMENT, "yield": "0.071"}
SERVICE_PAYLOAD = {
    "bond": {key: value for key, value in BOND.items()},
    "settlement": SETTLEMENT,
    "yield": "0.071",
}


def _tools() -> dict[str, object]:
    """Return the tool catalogue keyed by name."""
    return {tool.name: tool for tool in build_tools()}


def test_tool_names_and_schema_snapshot() -> None:
    """The catalogue exposes exactly the planned tools with strict schemas."""
    tools = _tools()

    assert set(tools) == {
        "price_bond",
        "yield_from_price",
        "bond_risk",
        "cash_flow_schedule",
        "list_conventions",
        "price_bonds",
    }
    price_schema = tools["price_bond"].input_schema
    assert price_schema["additionalProperties"] is False
    assert set(price_schema["required"]) == {
        "bond_id",
        "coupon_rate",
        "frequency",
        "issue_date",
        "maturity_date",
        "day_count",
        "settlement",
        "yield",
    }


def test_enum_arrays_are_generated_from_the_core() -> None:
    """Enum arrays cannot drift from the frozen models."""
    properties = _tools()["price_bond"].input_schema["properties"]

    assert properties["day_count"]["enum"] == [member.value for member in DayCount]
    assert properties["coupon_bdc"]["enum"] == [member.value for member in BDC]
    assert properties["maturity_bdc"]["enum"] == [member.value for member in BDC]
    assert properties["frequency"]["enum"] == list(
        get_args(Bond.model_fields["frequency"].annotation)
    )


def test_decimal_fields_are_bounded_strings() -> None:
    """Every decimal argument is a bounded string, never a JSON number."""
    properties = _tools()["price_bond"].input_schema["properties"]

    for name in ("face", "coupon_rate", "redemption", "yield"):
        assert properties[name] == {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_DECIMAL_TEXT,
            "description": properties[name]["description"],
        }


def test_price_bond_handler_matches_service() -> None:
    """The tool payload is exactly the service payload."""
    result = call_tool_sync("price_bond", PRICE_ARGUMENTS)
    expected = service.price_bond(
        PriceRequest.model_validate(SERVICE_PAYLOAD)
    ).model_dump(mode="json", by_alias=True)

    assert result.is_error is False
    assert result.structured_content == expected


def test_yield_handler_matches_service() -> None:
    """The solved yield is identical to the service value."""
    price = service.price_bond(
        PriceRequest.model_validate(SERVICE_PAYLOAD)
    ).clean_price
    arguments = {**BOND, "settlement": SETTLEMENT, "clean_price": format(price, "f")}
    result = call_tool_sync("yield_from_price", arguments)
    expected = service.yield_from_price(
        YieldRequest.model_validate(
            {
                "bond": BOND,
                "settlement": SETTLEMENT,
                "clean_price": format(price, "f"),
            }
        )
    ).model_dump(mode="json", by_alias=True)

    assert result.structured_content == expected


def test_risk_handler_matches_service() -> None:
    """Risk figures match the service exactly."""
    result = call_tool_sync("bond_risk", PRICE_ARGUMENTS)
    expected = service.bond_risk(
        RiskRequest.model_validate(SERVICE_PAYLOAD)
    ).model_dump(mode="json", by_alias=True)

    assert result.structured_content == expected


def test_schedule_handler_matches_service() -> None:
    """Schedule flows match the service exactly."""
    result = call_tool_sync(
        "cash_flow_schedule", {**BOND, "settlement": SETTLEMENT}
    )
    expected = service.cash_flow_schedule(
        ScheduleRequest.model_validate({"bond": BOND, "settlement": SETTLEMENT})
    ).model_dump(mode="json", by_alias=True)

    assert result.structured_content == expected


def test_conventions_handler_matches_service() -> None:
    """The convention tool mirrors the service catalogue."""
    result = call_tool_sync("list_conventions", {})
    expected = service.list_conventions().model_dump(mode="json", by_alias=True)

    assert result.structured_content == expected


def test_bond_id_is_not_interpolated_into_the_summary() -> None:
    """The id stays in structured data, never in prose."""
    arguments = {**PRICE_ARGUMENTS, "bond_id": "ZZ-SECRET-9"}
    result = call_tool_sync("price_bond", arguments)
    summary = result.content[0].text

    assert "ZZ-SECRET-9" not in summary
    assert result.structured_content["bond_id"] == "ZZ-SECRET-9"
    assert "\n" not in summary


@pytest.mark.parametrize(
    ("name", "arguments", "expected_field"),
    [
        ("price_bond", {**PRICE_ARGUMENTS, "yield": 0.071}, "yield"),
        ("price_bond", {**PRICE_ARGUMENTS, "yield": "1" * (MAX_DECIMAL_TEXT + 1)}, "yield"),
        ("price_bond", {**PRICE_ARGUMENTS, "bond_id": "bad;id"}, "bond.bond_id"),
        ("price_bond", {**PRICE_ARGUMENTS, "day_count": "NOPE"}, "bond.day_count"),
        ("price_bond", {**PRICE_ARGUMENTS, "settlement": "16-06-2025"}, "settlement"),
        ("price_bond", {**PRICE_ARGUMENTS, "settlement": "2025-02-30"}, "settlement"),
    ],
)
def test_bad_arguments_return_clean_tool_errors(
    name: str,
    arguments: dict,
    expected_field: str,
) -> None:
    """Every bad argument becomes a tool error, never an exception."""
    result = call_tool_sync(name, arguments)

    assert result.is_error is True
    assert result.structured_content["error"]["field"] == expected_field
    assert "Traceback" not in result.content[0].text


def test_batch_bound_is_a_clean_tool_error() -> None:
    """More than 50 batch items is refused without raising."""
    items = [{"bond": BOND, "yield": "0.071"} for _ in range(51)]
    result = call_tool_sync(
        "price_bonds",
        {"settlement": SETTLEMENT, "items": items},
    )

    assert result.is_error is True
    assert result.structured_content["error"]["code"] == "batch_too_large"


def test_batch_tool_isolates_bad_rows() -> None:
    """A bad row is reported while the rest of the batch is priced."""
    items = [
        {"bond": BOND, "yield": "0.071"},
        {"bond": {**BOND, "bond_id": "BAD", "coupon_rate": "1.5"}, "yield": "0.071"},
    ]
    result = call_tool_sync(
        "price_bonds",
        {"settlement": SETTLEMENT, "items": items},
    )

    assert result.is_error is False
    body = result.structured_content
    assert body["totals"]["ok"] == 1
    assert body["totals"]["errors"] == 1
    assert body["rows"][1]["error"]["field"] == "bond.coupon_rate"


def test_unknown_tool_is_a_clean_error() -> None:
    """An unknown tool name is reported, not raised."""
    result = call_tool_sync("not_a_tool", {})

    assert result.is_error is True
    assert result.structured_content["error"]["code"] == "bad_request"


def _run_stdio_session() -> tuple[list[str], dict[str, object], dict[str, object]]:
    """Start the real server and call every tool over stdio."""
    arguments_by_tool = {
        "price_bond": PRICE_ARGUMENTS,
        "yield_from_price": {
            **BOND,
            "settlement": SETTLEMENT,
            "clean_price": "97.4701887461",
        },
        "bond_risk": PRICE_ARGUMENTS,
        "cash_flow_schedule": {**BOND, "settlement": SETTLEMENT},
        "list_conventions": {},
        "price_bonds": {
            "settlement": SETTLEMENT,
            "items": [{"bond": BOND, "yield": "0.071"}],
        },
    }

    async def session_flow():
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "bondengine.mcp_server"],
            env={**os.environ, "PYTHONPATH": str(SRC_DIR)},
        )
        async with stdio_client(parameters) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                listed = await session.list_tools()
                names = [tool.name for tool in listed.tools]
                results = {}
                for name in names:
                    results[name] = await session.call_tool(
                        name,
                        arguments_by_tool[name],
                        read_timeout_seconds=20,
                    )
                bad = await session.call_tool(
                    "price_bond",
                    {**PRICE_ARGUMENTS, "yield": 0.071},
                    read_timeout_seconds=20,
                )
                return names, results, bad

    return asyncio.run(asyncio.wait_for(session_flow(), timeout=90))


def test_stdio_server_end_to_end() -> None:
    """The real process lists tools and answers every tool call over stdio."""
    names, results, bad = _run_stdio_session()

    assert names == [
        "price_bond",
        "yield_from_price",
        "bond_risk",
        "cash_flow_schedule",
        "list_conventions",
        "price_bonds",
    ]
    for name, result in results.items():
        assert result.is_error is False, f"{name} returned an error"
        assert result.structured_content is not None

    assert results["price_bond"].structured_content["bond_id"] == "GEC-2030-30E"
    assert results["cash_flow_schedule"].structured_content["cash_flows"]
    assert results["price_bonds"].structured_content["totals"]["ok"] == 1

    assert bad.is_error is True
    assert bad.structured_content["error"]["code"] == "invalid_term_sheet"
    assert bad.structured_content["error"]["field"] == "yield"
