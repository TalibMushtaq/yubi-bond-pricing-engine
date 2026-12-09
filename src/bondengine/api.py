"""FastAPI adapter over the stateless bondengine service layer.

Routes only translate HTTP into DTOs and back. All validation and pricing lives
in ``bondengine.service``; all money values leave as fixed-point strings.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import date
from pathlib import Path
from time import perf_counter_ns
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from bondengine import __version__, service
from bondengine.dto import (
    BatchRequest,
    BatchResponse,
    ConventionsResponse,
    CurveRequest,
    CurveResponse,
    PriceRequest,
    PriceResponse,
    RiskRequest,
    RiskResponse,
    ScheduleRequest,
    ScheduleResponse,
    ServiceError,
    YieldRequest,
    YieldResponse,
    service_error_from_exception,
    service_error_from_validation_errors,
)

__all__ = ["MAX_BODY_BYTES", "app"]

logger = logging.getLogger("bondengine.api")

_DEFAULT_MAX_BODY_BYTES = 5_242_880
_TRUE_FLAGS = {"1", "true", "yes", "on"}
_FALSE_FLAGS = {"0", "false", "no", "off"}


def _configured_max_body_bytes() -> int:
    """Read the body cap from ``BONDENGINE_MAX_BATCH_BYTES`` at import time."""
    raw = os.environ.get("BONDENGINE_MAX_BATCH_BYTES", "").strip()
    if not raw:
        return _DEFAULT_MAX_BODY_BYTES
    try:
        value = int(raw)
    except ValueError:
        return _DEFAULT_MAX_BODY_BYTES
    return value if value > 0 else _DEFAULT_MAX_BODY_BYTES


MAX_BODY_BYTES = _configured_max_body_bytes()
_MILLISECONDS_PER_NANOSECOND = 1_000_000
_SAMPLE_PORTFOLIO = Path(__file__).resolve().parents[2] / "data" / "sample_portfolio.csv"


class _BodyTooLarge(Exception):
    """Internal signal from the size guard; never leaves the middleware."""


async def _reject_too_large(send) -> None:
    """Send the canonical 413 envelope."""
    error = ServiceError(
        "batch_too_large",
        f"Request body exceeds {MAX_BODY_BYTES} bytes.",
    )
    response = JSONResponse(status_code=error.http_status, content=error.envelope())
    await response({"type": "http"}, _empty_receive, send)


async def _empty_receive() -> dict[str, Any]:
    """Receive stub for responses sent from middleware."""
    return {"type": "http.request", "body": b"", "more_body": False}


class BodySizeLimitMiddleware:
    """Reject request bodies over ``max_bytes`` before any handler reads them."""

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES) -> None:
        """Store the wrapped app and the byte cap."""
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:
        """Count streamed body bytes and stop with a 413 when the cap is passed."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        declared = headers.get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > self.max_bytes:
                    await _reject_too_large(send)
                    return
            except ValueError:
                pass

        received = 0

        async def limited_receive() -> dict[str, Any]:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            await _reject_too_large(send)


app = FastAPI(
    title="bondengine",
    version=__version__,
    description="Deterministic bond pricing over the frozen Decimal engine.",
)


