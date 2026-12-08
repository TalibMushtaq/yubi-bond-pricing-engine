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

Business-day defaults are recorded above. Day-count, schedule and elasticity choices will be
added here as each module lands, with `VERIFY` where the source text still needs checking.
