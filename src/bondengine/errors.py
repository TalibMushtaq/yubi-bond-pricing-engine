"""Typed exceptions for invalid inputs, unsupported conventions and solver failures."""

from __future__ import annotations


class BondEngineError(Exception):
    """Base class for all engine-specific errors."""


class InvalidTermSheetError(BondEngineError, ValueError):
    """Raised when a bond term sheet violates a domain constraint."""


class SettlementOutOfRangeError(BondEngineError, ValueError):
    """Raised when settlement falls before issue or after maturity."""


class NoConvergenceError(BondEngineError, RuntimeError):
    """Raised when a numerical solver cannot meet its tolerance."""


class UnsupportedConventionError(BondEngineError, ValueError):
    """Raised when a day-count or business-day convention is not supported."""
