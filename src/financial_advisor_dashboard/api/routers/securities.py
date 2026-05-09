"""Security endpoints — list (filterable), detail (with top holders), valuation history."""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from financial_advisor_dashboard.analytics import queries
from financial_advisor_dashboard.api.dependencies import DBConnection
from financial_advisor_dashboard.api.errors import SecurityNotFound
from financial_advisor_dashboard.domain.models import (
    SecurityDetail,
    SecurityListResponse,
    SecurityRow,
    TopHolderRow,
    ValuationEvent,
    ValuationHistoryResponse,
)

router = APIRouter(prefix="/securities", tags=["securities"])


@router.get(
    "",
    response_model=SecurityListResponse,
    summary="List securities (filterable by asset_class / liquidity / industry / geography / risk_level)",
)
def list_securities(
    con: DBConnection,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    asset_class: str | None = Query(
        None,
        openapi_examples={
            "public_equity": {"summary": "public_equity", "value": "public_equity"},
            "etf": {"summary": "etf", "value": "etf"},
            "private_equity_lp": {"summary": "private_equity_lp", "value": "private_equity_lp"},
            "venture_lp": {"summary": "venture_lp", "value": "venture_lp"},
            "private_company": {"summary": "private_company", "value": "private_company"},
        },
    ),
    liquidity: str | None = Query(
        None,
        pattern="^(liquid|semi_liquid|illiquid)$",
        openapi_examples={
            "liquid": {"summary": "liquid", "value": "liquid"},
            "semi_liquid": {"summary": "semi_liquid", "value": "semi_liquid"},
            "illiquid": {"summary": "illiquid", "value": "illiquid"},
        },
    ),
    industry: str | None = Query(
        None,
        openapi_examples={
            "technology": {"summary": "technology", "value": "technology"},
            "healthcare": {"summary": "healthcare", "value": "healthcare"},
            "financials": {"summary": "financials", "value": "financials"},
            "consumer": {"summary": "consumer", "value": "consumer"},
            "energy": {"summary": "energy", "value": "energy"},
        },
    ),
    geography: str | None = Query(
        None,
        openapi_examples={
            "us": {"summary": "us", "value": "us"},
            "developed_intl": {"summary": "developed_intl", "value": "developed_intl"},
            "emerging": {"summary": "emerging", "value": "emerging"},
            "global": {"summary": "global", "value": "global"},
        },
    ),
    risk_min: int | None = Query(
        None,
        ge=1,
        le=5,
        openapi_examples={
            "1": {"summary": "1 — lowest risk", "value": "1"},
            "3": {"summary": "3 — moderate", "value": "3"},
            "5": {"summary": "5 — highest risk", "value": "5"},
        },
    ),
    risk_max: int | None = Query(
        None,
        ge=1,
        le=5,
        openapi_examples={
            "1": {"summary": "1 — lowest risk", "value": "1"},
            "3": {"summary": "3 — moderate", "value": "3"},
            "5": {"summary": "5 — highest risk", "value": "5"},
        },
    ),
) -> SecurityListResponse:
    if risk_min is not None and risk_max is not None and risk_min > risk_max:
        from financial_advisor_dashboard.api.errors import APIError

        err = APIError("risk_min cannot exceed risk_max")
        err.status = 422
        err.slug = "validation-error"
        err.title = "Validation failed"
        raise err

    rows, total = queries.list_securities(
        con,
        limit=limit,
        offset=offset,
        asset_class=asset_class,
        liquidity=liquidity,
        industry=industry,
        geography=geography,
        risk_min=risk_min,
        risk_max=risk_max,
    )
    return SecurityListResponse(
        securities=[SecurityRow(**r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


_TickerPath = Annotated[
    str,
    Path(
        description="Security ticker (case-sensitive, exact match).",
        openapi_examples={
            "aapl": {"summary": "AAPL — Apple Inc.", "value": "AAPL"},
            "icln": {"summary": "ICLN — iShares Global Clean Energy", "value": "ICLN"},
            "hemcx": {"summary": "HEMCX — from spec example", "value": "HEMCX"},
        },
    ),
]


@router.get(
    "/{ticker}",
    response_model=SecurityDetail,
    summary="Security detail with firm-wide exposure + top holders + latest valuation",
)
def get_security(
    ticker: _TickerPath,
    con: DBConnection,
    top_holders_limit: int = Query(10, ge=1, le=100),
) -> SecurityDetail:
    rec = queries.get_security_detail(con, ticker, top_holders_limit=top_holders_limit)
    if rec is None:
        raise SecurityNotFound(f"Security '{ticker}' not found")
    return SecurityDetail(
        **{k: v for k, v in rec.items() if k != "top_holders"},
        top_holders=[TopHolderRow(**h) for h in rec["top_holders"]],
    )


@router.get(
    "/{ticker}/valuation-history",
    response_model=ValuationHistoryResponse,
    summary="Valuation event chain for a security (rich for private holdings)",
)
def get_valuation_history(ticker: _TickerPath, con: DBConnection) -> ValuationHistoryResponse:
    rec = queries.valuation_history(con, ticker)
    if rec is None:
        raise SecurityNotFound(f"Security '{ticker}' not found")
    return ValuationHistoryResponse(
        ticker=rec["ticker"],
        name=rec["name"],
        events=[ValuationEvent(**e) for e in rec["events"]],
    )
