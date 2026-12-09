# Yubi Bond Pricing Engine

Deterministic, high-precision bond pricing engine for the Yubi Engineering Campus Challenge,
Problem 1. Python 3.12, `Decimal` arithmetic on the exact path, and no runtime network calls.

> Status: engine under construction. Validated models, typed errors, day-count conventions,
> calendars, coupon schedules, yield-to-price/accrued-interest, price-to-yield, risk,
> market-data loaders, synthetic sample data, the CLI demo, golden-fixture parity,
> Hypothesis invariants, explicit edge cases, deterministic batch pricing, the benchmark
> harness and the secondary demand-elasticity model are in place; final documentation and
> submission are still to come.

## Quick start

Docker is the reproducible path and the one used for verification:

```bash
make test   # build the test image and run pytest
make run    # build the runtime image and run the demo
```

Local development requires Python 3.12 and the pinned dev dependencies:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.lock
make test-local
make run-local
```

`make bench` runs the quick benchmark and writes `bench_results.json` (gitignored);
`make bench-full` runs the larger workload. `make bench` and `make bench-full` are wired to
the benchmark harness.

## Layout

```text
src/bondengine/   engine modules and CLI
tests/            unit, invariant, golden-parity and edge-case tests
data/             synthetic term sheets, quotes and demand observations
scripts/          golden-fixture generator and benchmark harness
```

## Reproducibility

- Runtime and development dependencies are fully pinned with `==`.
- The Docker base image is pinned by tag and manifest digest.
- Exact-path money calculations use `Decimal`; rounding happens only at output boundaries.
- All sample data will be synthetic and fixed, with no wall-clock or network inputs.
- Golden fixtures are generated with `scripts/gen_golden.py` using `scripts/requirements-golden.txt`
  (`QuantLib==1.44`); QuantLib is not a runtime or Docker dependency.
- The package is imported from `src/` via `PYTHONPATH`; it is not installed into site-packages
  during development, tests or the Docker run.

## Status

Build steps land as small, reviewable commits. The current commit adds validated, immutable
domain models, typed errors, all seven day-count conventions, business-day calendars,
coupon-schedule generation, yield-to-price/accrued-interest calculations, the
Newton/bisection price-to-yield solver, analytic risk measures, market-data loaders, synthetic
sample data, the end-to-end CLI demo, golden-fixture parity tests, Hypothesis invariants,
explicit edge-case tests, deterministic batch pricing, the benchmark harness and the secondary
demand-elasticity model.