@app.middleware("http")
async def log_request(request: Request, call_next):
    """Log one line per request: method, path, status and elapsed milliseconds."""
    started = perf_counter_ns()
    response = await call_next(request)
    elapsed_ms = (perf_counter_ns() - started) // _MILLISECONDS_PER_NANOSECOND
    logger.info(
        "method=%s path=%s status=%s ms=%s",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response


# Added last, so it is the outermost middleware and sees the raw body first.
app.add_middleware(BodySizeLimitMiddleware, max_bytes=MAX_BODY_BYTES)


def _error_response(error: ServiceError) -> JSONResponse:
    """Render a service error with its canonical status and envelope."""
    return JSONResponse(status_code=error.http_status, content=error.envelope())


@app.exception_handler(ServiceError)
async def handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
    """Return the exact status and payload carried by the service error."""
    return _error_response(exc)


@app.exception_handler(RequestValidationError)
async def handle_request_validation(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Map body validation failures, keeping malformed JSON distinct from 422."""
    if any(error.get("type") == "json_invalid" for error in exc.errors()):
        return _error_response(ServiceError("bad_request", "Malformed JSON body."))
    return _error_response(service_error_from_validation_errors(exc.errors()))


@app.exception_handler(ValidationError)
async def handle_validation_error(
    request: Request,
    exc: ValidationError,
) -> JSONResponse:
    """Map a validation error raised inside a route onto the 422 envelope."""
    return _error_response(service_error_from_exception(exc))


@app.exception_handler(Exception)
async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    """Log the traceback server-side and return a detail-free 500."""
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    return _error_response(
        ServiceError("internal_error", "Unexpected server error.")
    )


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe with the package version."""
    return {"status": "ok", "version": __version__}


@app.get("/conventions", response_model=ConventionsResponse)
def conventions() -> ConventionsResponse:
    """List day counts, business-day conventions, frequencies and defaults."""
    return service.list_conventions()


@app.post("/price", response_model=PriceResponse)
def price(request: PriceRequest) -> PriceResponse:
    """Price a bond from a nominal annual yield."""
    return service.price_bond(request)


@app.post("/yield", response_model=YieldResponse)
def solve_yield(request: YieldRequest) -> YieldResponse:
    """Solve the yield that reproduces a clean price."""
    return service.yield_from_price(request)


@app.post("/risk", response_model=RiskResponse)
def risk(request: RiskRequest) -> RiskResponse:
    """Return duration, convexity, DV01 and yield elasticity."""
    return service.bond_risk(request)


@app.post("/curve", response_model=CurveResponse)
def curve(request: CurveRequest) -> CurveResponse:
    """Return the price-yield grid and its duration tangent."""
    return service.price_curve(request)


@app.post("/schedule", response_model=ScheduleResponse)
def schedule(request: ScheduleRequest) -> ScheduleResponse:
    """Return the bond's cash-flow schedule."""
    return service.cash_flow_schedule(request)


def _form_text(form, name: str) -> str | None:
    """Read an optional plain form field as text."""
    value = form.get(name)
    return value.strip() if isinstance(value, str) and value.strip() else None


def _bool_flag(value: str | None, *, default: bool, field: str) -> bool:
    """Parse a boolean flag, rejecting anything ambiguous."""
    if value is None or not value.strip():
        return default
    text = value.strip().lower()
    if text in _TRUE_FLAGS:
        return True
    if text in _FALSE_FLAGS:
        return False
    raise ServiceError(
        "bad_request",
        f"{field} must be true or false.",
        field=field,
    )


def _mode_flag(value: str | None, *, default: str = "exact") -> str:
    """Parse the pricing mode flag."""
    if value is None or not value.strip():
        return default
    text = value.strip().lower()
    if text not in {"exact", "fast"}:
        raise ServiceError(
            "bad_request",
            "mode must be exact or fast.",
            field="mode",
        )
    return text


def _date_flag(value: str | None, *, field: str = "settlement") -> date | None:
    """Parse an optional ISO date flag."""
    if value is None or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ServiceError(
            "bad_request",
            f"{field} must be an ISO date (YYYY-MM-DD).",
            field=field,
        ) from exc


def _batch_options(request: Request) -> dict[str, Any]:
    """Read the query-string batch flags shared by the CSV and JSON paths."""
    params = request.query_params
    return {
        "settlement": _date_flag(params.get("settlement")),
        "include_risk": _bool_flag(
            params.get("include_risk"),
            default=False,
            field="include_risk",
        ),
        "exact": _mode_flag(params.get("mode")) == "exact",
    }


async def _batch_from_multipart(request: Request) -> BatchResponse:
    """Read a multipart CSV upload and price it off the event loop."""
    form = await request.form()
    upload = form.get("file")
    if upload is None or isinstance(upload, str):
        raise ServiceError("bad_request", "Attach the batch CSV as the 'file' field.")
    raw = await upload.read()

    options = _batch_options(request)
    settlement_text = _form_text(form, "settlement")
    if settlement_text is not None:
        options["settlement"] = _date_flag(settlement_text)
    include_risk = _form_text(form, "include_risk")
    if include_risk is not None:
        options["include_risk"] = _bool_flag(
            include_risk,
            default=False,
            field="include_risk",
        )
    mode = _form_text(form, "mode")
    if mode is not None:
        options["exact"] = _mode_flag(mode) == "exact"

    return await run_in_threadpool(service.price_batch, raw, **options)


async def _batch_from_json(request: Request) -> BatchResponse:
    """Validate the JSON envelope, then price each row independently."""
    try:
        payload = BatchRequest.model_validate(await request.json())
    except json.JSONDecodeError as exc:
        raise ServiceError("bad_request", "Malformed JSON body.") from exc

    options = _batch_options(request)
    fields = payload.model_fields_set
    if "settlement" in fields:
        options["settlement"] = payload.settlement
    if "include_risk" in fields:
        options["include_risk"] = payload.include_risk
    if "mode" in fields:
        options["exact"] = payload.mode == "exact"

    return await run_in_threadpool(service.price_batch, payload.rows, **options)


@app.post("/batch", response_model=BatchResponse)
async def batch(request: Request) -> BatchResponse:
    """Price a CSV upload or a JSON ``{"rows": [...]}`` batch.

    This route is async only to read the body; the CPU work runs in the thread pool.
    """
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("multipart/form-data"):
        return await _batch_from_multipart(request)
    if content_type.startswith("application/json"):
        return await _batch_from_json(request)
    raise ServiceError(
        "bad_request",
        "Send the batch as multipart/form-data CSV or application/json rows.",
    )


@app.get("/sample-portfolio")
def sample_portfolio() -> Response:
    """Serve the bundled sample portfolio CSV for one-click review demos."""
    try:
        text = _SAMPLE_PORTFOLIO.read_text(encoding="utf-8")
    except OSError as exc:
        raise ServiceError(
            "internal_error",
            "The sample portfolio is unavailable.",
        ) from exc
    return Response(
        content=text,
        media_type="text/csv",
        headers={
            "content-disposition": 'attachment; filename="sample_portfolio.csv"',
        },
    )


@app.get("/")
def root() -> Response:
    """Point callers at the interactive schema."""
    return JSONResponse(
        {
            "service": "bondengine",
            "version": __version__,
            "docs": "/docs",
            "endpoints": [
                "/health",
                "/conventions",
                "/price",
                "/yield",
                "/risk",
                "/curve",
                "/schedule",
                "/batch",
                "/sample-portfolio",
            ],
        }
    )
