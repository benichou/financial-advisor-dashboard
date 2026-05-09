"""Pydantic models for API response shapes.

Decimals serialize to JSON as strings (no precision loss). Money lives in
`Decimal` end-to-end.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _Base(BaseModel):
    """Base model: emits Decimal as string in JSON to preserve precision."""

    model_config = ConfigDict(json_encoders={Decimal: str})


# === Stats ===
class TotalAUMResponse(_Base):
    total_aum: Decimal
    currency: str = "usd"
    holdings_count: int


class TopSecurityRow(_Base):
    ticker: str
    name: str | None
    exposure_usd: Decimal
    accounts_holding: int


class TopSecuritiesResponse(_Base):
    securities: list[TopSecurityRow]
    limit: int


class CustodianAdvisorRow(_Base):
    advisor_id: str
    advisor_name: str
    aum_at_custodian: Decimal
    rank: int


class CustodianLeaderboard(_Base):
    custodian: str
    advisors: list[CustodianAdvisorRow]


class CustodianLeaderboardResponse(_Base):
    custodians: list[CustodianLeaderboard]


# === Advisors ===
class CustodianBreakdown(_Base):
    name: str
    rep_id: str
    aum_at_custodian: Decimal
    account_count: int


class AdvisorSummary(_Base):
    id: str
    name: str
    total_aum: Decimal
    account_count: int
    custodians: list[CustodianBreakdown]


class AdvisorListResponse(_Base):
    advisors: list[AdvisorSummary]


# === Accounts ===
class HoldingDetail(_Base):
    ticker: str
    units: Decimal
    unit_price: Decimal
    market_value: Decimal
    security_name: str | None = None
    asset_class: str | None = None


class AccountSummary(_Base):
    number: str
    name: str
    custodian: str
    rep_id: str
    advisor_id: str | None = None
    advisor_name: str | None = None
    total_value: Decimal
    holdings_count: int


class AccountDetail(_Base):
    number: str
    name: str
    custodian: str
    rep_id: str
    advisor_id: str | None = None
    advisor_name: str | None = None
    holdings: list[HoldingDetail]
    total_value: Decimal


class AccountListResponse(_Base):
    accounts: list[AccountSummary]
    total: int
    limit: int
    offset: int


# === Securities ===
class TopHolderRow(_Base):
    account_number: str
    account_name: str
    units: Decimal
    market_value: Decimal


class SecurityRow(_Base):
    id: str
    ticker: str
    name: str
    asset_class: str | None = None
    sub_asset_class: str | None = None
    liquidity: str | None = None
    risk_level: int | None = None
    industry: str | None = None
    geography: str | None = None
    issuer_company: str | None = None
    date_added: str | None = None


class SecurityDetail(SecurityRow):
    firm_exposure_usd: Decimal
    accounts_holding: int
    latest_valuation_per_unit: Decimal | None = None
    top_holders: list[TopHolderRow]


class SecurityListResponse(_Base):
    securities: list[SecurityRow]
    total: int
    limit: int
    offset: int


# === Valuation events ===
class ValuationEvent(_Base):
    event_date: str
    event_type: str
    valuation_per_unit: Decimal
    total_valuation: Decimal | None = None
    source: str
    notes: str | None = None


class ValuationHistoryResponse(_Base):
    ticker: str
    name: str
    events: list[ValuationEvent]


# === Insights ===
class OrphanTickerRow(_Base):
    ticker: str
    accounts: int
    total_units: Decimal
    estimated_exposure_usd: Decimal


class UnassignedAccountRow(_Base):
    number: str
    name: str
    custodian: str
    rep_id: str
    market_value: Decimal


class EmptyAdvisorRow(_Base):
    id: str
    name: str
    custodians: list[str]


class DataQualityResponse(_Base):
    summary: dict[str, int]
    orphan_tickers: list[OrphanTickerRow]
    unassigned_accounts: list[UnassignedAccountRow]
    empty_advisors: list[EmptyAdvisorRow]


class PortfolioBucketRow(_Base):
    bucket: str
    aum: Decimal
    pct: float


class PortfolioBreakdownResponse(_Base):
    total_aum: Decimal
    by_bucket: list[PortfolioBucketRow]


# === Health ===
class HealthResponse(_Base):
    status: str
    version: str


class ReadyResponse(_Base):
    status: str
    checks: dict[str, Any]
    version: str


# === LLM ===
class AskRequest(_Base):
    question: str = Field(
        min_length=1,
        max_length=500,
        description=(
            "Natural-language question about the firm's advisors, accounts, "
            "holdings, custodians, or securities. The LLM picks among 7 "
            "deterministic analytics tools to answer it. Try-it-out examples "
            "are wired at the endpoint level — see the Swagger dropdown."
        ),
    )


class ToolCallTrace(_Base):
    name: str
    input: dict[str, Any]
    output_summary: str


class LLMUsage(_Base):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


class AskResponse(_Base):
    question: str
    answer: str
    tool_calls: list[ToolCallTrace]
    usage: LLMUsage
    model: str
    iterations: int
    refusal: str | None = None


class AdvisorBrief(_Base):
    advisor_id: str
    advisor_name: str
    narrative: str
    generated_at: datetime
    usage: LLMUsage
    model: str
