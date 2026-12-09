# Yubi Bond Pricing Engine

Deterministic, high-precision bond pricing engine for the Yubi Engineering Campus Challenge,
Problem 1. Python 3.12, `Decimal` arithmetic on the exact path, and no runtime network calls.

> Status: engine, service layer, HTTP API, MCP server and the `par` workbench are built.
> Final fresh-clone verification and submission freeze are pending.

## Quick start

Docker is the reproducible path and the only requirement: no local Python or Node is needed.

```bash
make test   # build the test image and run pytest
make run    # build the runtime image and run the demo
make ui     # build and start the engine + par stack on http://localhost:3000
```

Local development requires Python 3.12 and the pinned dev dependencies:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.lock
make test-local
make run-local
```

## Commands

| Command | Purpose |
|---|---|
| `make run` | Build the runtime image and run the CLI demo |
| `make run-local` | Run the demo with the local Python 3.12 environment |
| `make test` | Run the full test suite in the Docker test image |
| `make test-local` | Run the full test suite locally |
| `make bench` | Quick benchmark; writes gitignored `bench_results.json` |
| `make bench-full` | Larger latency, throughput, scaling and fast-path-error benchmark |
| `make lint` | Ruff checks over `src`, `tests` and `scripts` |
| `make api` | Run the FastAPI service on `127.0.0.1:8000` |
| `make mcp` | Run the MCP stdio server |
| `make ui` | Build and start the Compose stack (engine + `par`) |
| `make smoke-ui` | Build the stack and verify the proxy end to end |
| `make clean` | Remove Python/test caches |

The CLI exposes `python -m bondengine.cli demo`, `batch` and `--version`. Batch pricing reads
bond term sheets plus either a separate quote file or quote columns on the same rows:

```bash
python -m bondengine.cli batch \
  --input data/sample_bonds.csv \
  --quotes data/sample_quotes.csv \
  --settlement 2025-06-16 \
  --workers 1
