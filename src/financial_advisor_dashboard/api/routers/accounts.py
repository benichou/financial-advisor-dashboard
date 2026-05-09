"""Account endpoints — list + detail with resolved security info."""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from financial_advisor_dashboard.analytics import queries
from financial_advisor_dashboard.api.dependencies import DBConnection
from financial_advisor_dashboard.api.errors import AccountNotFound
from financial_advisor_dashboard.domain.models import (
    AccountDetail,
    AccountListResponse,
    AccountSummary,
    HoldingDetail,
)

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=AccountListResponse, summary="Paginated account list")
def list_accounts(
    con: DBConnection,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> AccountListResponse:
    rows, total = queries.list_accounts(con, limit=limit, offset=offset)
    return AccountListResponse(
        accounts=[AccountSummary(**r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{number}",
    response_model=AccountDetail,
    summary="Account detail with holdings + resolved security info",
)
def get_account(
    # Inline Annotated[str, Path(...)] — only this one endpoint needs this
    # path metadata, so a module-level alias (cf. _AdvisorIdPath in
    # routers/advisors.py) would be overkill. Keeping the metadata in the
    # type annotation (rather than as a `= Path(...)` default) lets the
    # next parameter `con: DBConnection` stay default-less.
    number: Annotated[
        str,
        Path(
            description="Account number (string). See /api/v1/accounts for the full list.",
            openapi_examples={
                "seeded": {
                    "summary": "54629892 (from seeded fixtures)",
                    "value": "54629892",
                },
            },
        ),
    ],
    con: DBConnection,
) -> AccountDetail:
    rec = queries.get_account_detail(con, number)
    if rec is None:
        raise AccountNotFound(f"Account '{number}' not found")
    return AccountDetail(
        number=rec["number"],
        name=rec["name"],
        custodian=rec["custodian"],
        rep_id=rec["rep_id"],
        advisor_id=rec["advisor_id"],
        advisor_name=rec["advisor_name"],
        holdings=[HoldingDetail(**h) for h in rec["holdings"]],
        total_value=rec["total_value"],
    )
