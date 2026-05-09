# NEXT_STEPS_BACKLOG — Post-Launch Roadmap

Items deferred from the front-page [NEXT_STEPS.md](./NEXT_STEPS.md) roadmap. The front page covers what's needed to **launch** the service in production; this file covers what comes **after** launch — product features that drive advisor and compliance value, plus the long-tail of operability / API maturity / multi-tenancy / data-quality / testing / AI-feature hardening refinements.

Grouped by category. Each item documents the *why* alongside the *what*.

---

## Post-launch product features

These were on the front-page roadmap initially but moved here because they're product features, not launch blockers. Once the Sprint 1 foundations and Sprint 2 operability items in [NEXT_STEPS.md](./NEXT_STEPS.md) are in place, these become the obvious "what do we build next" list.

- **Concentration-risk per household** — `/insights/concentration-risk` returning households where >X% of AUM is in a single security. Direct compliance signal and an advisor's first conversation in any client review.
- **Custodian Diversity Index (HHI)** — firm-wide single-custodian risk exposure expressed as a Herfindahl–Hirschman Index. Surfaces "we're 78% on Schwab" at a glance.
- **Cohort comparison** — *"this advisor vs. the median advisor's book"*. Powers performance reviews and discovers practice-management opportunities.
- **Q1 strict-vs-permissive toggle.** Today the implementation defaults to *permissive* ("advisors are managing" includes unassigned holdings). Strict reading is a one-line `LEFT JOIN → INNER JOIN` change. Expose as `?include_unassigned=true|false` query param so consumers can pick.
- **AI audit-log persistence.** Today `/ask` tool calls + question + token usage emit to structlog. For SEC Rule 204-2 these need to land in the immutable `audit_log` table — every `/ask` call writes the question, every tool-call invocation, the final narrative, the model id, the cents-validator outcome, and the Anthropic `_request_id` header for traceability.

---

## Security & Compliance refinements

- **PII handling.** Field-level KMS encryption for SSNs, account numbers. Access logged. Never log balances next to names in the same record.
- **Reg-compliance hooks.** Marketing Rule (Rule 206(4)-1) disclaimers on any "performance" surfaces; Reg S-P encryption-in-transit verified.
- **Logging hygiene.** Structured logs that redact PII at source. No raw account numbers in logs ever.

## Performance & Scale refinements

- **Cursor-based pagination.** Migrate offset-based pagination to cursor on `(created_at, id)`. Stable under concurrent writes; offset pagination drifts when new rows arrive between pages.
- **Read replicas.** When read load grows; analytics queries off the primary.
- **Connection pooling.** DuckDB is single-writer (per-request context manager today). With Postgres + asyncpg, real pooling.

## Operability refinements

- **CI hardening.** Today: lint + test + Docker smoke. Add: dependency-vulnerability scanning (`uv pip audit`), supply-chain attestations (SLSA), automatic version bumps.
- **k8s probes.** `/healthz` and `/readyz` are wired today; production attaches them to liveness / readiness probes with appropriate timeouts.
- **Container hardening.** Non-root user (✅ today), minimal base image (✅ slim-bookworm), distroless considered. Dockerfile is already `HEALTHCHECK`-ed.
- **Graceful shutdown.** SIGTERM handler that drains in-flight requests before closing the database connection.

## API Maturity

- **Schema versioning.** Versioned API paths (`/api/v1/...` ✅ today); written deprecation policy.
- **OpenAPI client gen.** FastAPI auto-generates the OpenAPI spec; production would generate TypeScript clients for the dashboard frontend.
- **Idempotency keys** on any mutating endpoints (none today; relevant once we add write paths).

## Business Logic — additional analytics

- **Position-size outliers** — flag holdings >2σ from the firm's typical position size in that security. Risk-management signal.
- **Per-household concentration drift over time** — depends on snapshot versioning (front-page item #9). Charts how concentration moved over the last N quarters.

## Multi-tenancy

- **Multi-firm support.** `firm_id` on all entities; row-level access; cross-firm-leak detection in CI.
- **Per-advisor branding / customization** of the dashboard.

## Data Quality at Scale

- **Auto-classification of orphan tickers.** When a ticker arrives that's not in our securities universe, infer asset class from ticker patterns (e.g., known crypto symbols → `crypto`) with a manual review queue.
- **Stale-data freshness checks.** Raise warnings for private holdings whose latest valuation event is >365 days old.

## Testing Discipline

- **Property-based tests** (Hypothesis) for the analytics — generate random inputs, assert invariants (sum of per-custodian AUM ≤ total AUM, etc.).
- **Load / performance tests** (Locust or k6) for the API once we have realistic traffic patterns.
- **Contract tests** between this service and the dashboard frontend (consumer-driven contracts via Pact).

## AI features (creative-extension hardening)

- **Streaming `/ask` responses.** Today's implementation is request-response. For long tool chains, server-sent events or `client.messages.stream(...)` would surface intermediate tool calls to the UI as they happen. Tests would shift from `MagicMock(messages.create)` to mocking the stream iterator.
- **Multi-turn conversation memory on `/ask`.** Each `/ask` is independent today. Add a session/conversation id, persist `messages` to a store (Redis or Postgres), and resume on follow-up questions. Token budget enforced cumulatively across the conversation, not per-call.
- **Persistent (Redis) cache for `/brief`.** Today every brief request hits Anthropic. Cache by `(advisor_id, ingest_version)` — the brief only changes when the underlying portfolio changes. Eviction on `advisor-process` re-ingest. ~80% token savings on repeat advisor views.
- **Per-account drill-down tools** — `get_account_detail`, `list_advisor_accounts`. Deliberately gated out of the `/ask` tool set today because they expose client account numbers and names. Will require PII-aware authorization (advisor-scoped row-level access) before being LLM-reachable.
- **Structured outputs alongside narrative.** Today `AskResponse` returns prose + a tool-call trace. Frontends rendering charts could benefit from a structured `findings` array (e.g., `[{type: "metric", label: "Total AUM", value: "$X"}]`) emitted as a forced final tool call. Keeps the narrative human-friendly while giving the UI machine-readable data.
- **Prompt versioning.** Markdown prompts in `llm/prompts/*.md` are checked into git, but there's no versioning header. For A/B testing or rollback, add a `prompt_version` field to `AskResponse` and `AdvisorBrief` keyed off a hash of the rendered system prompt.
- **Harden `/brief` against magnitude-shorthand non-determinism.** Today the brief uses a strong prompt + cents-quantized pre-formatted dollar values + one self-correcting retry on `LLMUnverifiedFigureError`. Empirically this drops the failure rate from ~70% to ~20% but doesn't eliminate it — Claude occasionally still writes `$26 billion` or computes a subtotal even with explicit instructions and feedback. Three escalation paths: (a) **lower `temperature`** on the brief call (Sonnet 4.5 default is 1.0; 0.2 would tighten adherence at small narrative-quality cost), (b) **forced structured output** — make the brief generate via a tool call with a fixed JSON schema where every dollar field is enum-constrained to the values from the context, then render the JSON to markdown server-side, (c) **multi-retry with bounded backoff** — currently one retry; could be 3 with the offending figure history accumulated in the user message.

---

_Last updated: 2026-04-29_
