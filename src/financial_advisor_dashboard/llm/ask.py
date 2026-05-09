"""Agentic /ask loop.

Claude picks among the 7 curated tools to answer a natural-language question,
our code executes the deterministic SQL, Claude narrates the result. Every
numeric figure in the final narrative is checked against the tool results
(money-safety boundary).
"""

import asyncio
import json
from typing import Any, cast

import duckdb
from anthropic.types import ToolUseBlock

from financial_advisor_dashboard.api.errors import LLMIterationCapError, LLMTimeoutError
from financial_advisor_dashboard.config.logging import get_logger
from financial_advisor_dashboard.config.settings import settings
from financial_advisor_dashboard.domain.models import (
    AskResponse,
    LLMUsage,
    ToolCallTrace,
)
from financial_advisor_dashboard.llm.client import AnthropicProvider, invoke, model_for_client
from financial_advisor_dashboard.llm.prompts import render
from financial_advisor_dashboard.llm.tools import TOOLS, dispatch, result_row_count
from financial_advisor_dashboard.llm.validators import verify_figures_grounded

log = get_logger("llm.ask")


def _build_system_blocks() -> list[dict[str, Any]]:
    """System prompt as a single text block with a cache_control breakpoint.

    Caching the last system block caches the whole prefix (tools + system)
    per Anthropic's render order.
    """
    return [
        {
            "type": "text",
            "text": render("ask_system.md"),
            "cache_control": {"type": "ephemeral"},
        }
    ]


def _extract_text(content: list[Any]) -> str:
    """Concatenate text blocks from a Message.content list."""
    parts: list[str] = []
    for block in content:
        if getattr(block, "type", None) == "text":
            parts.append(block.text)
    return "".join(parts).strip()


async def run_ask(
    question: str,
    con: duckdb.DuckDBPyConnection,
    client: AnthropicProvider,
) -> AskResponse:
    """Run the /ask agentic loop. Wraps the sync Anthropic SDK in to_thread."""
    return await asyncio.to_thread(_run_ask_sync, question, con, client)


def _run_ask_sync(
    question: str,
    con: duckdb.DuckDBPyConnection,
    client: AnthropicProvider,
) -> AskResponse:
    log.info("ask_request", question=question[:200])

    system = _build_system_blocks()
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": render("ask_user.md", question=question)}
    ]

    tool_calls: list[ToolCallTrace] = []
    tool_results_full: list[Any] = []  # for the figure validator
    usage = LLMUsage()
    iterations = 0
    answer = ""
    refusal: str | None = None

    while True:
        if iterations >= settings.claude_max_tool_iterations:
            log.warning("ask_iteration_cap", iterations=iterations)
            raise LLMIterationCapError(
                f"Exceeded tool iteration cap of {settings.claude_max_tool_iterations}"
            )
        iterations += 1

        response = invoke(client, system=system, messages=messages, tools=TOOLS)

        # Accumulate usage across the loop
        usage.input_tokens += response.usage.input_tokens
        usage.output_tokens += response.usage.output_tokens
        usage.cache_read_input_tokens += getattr(response.usage, "cache_read_input_tokens", 0) or 0
        usage.cache_creation_input_tokens += (
            getattr(response.usage, "cache_creation_input_tokens", 0) or 0
        )

        # Cumulative-token budget cap (cheaper guard than iteration cap)
        if usage.input_tokens + usage.output_tokens > settings.claude_token_budget_per_request:
            log.warning("ask_token_budget_exceeded", usage=usage.model_dump())
            raise LLMIterationCapError(
                f"Token budget of {settings.claude_token_budget_per_request} exceeded"
            )

        stop_reason = response.stop_reason

        if stop_reason == "tool_use":
            # Append the assistant turn (verbatim — preserves tool_use blocks)
            messages.append({"role": "assistant", "content": response.content})

            # Execute every tool_use block and collect tool_result blocks for
            # one combined user message (Anthropic requires all results go
            # together in a single user turn).
            tool_result_blocks: list[dict[str, Any]] = []
            for block in response.content:
                if not isinstance(block, ToolUseBlock):
                    continue
                # Anthropic SDK types `block.input` as `object`; at runtime it
                # is always the dict deserialized from the model's JSON output.
                tool_input = cast(dict[str, Any], block.input)
                try:
                    result = dispatch(block.name, tool_input, con)
                    result_json = json.dumps(result, default=str)
                    tool_results_full.append(result)
                    log.info(
                        "tool_call",
                        tool_name=block.name,
                        tool_input=tool_input,
                        result_row_count=result_row_count(result),
                    )
                    tool_result_blocks.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result_json,
                            "is_error": False,
                        }
                    )
                    tool_calls.append(
                        ToolCallTrace(
                            name=block.name,
                            input=tool_input,
                            output_summary=f"{result_row_count(result)} rows",
                        )
                    )
                except Exception as e:
                    # Don't bail the loop — let Claude see the failure and recover.
                    log.error("tool_dispatch_failed", tool_name=block.name, error=str(e))
                    tool_result_blocks.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": f"Error: {type(e).__name__}: {e}",
                            "is_error": True,
                        }
                    )
                    tool_calls.append(
                        ToolCallTrace(
                            name=block.name,
                            input=tool_input,
                            output_summary=f"error: {type(e).__name__}",
                        )
                    )

            messages.append({"role": "user", "content": tool_result_blocks})
            continue

        if stop_reason in ("end_turn", "pause_turn"):
            answer = _extract_text(response.content)
            break

        if stop_reason == "max_tokens":
            log.warning("ask_max_tokens_hit", iterations=iterations)
            raise LLMTimeoutError("AI assistant hit the response token limit before finishing")

        if stop_reason == "refusal":
            refusal = _extract_text(response.content) or "Request refused."
            break

        # Defensive fallback for any future stop_reason we haven't enumerated.
        log.warning("ask_unknown_stop_reason", stop_reason=stop_reason)
        answer = _extract_text(response.content)
        break

    # Money-safety check — every figure in the narrative must be grounded in
    # at least one tool result. Raises LLMUnverifiedFigureError on failure.
    if answer:
        verify_figures_grounded(answer, tool_results_full)

    log.info(
        "ask_response",
        iterations=iterations,
        answer_len=len(answer),
        refusal=bool(refusal),
        usage=usage.model_dump(),
    )

    return AskResponse(
        question=question,
        answer=answer,
        tool_calls=tool_calls,
        usage=usage,
        model=model_for_client(client),
        iterations=iterations,
        refusal=refusal,
    )
