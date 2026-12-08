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

No market-convention assumptions have been chosen yet. Future day-count, business-day and
elasticity decisions will be recorded here, with `VERIFY` where the source text still needs
checking.
