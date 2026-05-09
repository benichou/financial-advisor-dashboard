"""LLM endpoints — `/ask` natural-language analytics gateway.

The `/advisors/{id}/brief` endpoint lives in routers/advisors.py for URL
grouping; this module owns just `/ask`.
"""

from typing import Annotated

from fastapi import APIRouter, Body
from fastapi.openapi.models import Example

from financial_advisor_dashboard.api.dependencies import DBConnection, LLMClient
from financial_advisor_dashboard.domain.models import AskRequest, AskResponse
from financial_advisor_dashboard.llm.ask import run_ask

router = APIRouter(tags=["llm"])

# Body examples are defined at the route level (not on the AskRequest model
# via Field) so they land at `requestBody.content.application/json.examples`
# in OpenAPI — the dict form Swagger UI renders as a "Try it out" dropdown.
_ASK_EXAMPLES: dict[str, Example] = {
    "total_aum": {
        "summary": "Single-tool — total AUM",
        "description": "Fastest happy-path. Calls `total_aum`, returns a one-sentence narrative.",
        "value": {"question": "What is the firm's total assets under management?"},
    },
    "multi_tool_chain": {
        "summary": "Multi-tool chain — best agentic-loop demo",
        "description": "Forces 2+ tool calls in sequence (custodian leaderboard, then advisors).",
        "value": {
            "question": (
                "Which custodian holds the most AUM, and which advisor leads at that custodian?"
            )
        },
    },
    "top_securities": {
        "summary": "Top exposures",
        "description": "Calls `top_securities` with a limit parameter.",
        "value": {"question": "What are our top 5 securities by exposure?"},
    },
    "portfolio_breakdown": {
        "summary": "Portfolio breakdown by liquidity",
        "description": "Calls `portfolio_breakdown` with `dimension=liquidity`.",
        "value": {"question": "How is the firm's AUM split across asset classes by liquidity?"},
    },
    "data_quality": {
        "summary": "Data-quality diagnostic",
        "description": "Calls `data_quality`. Useful for the 'AI helps an ops person triage' angle.",
        "value": {"question": "Are there any data quality issues I should know about?"},
    },
    "out_of_scope_refusal": {
        "summary": "Out-of-scope (expect a polite refusal)",
        "description": "Demonstrates the prompt boundary holds. `tool_calls=[]`, narrative refuses.",
        "value": {"question": "What's the weather in Paris?"},
    },
}


@router.post(
    "/ask",
    response_model=AskResponse,
    summary="Natural-language analytics gateway (Anthropic tool-use loop)",
)
async def ask(
    # Annotated[AskRequest, Body(...)] attaches a gallery of named example
    # bodies to the OpenAPI schema (Swagger UI renders them as a dropdown)
    # without colonising the default-value slot. That matters here because
    # `con` and `client` are also DI-injected and have no defaults — the
    # legacy `payload: AskRequest = Body(...)` style would force them to.
    payload: Annotated[AskRequest, Body(openapi_examples=_ASK_EXAMPLES)],
    con: DBConnection,
    client: LLMClient,
) -> AskResponse:
    return await run_ask(payload.question, con, client)
