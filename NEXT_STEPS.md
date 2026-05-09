# NEXT_STEPS — Ready-to-Launch Roadmap

The 10 highest-impact items required to take this project to **production launch**, grouped into the two sprints needed before going live. Each entry documents the *why* alongside the *what* to make the prioritization logic explicit.

Post-launch product features (concentration risk, HHI index, cohort comparison, etc.) and the long-tail of refinements (cursor-based pagination, container hardening, prompt versioning, property-based tests, etc.) live in [NEXT_STEPS_BACKLOG.md](./NEXT_STEPS_BACKLOG.md) so this front-page roadmap stays scannable.

---

## Foundations *(Sprint 1 — without these, nothing else matters)*

1. **Move DuckDB → PostgreSQL for OLTP.** DuckDB is OLAP-shaped (in-process, columnar, analytics-first). Production wants OLTP (transactional, multi-writer, durable). Schemas port directly; the only meaningful rewrite is the `UNNEST` patterns. A hybrid endpoint is natural: Postgres OLTP + materialized views or a separate analytics replica for heavier aggregations.

2. **Migrations via Alembic.** Schema versioning becomes mandatory once persistence is on Postgres. Wire on the same commit that introduces Alembic.

3. **Streaming ingestion.** Replace the JSON file loader with an **SQS or Kafka** consumer; idempotency via `UNIQUE(source, source_event_id)` on an events table. Today's full-reload ingest is acceptable at this stage; production needs incremental updates and replay.

4. **AuthN / AuthZ.** Advisor SSO (Okta or WorkOS); client password + MFA; **household-scoped row-level access**. Without this nothing else is enforceable.

5. **Audit logging.** Append-only `audit_log` table per **SEC Rule 204-2 (Books and Records)**, typically 5–7 year retention. Every state-changing API call writes a row with actor, action, resource, before/after JSON, request ID, IP. Also captures every `/ask` question, tool-call invocation, final narrative, and Anthropic `_request_id` for AI traceability.

## Operability *(Sprint 2 — visibility before optimization)*

6. **Caching layer (Redis).** Hot stats (`top-securities`, `total-aum`, `custodians/leaderboard`, `/advisors/{id}/brief`) cached and invalidated on ingest. Today's per-request recompute is fine at our scale, wasteful at production scale.

7. **Observability.** structlog (JSON logs ✅ today), OpenTelemetry tracing, Prometheus metrics, error tracking via Sentry. Wire request_id through all spans.

8. **Rate limiting.** Per-advisor caps on expensive endpoints (insights, AI). Sliding-window limiter (Redis) returning `429 application/problem+json` with `Retry-After`. Especially important for `/ask` and `/brief` — Anthropic bills per token and there's no spending guardrail today beyond the per-request budget cap.

9. **Snapshot versioning.** Keep historical AUM / holdings snapshots — required for time-weighted-return reporting and the "AUM trend over time" surfaces a real advisor dashboard would expose.

10. **Reference-data normalization.** "Charles Schwab" vs "Schwab" — institution names need a normalized `institution_id` lookup table; today we use string equality. Same pattern for ticker variants and CUSIP/ISIN cross-references.

---

**Sprint sequencing summary:**

1. **Sprint 1 (foundations, items 1–5):** Postgres + Alembic + streaming ingest + AuthN + audit logging. Without these, nothing else is enforceable, durable, or replayable.
2. **Sprint 2 (operability, items 6–10):** Caching, observability, rate-limit guardrails, time-series support, reference-data normalization. Visibility and cost guardrails before scale.

After these two sprints the project would be genuinely production-deployable for a wealth-management fintech. Post-launch product features (concentration risk, HHI, cohort comparison, Q1 toggle, AI audit-log persistence) and the long-tail of operability / API maturity / multi-tenancy / data-quality / testing / AI hardening items live in [NEXT_STEPS_BACKLOG.md](./NEXT_STEPS_BACKLOG.md).

_Last updated: 2026-04-29_