```

Each row is validated independently: bad rows are reported to stderr and skipped, while valid
rows are priced in input order and written as CSV to stdout or `--output FILE`. The process
exits `0` once the input is read, even when individual rows fail. Add `--mode fast` for the
labeled float throughput path. `--workers` defaults to the CPU count capped at eight.

## HTTP API

The FastAPI adapter is a thin layer over `bondengine.service`; it adds no pricing logic.

```bash
PYTHONPATH=src python -m uvicorn bondengine.api:app --host 127.0.0.1 --port 8000
```

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Status and package version |
| `GET` | `/conventions` | Day counts, business-day conventions, frequencies, Indian defaults |
| `POST` | `/price` | Clean, accrued and dirty price from a yield |
| `POST` | `/yield` | Yield from a clean price |
| `POST` | `/risk` | Duration, convexity, DV01 and yield elasticity |
| `POST` | `/curve` | Price-yield grid plus the exact duration tangent |
| `POST` | `/schedule` | Cash-flow schedule with adjusted payment dates |
| `POST` | `/batch` | CSV upload or JSON rows, with per-row error isolation |
| `GET` | `/sample-portfolio` | Bundled 22-row sample portfolio CSV |

Every decimal travels as a JSON **string** (`"0.0825"`, `"97.4701887461"`); JSON numbers are
rejected with `422` because they are IEEE-754 doubles. Errors use one envelope:
`{"error": {"code": "...", "message": "...", "field": "bond.coupon_rate"}}`. Request bodies and
batches are capped at 5 MB and 5,000 rows by default; `BONDENGINE_MAX_BATCH` and
`BONDENGINE_MAX_BATCH_BYTES` override both.

`POST /batch` accepts `include_risk=true|false` (default `false`) and `mode=exact|fast`
(default `exact`) as query or form flags. Each priced row repeats the full term sheet plus
clean, accrued and dirty prices, and adds modified duration, convexity and DV01 when risk is
requested. `totals` carries a Decimal portfolio summary: min/max/average clean price, average
yield and discount/par/premium counts against face.

## MCP server

`python -m bondengine.mcp_server` serves six read-only tools over stdio: `price_bond`,
`yield_from_price`, `bond_risk`, `cash_flow_schedule`, `list_conventions` and `price_bonds`.
Prices are per 100 face, rates are decimal fractions, dates are `YYYY-MM-DD`, and every number
is returned verbatim as text.

For any stdio MCP client, point it at the launcher. It pins the venv interpreter and
`PYTHONPATH`, so there is no per-client environment setup:

```json
{
  "mcpServers": {
    "bondengine": {
      "command": "/absolute/path/to/yubi-bond-pricing-engine/scripts/mcp.sh"
    }
  }
}
```

Client-specific shapes follow; replace `/absolute/path/...` with this repository.

If your host runs any Python other than 3.12, skip the launcher and use the Docker `stdio`
command, which carries its own pinned interpreter:

```json
{
  "mcpServers": {
    "bondengine": {
      "command": "docker",
      "args": [
        "run", "--rm", "-i", "-e", "PYTHONPATH=/app/src",
        "yubi-bond", "python", "-m", "bondengine.mcp_server"
      ]
    }
  }
}
```

Build the image once with `make run` (or `docker build --target runtime -t yubi-bond .`).

Scripted one-shot pipes should hold stdin open for a moment after the last request
(`{ cat requests.ndjson; sleep 1; } | docker run --rm -i ...`). The stdio transport closes
its write side as soon as it sees EOF, so a client that hangs up immediately can miss the
final response; interactive MCP clients keep the stream open and are unaffected.

Local Python registration (absolute path to this repository):

```json
{
  "mcpServers": {
    "bondengine": {
      "command": "python3.12",
      "args": ["-m", "bondengine.mcp_server"],
      "env": { "PYTHONPATH": "/absolute/path/to/yubi-bond-pricing-engine/src" }
    }
  }
}
```

OpenCode (V2) registers local servers under `mcp.servers`, not `mcpServers`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "bondengine": {
        "type": "local",
        "command": [
          "/absolute/path/to/yubi-bond-pricing-engine/.venv/bin/python",
          "-m",
          "bondengine.mcp_server"
        ],
        "environment": {
          "PYTHONPATH": "/absolute/path/to/yubi-bond-pricing-engine/src"
        },
        "protocol": "legacy"
      }
    }
  }
}
```

Or add it with the CLI, then check it:

```bash
opencode mcp add bondengine --global \
  --env PYTHONPATH=/absolute/path/to/yubi-bond-pricing-engine/src \
  -- /absolute/path/to/yubi-bond-pricing-engine/.venv/bin/python -m bondengine.mcp_server
opencode mcp list
```

`protocol: "legacy"` skips OpenCode's 2026-07-28 probe, which this server predates.
The `mcpServers` snippets here are for Claude Desktop-style clients; the Docker `stdio`
snippet above is the version-independent choice.

Sample prompt: "Price a 100 face, 6.5% half-yearly bond issued 2020-07-15, maturing 2030-07-15,
30E/360, at a 7.1% yield settled 2025-06-16. Quote the clean, accrued and dirty prices exactly
as returned."

## par workbench

`make ui` builds two containers: the engine (FastAPI, internal network only) and `par`
(Next.js on port 3000). Open <http://localhost:3000>.

```text
CLI (cli.py) ──────────────┐
FastAPI (api.py) ──────────┼──► service.py + dto.py ──► bondengine core (pure Decimal)
MCP stdio (mcp_server.py) ─┘                                   ▲
par (Next.js) ──► /api/engine/* proxy ─────────────────────────┘
```

The terminal has three tabs:

- **Pricer** — a structured term sheet beside a live KPI strip, a five-metric risk strip and an
  interactive price-yield curve. Solve price from yield or yield from clean price; the exact
  engine string sits behind an `Exact (40 dp)` popover.
- **Schedule** — the full cash-flow table with adjusted payment dates and a formula-safe CSV
  export.
