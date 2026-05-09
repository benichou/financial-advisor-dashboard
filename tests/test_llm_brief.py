"""Tests for GET /api/v1/advisors/{id}/brief."""

import httpx
import pytest

from tests.conftest import make_text_response


@pytest.fixture
async def client(app_with_llm):  # type: ignore[no-untyped-def]
    transport = httpx.ASGITransport(app=app_with_llm)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _first_advisor_id(seeded_db) -> str:  # type: ignore[no-untyped-def]
    row = seeded_db.execute("SELECT id FROM advisors ORDER BY id LIMIT 1").fetchone()
    assert row is not None
    return str(row[0])


async def test_brief_happy_path(client, mock_anthropic_client, seeded_db) -> None:  # type: ignore[no-untyped-def]
    advisor_id = _first_advisor_id(seeded_db)
    mock_anthropic_client.messages.create.return_value = make_text_response(
        "Three paragraphs of brief content here. The advisor manages a sizeable book."
    )
    resp = await client.get(f"/api/v1/advisors/{advisor_id}/brief")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["advisor_id"] == advisor_id
    assert body["narrative"]
    assert "generated_at" in body
    assert body["model"]


async def test_brief_unknown_advisor_404(client) -> None:  # type: ignore[no-untyped-def]
    """Unknown advisor must 404 BEFORE any LLM call."""
    resp = await client.get("/api/v1/advisors/this-id-does-not-exist/brief")
    assert resp.status_code == 404
    assert resp.json()["type"] == "/errors/advisor-not-found"


async def test_brief_503_when_llm_disabled(app_with_seeded_db, seeded_db) -> None:  # type: ignore[no-untyped-def]
    """No API key → 503 RFC 7807, even for valid advisor."""
    advisor_id = _first_advisor_id(seeded_db)
    app_with_seeded_db.state.anthropic_client = None
    transport = httpx.ASGITransport(app=app_with_seeded_db)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.get(f"/api/v1/advisors/{advisor_id}/brief")
    assert resp.status_code == 503
    assert resp.json()["type"] == "/errors/llm-unavailable"


async def test_brief_no_llm_called_for_unknown_advisor(client, mock_anthropic_client) -> None:  # type: ignore[no-untyped-def]
    """Sanity: 404 path must not invoke the SDK."""
    await client.get("/api/v1/advisors/nonexistent/brief")
    mock_anthropic_client.messages.create.assert_not_called()
