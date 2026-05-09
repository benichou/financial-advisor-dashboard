"""Liveness + Readiness endpoints. Used by Dockerfile HEALTHCHECK and CI smoke."""

import time

from fastapi import APIRouter, Request

from financial_advisor_dashboard.config.settings import settings
from financial_advisor_dashboard.domain.models import HealthResponse, ReadyResponse

router = APIRouter(tags=["health"])

_START_TIME = time.monotonic()


@router.get("/healthz", response_model=HealthResponse, summary="Liveness probe")
def healthz() -> HealthResponse:
    return HealthResponse(status="ok", version=settings.api_version)


@router.get("/readyz", response_model=ReadyResponse, summary="Readiness probe (DB connectivity)")
def readyz(request: Request) -> ReadyResponse:
    checks: dict[str, object] = {
        "uptime_seconds": int(time.monotonic() - _START_TIME),
    }
    con = getattr(request.app.state, "db", None)
    db_ok = False
    data_loaded = False
    if con is not None:
        try:
            con.execute("SELECT 1").fetchone()
            db_ok = True
            row = con.execute("SELECT COUNT(*) FROM advisors").fetchone()
            data_loaded = (row[0] if row else 0) > 0
        except Exception as e:
            checks["db_error"] = type(e).__name__
    checks["database"] = "ok" if db_ok else "unavailable"
    checks["data_loaded"] = data_loaded

    overall = "ready" if (db_ok and data_loaded) else "not_ready"
    response = ReadyResponse(status=overall, checks=checks, version=settings.api_version)
    if overall != "ready":
        # Surface as 503 via FastAPI by raising — but we want JSON body, so use the response model
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=503, content=response.model_dump())  # type: ignore[return-value]
    return response
