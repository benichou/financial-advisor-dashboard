# syntax=docker/dockerfile:1.6
# Multi-stage Dockerfile: builder produces a wheel; runtime is minimal & non-root.

# ---------------------------------------------------------------------------
# Stage 1 — Builder
# ---------------------------------------------------------------------------
FROM python:3.12.11-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /uvx /bin/

ENV UV_SYSTEM_PYTHON=1 \
    UV_PYTHON=3.12 \
    UV_LINK_MODE=copy

WORKDIR /build

# Cache dependency resolution
COPY pyproject.toml uv.lock README.md ./
COPY src/ src/

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev && \
    uv build --wheel --out-dir /build/dist

# ---------------------------------------------------------------------------
# Stage 2 — Runtime
# ---------------------------------------------------------------------------
FROM python:3.12.11-slim-bookworm AS runtime

COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /uvx /bin/

# curl needed for HEALTHCHECK; ca-certificates for HTTPS to upstream APIs (future)
RUN apt-get update && \
    apt-get install -y --no-install-recommends curl ca-certificates && \
    rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1

# Non-root user
RUN useradd --create-home --uid 1000 appuser

WORKDIR /app
COPY --from=builder /build/dist/*.whl /tmp/

RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system /tmp/*.whl && \
    rm /tmp/*.whl

# Bundle sample data so container is self-runnable for the reviewer
COPY data/ /app/data/

# /app is created by WORKDIR as root-owned; appuser needs write access to
# create dashboard.db at runtime (CMD ingests JSON → DuckDB on startup).
RUN chown -R appuser:appuser /app

USER appuser
EXPOSE 8000

# Initialize DuckDB on first start using bundled sample data, then run server.
# Reviewer can swap files via -v mount on /app/data.
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -fsS http://localhost:8000/healthz || exit 1

ENV DATABASE_PATH=/app/dashboard.db

CMD ["sh", "-c", "advisor-process --advisors=/app/data/advisors.json --accounts=/app/data/accounts.json --securities=/app/data/securities.json --valuation-events=/app/data/valuation_events.json --database-path=$DATABASE_PATH && uvicorn financial_advisor_dashboard.api.app:app --host 0.0.0.0 --port 8000"]
