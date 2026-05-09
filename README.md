# 📊 Financial Advisor Dashboard

> Backend for a financial advisor dashboard — a DuckDB-powered data-processing job that produces three headline analytics (Q1 total AUM / Q2 top securities / Q3 per-custodian leaderboard), plus a FastAPI JSON layer exposing the underlying advisors, accounts, and securities — with an AI layer powered by **Anthropic Claude** (direct API or **AWS Bedrock**).

[![build](https://github.com/benichou/financial-advisor-dashboard/actions/workflows/build.yml/badge.svg)](https://github.com/benichou/financial-advisor-dashboard/actions/workflows/build.yml)
[![tests](https://github.com/benichou/financial-advisor-dashboard/actions/workflows/test.yml/badge.svg)](https://github.com/benichou/financial-advisor-dashboard/actions/workflows/test.yml)
[![lint](https://github.com/benichou/financial-advisor-dashboard/actions/workflows/lint.yml/badge.svg)](https://github.com/benichou/financial-advisor-dashboard/actions/workflows/lint.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-OLAP-FFF000?logo=duckdb&logoColor=black)
![Anthropic](https://img.shields.io/badge/Anthropic-Claude-CC785C?logo=anthropic&logoColor=white)
![AWS Bedrock](https://img.shields.io/badge/AWS-Bedrock-FF9900?logo=amazonaws&logoColor=white)
![License](https://img.shields.io/badge/license-proprietary-lightgrey)

> **Overview.** This repo invests in depth and product fit. The core Q1/Q2/Q3 + entity API endpoints come with production-shaped polish — typed end-to-end, RFC 7807 errors, `Decimal`-only money handling, idempotent ingest, an AUM-reconciliation invariant test, an end-to-end smoke-test harness, structured logging, ERD docs, CI/CD, Docker. Three additional layers build on top of the core endpoints to showcase how the schema and analytics layer extend gracefully when richer data and use cases are added:
>
> - **(a) AI-powered NL queries** via Anthropic Claude (direct API or AWS Bedrock) — `POST /api/v1/ask` and `GET /api/v1/advisors/{id}/brief`. A natural-language analytics gateway and proactive meeting-prep narrative for an advisor-facing command center. Demonstrates a money-safety boundary (validator rejects any dollar figure not grounded in a tool result).
> - **(b) Historical valuation tracking** for private holdings — a `valuation_events` table + `/api/v1/securities/{ticker}/valuation-history` endpoint, extending the `unitPrice`-on-holding model into a time-series view.
> - **(c) Risk / industry / geography / liquidity exposure breakdowns** — `/api/v1/insights/portfolio-by-{dimension}` endpoints, powered by nullable enrichment fields on `securities` that gracefully degrade to `unknown` when input data carries only the core fields.
>
> The core endpoints (Q1/Q2/Q3 + entity API) sit above the **"AI features"** section; the additional layers are clearly labeled throughout.

---

## Quickstart

Four commands to a running, verified API:

```bash
# 1. Install dependencies (uv handles the venv)
uv sync

# 2. Process the data — ingests JSON → DuckDB tables and prints the 3
#    required analytics answers on stdout (Q1 total AUM, Q2 top securities,
#    Q3 custodian leaderboard)
uv run advisor-process \
  --advisors=data/advisors.json \
  --accounts=data/accounts.json \
  --securities=data/securities.json \
  --valuation-events=data/valuation_events.json   # optional

# 3. Start the API (leave running in this terminal)
uv run uvicorn financial_advisor_dashboard.api.app:app --reload

# 4. In a SECOND terminal — smoke-test every endpoint end-to-end
uv run python scripts/smoke_test.py
```

Step 4 hits all 21 public endpoints in sequence with colored pass/skip/fail
output. Expected: **21/21 passed** when AWS Bedrock or
`ANTHROPIC_API_KEY` is configured; **19/21 with 2 skipped** otherwise (the
two LLM endpoints serve `503 application/problem+json` and the script
treats those as "skipped", not "failed").

Then visit:
- **`http://localhost:8000/docs`** — interactive Swagger UI (try out any endpoint)
- **`http://localhost:8000/api/v1/stats/total-aum`** — Q1 answer
- **`http://localhost:8000/api/v1/stats/top-securities`** — Q2 answer
- **`http://localhost:8000/api/v1/stats/custodians/leaderboard`** — Q3 answer

### Interactive testing in Swagger UI

Click **"Try it out"** on any endpoint at `/docs`. Path parameters and the
`/ask` request body have **curated example dropdowns** — no need to look up
valid IDs first:

| Endpoint | Dropdown values |
|---|---|
| `/api/v1/stats/custodians/{name}/leaderboard` | Schwab · Pershing · Fidelity · BNY Mellon |
| `/api/v1/advisors/{advisor_id}` (+ `/accounts`, `/brief`) | "Advisor 1 (Allison Hill)" · "Advisor 4" |
| `/api/v1/accounts/{number}` | 54629892 (from seeded fixtures) |
| `/api/v1/securities/{ticker}` (+ `/valuation-history`) | AAPL · ICLN · HEMCX |
| `POST /api/v1/ask` (request body) | 6 named scenarios — single-tool / multi-tool / top-exposures / portfolio-breakdown / data-quality / out-of-scope-refusal |

Pick a dropdown option, click **Execute**, see the response inline. The
`/ask` body dropdown is the fastest way to demo the full agentic loop —
"Multi-tool chain" is the best showcase.

## Testing with your own data files

The `advisor-process` CLI accepts custom input paths. To test with your own data:

```bash
uv run advisor-process \
  --advisors=/path/to/your/advisors.json \
  --accounts=/path/to/your/accounts.json \
  --securities=/path/to/your/securities.json
```

The ingest is **idempotent** (`CREATE OR REPLACE TABLE` semantics). Re-running with new data fully replaces the previous load. The `valuation-events` file is optional — if absent, holdings use the `unitPrice` from the input as their current valuation.

After re-ingesting, re-run `uv run python scripts/smoke_test.py` to verify every endpoint still responds correctly with the new data — the smoke test discovers advisor IDs, account numbers, and tickers dynamically from the list endpoints, so it works against any seeded dataset (no fixture IDs hardcoded).

## Architecture

```
data/*.json                                          (input feeds)
    │
    ▼  DuckDB read_json + UNNEST + DECIMAL casts
DuckDB tables  (advisors, advisor_custodians, accounts, holdings, securities, valuation_events)
    │
    ▼  raw SQL via stdlib `duckdb` connection
Analytics layer  (Q1, Q2, Q3 + advisor_summary, security_detail, data_quality, insights)
    │
    ▼
FastAPI routers  (stats, advisors, accounts, securities, insights)
    │
    ▼
JSON responses  (consumer-shaped for a dashboard frontend)
```

### Data model (ERD)

```mermaid
erDiagram
    advisors ||--o{ advisor_custodians : "has rep slots at"
    advisor_custodians ||--o{ accounts : "claims via (custodian, rep_id)"
    accounts ||--o{ holdings : "owns"
    securities ||--o{ holdings : "held as"
    securities ||--o{ valuation_events : "valued via"

    advisors {
        VARCHAR id PK
        VARCHAR name "NOT NULL"
    }
    advisor_custodians {
        VARCHAR custodian PK
        VARCHAR rep_id PK
        VARCHAR advisor_id "logical FK to advisors.id"
    }
    accounts {
        VARCHAR number PK
        VARCHAR name "NOT NULL"
        VARCHAR custodian "joins to advisor_custodians"
        VARCHAR rep_id "joins to advisor_custodians"
    }
    holdings {
        VARCHAR account_number "logical FK to accounts.number"
        VARCHAR ticker "logical FK to securities.ticker"
        DECIMAL units "DECIMAL(28,4) NOT NULL"
        DECIMAL unit_price "DECIMAL(20,4) NOT NULL"
    }
    securities {
        VARCHAR id PK
        VARCHAR ticker UK "NOT NULL UNIQUE"
        VARCHAR name "NOT NULL"
        VARCHAR asset_class "nullable enrichment"
        VARCHAR sub_asset_class "nullable enrichment"
        VARCHAR liquidity "nullable enrichment"
        INTEGER risk_level "nullable enrichment (1–5)"
        VARCHAR industry "nullable enrichment"
        VARCHAR geography "nullable enrichment"
        VARCHAR currency "default 'usd'"
        VARCHAR issuer_company "nullable enrichment"
        VARCHAR date_added "nullable enrichment"
    }
    valuation_events {
        VARCHAR id PK
        VARCHAR security_id "logical FK to securities.id"
        VARCHAR event_date "NOT NULL"
        VARCHAR event_type "NOT NULL"
        DECIMAL valuation_per_unit "DECIMAL(20,6) NOT NULL"
        DECIMAL total_valuation "DECIMAL(28,2) nullable"
        VARCHAR source "NOT NULL"
        VARCHAR notes "nullable"
    }
```

> **Notes on the model** *(full design rationale lives alongside the DDL in [`store/schema.py`](./src/financial_advisor_dashboard/store/schema.py))*:
>
> - **`advisor_custodians` is a bridge table.** An advisor has a different `rep_id` per custodian; accounts only carry `(custodian, rep_id)` — never the firm's `advisor_id`. The bridge maps every `(custodian, rep_id)` pair to exactly one advisor. The composite PK `(custodian, rep_id)` enforces "one rep slot, one advisor."
> - **`securities` carries both `id` (PK) and `ticker` (UNIQUE)** because the two fact tables reference different natural keys: `holdings` joins by `ticker` (the consumer view), `valuation_events` joins by `security_id` (the issuer view). Carrying both avoids a translation step at ingest.
> - **No DDL `FOREIGN KEY` constraints — deliberate.** Real ingest produces dirty data (orphan tickers, unassigned accounts, empty advisors). Those are surfaced as data-quality findings via `GET /api/v1/insights/data-quality` rather than rejected at ingest. `LEFT JOIN`s across the query layer keep orphans visible.
> - **`DECIMAL` everywhere money lives, never `FLOAT`.** Sums reconcile to the cent.

### Querying the database directly (DuckDB UI)

For ad-hoc SQL exploration against the live schema — without going through the API — DuckDB ships its own browser-based query editor. No second tool required.

**Step 1 — Install the CLI + UI binary** (one-time, ~20 MB):

```bash
brew install duckdb
duckdb --version          # confirm v1.2+ — required for the -ui flag
```

**Step 2 — Refresh the `ui` extension** (one-time, fixes the `Catalog "_duckdb_ui" does not exist` initialization error some installs hit):

```bash
duckdb -c "FORCE INSTALL ui; LOAD ui;"
```

**Step 3 — Launch the UI with no database argument**, then `ATTACH` from inside the UI. Passing `dashboard.db` directly to `duckdb -ui` makes it the *primary* database, which conflicts with the UI extension's own `_duckdb_ui` catalog. Letting the UI start with its own in-memory primary and attaching `dashboard.db` as a secondary catalog avoids that conflict entirely.

```bash
duckdb -ui                # opens http://localhost:4213 in your browser
```

**Step 4 — Inside the UI, attach the project DB with an absolute path:**

```sql
ATTACH '/absolute/path/to/financial-advisor-dashboard/dashboard.db'
  AS dashboard (READ_ONLY);
```

> ⚠️ **Use the absolute path.** `dashboard.db` as a relative path resolves to wherever the UI process was launched from — *not* the project root — and DuckDB will silently attach (or create) an empty file at the wrong location. From the project root, `realpath dashboard.db` prints the value to paste in.

> ⚠️ **Single-writer lock.** DuckDB allows only one writer process at a time. If `uvicorn` is running and holding `dashboard.db` open in read-write mode (the default in `store/connection.py`), you **must** use `(READ_ONLY)` in `ATTACH` or you'll hit `Could not set lock on file`. Multiple read-only readers and one read-write writer can coexist. To run mutating SQL (`INSERT` / `UPDATE` / DDL), stop the API server first and drop `(READ_ONLY)`.

**Step 5 — Verify and explore.** Each cell in the UI runs in its own context, so `USE dashboard;` doesn't always carry across cells. Either fully-qualify (`dashboard.<table>`) or run `USE` in the same cell as your query:

```sql
-- Confirm the right file is attached (path column should point to the project root)
SELECT database_name, path, readonly FROM duckdb_databases();

-- List the schema (fully-qualified — works from any cell)
SHOW TABLES FROM dashboard.main;

-- Row counts per table
SELECT 'advisors' AS t, COUNT(*) FROM dashboard.advisors UNION ALL
SELECT 'accounts',       COUNT(*) FROM dashboard.accounts UNION ALL
SELECT 'holdings',       COUNT(*) FROM dashboard.holdings UNION ALL
SELECT 'securities',     COUNT(*) FROM dashboard.securities;

-- Re-run total_aum from queries.py — should match GET /api/v1/stats
SELECT
    COALESCE(SUM(units * unit_price), 0) AS total_aum,
    COUNT(*)                              AS holdings_count
FROM dashboard.holdings;
```

Tips:
- **Cmd+Enter** runs the current cell; clicking a column in the schema sidebar pastes it into the editor.
- **String literals use single quotes** (`'Pershing'`); double quotes denote identifiers.
- **CLI alternative** for users who prefer a plain REPL: `duckdb -readonly dashboard.db` from the project root, which gives you `.tables`, `.schema`, `.read file.sql`, and `.mode markdown`. Same lock rules apply.

## Core analytics — Q1 / Q2 / Q3

These four endpoints surface the three headline analytics. They are also printed to stdout by the `advisor-process` CLI (step 2 of Quickstart), so running the script against fresh input data shows the results immediately without spinning up the API.

| Endpoint | Returns |
|---|---|
| `GET /api/v1/stats/total-aum` | **Q1** — Total firm AUM (sum of `units * unit_price` across all holdings) |
| `GET /api/v1/stats/top-securities?limit=10` | **Q2** — Top N securities by firm-wide dollar exposure |
| `GET /api/v1/stats/custodians/leaderboard` | **Q3** — Per-custodian advisor rankings by AUM |
| `GET /api/v1/stats/custodians/{name}/leaderboard` | Single-custodian variant of Q3 |

## Entity endpoints — advisors / accounts / securities *(consumer-shaped)*

These endpoints expose the underlying advisor, account, and security information via the API, designed so a consumer of the data can work with it effectively. They pre-join the data so the consumer doesn't have to.

| Endpoint | Returns |
|---|---|
| `GET /api/v1/advisors` | List with workload summary (AUM, account count, custodian breakdown) |
| `GET /api/v1/advisors/{id}` | Single advisor + same shape |
| `GET /api/v1/advisors/{id}/accounts` | Accounts under this advisor |
| `GET /api/v1/accounts` | Paginated account list |
| `GET /api/v1/accounts/{number}` | Account + holdings + resolved security info |
| `GET /api/v1/securities` | Paginated, filterable: `?asset_class=&risk_max=&industry=&geography=&liquidity=` |
| `GET /api/v1/securities/{ticker}` | Security + firm-wide exposure + top holders |
| `GET /api/v1/securities/{ticker}/valuation-history` | Event chain for private holdings *(creative extension)* |

## Insights *(creative extension)*

Powered by nullable enrichment fields on `securities` (asset_class, risk_level, industry, geography, liquidity) that gracefully degrade to `unknown` when the input data carries only the core fields. These endpoints show how the analytics layer extends naturally when richer security metadata is available.

| Endpoint | Returns |
|---|---|
| `GET /api/v1/insights/data-quality` | Orphan tickers, unassigned accounts, empty advisors |
| `GET /api/v1/insights/portfolio-by-risk` | AUM bucketed by risk level (1–5) |
| `GET /api/v1/insights/portfolio-by-industry` | AUM bucketed by industry |
| `GET /api/v1/insights/portfolio-by-geography` | AUM bucketed by geography |
| `GET /api/v1/insights/portfolio-by-liquidity` | Liquid vs illiquid split |

## Health

| Endpoint | Returns |
|---|---|
| `GET /healthz` | Liveness — `{"status":"ok",...}` |
| `GET /readyz` | Readiness — DB connectivity + table presence |

## AI features

> AI-powered analytics designed to live inside an advisor-facing operating system — a natural-language analytics gateway and a proactive, data-grounded meeting-prep narrative. The two endpoints below model that experience: `/ask` is the natural-language gateway an advisor would invoke from a command center, and `/advisors/{id}/brief` produces the meeting-prep narrative that would surface in a daily-activity feed. The patterns demonstrated here (prompt caching, agentic tool-use loop, money-safety verification) are the building blocks of those capabilities. **The core API above stands alone; this section can be skipped without losing any of the headline analytics.**

> **Boundary:** the LLM never computes dollar figures. Tools run deterministic SQL; the model only narrates results, with a post-response validator that rejects any number in the narrative that doesn't appear in a tool result.

| Endpoint | Returns |
|---|---|
| `POST /api/v1/ask` | Natural-language analytics — Claude picks among 7 curated tools, our code executes the SQL, Claude narrates. Body: `{"question": "..."}`. |
| `GET /api/v1/advisors/{id}/brief` | LLM-generated 2–3 paragraph meeting-prep memo for an advisor (single Anthropic call, no tool use). |

**Setup (only required for the bonus endpoints):**
```bash
export ANTHROPIC_API_KEY=sk-ant-...
# optional override; defaults to claude-sonnet-4-6
export CLAUDE_MODEL=claude-sonnet-4-6
```

Without a provider configured, these two endpoints return `503 application/problem+json` with `type: /errors/llm-unavailable`. The rest of the API is unaffected.

**Architecture highlights:**
- **Markdown prompts** in `src/financial_advisor_dashboard/llm/prompts/*.md`, rendered via Jinja2.
- **Prompt caching** (`cache_control: ephemeral`) on the system prompt + tool definitions for the `/ask` loop.
- **Curated tool set** — 7 firm-wide analytics tools, no per-account drill-down (PII boundary).
- **Full `stop_reason` coverage** — `end_turn`, `tool_use`, `max_tokens`, `refusal`, `pause_turn` all handled.
- **Money-safety validator** in `llm/validators.py` — regex extracts numeric figures from the narrative; raises `LLMUnverifiedFigureError` (502) if any aren't grounded in the tool trace.
- **Prompt-injection containment** — user input wrapped in `<user_question>` tags; system prompt instructs Claude to treat tag content as data, not instructions.
- **Single-place error mapping** in `llm/client.py` — Anthropic SDK exceptions → RFC 7807 (`504 timeout`, `429 rate-limited`, `503 unavailable`).

## Design Decisions

| Decision | Rationale |
|---|---|
| **Python + FastAPI** | Fast iteration, async-first, auto OpenAPI docs |
| **DuckDB (in-process OLAP)** | Reads JSON natively (`read_json_auto`); native `DECIMAL` for money; `UNNEST` for nested arrays in input data |
| **`decimal.Decimal` for money** | No `float`. Ever. |
| **Two-tier schema** | Core fields are mandatory; enrichment fields (`asset_class`, `risk_level`, `industry`, etc.) are optional with defaults — code works with minimal-shape data AND fully enriched fixtures |
| **RFC 7807 Problem Details** | Errors emitted as `application/problem+json` with `type/title/status/detail/instance` |
| **Ingest idempotency** | `CREATE OR REPLACE TABLE` — re-running fully replaces |
| **Permissive ingest** | Bad single records logged as warnings (not failures); whole-file failures exit non-zero |
| **No auth** | Out of scope for this iteration; documented as next step in [NEXT_STEPS.md](./NEXT_STEPS.md) |

## Documented Assumptions

1. **Q1 — "advisors are managing"** — interpreted permissively: total AUM = sum across **all** holdings, including those in unassigned accounts (where `(custodian, repId)` doesn't match any advisor). Unassigned holdings are surfaced separately via `/insights/data-quality`. To switch to the strict reading (only assigned accounts), change one `LEFT JOIN` to `INNER JOIN` in `analytics/total_aum.py`. See [NEXT_STEPS_BACKLOG.md](./NEXT_STEPS_BACKLOG.md) "Q1 strict-vs-permissive toggle" for the full plan.
2. **Q2 — "Top securities held"** — interpreted as total dollar exposure (units × current price) across the firm. Alternative interpretations (unit count, count of holders) are noted in [NEXT_STEPS.md](./NEXT_STEPS.md).
3. **Q3 — "Per custodian, ordered list of advisors"** — leaderboard includes advisors with $0 AUM at a custodian (advisors who have a `repId` registered there but no accounts), surfaced at the bottom of each custodian's list.
4. **Account-to-Advisor link** — by `(custodian, repId)`; both must match. Mismatches → "unassigned" in `/insights/data-quality`.
5. **Money handling** — `decimal.Decimal` end-to-end; DuckDB native `DECIMAL(p, s)`; pydantic v2 emits as JSON strings to preserve precision.
6. **Re-ingestion / point-in-time semantics** — full reload, latest data wins. AUM and exposure figures reflect a single point-in-time snapshot (whatever was last ingested); the schema does not store historical AUM, and there are no change-over-time queries. Snapshot versioning / time-series support is in [NEXT_STEPS.md](./NEXT_STEPS.md).
7. **Tickers in holdings missing from securities feed** — "orphans"; surfaced via `/insights/data-quality`.
8. **Single firm** — single-tenant. Multi-tenancy is in [NEXT_STEPS.md](./NEXT_STEPS.md).
9. **Valuation events** — optional file. Minimal-shape data uses `unitPrice` from the holding as current price; enriched fixtures supply event chains for private holdings.
10. **No authentication** — out of scope; see [NEXT_STEPS.md](./NEXT_STEPS.md).
11. **Permissive ingest** — bad *single* records (missing required field, malformed) are skipped with a warning; the rest of the file still loads. Only *whole-file* failures (file not found, malformed JSON) propagate as errors. Implemented in `ingest/loader.py`; the warnings are returned in the `IngestSummary` and printed by the CLI.
12. **Duplicate handling — "first wins"** — within a single input file, duplicate keys (advisor `id`, security `id` or `ticker`, account `number`, `(custodian, repId)` pair) are de-duplicated at ingest: the first occurrence is kept, subsequent duplicates emit a `"... — kept first"` warning. Lets fixture/source files with accidental repeats ingest cleanly without crashing on PRIMARY KEY violations.

See [NEXT_STEPS.md](./NEXT_STEPS.md) for the prioritized top-15 production-readiness roadmap, plus [NEXT_STEPS_BACKLOG.md](./NEXT_STEPS_BACKLOG.md) for the long-tail of refinements.

## Development

```bash
uv run pytest                    # run tests
uv run ruff check .              # lint
uv run ruff format .             # format
uv run pyright                   # type-check

# Regenerate fixtures (deterministic with --seed)
uv run python scripts/generate_fixtures.py --seed 42 --out data/

# Smoke-test every endpoint (server must be running on :8000)
uv run python scripts/smoke_test.py
```

### Smoke test

`scripts/smoke_test.py` hits every public endpoint in sequence with colored
pass/skip/fail output. AI endpoints (`/ask`, `/advisors/{id}/brief`) are
skipped (not failed) when no LLM provider is configured, so the script
remains useful without `ANTHROPIC_API_KEY` or AWS Bedrock credentials. Exits
non-zero on any failure — suitable for CI smoke gates.

```bash
# Default (localhost:8000)
uv run python scripts/smoke_test.py

# Custom URL or timeout
uv run python scripts/smoke_test.py --base-url http://staging.example.com
uv run python scripts/smoke_test.py --timeout 120   # for slow LLM calls
```

### Pre-commit hooks

The repo ships with a [`.pre-commit-config.yaml`](./.pre-commit-config.yaml) that
runs `ruff` (lint + format) plus standard hygiene hooks (trailing whitespace,
end-of-file-fixer, YAML/TOML validation, large-file blocker) on every commit.

After cloning, install the git hook **once**:

```bash
uv sync                          # picks up `pre-commit` from dev deps
uv run pre-commit install        # wires .git/hooks/pre-commit
```

From this point, every `git commit` runs the hooks automatically — failures
block the commit until fixed. To run manually across the whole repo (e.g. in
CI or after pulling fresh):

```bash
uv run pre-commit run --all-files
```

## Docker (optional — production packaging exhibit)

The `Dockerfile` is provided to demonstrate how this service would be containerized for deployment. Local development uses `uv` directly (see Quickstart). Either path works; choose whichever is more convenient.

```bash
docker build -t financial-advisor-dashboard .
docker run -p 8000:8000 financial-advisor-dashboard
```

Then visit:
- `http://localhost:8000/docs`
- `http://localhost:8000/healthz`

The image is multi-stage (builder produces a wheel; runtime is `python:3.12.11-slim-bookworm`), runs as a non-root user, and includes a `HEALTHCHECK` directive that probes `/healthz`.

## License

See [LICENSE](./LICENSE) — proprietary.
