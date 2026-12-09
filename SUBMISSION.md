Submission Header: Problem 1 - High-Precision Bond Pricing Engine
Candidate Name: Talib Mushtaq Dar
Institution & Roll Identifier: Alva's Institute of Engineering and Technology | TODO(owner: roll number)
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
`python -m bondengine.cli demo` loads the bundled synthetic data and prints prices, risk,
invariant checks, a mini benchmark and demand elasticity. `market_data` accepts CSV or JSON;
`price_batch` and `yield_batch` are the batch APIs. Single-bond CLI flags and CSV batch output
remain a known gap.

4. System Architecture & Technical Approach
`market_data -> validated Bond/Quote models -> calendar/day-count -> schedule ->
pricing/yield_solver -> risk -> batch/CLI`; elasticity is separate. Exact money uses Decimal
at precision 40 with local contexts and output-boundary rounding. Dirty price is
`Σ CF_i / (1+y/m)^(k_i m/f)`, where `k_i = w+i`; accrued interest follows the bond day count;
clean = dirty minus accrued. The solver uses the analytic derivative, relative price
tolerance, a shrinking bracket and bisection fallback. Risk uses analytic first and second
derivatives. Batch uses chunked process pools and index-based reassembly; the optional float
fast path is clearly labeled.

5. Invariants, Concurrency & Edge Conditions
377 automated tests cover yield/price round trips within 1e-10, monotonic prices, par
identity, zero-coupon closed form, clean/dirty identity and accrued bounds,
convexity/tangent behavior, duration/DV01 bump checks, cash-flow conservation and schedule
ordering. Batch results are identical across worker counts and chunk sizes, preserving
duplicates and input order. Edge cases include leap days, coupon-date settlement, one day
before coupon, maturity, weekend maturity, EOM, short/long stubs, zero-coupon,
near-zero/negative/50% yields, 1-day and 40-year bonds, frequency 12, invalid terms and
non-convergence. Golden parity covers 43 cases.

6. Empirical Benchmarks & Performance Metrics
Full benchmark on an 11th Gen Intel i5-11400H, 12 cores, Python 3.12.16, Linux, 8 workers,
seed 20261208. `price_from_yield`: p50 0.0543 ms, p95 0.0602 ms, p99 0.0979 ms, 17,976
calls/s. `yield_from_price`: p50 0.4197 ms, p95 0.4458 ms, p99 0.4774 ms, 2,354 calls/s.
Exact batch at 4 workers: 916.3 bonds/s; fast path: 2,185.2 bonds/s. Scaling at 4 workers:
1k/10k/100k = 487.6/965.4/895.5 bonds/s. Fast-vs-exact maximum relative error over 1,000
cases: 2.22e-14. Full run: 2m37s.

7. Trade-Off Analysis & Scalability Limits
Decimal gives exactness and explainability but is slower; the float fast path is
throughput-only and never used for reported money. Process pools help up to four workers
here; eight workers regress because startup, pickling and memory overhead dominate. At 10x
volume, the 100k batch already plateaus near 900 bonds/s; fixes are larger chunks, persistent
workers, shared-memory ladders and vectorized fast paths. Zero-coupon ICMA is intentionally
unsupported until a reference period is defined.

8. AI Assistance Audit Log
Tools used: an AI coding agent (OpenCode) for planning, implementation, tests and documentation.
Example A (SEBI leap-year denominator): commit 5b4d9c1 used February 29 in each individual
accrual period, producing inconsistent denominators for the two halves of the 2016 leap
coupon year. Commit 80feee2 corrected this by anchoring coupon years to the issue date; tests
now enforce 182/366 and 184/366 and 29-Feb anchors. Diagnosis: the rule is per coupon year,
not per accrual period.
Example B (yield solver robustness): commit 03e121b used a fixed 5.0 upper yield bound and
failed for high-yield short-duration bonds. Commit 1e34f77 added geometric bracket expansion
to a 1000 cap, cash-flow ladder reuse, shrinking brackets and stronger convergence checks.
Diagnosis: fixed brackets are not robust; expansion plus bisection fallback is.
TODO(owner): confirm this factual draft and add any personal attestation required.
