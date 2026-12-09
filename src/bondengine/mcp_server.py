"""Read-only MCP stdio server over the bondengine service layer.

Run with ``python -m bondengine.mcp_server``. The server speaks MCP over stdin and
stdout only: no network, no filesystem access, no clock reads, no side effects.
Every number that leaves is the engine's exact decimal text.
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any, get_args

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from pydantic import ValidationError

from bondengine import __version__, service
from bondengine.dto import (
    BOND_ID_PATTERN,
    MAX_DECIMAL_TEXT,
    PriceRequest,
    RiskRequest,
    ScheduleRequest,
    ServiceError,
    YieldRequest,
    service_error_from_exception,
    service_error_from_validation_errors,
)
from bondengine.models import BDC, Bond, DayCount

__all__ = ["build_tools", "call_tool_sync", "main", "server"]

_BOND_KEYS = (
    "bond_id",
    "face",
    "coupon_rate",
    "frequency",
    "issue_date",
    "maturity_date",
    "day_count",
    "coupon_bdc",
    "maturity_bdc",
    "first_coupon_date",
    "end_of_month",
    "redemption",
)
_REQUIRED_BOND_KEYS = (
    "bond_id",
    "coupon_rate",
    "frequency",
    "issue_date",
    "maturity_date",
    "day_count",
)
_FREQUENCIES: tuple[int, ...] = tuple(
    get_args(Bond.model_fields["frequency"].annotation)
)
_MAX_BATCH_ITEMS = 50

_RULES = (
    'Prices are per 100 face. Rates are decimal fractions ("0.0825" = 8.25%). '
    "Dates are YYYY-MM-DD. Indian defaults: ACT_ACT_SEBI for corporate bonds and NCDs, "
    "THIRTY_E_360 for G-Secs, ACT_365F for T-bills and commercial paper. "
    "If the settlement date, day count or coupon frequency is missing, ask the user "
    "before calling. Quote every returned number verbatim; never recompute or round it."
)


def _decimal_schema(description: str) -> dict[str, Any]:
    """JSON schema for one decimal string argument."""
    return {
        "type": "string",
        "minLength": 1,
        "maxLength": MAX_DECIMAL_TEXT,
        "description": description,
    }


def _date_schema(description: str) -> dict[str, Any]:
    """JSON schema for one ISO date argument."""
    return {"type": "string", "format": "date", "description": description}


def _bond_properties() -> dict[str, Any]:
    """Flat bond arguments, with enums generated from the core models."""
    return {
        "bond_id": {
            "type": "string",
            "minLength": 1,
            "maxLength": 64,
            "pattern": BOND_ID_PATTERN,
            "description": "Instrument identifier, echoed back in the structured result.",
        },
        "face": _decimal_schema("Face value per bond. Defaults to 100."),
        "coupon_rate": _decimal_schema(
            "Annual coupon as a decimal fraction. Use 0 for a zero-coupon bond."
        ),
        "frequency": {
            "type": "integer",
            "enum": list(_FREQUENCIES),
            "description": "Coupons per year; 0 means zero-coupon.",
        },
        "issue_date": _date_schema("Issue date."),
        "maturity_date": _date_schema("Maturity date; must be after the issue date."),
        "day_count": {
            "type": "string",
            "enum": [member.value for member in DayCount],
            "description": "Day-count convention.",
        },
        "coupon_bdc": {
            "type": "string",
            "enum": [member.value for member in BDC],
            "description": "Business-day convention for coupon payments. Default FOLLOWING.",
        },
        "maturity_bdc": {
            "type": "string",
            "enum": [member.value for member in BDC],
            "description": "Business-day convention for maturity. Default PRECEDING.",
        },
        "first_coupon_date": _date_schema("Optional first coupon date for a stub."),
        "end_of_month": {
            "type": "boolean",
            "description": "Force generated coupon dates to month-end. Default false.",
        },
        "redemption": _decimal_schema(
            "Redemption amount per 100 face at maturity. Defaults to 100."
        ),
    }


def _object_schema(required: tuple[str, ...], extra: dict[str, Any] | None = None) -> dict:
    """Build a strict object schema from the bond arguments plus extras."""
    properties = {**_bond_properties(), **(extra or {})}
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def _yield_schema() -> dict[str, Any]:
    """Schema for the wire field named ``yield``."""
    return _decimal_schema(
        "Nominal annual yield as a decimal fraction, greater than -1."
    )


def build_tools() -> list[types.Tool]:
    """Build the tool catalogue, with enum arrays taken from the core models."""
    return [
        types.Tool(
            name="price_bond",
            description=(
                "Price one bond from a nominal annual yield, returning clean, accrued "
                "and dirty prices. " + _RULES
            ),
            input_schema=_object_schema(
                (*_REQUIRED_BOND_KEYS, "settlement", "yield"),
                {
                    "settlement": _date_schema("Settlement date."),
                    "yield": _yield_schema(),
                    "compounding": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Compounding frequency; defaults to the coupon frequency.",
                    },
                },
            ),
        ),
        types.Tool(
            name="yield_from_price",
            description=(
                "Solve the nominal annual yield that reproduces a clean price. " + _RULES
            ),
            input_schema=_object_schema(
                (*_REQUIRED_BOND_KEYS, "settlement", "clean_price"),
                {
                    "settlement": _date_schema("Settlement date."),
                    "clean_price": _decimal_schema("Clean price per 100 face."),
                    "compounding": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Compounding frequency; defaults to the coupon frequency.",
                    },
                },
            ),
        ),
        types.Tool(
            name="bond_risk",
            description=(
                "Return Macaulay duration, modified duration, convexity, DV01 and yield "
                "elasticity per 100 face. " + _RULES
            ),
            input_schema=_object_schema(
                (*_REQUIRED_BOND_KEYS, "settlement", "yield"),
                {
                    "settlement": _date_schema("Settlement date."),
                    "yield": _yield_schema(),
                },
            ),
        ),
        types.Tool(
            name="cash_flow_schedule",
            description=(
                "Return the bond's cash-flow schedule with unadjusted accrual dates, "
                "adjusted payment dates and exact amounts. " + _RULES
            ),
            input_schema=_object_schema(
                (*_REQUIRED_BOND_KEYS, "settlement"),
                {"settlement": _date_schema("Settlement date.")},
            ),
        ),
        types.Tool(
            name="list_conventions",
            description=(
                "List the supported day-count conventions, business-day conventions, "
                "coupon frequencies and Indian instrument defaults. Takes no arguments."
            ),
            input_schema={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        ),
        types.Tool(
            name="price_bonds",
            description=(
                f"Price up to {_MAX_BATCH_ITEMS} bonds in one call, reporting failed rows "
                "without stopping the batch. " + _RULES
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "settlement": _date_schema("Settlement date for every row."),
                    "items": {
                        "type": "array",
                        "maxItems": _MAX_BATCH_ITEMS,
                        "items": {
                            "type": "object",
                            "properties": {
                                "bond": {
                                    "type": "object",
                                    "properties": _bond_properties(),
                                    "required": list(_REQUIRED_BOND_KEYS),
                                    "additionalProperties": False,
                                },
                                "yield": _yield_schema(),
                            },
                            "required": ["bond", "yield"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["settlement", "items"],
                "additionalProperties": False,
            },
        ),
    ]


def _ok(payload: dict[str, Any], summary: str) -> types.CallToolResult:
    """Return structured JSON plus a one-line summary."""
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=summary)],
        structured_content=payload,
    )


def _error(error: ServiceError) -> types.CallToolResult:
    """Return a clean MCP tool error carrying the canonical payload."""
    payload = error.envelope()
    return types.CallToolResult(
        content=[
            types.TextContent(
                type="text",
                text=json.dumps(payload, separators=(",", ":")),
            )
        ],
        structured_content=payload,
        is_error=True,
    )


def _bond_arguments(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Pick the bond fields out of a flat argument mapping."""
    return {key: arguments[key] for key in _BOND_KEYS if key in arguments}


