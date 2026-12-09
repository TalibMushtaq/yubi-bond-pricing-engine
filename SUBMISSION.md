Submission Header: Problem 1 - High-Precision Bond Pricing Engine
Candidate Name: Talib Mushtaq Dar
Institution & Roll Identifier: Off-campus applicant | N/A
GitHub Repository Link: TODO(owner)
Target Commit Hash: TODO(owner)

1. Problem Definition
Build a deterministic, high-throughput bond pricing engine for out-of-sample term sheets and
stress workloads. It must handle market data, day-count and business-day conventions, coupon
schedules and stubs, clean/dirty prices, yield solving, risk, batch throughput and price
elasticity, while remaining explainable and free of hardcoded prices.

2. Solution Approach with usecase
1. Load synthetic or out-of-sample bond terms and quotes from CSV/JSON.
2. Generate unadjusted coupon schedules, adjust payment dates and compute accrued interest.
3. Price from yield or solve yield from clean price with Newton/bisection.
4. Report duration, convexity, DV01 and yield elasticity.
5. Price or yield-solve batches with deterministic input-order output.
6. Fit demand elasticity for the secondary market-demand view.
Trade-offs: Decimal exactness over float speed on the primary path; maturity-backward
schedules to guarantee maturity as the final cash flow; a clearly labeled secondary demand
model rather than pretending demand elasticity is bond risk.

3. User Interface Design
`par` is a dense fixed-income terminal: a Pricer with live price, risk and an interactive
curve; a Schedule tab; and a Portfolio & Compare workspace that prices a 5,000-row CSV,
filters and sorts it, and overlays 2–5 bonds' curves. Decimals stay strings end to end; the
FastAPI and MCP adapters share one service layer.

4. System Architecture & Technical Approach
`market_data -> validated Bond/Quote models -> calendar/day-count -> schedule ->
pricing/yield_solver -> risk -> batch/CLI`; elasticity is separate. `service.py` wraps the
same functions for HTTP and MCP, and `dto.py` keeps every decimal a string on the wire.
Exact money uses Decimal at precision 40 with local contexts and output-boundary rounding.
Dirty price is
`Σ CF_i / (1+y/m)^(k_i m/f)`, where `k_i = w+i`; accrued interest follows the bond day count;
clean = dirty minus accrued. The solver uses the analytic derivative, relative price
tolerance, a shrinking bracket and bisection fallback. Risk uses analytic first and second
derivatives. Batch uses chunked process pools and index-based reassembly; the optional float
fast path is clearly labeled.

5. Invariants, Concurrency & Edge Conditions
489 Python tests and 49 UI tests cover yield/price round trips within 1e-10, monotonic
prices, par identity, zero-coupon closed form, clean/dirty identity and accrued bounds,
convexity/tangent behavior, duration/DV01 bump checks, cash-flow conservation and schedule
ordering. Service, HTTP and MCP tests compare every transport with direct engine calls. Batch results are identical across worker counts and chunk sizes, preserving
duplicates and input order. Edge cases include leap days, coupon-date settlement, one day
before coupon, maturity, weekend maturity, EOM, short/long stubs, zero-coupon,
near-zero/negative/50% yields, 1-day and 40-year bonds, frequency 12, invalid terms and
non-convergence. Golden parity covers 43 cases.

6. Empirical Benchmarks & Performance Metrics
Quick benchmark on an 11th Gen Intel i5-11400H, 12 cores, Python 3.12.16, Linux, 8 workers,
seed 20261208. `price_from_yield`: p50 0.0576 ms, p95 0.0633 ms, p99 0.0707 ms, 17,156
calls/s. `yield_from_price`: p50 0.4548 ms, p95 0.5112 ms, p99 0.8466 ms, 2,135 calls/s.
Exact batch at 1/2 workers: 273.2/280.2 bonds/s; fast path: 641.1/606.5 bonds/s. Scaling at
2 workers: 100/500/1,000 = 276.0/277.7/533.1 bonds/s. Fast-vs-exact maximum relative error
over 100 cases: 1.17e-14.

7. Trade-Off Analysis & Scalability Limits
Decimal gives exactness and explainability but is slower; the float fast path is
throughput-only and never used for reported money. Process pools help up to a small worker
count here; additional workers regress because startup, pickling and memory overhead
dominate. At 10x volume, the 100k batch already plateaus near 900 bonds/s; fixes are larger
chunks, persistent workers, shared-memory ladders and vectorized fast paths. Zero-coupon ICMA
is intentionally unsupported until a reference period is defined.

8. AI Assistance Audit Log
Tools used: TODO(owner).
TODO(owner: write one real flawed-AI example in your own words).
