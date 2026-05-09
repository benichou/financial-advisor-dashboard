"""Insights endpoints — data quality + portfolio segmentation by risk/industry/geography/liquidity."""

from fastapi import APIRouter

from financial_advisor_dashboard.analytics import queries
from financial_advisor_dashboard.api.dependencies import DBConnection
from financial_advisor_dashboard.domain.models import (
    DataQualityResponse,
    EmptyAdvisorRow,
    OrphanTickerRow,
    PortfolioBreakdownResponse,
    PortfolioBucketRow,
    UnassignedAccountRow,
)

router = APIRouter(prefix="/insights", tags=["insights"])


@router.get(
    "/data-quality",
    response_model=DataQualityResponse,
    summary="Operational data hygiene: orphan tickers, unassigned accounts, empty advisors",
)
def get_data_quality(con: DBConnection) -> DataQualityResponse:
    rec = queries.data_quality(con)
    return DataQualityResponse(
        summary=rec["summary"],
        orphan_tickers=[OrphanTickerRow(**r) for r in rec["orphan_tickers"]],
        unassigned_accounts=[UnassignedAccountRow(**r) for r in rec["unassigned_accounts"]],
        empty_advisors=[EmptyAdvisorRow(**r) for r in rec["empty_advisors"]],
    )


def _breakdown_response(rec: dict) -> PortfolioBreakdownResponse:
    return PortfolioBreakdownResponse(
        total_aum=rec["total_aum"],
        by_bucket=[PortfolioBucketRow(**b) for b in rec["by_bucket"]],
    )


@router.get(
    "/portfolio-by-risk",
    response_model=PortfolioBreakdownResponse,
    summary="AUM bucketed by risk_level (1–5)",
)
def get_portfolio_by_risk(con: DBConnection) -> PortfolioBreakdownResponse:
    return _breakdown_response(queries.portfolio_breakdown(con, "risk_level"))


@router.get(
    "/portfolio-by-industry",
    response_model=PortfolioBreakdownResponse,
    summary="AUM bucketed by industry",
)
def get_portfolio_by_industry(con: DBConnection) -> PortfolioBreakdownResponse:
    return _breakdown_response(queries.portfolio_breakdown(con, "industry"))


@router.get(
    "/portfolio-by-geography",
    response_model=PortfolioBreakdownResponse,
    summary="AUM bucketed by geography",
)
def get_portfolio_by_geography(con: DBConnection) -> PortfolioBreakdownResponse:
    return _breakdown_response(queries.portfolio_breakdown(con, "geography"))


@router.get(
    "/portfolio-by-liquidity",
    response_model=PortfolioBreakdownResponse,
    summary="AUM bucketed by liquidity (liquid / semi_liquid / illiquid)",
)
def get_portfolio_by_liquidity(con: DBConnection) -> PortfolioBreakdownResponse:
    return _breakdown_response(queries.portfolio_breakdown(con, "liquidity"))