- **Portfolio & Compare** — drop a CSV (up to 5,000 rows), price it with optional risk, then
  search, filter, sort and page the results. Select 2–5 bonds to compare them side by side and
  overlay their curves on one shared scale.

The browser never prices anything; the Next.js route handler proxies `/api/engine/*` to the
engine, Zod validates every response, and decimals stay strings end to end. Display rounding
is string-only (`formatFixed`), never `Number`. Shareable links encode the whole term sheet in
the query string.

## Architecture flow

```text
data/*.csv or JSON
   -> market_data loaders + Pydantic validation
   -> Bond / Quote models
   -> calendar + day-count + schedule generation
   -> pricing (accrued, clean, dirty)
   -> yield_solver (Newton + bisection fallback)
   -> risk (duration, convexity, DV01, yield elasticity)
   -> batch (chunked process pool, input-order output)
   -> CLI demo
elasticity -> secondary demand model from (price, quantity) observations
```

Exact money uses a 40-digit local `Decimal` context and rounds only at output boundaries.
`price_from_yield` uses the street convention
`P_dirty = Σ CF_i / (1 + y/m)^(k_i m/f)` with `k_i = w + i`; clean price is dirty minus
accrued interest. The yield solver uses an analytic derivative, relative price tolerance,
a shrinking bracket and bisection fallback. Risk measures use analytic first and second
derivatives. Golden fixtures are independent references, not generated by the engine.

## Data

- `data/sample_bonds.csv`: 14 synthetic bonds covering annual, semiannual, quarterly and
  monthly coupons, zero-coupon, SEBI/30E/ACT365/30US conventions, EOM, stubs and leap years.
- `data/sample_quotes.csv`: yields and clean-price-only quotes; the demo solves the latter.
- `data/sample_demand.csv`: 10 positive price/quantity observations for the secondary
  demand-elasticity model.
- `data/sample_portfolio.csv`: 22 rows (20 valid NCDs, G-Secs, quarterly and zero-coupon
  bonds, plus 2 deliberately malformed rows) for the portfolio review workspace.
- The demo uses a fixed settlement of `2025-06-16`. All sample data is synthetic and fixed.
- The demand model is a labeled secondary assumption; primary bond yield elasticity is in
  `risk.py`.

## Layout

```text
src/bondengine/   engine modules, service layer, CLI, HTTP API and MCP server
ui/               par workbench: Next.js app, proxy route, components and tests
tests/            unit, invariant, golden-parity, service, API, MCP and batch tests
data/             synthetic term sheets, quotes and demand observations
scripts/          golden-fixture generator and benchmark harness
```

## Reproducibility

- Runtime and development dependencies are fully pinned with `==`; Node dependencies are
  pinned exactly and installed with `npm ci`.
- Every Docker base image, Python and Node, is pinned by tag and manifest digest.
- Exact-path money calculations use `Decimal`; rounding happens only at output boundaries.
- Golden fixtures are generated with `scripts/gen_golden.py` using
  `scripts/requirements-golden.txt` (`QuantLib==1.44`); QuantLib is not a runtime or Docker
  dependency.
- The package is imported from `src/` via `PYTHONPATH`; it is not installed into
  site-packages during development, tests or the Docker run.
- `make run`, `make test` and `make bench` need no Node, UI or Compose stack; only
  `make ui` and `make smoke-ui` touch the browser layer.
- Tests cover 43 golden cases, Hypothesis invariants, explicit edge cases and batch
  determinism across worker counts and chunk sizes.

## Known limitations

- Zero-coupon bonds with `ACT_ACT_ICMA` are unsupported because ICMA requires a coupon
  reference period. A policy is needed before enabling that combination.
- Batch scaling plateaus above four workers on the current machine; process startup,
  pickling and memory overhead dominate.
- The CLI single-bond flag commands are not implemented; `batch` covers CSV/JSON pricing and
  the library APIs remain available directly.
- Demand elasticity is a market-demand illustration, not a substitute for bond risk.
