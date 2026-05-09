"""Shared pytest fixtures.

Strategy: each test gets a fresh in-memory DuckDB seeded from the committed
`data/*.json` fixtures. Tests are isolated; no shared state between them.
"""

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import duckdb
import pytest
from anthropic.types import TextBlock, ToolUseBlock

from financial_advisor_dashboard.ingest.loader import ingest_all

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"


@pytest.fixture
def seeded_db() -> Iterator[duckdb.DuckDBPyConnection]:
    """In-memory DuckDB seeded from committed fixtures."""
    con = duckdb.connect(":memory:")
    ingest_all(
        con,
        advisors_path=DATA_DIR / "advisors.json",
        accounts_path=DATA_DIR / "accounts.json",
        securities_path=DATA_DIR / "securities.json",
        valuation_events_path=DATA_DIR / "valuation_events.json",
    )
    try:
        yield con
    finally:
        con.close()


@pytest.fixture
def app_with_seeded_db(seeded_db):  # type: ignore[no-untyped-def]
    """FastAPI app instance with the seeded in-memory DB attached.

    Note: we override the lifespan-managed `app.state.db` directly because
    the lifespan opens a fresh on-disk connection. Tests use this fixture
    via httpx.AsyncClient(app=app, ...).
    """
    from financial_advisor_dashboard.api.app import create_app

    app = create_app()
    app.state.db = seeded_db
    return app


# ---------------------------------------------------------------------------
# LLM test helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_anthropic_client() -> MagicMock:
    """A bare MagicMock — tests configure `.messages.create.side_effect` or
    `.return_value` to script the conversation."""
    return MagicMock()


@pytest.fixture
def app_with_llm(app_with_seeded_db, mock_anthropic_client):  # type: ignore[no-untyped-def]
    """App with seeded DB and a mock Anthropic client attached to app.state."""
    app_with_seeded_db.state.anthropic_client = mock_anthropic_client
    return app_with_seeded_db


def make_text_response(
    text: str,
    *,
    stop_reason: str = "end_turn",
    input_tokens: int = 10,
    output_tokens: int = 20,
    cache_read_input_tokens: int = 0,
    cache_creation_input_tokens: int = 0,
) -> SimpleNamespace:
    """Build a fake Anthropic Message with one text block.

    Uses real SDK types for content blocks so `isinstance(block, TextBlock)`
    style checks in production code narrow correctly.
    """
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=[TextBlock(type="text", text=text, citations=None)],
        usage=SimpleNamespace(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_input_tokens=cache_read_input_tokens,
            cache_creation_input_tokens=cache_creation_input_tokens,
        ),
    )


def make_tool_use_response(
    tool_name: str,
    tool_input: dict[str, Any],
    *,
    tool_use_id: str = "tu_1",
    input_tokens: int = 10,
    output_tokens: int = 20,
) -> SimpleNamespace:
    """Build a fake Anthropic Message with one tool_use block (stop_reason=tool_use)."""
    return SimpleNamespace(
        stop_reason="tool_use",
        content=[
            ToolUseBlock(type="tool_use", id=tool_use_id, name=tool_name, input=tool_input),
        ],
        usage=SimpleNamespace(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
        ),
    )


def make_multi_tool_use_response(
    tool_calls: list[tuple[str, dict[str, Any]]],
    *,
    input_tokens: int = 10,
    output_tokens: int = 20,
) -> SimpleNamespace:
    """Build a fake response with multiple tool_use blocks in one assistant turn."""
    return SimpleNamespace(
        stop_reason="tool_use",
        content=[
            ToolUseBlock(type="tool_use", id=f"tu_{i}", name=name, input=tinput)
            for i, (name, tinput) in enumerate(tool_calls)
        ],
        usage=SimpleNamespace(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
        ),
    )
