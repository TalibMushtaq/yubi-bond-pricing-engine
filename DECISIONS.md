# Decisions

One line per ambiguity. `VERIFY` marks a market-convention assumption that still needs checking
against a primary source.

| Date | Question | Choice | Reason |
|---|---|---|---|
| 2026-12-08 | Which Python runtime is used for verified runs? | Python 3.12 via `python:3.12-slim-bookworm` | The engine targets Python 3.12; the host also has 3.14, so Docker is the reproducible runtime. |
| 2026-12-08 | How are dependencies pinned? | Exact versions from a clean `pip freeze` inside the pinned Python 3.12 image, all with `==` | Reproducible builds and no floating ranges. |
| 2026-12-08 | Is the package installed into site-packages? | No; `src/` is placed on `PYTHONPATH` for local runs, tests and Docker | Avoids an editable-install step while the engine is being built. |
| 2026-12-08 | Docker base image pinning | Tag plus manifest digest `sha256:44cf1793...` | The tag alone is mutable; the digest resolves to the intended multi-arch image. |
| 2026-12-08 | Lint tool | `ruff==0.17.6`, pinned in the dev lock | One tool covers formatting checks and lint rules. |
| 2026-12-08 | Zero-coupon representation | `frequency == 0` requires `coupon_rate == 0` and no `first_coupon_date` | A coupon-bearing or coupon-dated term sheet with zero frequency is contradictory. |
| 2026-12-08 | Float inputs to money and rate fields | Rejected at the Pydantic boundary; use `Decimal`, strings or integers | Stops binary floating-point error before the exact path starts. |
| 2026-12-08 | Quote with both clean price and yield | Allowed; at least one is required | Market-data files may carry either representation, or both. |
| 2026-12-08 | Default coupon and maturity business-day conventions | `FOLLOWING` for coupons, `PRECEDING` for maturity | Spec default; `VERIFY` against SEBI practice before relying on it. |
| 2026-12-08 | Result-model context | `PriceResult` and `RiskResult` carry `bond_id`, `settlement` and `yield_rate` | Keeps CLI and batch output traceable without a side lookup. |
| 2026-12-08 | PriceResult consistency | Enforce `dirty_price == clean_price + accrued_interest` exactly | Makes the clean/dirty invariant hold at the result boundary. |
| 2026-12-08 | Error type for direct model construction | Pydantic `ValidationError`; loaders will wrap it in `InvalidTermSheetError` | Uses Pydantic's standard boundary behavior while keeping a typed error for CSV/JSON input. |
| 2026-12-08 | `THIRTY_360_US` variant | US/SIA rules: last-day-of-February start becomes 30, 31st adjustments, and the end-of-February end adjustment when both dates are February month-ends | Matches the `THIRTY_360_US` name and QuantLib `Thirty360.USA`; the plain ISDA bond-basis variant has no February rule. |
| 2026-12-08 | `THIRTY_E_360` February behaviour | No February adjustment; a 28 Feb to 29 Feb 12-month period can produce 361 days | Standard 30E/360. The 12-month cap invariant is tested on `THIRTY_360_US`; `VERIFY` if the evaluator expects a capped variant. |
| 2026-12-08 | `ACT_ACT_ICMA` reference period | `ref_start`/`ref_end` must bracket the calculation period; one reference coupon period per call | The public signature has no schedule, so the schedule layer will split long or short stubs. |
| 2026-12-08 | `ACT_ACT_SEBI` coupon-year start and denominator | Coupon years start on the issue/allotment anniversary; every coupon in a coupon year uses that year's actual length in days as its denominator | `VERIFY`: aligns with the SEBI per-coupon-year rule; for non-29-Feb anchors this is 366 iff 29 Feb lies in the year. |
| 2026-12-08 | `ACT_ACT_SEBI` 29 Feb anchor policy | Anniversaries are generated from the original anchor with the day clamped to month-end; the denominator is the actual coupon-year length, so a full 29 Feb-anchored coupon year is exactly 1 | `VERIFY`: the circular does not address 29 Feb anchors. |
| 2026-12-08 | `ACT_ACT_SEBI` tenors not covering whole years | Split the period at coupon-year boundaries; each segment uses its own coupon-year denominator and the Decimal segments are summed | `VERIFY`: the circular does not spell out partial-coupon-year tenors. |
| 2026-12-08 | SEBI Decimal exactness and money policy | Full coupon years and the exact 2016 cases use exact equality; non-uniform split sums are asserted within `1e-35`. Pricing and accrued-interest money uses `face * rate * days / denominator` with one division and rounding only at the output boundary | Finite Decimal division cannot represent 1/365 exactly, and summing rounded year fractions would compound the error. |
| 2026-12-08 | `price_from_yield` compounding default | Coupon frequency for coupon bonds; annual for zero-coupon bonds | Spec default. |
| 2026-12-08 | Settlement exactly on maturity | Clean and dirty price equal redemption; accrued interest is zero | `VERIFY`: exact-maturity trade convention; avoids a zero-remaining-cash-flow price. |
| 2026-12-08 | Zero-coupon terminal value | Uses `redemption`, not `face` | Redemption is the actual cash flow at maturity. |
| 2026-12-08 | Price output precision | `PriceResult` stores unrounded Decimal values; presentation rounds later | Preserves the clean/dirty identity and avoids mid-calculation rounding. |
| 2026-12-08 | Accrued-interest money path | Simple conventions and ICMA use `face * rate * days / denominator`; ISDA and SEBI sum one-division money per year/coupon-year segment | Implements the one-division policy without multiplying a summed rounded year fraction. |
| 2026-12-08 | Yield solver tolerance and bracket | Relative price tolerance `1e-22 * max(target, 1e-12)` (about `1e-20` at price 100), plus yield accuracy `1e-14`; lower bound `-0.99+1e-12`; upper bound expands 5, 10, 20, ... to a cap of 1000; maximum 100 iterations | Absolute price tolerance alone is unsafe for tiny prices; yield accuracy is the real acceptance test. |
| 2026-12-08 | Yield solver seed | Current yield (`annual coupon / clean price`) for coupon bonds; coupon rate otherwise | Deterministic seed; bisection fallback handles Newton failure. |
| 2026-12-08 | Settlement exactly on maturity in the yield solver | Raise `NoConvergenceError` because price is independent of yield | `VERIFY`: exact-maturity trade convention; consistent with pricing returning redemption. |
| 2026-12-08 | Non-positive target dirty price | Raise `NoConvergenceError` | No positive dirty-price solution exists; matches the specified non-convergent-price edge case. |
| 2026-12-08 | 1-day zero-coupon test interpretation | Compounded annual yield at a 2%-below-par 1-day price is about 1593%, so it exceeds the 1000% cap; a 7.3 yield corresponds to about `99.4219` | The engine uses compounded yield, not simple annualized yield; the cap-failure and 7.3 tests are kept as distinct cases. |
| 2026-12-08 | Solver cash-flow ladder | Precompute `(amount, exponent)` pairs per `(bond, settlement, compounding)` and evaluate only yield-dependent discounting during solves | Removes repeated schedule construction from every Newton/bisection step. |
| 2026-12-08 | Pricing helper visibility | Public `compounding_frequency`, `cash_flow_ladder`, `dirty_price_and_derivative` and `dirty_price_and_derivative_from_ladder` | The solver should not import underscore-prefixed internals. |
| 2026-12-08 | Risk-measure basis | Duration, convexity, DV01 and yield elasticity use the dirty price per 100 face; general compounding `m` applies | Matches the specified risk formulas; zero-coupon bonds use annual compounding. |
| 2026-12-08 | Risk at maturity | All risk measures are zero when settlement equals maturity | No remaining cash flows. |
| 2026-12-08 | Risk bump checks | Modified duration, convexity and DV01 are cross-checked against central repricing at ±1 bp and ±10 bp; the 10 bp duration tolerance is `2e-4` because of finite-difference truncation | Documents the numerical comparison tolerance rather than hiding it. |
| 2026-12-08 | Market-data parsing | CSV and JSON are accepted; JSON numbers use `parse_float=Decimal`; unknown columns are ignored; Pydantic validation errors are wrapped in `InvalidTermSheetError` with file/row context | Preserves exact decimals and gives actionable input errors. |
| 2026-12-08 | Sample data and demo settlement | Fourteen synthetic bonds cover frequencies 0/1/2/4/12, SEBI/30E/ACT365/30US conventions, EOM, stubs and a leap-year case; the demo uses a fixed settlement of 2025-06-16 | Keeps the demo deterministic and ensures every sample bond is alive at settlement. |
| 2026-12-08 | Quote settlement input | `Quote` carries price/yield only; settlement is supplied by the caller | Keeps market data separate from the explicit settlement input. |
| 2026-12-08 | CLI demo scope | The demo prints pricing, risk, invariant checks and a mini benchmark, and loads demand observations; elasticity metrics are deferred to the elasticity module | Preserves the build order; the final demo will include the elasticity section. |
| 2026-12-09 | Golden fixture provenance | 43 cases: 36 from QuantLib 1.44 schedules/cash flows and 7 hand references for SEBI, stubs and zero-coupon; generated by `scripts/gen_golden.py` | QuantLib supplies independent schedules/cash flows; hand references cover conventions QuantLib cannot express. |
| 2026-12-09 | Golden parity tolerance | `1e-8` for QuantLib-cashflow cases; `1e-18` for hand cases | QuantLib cash-flow amounts are floats; hand references are exact Decimal. |
| 2026-12-09 | QuantLib own-price cross-check | Not used as the golden value; the fixture applies the spec pricing formula to QuantLib cash flows | QuantLib's own clean price uses a different EOM discounting path for some conventions; its cash flows and day counts remain independent references. |
| 2026-12-09 | Golden regeneration dependency | `scripts/requirements-golden.txt` pins `QuantLib==1.44`; it is not a runtime or Docker dependency | Golden generation is a one-off validation step. |
| 2026-12-09 | Hypothesis test settings | `max_examples=30`, `derandomize=True`, `deadline=None` | Keeps property tests reproducible and bounded in runtime. |
| 2026-12-09 | Par-identity property scope | Use regular 30E/360 bonds with day-15 coupon dates | Isolates the coupon-equals-yield identity from day-of-month clamping artifacts. |
| 2026-12-09 | Risk property tolerances | Duration vs 1 bp uses `5e-5`; DV01 vs +1 bp uses 1% relative | Finite-difference truncation and convexity scale with maturity. |
| 2026-12-09 | Batch determinism/order | Results are written back by original chunk index; output order equals input order for any worker count or chunk size | Ordering must not depend on process completion order. |
| 2026-12-09 | Batch worker default | `workers=None` uses `min(cpu_count, 8)`; sequential when one worker or one chunk; process pools prefer `fork` on Linux | Bounds resource use while keeping small batches cheap. |
| 2026-12-09 | Batch fast path | `exact=False` discounts the exact cash-flow ladder with binary floats and is clearly labeled non-exact; tests require `1e-9` relative agreement | Optional throughput path without adding numpy; the quick benchmark measured `1.17e-14` maximum relative error. |
| 2026-12-09 | Zero-coupon with `ACT_ACT_ICMA` | Not resolved: ICMA needs a coupon reference period, so pricing such a bond raises `UnsupportedConventionError`. The benchmark generator pairs zero-coupon bonds with `ACT_365F` | `VERIFY`: decide whether to reject this combination at the model boundary or define a reference period. |
| 2026-12-09 | Benchmark modes | `make bench` is quick (2,000 price / 200 yield latency samples, 200-bond batches); `make bench-full` uses 10,000 / 10,000 and 1k/10k/100k scaling | `make run` stays fast while the full harness can measure seriously. |
| 2026-12-09 | Benchmark output | `scripts/bench.py` prints a table and writes `bench_results.json`, which is gitignored | Generated numbers must never be committed or hand-edited. |
| 2026-12-08 | Day-count date interval | Actual days use `end - start` (start included, end excluded) | Standard calendar-day difference. |
| 2026-12-08 | Calendar defaults | Saturday/Sunday weekends plus an optional explicit holiday set | Matches the specified `WeekendCalendar` and `ExplicitHolidayCalendar`; no Mumbai holiday list is bundled. |
| 2026-12-08 | Coupon schedule anchor | Generate regular dates backward from maturity; an explicit `first_coupon_date` overrides the first coupon and creates the first stub | Guarantees the last flow is maturity and keeps regular dates aligned with the redemption date. |
| 2026-12-08 | End-of-month schedules | Generated regular dates use `relativedelta(..., day=31)` when `end_of_month` is set; an explicit first coupon date is used as supplied | Produces 28/29 February and 30/31 month-ends without silently rewriting term-sheet input. |
| 2026-12-08 | Coupon amount calculation | `face * coupon_rate * year_fraction(accrual_start, accrual_end)`; stubs are prorated and no intermediate rounding is applied | Keeps cash-flow conservation and computes amounts on the unadjusted schedule. |
| 2026-12-08 | Payment-date adjustment | Accrual dates stay unadjusted; coupons use `coupon_bdc`, the final flow uses `maturity_bdc` | Payment adjustment must never change the coupon amount. |
| 2026-12-08 | `previous_next_coupon` boundary cases | Before the first coupon, previous is the issue date; on a coupon date it returns that date and the next coupon; at maturity it returns maturity twice | Gives zero accrued interest on a coupon date and a usable boundary for the first accrual period. |
| 2026-12-08 | ACT/ACT ICMA schedule support | Quasi-coupon dates are generated from maturity, including one date on or before issue; long first stubs are split across reference periods | Keeps ICMA coupon amounts correct for regular, short and long first coupons. |

Business-day defaults and day-count convention choices are recorded above. Pricing and risk
choices will be added as each module lands, with `VERIFY` where the source text still needs
checking.
