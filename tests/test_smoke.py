"""Package smoke tests: every module imports and the CLI runs the demo."""

from __future__ import annotations

import importlib

import pytest

MODULES = [
    "bondengine",
    "bondengine.batch",
    "bondengine.calendar",
    "bondengine.cli",
    "bondengine.daycount",
    "bondengine.elasticity",
    "bondengine.errors",
    "bondengine.market_data",
    "bondengine.models",
    "bondengine.pricing",
    "bondengine.risk",
    "bondengine.schedule",
    "bondengine.yield_solver",
]


@pytest.mark.parametrize("module_name", MODULES)
def test_module_imports(module_name: str) -> None:
    """Every engine module must import cleanly."""
    importlib.import_module(module_name)


def test_cli_demo_boots(capsys: pytest.CaptureFixture[str]) -> None:
    """The Docker entry point runs the sample demo and passes its checks."""
    from bondengine.cli import main

    assert main(["demo"]) == 0
    output = capsys.readouterr().out
    assert "Yubi Bond Pricing Demo" in output
    assert "DEMAND ELASTICITY" in output
    assert "PASS" in output
    assert "FAIL" not in output
