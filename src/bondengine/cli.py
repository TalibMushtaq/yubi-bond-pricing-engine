"""Command-line entry point for the bond pricing engine."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from bondengine import __version__


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog="bondengine",
        description="Deterministic high-precision bond pricing engine.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="command")
    subparsers.add_parser("demo", help="Run the end-to-end demo.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run the selected command."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "demo":
        print("bondengine skeleton: demo pipeline is not implemented yet.")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
