"""Benchmark harness entry point."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence


def build_parser() -> argparse.ArgumentParser:
    """Build the benchmark argument parser."""
    parser = argparse.ArgumentParser(prog="bench", description="Benchmark the pricing engine.")
    parser.add_argument("--quick", action="store_true", help="Use smaller workload sizes.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Report that the harness is not implemented yet."""
    build_parser().parse_args(argv)
    print("Benchmark harness is not implemented yet.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
