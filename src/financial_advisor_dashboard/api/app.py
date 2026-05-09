"""FastAPI application factory.

Wires routers, error handlers, request-id middleware, and DB lifecycle.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from financial_advisor_dashboard.api.errors import (
    APIError,
    api_error_handler,
    unhandled_exception_handler,
    validation_error_handler,
)
from financial_advisor_dashboard.api.routers import (
    accounts,
    advisors,
    health,
    insights,
    llm,
    securities,
    stats,
)
from financial_advisor_dashboard.config.logging import configure_logging
from financial_advisor_dashboard.config.settings import settings
from financial_advisor_dashboard.llm.client import make_anthropic_client
from financial_advisor_dashboard.store.connection import open_connection


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open DuckDB connection and Anthropic client at startup; close at shutdown."""
    configure_logging()
    log = structlog.get_logger("financial_advisor_dashboard.api")
    log.info("starting", database_path=settings.database_path)
    app.state.db = open_connection()
    app.state.anthropic_client = make_anthropic_client()
    try:
        yield
    finally:
        log.info("shutting_down")
        app.state.db.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.api_title,
        version=settings.api_version,
        description=settings.api_description,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        structlog.contextvars.bind_contextvars(request_id=request_id)
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        return response

    # Error handlers
    app.add_exception_handler(APIError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    # Routers
    api_v1 = "/api/v1"
    app.include_router(stats.router, prefix=api_v1)
    app.include_router(advisors.router, prefix=api_v1)
    app.include_router(accounts.router, prefix=api_v1)
    app.include_router(securities.router, prefix=api_v1)
    app.include_router(insights.router, prefix=api_v1)
    app.include_router(llm.router, prefix=api_v1)
    app.include_router(health.router)  # /healthz, /readyz at root

    return app


app = create_app()
