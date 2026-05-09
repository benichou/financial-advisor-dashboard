"""Tests for the /ask agentic loop.

The Anthropic SDK is mocked at the boundary: tests configure
`mock_anthropic_client.messages.create.side_effect` with a sequence of fake
Message objects (built via conftest helpers).
"""

import httpx
import pytest

from tests.conftest import (
    make_multi_tool_use_response,
    make_text_response,
    make_tool_use_response,
)


@pytest.fixture
async def client(app_with_llm):  # type: ignore[no-untyped-def]
    transport = httpx.ASGITransport(app=app_with_llm)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# ---------------------------------------------------------------------------
# Happy paths
# ---------------------------------------------------------------------------


async def test_ask_one_tool_then_answer(client, mock_anthropic_client) -> None:  # type: ignore[no-untyped-def]
    """Loop: tool_use → tool_result → end_turn."""
    mock_anthropic_client.messages.create.side_effect = [
        make_tool_use_response("total_aum", {}),
        make_text_response("The firm's total AUM is in the result above."),
    ]
    resp = await client.post("/api/v1/ask", json={"question": "What is total AUM?"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["answer"]
    assert body["iterations"] == 2
    assert len(body["tool_calls"]) == 1
    assert body["tool_calls"][0]["name"] == "total_aum"
    assert body["refusal"] is None


async def test_ask_no_tool_just_answer(client, mock_anthropic_client) -> None:  # type: ignore[no-untyped-def]
    """Loop: end_turn on first iteration with no tool calls."""
    mock_anthropic_client.messages.create.side_effect = [
        make_text_response("That's outside my scope.")
    ]
    resp = await client.post("/api/v1/ask", json={"question": "What's the weather?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["iterations"] == 1
    assert body["tool_calls"] == []


async def test_ask_multi_tool_in_one_turn(client, mock_anthropic_client) -> None:  # type: ignore[no-untyped-def]
    """Claude can emit N tool_use blocks in one assistant turn — all must
    execute and ALL tool_result blocks must go in one user message."""
    mock_anthropic_client.messages.create.side_effect = [
        make_multi_tool_use_response([("total_aum", {}), ("data_quality", {})]),
        make_text_response("Two tools ran successfully."),
    ]
    resp = await client.post("/api/v1/ask", json={"question": "Health check?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["iterations"] == 2
    assert len(body["tool_calls"]) == 2
    assert {tc["name"] for tc in body["tool_calls"]} == {"total_aum", "data_quality"}


# ---------------------------------------------------------------------------
# Error paths
# ---------------------------------------------------------------------------


async def test_ask_iteration_cap_exceeded(client, mock_anthropic_client) -> None:  # type: ignore[no-untyped-def]
    """If Claude keeps tool-calling forever, we abort with 500."""
    mock_anthropic_client.messages.create.side_effect = [
        make_tool_use_response("total_aum", {}, tool_use_id=f"tu_{i}") for i in range(20)
    ]
    resp = await client.post("/api/v1/ask", json={"question": "loop forever"})
    assert resp.status_code == 500
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["type"] == "/errors/llm-iteration-cap"


async def test_ask_refusal_returns_200_with_payload(client, mock_anthropic_client) -> None:  # type: ignore[no-untyped-def]
    mock_anthropic_client.messages.create.side_effect = [
        make_text_response("I can't help with that.", stop_reason="refusal"),
    ]
    resp = await client.post("/api/v1/ask", json={"question": "..."})
    assert resp.status_code == 200
    body = resp.json()
    assert body["refusal"] == "I can't help with that."
    assert body["answer"] == ""


async def test_ask_max_tokens_mid_response_504(client, mock_anthropic_client) -> None:  # type: ignore[no-untyped-def]
    mock_anthropic_client.messages.create.side_effect = [
        make_text_response("partial...", stop_reason="max_tokens"),
    ]
    resp = await client.post("/api/v1/ask", json={"question": "..."})
    assert resp.status_code == 504
    assert resp.json()["type"] == "/errors/llm-timeout"


async def test_ask_fabricated_figure_502(client, mock_anthropic_client) -> None:  # type: ignore[no-untyped-def]
    """The narrative quotes a number that wasn't in any tool result."""
    mock_anthropic_client.messages.create.side_effect = [
        make_text_response("Total AUM is exactly $99,999,999,999.42 across the firm."),
    ]
    resp = await client.post("/api/v1/ask", json={"question": "What is total AUM?"})
    assert resp.status_code == 502
    assert resp.json()["type"] == "/errors/llm-unverified-figure"


async def test_ask_validation_error_on_empty_question(client) -> None:  # type: ignore[no-untyped-def]
    resp = await client.post("/api/v1/ask", json={"question": ""})
    assert resp.status_code == 422


async def test_ask_503_when_llm_disabled(app_with_seeded_db) -> None:  # type: ignore[no-untyped-def]
    """When ANTHROPIC_API_KEY is unset, app.state.anthropic_client is None
    and the dependency should return 503 RFC 7807."""
    app_with_seeded_db.state.anthropic_client = None
    transport = httpx.ASGITransport(app=app_with_seeded_db)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.post("/api/v1/ask", json={"question": "anything"})
    assert resp.status_code == 503
    assert resp.json()["type"] == "/errors/llm-unavailable"


# ---------------------------------------------------------------------------
# Tool-dispatch resilience
# ---------------------------------------------------------------------------


async def test_ask_invalid_tool_input_is_recoverable(client, mock_anthropic_client) -> None:  # type: ignore[no-untyped-def]
    """If a tool dispatch fails, we send is_error=true to Claude and let it
    recover. The loop continues; the request doesn't 500 outright."""
    mock_anthropic_client.messages.create.side_effect = [
        make_tool_use_response("portfolio_breakdown", {"dimension": "not_a_real_dimension"}),
        make_text_response("Sorry, that dimension isn't valid."),
    ]
    resp = await client.post("/api/v1/ask", json={"question": "breakdown by ?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["tool_calls"][0]["output_summary"].startswith("error:")
