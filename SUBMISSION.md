Submission Header: Problem 1 - High-Precision Bond Pricing Engine
Candidate Name: Talib Mushtaq Dar
Institution & Roll Identifier: Not applicable (off-campus applicant)
GitHub Repository Link: https://github.com/TalibMushtaq/yubi-bond-pricing-engine
Target Commit Hash: See submitted commit SHA (recorded in submission form; Git commits cannot self-reference)

1. Problem Definition
Build a deterministic, high-throughput bond pricing engine for out-of-sample term sheets and
stress workloads: conventions, coupon schedules and stubs, clean/dirty prices, yield solving,
risk, batch throughput and price elasticity, all explainable and free of hardcoded prices.

2. Solution Approach with usecase
1. Load synthetic or out-of-sample terms and quotes from CSV/JSON.
2. Build unadjusted schedules, adjust payment dates, compute accrued interest.
3. Price from yield or solve yield from clean price with Newton/bisection.
4. Report duration, convexity, DV01 and yield elasticity.
5. Price or yield-solve batches with deterministic input-order output.
6. Fit demand elasticity for the secondary market-demand view.
Trade-offs: Decimal exactness over float speed; maturity-backward schedules so maturity is
the final cash flow; a labeled secondary demand model, not a bond-risk substitute.

3. User Interface Design
`basis` is a 12-column dark/light institutional fixed-income terminal. Prices display as strings
at 4 dp with expandable exact 40 dp copy; every value travels as zero-float `DecStr`, so no
JavaScript `Number` touches money. Risk gauges are color-coded and face-normalized: DV01 in
price points per 100 face, convexity on an inverted scale. The Pricer tab pairs the term sheet
with an interactive SVG price-yield curve; the Schedule tab exports formula-safe CSV; Portfolio
& Compare prices a 5,000-row drag-and-drop CSV and overlays 2-5 bonds on one shared axis.

4. System Architecture & Technical Approach
`market_data -> validated models -> calendar/day-count -> schedule -> pricing/yield_solver
-> risk -> batch/CLI`; elasticity is separate. `service.py` wraps the same functions for HTTP
and MCP; `dto.py` keeps decimals as strings on the wire. Exact money uses Decimal at precision
40, rounding only at output boundaries. Dirty price is `Σ CF_i / (1+y/m)^(k_i m/f)`,
`k_i = w+i`; accrued follows the bond day count; clean = dirty minus accrued. The solver uses
the analytic derivative, relative tolerance, a shrinking bracket and bisection fallback. Risk
uses analytic first and second derivatives. Batch uses chunked process pools with index-based
reassembly; the float fast path is labeled.

5. Invariants, Concurrency & Edge Conditions
489 Python tests and 104 UI tests cover yield/price round trips within 1e-10, monotonic
prices, par identity, zero-coupon closed form, clean/dirty identity and accrued bounds,
convexity, duration/DV01 bump checks, cash-flow conservation and schedule ordering. Service,
HTTP and MCP tests compare each transport with direct engine calls. Batch
results are identical across worker counts and chunk sizes, preserving duplicates and input
order. Edge cases cover leap days, coupon-date settlement, one day before coupon, maturity,
weekend maturity, EOM, stubs, zero-coupon, near-zero/negative/50% yields, 1-day and 40-year
bonds, frequency 12, invalid terms and non-convergence. Golden parity covers 43 cases.

6. Empirical Benchmarks & Performance Metrics
Benchmark: 11th Gen Intel i5-11400H, 12 cores, Python 3.12.16, Linux, 8 workers, seed 20261208. `price_from_yield`: p50 0.0576 ms, p95 0.0633 ms, p99 0.0707 ms, 17,156
calls/s. `yield_from_price`: p50 0.4548 ms, p95 0.5112 ms, p99 0.8466 ms, 2,135 calls/s.
Exact batch at 1/2 workers: 273.2/280.2 bonds/s; fast path: 641.1/606.5 bonds/s. Scaling at
2 workers: 100/500/1,000 = 276.0/277.7/533.1 bonds/s. Fast-vs-exact maximum relative error
over 100 cases: 1.17e-14.

7. Trade-Off Analysis & Scalability Limits
Decimal gives exactness but is slower; the float fast path is throughput-only and never used
for reported money. Process pools help to a small worker count, then regress because startup,
pickling and memory overhead dominate. At 10x volume two bottlenecks bind: Python process and
IPC overhead per batch row, and single-node CPU saturation inside the `Decimal` batch loop,
where the 100k batch plateaus near 900 bonds/s. Remediation: stateless workers behind a queue
and load balancer so batches shard horizontally, or hot kernels in Rust/PyO3 with proven exact
decimal parity against the golden fixtures. Zero-coupon ICMA stays unsupported pending a
reference period.

8. AI Assistance Audit Log
Tools used: OpenCode agent on the DeepSeek V4.1 model for code, tests, docs and UI; the
candidate reviewed every formula, fixture and benchmark.
Flawed output 1: AI-written service DTOs capped decimal text at 40 characters, but the engine
emits 40 significant digits, so a 42-character `/price` clean price was rejected when fed
back into `/yield`, breaking round trips. Root cause: the cap was sized for display, not the
engine's output. Fix: raised to 60 with the reason in a comment, plus Hypothesis
`/price -> /yield` round-trip tests.
Flawed output 2: the UI left `Redemption` stuck on a stale `Face` value and pushed raw
42-digit strings into the headline, wrapping the layout. Fix: redemption follows face until
overridden, and display rounding is string-only 4 dp with the exact value in a popover.
