**Submission Header:** Problem 1 - High-Precision Bond Pricing Engine
**Candidate Name:** Talib Mushtaq Dar
**Institution & Roll Identifier:** Not applicable (off-campus applicant)
**GitHub Repository Link:** https://github.com/TalibMushtaq/yubi-bond-pricing-engine
**Target Commit Hash:** See submitted commit SHA (recorded in submission form; Git commits cannot self-reference)

## 1. Problem Definition

- Build a deterministic, high-throughput bond pricing engine for out-of-sample term sheets and
  batch workloads.
- It handles market conventions, day-count fractions (including SEBI ACT/ACT), coupon schedules
  with stubs, clean/dirty pricing, yield solving, risk sensitivities and demand-side price
  elasticity without hardcoded prices or floating-point drift.

## 2. Solution Approach with usecase

- From a user's perspective, the workflow runs in six steps:
  1. Load bond terms and quotes via CSV, JSON, API, MCP or UI.
  2. Build unadjusted schedules backward from maturity, adjust payment dates, compute accrued
     interest.
  3. Price from yield, or solve YTM from clean price via safeguarded Newton-Raphson.
  4. Compute Macaulay/modified duration, convexity, DV01 and yield elasticity.
  5. Process batches deterministically while preserving input order.
  6. Fit a separate demand-elasticity model for secondary market-demand analysis.
- Trade-offs: `Decimal` exactness over float speed; schedules built backward so maturity aligns
  with the final cash flow; demand elasticity kept isolated from bond risk.

## 3. User Interface Design

- `basis` is a 12-column dark/light fixed-income workstation. Prices render as strings at 4 dp
  with expandable exact 40 dp copy; every number crosses the wire as a string (`DecStr`), so
  JavaScript `Number` never touches money.
- Risk gauges are color-coded: DV01 normalized per 100 face and convexity inverted.
- Users can drag an interactive SVG price-yield curve, export formula-safe schedule CSVs, or drop
  a 5,000-row CSV into Portfolio & Compare to overlay 2-5 bond curves.

## 4. System Architecture & Technical Approach

- The core follows a linear pipeline: `market_data -> models -> calendar/day-count -> schedule ->
  pricing/yield_solver -> risk -> batch/CLI`, with `elasticity` separate. A stateless service
  layer (`service.py`, `dto.py`) exposes this frozen core to FastAPI and an MCP `stdio` server.
- Exact math runs in Python `Decimal` (precision 40), rounding only at output boundaries. Dirty
  price is `Σ CF_i/(1+y/m)^(k_i*m/f)` (`k_i=w+i`), accrued follows the bond day count, and clean
  = dirty minus accrued.
- The solver combines analytic derivatives, a shrinking bracket and bisection fallback. Risk uses
  analytic derivatives. Batch runs chunked process pools with index-based reassembly, plus a
  labeled float fast path.

## 5. Invariants, Concurrency & Edge Conditions

- 489 Python tests and 104 UI tests (43 golden cases plus Hypothesis properties).
- Invariants cover price-yield round trips within `1e-10`, price monotonicity, par identity,
  zero-coupon closed-form parity, clean/dirty and accrued bounds, analytic-vs-bump duration/DV01
  checks, cash-flow conservation, and exact parity across HTTP, MCP and direct calls.
- Batch results stay identical across worker counts and chunk sizes, preserving order and
  duplicates.
- Edge cases include leap days, SEBI 365/366 periods, coupon-date and T-1 settlements, weekend
  maturities, EOM, stubs, negative/50% yields, 1-day to 40-year tenors, monthly payouts and
  invalid terms.

## 6. Empirical Benchmarks & Performance Metrics

- Environment: Intel i5-11400H (12 cores), Python 3.12.16, Linux, 8 workers, seed `20261208`.
- `price_from_yield`: p50 `0.0576ms`, p95 `0.0633ms`, p99 `0.0707ms` (`17,156 calls/s`).
- `yield_from_price`: p50 `0.4548ms`, p95 `0.5112ms`, p99 `0.8466ms` (`2,135 calls/s`).
- Exact batch (1/2 workers): `273.2/280.2 bonds/s`; fast path: `641.1/606.5 bonds/s`.
- 2-worker scaling (100/500/1,000): `276.0/277.7/533.1 bonds/s`.
- Fast-vs-exact max relative error (100 cases): `1.17e-14`.

## 7. Trade-Off Analysis & Scalability Limits

- Exact `Decimal` math trades speed for auditability, so the float fast path is opt-in and never
  used for reported money. Process pools help modestly before startup and pickling dominate.
- At 10x scale, two bottlenecks bind: per-row IPC overhead and single-node CPU saturation in the
  `Decimal` loop (plateauing near `900 bonds/s` at 100k bonds).
- Remediation: shard batches horizontally across stateless workers behind a queue/load balancer,
  or port hot kernels to Rust/PyO3 validated against golden fixtures.
- Zero-coupon ICMA stays unsupported pending a reference period.

## 8. AI Assistance Audit Log (Mandatory)

- Tools used: OpenCode (DeepSeek V4.1) and Google Gemini for scaffolding, tests and UI iteration;
  every formula, convention and benchmark was audited personally.
- **SEBI ACT/ACT 366 rule:** AI initially picked 365 vs. 366 by checking whether the settlement
  calendar year was a leap year. Under SEBI rules, 366 applies only when Feb 29 falls inside the
  coupon period. I caught it on leap-boundary periods, rewrote the check around Feb 29 inclusion,
  and added SEBI leap-year tests.
- **40-char `DecStr` cap:** AI capped wire decimal strings at 40 characters, rejecting
  42-character `/price` outputs on `/price -> /yield` round trips. I traced it to the DTO
  validator, raised it to 60, and added round-trip tests.
