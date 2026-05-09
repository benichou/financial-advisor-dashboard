"""Advisor meeting-prep brief generator.

Pre-fetches deterministic context (advisor summary + top holdings), feeds it
into Claude as a single user message with a cached system prompt. No tool
use — context is fixed at request time.
"""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import duckdb

from financial_advisor_dashboard.analytics import queries
from financial_advisor_dashboard.api.errors import AdvisorNotFound, LLMUnverifiedFigureError
from financial_advisor_dashboard.config.logging import get_logger
from financial_advisor_dashboard.domain.models import AdvisorBrief, LLMUsage
from financial_advisor_dashboard.llm.client import AnthropicProvider, invoke, model_for_client
from financial_advisor_dashboard.llm.prompts import render
from financial_advisor_dashboard.llm.validators import verify_figures_grounded

log = get_logger("llm.brief")


def _extract_text(content: list[Any]) -> str:
    parts: list[str] = []
    for block in content:
        if getattr(block, "type", None) == "text":
            parts.append(block.text)
    return "".join(parts).strip()


def _fmt_money(d: Decimal) -> str:
    """Format a Decimal as `$1,234,567.89` (cents-quantized, comma-grouped).

    Pre-formatting reduces the LLM's temptation to "make figures readable"
    via magnitude shorthand ($26M, $1.2B) — the easy path is now to copy
    the formatted string verbatim.
    """
    return f"${d.quantize(Decimal('0.01')):,.2f}"


async def generate_brief(
    advisor_id: str,
    con: duckdb.DuckDBPyConnection,
    client: AnthropicProvider,
) -> AdvisorBrief:
    """Generate a 3-paragraph meeting-prep brief. Wraps sync SDK in to_thread."""
    return await asyncio.to_thread(_generate_brief_sync, advisor_id, con, client)


def _generate_brief_sync(
    advisor_id: str,
    con: duckdb.DuckDBPyConnection,
    client: AnthropicProvider,
) -> AdvisorBrief:
    advisors = queries.list_advisors(con, advisor_id=advisor_id)
    if not advisors:
        raise AdvisorNotFound(f"No advisor with id={advisor_id}")
    advisor = advisors[0]

    # Short-circuit for empty advisors — saves tokens, fully deterministic.
    if advisor["account_count"] == 0:
        log.info("brief_short_circuit", advisor_id=advisor_id, reason="no_accounts")
        narrative = (
            f"{advisor['name']} has no accounts under management at this time. "
            "No portfolio activity to review."
        )
        return AdvisorBrief(
            advisor_id=advisor_id,
            advisor_name=advisor["name"],
            narrative=narrative,
            generated_at=datetime.now(UTC),
            usage=LLMUsage(),
            model="(no LLM call — empty advisor)",
        )

    top_holdings = queries.top_holdings_for_advisor(con, advisor_id, limit=10)

    # Render context block (variability lives in the user message, not system)
    # Pre-format Decimals as `$X,XXX,XXX.XX` (cents-quantized) before passing
    # to the template. This makes verbatim copying the easy path for Claude
    # and discourages magnitude shorthand ($26M, $1.2B) that the figure
    # validator would reject as ungrounded.
    custodians_for_template = [
        {
            "name": c["name"],
            "aum_at_custodian": _fmt_money(c["aum_at_custodian"]),
            "account_count": c["account_count"],
        }
        for c in advisor["custodians"]
    ]
    top_holdings_for_template = [
        {
            "ticker": h["ticker"],
            "name": h["name"],
            "market_value": _fmt_money(h["market_value"]),
            "accounts_holding": h["accounts_holding"],
        }
        for h in top_holdings
    ]
    context_md = render(
        "brief_context.md",
        advisor_name=advisor["name"],
        total_aum=_fmt_money(advisor["total_aum"]),
        account_count=advisor["account_count"],
        custodians=custodians_for_template,
        top_holdings=top_holdings_for_template,
    )

    system = [
        {
            "type": "text",
            "text": render("brief_system.md"),
            "cache_control": {"type": "ephemeral"},
        }
    ]
    messages = [{"role": "user", "content": context_md}]

    log.info("brief_request", advisor_id=advisor_id, top_holdings_count=len(top_holdings))
    response = invoke(client, system=system, messages=messages)
    narrative = _extract_text(response.content)

    usage = LLMUsage(
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        cache_read_input_tokens=getattr(response.usage, "cache_read_input_tokens", 0) or 0,
        cache_creation_input_tokens=getattr(response.usage, "cache_creation_input_tokens", 0) or 0,
    )

    # Money-safety check with one self-correcting retry. If the figure
    # validator fails, hand the offending figure back to Claude with explicit
    # feedback and ask for a clean regeneration. This handles non-determinism
    # in the LLM's adherence to the "no aggregation" rule. If the retry also
    # fails, propagate as 502 — the safety boundary holds.
    try:
        verify_figures_grounded(narrative, [advisor, top_holdings])
    except LLMUnverifiedFigureError as first_err:
        log.warning(
            "brief_figure_validation_failed_retrying",
            advisor_id=advisor_id,
            error=str(first_err),
        )
        retry_messages = [
            *messages,
            {"role": "assistant", "content": narrative},
            {
                "role": "user",
                "content": (
                    f"Your previous response failed validation: {first_err}. "
                    "Regenerate the brief WITHOUT that figure. "
                    "Either omit the sentence containing it, or rewrite it "
                    "using ONLY dollar amounts that appear verbatim in the "
                    "original context above. Do not aggregate or sum."
                ),
            },
        ]
        retry_response = invoke(client, system=system, messages=retry_messages)
        narrative = _extract_text(retry_response.content)
        usage.input_tokens += retry_response.usage.input_tokens
        usage.output_tokens += retry_response.usage.output_tokens
        usage.cache_read_input_tokens += (
            getattr(retry_response.usage, "cache_read_input_tokens", 0) or 0
        )
        usage.cache_creation_input_tokens += (
            getattr(retry_response.usage, "cache_creation_input_tokens", 0) or 0
        )
        # Re-validate; any second failure propagates as 502.
        verify_figures_grounded(narrative, [advisor, top_holdings])
        log.info("brief_retry_succeeded", advisor_id=advisor_id)

    log.info(
        "brief_response",
        advisor_id=advisor_id,
        narrative_len=len(narrative),
        usage=usage.model_dump(),
    )

    return AdvisorBrief(
        advisor_id=advisor_id,
        advisor_name=advisor["name"],
        narrative=narrative,
        generated_at=datetime.now(UTC),
        usage=usage,
        model=model_for_client(client),
    )