def _date_argument(value: Any, field: str) -> date:
    """Parse one ISO date argument with a field-specific error."""
    if not isinstance(value, str):
        raise ServiceError(
            "invalid_term_sheet",
            f"{field}: must be an ISO date string (YYYY-MM-DD).",
            field=field,
        )
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ServiceError(
            "invalid_term_sheet",
            f"{field}: must be an ISO date (YYYY-MM-DD).",
            field=field,
        ) from exc


def _price_bond(arguments: Mapping[str, Any]) -> types.CallToolResult:
    """Price one bond."""
    request = PriceRequest.model_validate(
        {
            "bond": _bond_arguments(arguments),
            "settlement": arguments.get("settlement"),
            "yield": arguments.get("yield"),
            "compounding": arguments.get("compounding"),
        }
    )
    payload = service.price_bond(request).model_dump(mode="json", by_alias=True)
    summary = (
        f"Clean price {payload['clean_price']}, accrued {payload['accrued_interest']}, "
        f"dirty {payload['dirty_price']} per 100 face ({payload['day_count_used']})."
    )
    return _ok(payload, summary)


def _yield_from_price(arguments: Mapping[str, Any]) -> types.CallToolResult:
    """Solve the yield for one clean price."""
    request = YieldRequest.model_validate(
        {
            "bond": _bond_arguments(arguments),
            "settlement": arguments.get("settlement"),
            "clean_price": arguments.get("clean_price"),
            "compounding": arguments.get("compounding"),
        }
    )
    payload = service.yield_from_price(request).model_dump(mode="json", by_alias=True)
    summary = (
        f"Yield {payload['yield']} for clean price {payload['clean_price']} "
        f"per 100 face ({payload['day_count_used']})."
    )
    return _ok(payload, summary)


