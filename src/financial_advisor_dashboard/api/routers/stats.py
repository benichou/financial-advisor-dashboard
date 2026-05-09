"""Stats endpoints — answers the 3 required analytics questions from the spec."""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from financial_advisor_dashboard.analytics import queries
from financial_advisor_dashboard.api.dependencies import DBConnection
from financial_advisor_dashboard.api.errors import CustodianNotFound
from financial_advisor_dashboard.domain.models import (
    CustodianAdvisorRow,
    CustodianLeaderboard,
    CustodianLeaderboardResponse,
    TopSecuritiesResponse,
    TopSecurityRow,
    TotalAUMResponse,
)

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get(
    "/total-aum",
    response_model=TotalAUMResponse,
    summary="Q1 — Total AUM across all accounts the advisors are managing",
)
def get_total_aum(con: DBConnection) -> TotalAUMResponse:
    result = queries.total_aum(con)
    return TotalAUMResponse(
        total_aum=result["total_aum"],
        holdings_count=result["holdings_count"],
    )


@router.get(
    "/top-securities",
    response_model=TopSecuritiesResponse,
    summary="Q2 — Top securities held (firm-wide dollar exposure)",
)
def get_top_securities(
    con: DBConnection,
    limit: int = Query(10, ge=1, le=200),
) -> TopSecuritiesResponse:
    rows = queries.top_securities(con, limit=limit)
    return TopSecuritiesResponse(
        securities=[TopSecurityRow(**r) for r in rows],
        limit=limit,
    )


@router.get(
    "/custodians/leaderboard",
    response_model=CustodianLeaderboardResponse,
    summary="Q3 — For each custodian, advisors ranked by AUM at that custodian",
)
def get_custodian_leaderboard(con: DBConnection) -> CustodianLeaderboardResponse:
    grouped = queries.custodian_leaderboard(con)
    return CustodianLeaderboardResponse(
        custodians=[
            CustodianLeaderboard(
                custodian=g["custodian"],
                advisors=[CustodianAdvisorRow(**r) for r in g["advisors"]],
            )
            for g in grouped
        ]
    )


@router.get(
    "/custodians/{name}/leaderboard",
    response_model=CustodianLeaderboard,
    summary="Single-custodian leaderboard",
)
def get_single_custodian_leaderboard(
    name: Annotated[
        str,
        Path(
            description="Custodian name (case-sensitive, exact match).",
            openapi_examples={
                "schwab": {"summary": "Schwab", "value": "Schwab"},
                "pershing": {"summary": "Pershing", "value": "Pershing"},
                "fidelity": {"summary": "Fidelity", "value": "Fidelity"},
                "bny_mellon": {"summary": "BNY Mellon", "value": "BNY Mellon"},
            },
        ),
    ],
    con: DBConnection,
) -> CustodianLeaderboard:
    grouped = queries.custodian_leaderboard(con, custodian=name)
    if not grouped:
        raise CustodianNotFound(f"Custodian '{name}' not found")
    g = grouped[0]
    return CustodianLeaderboard(
        custodian=g["custodian"],
        advisors=[CustodianAdvisorRow(**r) for r in g["advisors"]],
    )
