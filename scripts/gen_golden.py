"""Generate independent golden fixtures (QuantLib is not a runtime dependency)."""

from __future__ import annotations

import sys
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    """Report that the generator is not implemented yet."""
    del argv
    print("Golden-fixture generator is not implemented yet.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