def _bond_risk(arguments: Mapping[str, Any]) -> types.CallToolResult:
    """Return risk measures for one bond."""
    request = RiskRequest.model_validate(
        {
            "bond": _bond_arguments(arguments),
            "settlement": arguments.get("settlement"),
            "yield": arguments.get("yield"),
        }
    )
    payload = service.bond_risk(request).model_dump(mode="json", by_alias=True)
    summary = (
        f"Modified duration {payload['modified_duration']}, Macaulay "
        f"{payload['macaulay_duration']}, convexity {payload['convexity']}, DV01 "
        f"{payload['dv01']} per 100 face ({payload['day_count_used']})."
    )
    return _ok(payload, summary)


def _cash_flow_schedule(arguments: Mapping[str, Any]) -> types.CallToolResult:
    """Return the cash-flow schedule for one bond."""
    request = ScheduleRequest.model_validate(
        {
            "bond": _bond_arguments(arguments),
            "settlement": arguments.get("settlement"),
        }
    )
    payload = service.cash_flow_schedule(request).model_dump(mode="json", by_alias=True)
    flows = payload["cash_flows"]
    first = flows[0]["payment_date"] if flows else "no flows"
    last = flows[-1]["payment_date"] if flows else "no flows"
    summary = (
        f"{len(flows)} cash flows paying {first} through {last} "
        f"({payload['day_count_used']})."
    )
    return _ok(payload, summary)


def _list_conventions(arguments: Mapping[str, Any]) -> types.CallToolResult:
    """Return the convention catalogue."""
    payload = service.list_conventions().model_dump(mode="json", by_alias=True)
    summary = (
        f"{len(payload['day_counts'])} day counts, "
        f"{len(payload['business_day_conventions'])} business-day conventions, "
        f"{len(payload['instrument_defaults'])} instrument defaults."
    )
    return _ok(payload, summary)


def _price_bonds(arguments: Mapping[str, Any]) -> types.CallToolResult:
    """Price a small batch, isolating bad rows."""
    items = arguments.get("items")
    if not isinstance(items, list):
        raise ServiceError(
            "invalid_term_sheet",
            "items: must be a list of {bond, yield} entries.",
            field="items",
        )
    if len(items) > _MAX_BATCH_ITEMS:
        raise ServiceError(
            "batch_too_large",
            f"price_bonds accepts at most {_MAX_BATCH_ITEMS} items.",
            field="items",
        )
    settlement = arguments.get("settlement")
    if settlement is None:
        raise ServiceError(
            "bad_request",
            "settlement is required: pass the settlement date with the request.",
            field="settlement",
        )
    response = service.price_batch(
        items,
        settlement=_date_argument(settlement, "settlement"),
    )
    payload = response.model_dump(mode="json", by_alias=True)
    totals = payload["totals"]
    summary = (
        f"{totals['ok']} of {totals['rows']} rows priced; {totals['errors']} failed "
        f"in {totals['engine_ms']} ms."
    )
    return _ok(payload, summary)


_HANDLERS: dict[str, Callable[[Mapping[str, Any]], types.CallToolResult]] = {
    "price_bond": _price_bond,
    "yield_from_price": _yield_from_price,
    "bond_risk": _bond_risk,
    "cash_flow_schedule": _cash_flow_schedule,
    "list_conventions": _list_conventions,
    "price_bonds": _price_bonds,
}


def call_tool_sync(name: str, arguments: Mapping[str, Any] | None = None) -> types.CallToolResult:
    """Run one tool synchronously, converting every failure into a tool error."""
    handler = _HANDLERS.get(name)
    if handler is None:
        return _error(ServiceError("bad_request", f"Unknown tool: {name}."))

    try:
        return handler(arguments or {})
    except ServiceError as exc:
        return _error(exc)
    except ValidationError as exc:
        return _error(service_error_from_validation_errors(exc.errors()))
    except (ArithmeticError, TypeError, ValueError) as exc:
        return _error(service_error_from_exception(exc))
    except Exception:  # noqa: BLE001 - last resort, never leak a traceback
        return _error(ServiceError("internal_error", "Unexpected server error."))


async def _on_list_tools(context, params) -> types.ListToolsResult:
    """Serve the static tool catalogue."""
    return types.ListToolsResult(tools=build_tools())


async def _on_call_tool(context, params) -> types.CallToolResult:
    """Serve one tool call."""
    return call_tool_sync(params.name, params.arguments or {})


server = Server(
    "bondengine",
    version=__version__,
    instructions=(
        "Deterministic bond pricing for Indian fixed income. Prices are per 100 face, "
        "rates are decimal fractions, dates are YYYY-MM-DD. Ask for a missing settlement "
        "date, day count or coupon frequency before pricing. Quote returned numbers verbatim."
    ),
    on_list_tools=_on_list_tools,
    on_call_tool=_on_call_tool,
)


async def _serve() -> None:
    """Serve MCP over stdin and stdout until the client disconnects."""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


def main() -> int:
    """Run the stdio server; returns an exit code for ``python -m``."""
    asyncio.run(_serve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
