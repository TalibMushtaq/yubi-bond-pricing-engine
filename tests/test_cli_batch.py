"""Behavior tests for the ``bondengine batch`` CLI subcommand."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from pathlib import Path

from bondengine.cli import main
from bondengine.market_data import load_bonds
from bondengine.models import Bond, DayCount
from bondengine.pricing import price_from_yield

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
SETTLEMENT = date(2025, 6, 16)
TOLERANCE = Decimal("1e-9")

HEADER = [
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
    "yield_rate",
]


def _write_csv(path: Path, rows: list[list[str]]) -> Path:
    """Write a batch CSV with the shared header."""
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(rows)
    return path


def _read_output(text: str) -> list[dict[str, str]]:
    """Parse the CSV printed by the batch command."""
    return list(csv.DictReader(io.StringIO(text)))


def test_batch_cli_prices_sample_data_to_stdout(capsys) -> None:
    """The sample bonds and quotes price successfully on stdout."""
    exit_code = main(
        [
            "batch",
            "--input",
            str(DATA_DIR / "sample_bonds.csv"),
            "--quotes",
            str(DATA_DIR / "sample_quotes.csv"),
            "--settlement",
            SETTLEMENT.isoformat(),
            "--workers",
            "1",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    rows = _read_output(captured.out)
    assert len(rows) == 14
    assert all(row["status"] == "ok" for row in rows)
    assert captured.err == ""

    bonds = load_bonds(DATA_DIR / "sample_bonds.csv")
    expected = price_from_yield(bonds[0], SETTLEMENT, Decimal("0.0710"))
    assert abs(Decimal(rows[0]["clean_price"]) - expected.clean_price) <= TOLERANCE


def test_batch_cli_writes_output_file(tmp_path, capsys) -> None:
    """--output writes the same structured table to a file."""
    destination = tmp_path / "batch.csv"
    exit_code = main(
        [
            "batch",
            "--input",
            str(DATA_DIR / "sample_bonds.csv"),
            "--quotes",
            str(DATA_DIR / "sample_quotes.csv"),
            "--settlement",
            SETTLEMENT.isoformat(),
            "--workers",
            "1",
            "--output",
            str(destination),
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.out == ""
    rows = _read_output(destination.read_text(encoding="utf-8"))
    assert len(rows) == 14
    assert rows[0]["bond_id"] == "GEC-2030-30E"
    assert rows[0]["status"] == "ok"


def test_batch_cli_continues_after_bad_rows(tmp_path, capsys) -> None:
    """Valid rows are priced while malformed rows are reported and skipped."""
    source = _write_csv(
        tmp_path / "mixed.csv",
        [
            [
                "GOOD-1", "100", "0.07", "2", "2024-01-15", "2031-01-15",
                "THIRTY_E_360", "FOLLOWING", "PRECEDING", "", "false", "100",
                "0.075",
            ],
            [
                "BAD-COUPON", "100", "-0.01", "2", "2024-01-15", "2031-01-15",
                "THIRTY_E_360", "FOLLOWING", "PRECEDING", "", "false", "100",
                "0.08",
            ],
            [
                "GOOD-2", "100", "0.0825", "4", "2023-06-15", "2030-06-15",
                "ACT_ACT_SEBI", "FOLLOWING", "PRECEDING", "", "false", "100",
                "0.081",
            ],
            [
                "BAD-DATE", "100", "0.07", "2", "2031-01-15", "2030-01-15",
                "THIRTY_E_360", "FOLLOWING", "PRECEDING", "", "false", "100",
                "0.07",
            ],
            [
                "GOOD-3", "100", "0.065", "1", "2022-03-01", "2032-03-01",
                "ACT_365F", "FOLLOWING", "PRECEDING", "", "false", "100",
                "0.072",
            ],
            [
                "NO-QUOTE", "100", "0.07", "2", "2024-01-15", "2031-01-15",
                "THIRTY_E_360", "FOLLOWING", "PRECEDING", "", "false", "100",
                "",
            ],
            [
                "BAD-SETTLE", "100", "0.07", "2", "2026-01-15", "2031-01-15",
                "THIRTY_E_360", "FOLLOWING", "PRECEDING", "", "false", "100",
                "0.07",
            ],
        ],
    )

    exit_code = main(
        [
            "batch",
            "--input",
            str(source),
            "--settlement",
            SETTLEMENT.isoformat(),
            "--workers",
            "1",
        ]
    )
    captured = capsys.readouterr()
    rows = _read_output(captured.out)

    assert exit_code == 0
    assert [row["status"] for row in rows] == [
        "ok",
        "failed",
        "ok",
        "failed",
        "ok",
        "failed",
        "failed",
    ]

    expected_bonds = {
        "GOOD-1": Bond(
            bond_id="GOOD-1",
            coupon_rate=Decimal("0.07"),
            frequency=2,
            issue_date=date(2024, 1, 15),
            maturity_date=date(2031, 1, 15),
            day_count=DayCount.THIRTY_E_360,
        ),
        "GOOD-2": Bond(
            bond_id="GOOD-2",
            coupon_rate=Decimal("0.0825"),
            frequency=4,
            issue_date=date(2023, 6, 15),
            maturity_date=date(2030, 6, 15),
            day_count=DayCount.ACT_ACT_SEBI,
        ),
        "GOOD-3": Bond(
            bond_id="GOOD-3",
            coupon_rate=Decimal("0.065"),
            frequency=1,
            issue_date=date(2022, 3, 1),
            maturity_date=date(2032, 3, 1),
            day_count=DayCount.ACT_365F,
        ),
    }
    for row in rows:
        if row["status"] == "ok":
            bond = expected_bonds[row["bond_id"]]
            expected = price_from_yield(bond, SETTLEMENT, Decimal(row["yield_rate"]))
            assert abs(Decimal(row["clean_price"]) - expected.clean_price) <= TOLERANCE

    assert "row 2 (BAD-COUPON)" in captured.err
    assert "row 4 (BAD-DATE)" in captured.err
    assert "row 6 (NO-QUOTE)" in captured.err
    assert "row 7 (BAD-SETTLE)" in captured.err


def test_batch_cli_is_deterministic_with_multiple_workers(tmp_path, capsys) -> None:
    """Two runs with two workers produce byte-identical output."""
    rows = [
        [
            f"BOND-{index:04d}",
            "100",
            "0.07",
            "2",
            "2024-01-15",
            "2031-01-15",
            "THIRTY_E_360",
            "FOLLOWING",
            "PRECEDING",
            "",
            "false",
            "100",
            "0.075",
        ]
        for index in range(520)
    ]
    source = _write_csv(tmp_path / "many.csv", rows)
    argv = [
        "batch",
        "--input",
        str(source),
        "--settlement",
        SETTLEMENT.isoformat(),
        "--workers",
        "2",
    ]

    assert main(argv) == 0
    first = capsys.readouterr().out
    assert main(argv) == 0
    second = capsys.readouterr().out

    assert first == second
    assert len(_read_output(first)) == 520


def test_batch_cli_missing_input_exits_nonzero(tmp_path, capsys) -> None:
    """A missing input file is fatal and returns a non-zero exit code."""
    exit_code = main(
        [
            "batch",
            "--input",
            str(tmp_path / "missing.csv"),
            "--settlement",
            SETTLEMENT.isoformat(),
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 2
    assert "ERROR:" in captured.err
