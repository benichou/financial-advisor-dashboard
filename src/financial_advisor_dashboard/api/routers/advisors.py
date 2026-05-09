"""Advisor endpoints — consumer-shaped (workload summaries + custodian breakdowns)."""

from typing import Annotated

from fastapi import APIRouter, Path

from financial_advisor_dashboard.analytics import queries
from financial_advisor_dashboard.api.dependencies import DBConnection, LLMClient
from financial_advisor_dashboard.api.errors import AdvisorNotFound
from financial_advisor_dashboard.domain.models import (
    AccountSummary,
    AdvisorBrief,
    AdvisorListResponse,
    AdvisorSummary,
    CustodianBreakdown,
)
from financial_advisor_dashboard.llm.brief import generate_brief

router = APIRouter(prefix="/advisors", tags=["advisors"])


def _to_summary(rec: dict) -> AdvisorSummary:
    return AdvisorSummary(
        id=rec["id"],
        name=rec["name"],
        total_aum=rec["total_aum"],
        account_count=rec["account_count"],
        custodians=[CustodianBreakdown(**c) for c in rec["custodians"]],
    )


@router.get("", response_model=AdvisorListResponse, summary="List advisors with workload summary")
def list_advisors(con: DBConnection) -> AdvisorListResponse:
    return AdvisorListResponse(advisors=[_to_summary(r) for r in queries.list_advisors(con)])


# Reusable path-parameter alias. Used by three endpoints below
# (get_advisor, get_advisor_accounts, get_advisor_brief) so the description
# and Swagger "Try it out" examples stay defined in exactly one place.
#
# The first arg of Annotated[...] (`str`) is the real type a type checker
# sees; everything after is FastAPI metadata it inspects at request time.
_AdvisorIdPath = Annotated[
    str,
    Path(
        description="Advisor id (string). See /api/v1/advisors for the full list.",
        openapi_examples={
            "first": {"summary": "Advisor 1 (Allison Hill)", "value": "1"},
            "fourth": {"summary": "Advisor 4", "value": "4"},
        },
    ),
]


@router.get("/{advisor_id}", response_model=AdvisorSummary, summary="Advisor detail")
def get_advisor(advisor_id: _AdvisorIdPath, con: DBConnection) -> AdvisorSummary:
    rows = queries.list_advisors(con, advisor_id=advisor_id)
    if not rows:
        raise AdvisorNotFound(f"Advisor '{advisor_id}' not found")
    return _to_summary(rows[0])


@router.get(
    "/{advisor_id}/accounts",
    response_model=list[AccountSummary],
    summary="Accounts under this advisor",
)
def get_advisor_accounts(advisor_id: _AdvisorIdPath, con: DBConnection) -> list[AccountSummary]:
    # Verify advisor exists
    if not queries.list_advisors(con, advisor_id=advisor_id):
        raise AdvisorNotFound(f"Advisor '{advisor_id}' not found")
    rows = queries.list_advisor_accounts(con, advisor_id)
    return [AccountSummary(**r) for r in rows]


@router.get(
    "/{advisor_id}/brief",
    response_model=AdvisorBrief,
    summary="LLM-generated meeting-prep brief for this advisor",
)
async def get_advisor_brief(
    advisor_id: _AdvisorIdPath, con: DBConnection, client: LLMClient
) -> AdvisorBrief:
    return await generate_brief(advisor_id, con, client)
