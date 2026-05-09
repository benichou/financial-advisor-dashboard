"""Tests for the Jinja2 prompt loader and the four prompt templates."""

import pytest
from jinja2.exceptions import UndefinedError

from financial_advisor_dashboard.llm.prompts import render


def test_ask_system_renders_byte_stable() -> None:
    """The system prompt is the cached prefix — must render byte-for-byte
    identical across calls. If this breaks, prompt caching silently no-ops."""
    a = render("ask_system.md")
    b = render("ask_system.md")
    assert a == b
    assert isinstance(a, str)
    assert len(a) > 100  # sanity — not empty


def test_brief_system_renders_byte_stable() -> None:
    a = render("brief_system.md")
    b = render("brief_system.md")
    assert a == b
    assert len(a) > 100


def test_ask_system_contains_money_safety_rule() -> None:
    text = render("ask_system.md")
    assert "verbatim" in text.lower()
    assert "<user_question>" in text  # injection guard mentions the wrapper


def test_brief_system_contains_money_safety_rule() -> None:
    text = render("brief_system.md")
    assert "verbatim" in text.lower()


def test_ask_user_wraps_question_in_tags() -> None:
    out = render("ask_user.md", question="What is total AUM?")
    assert "<user_question>" in out
    assert "</user_question>" in out
    assert "What is total AUM?" in out


def test_strict_undefined_raises_on_missing_variable() -> None:
    """ask_user.md requires `question` — omitting it should raise loudly."""
    with pytest.raises(UndefinedError):
        render("ask_user.md")


def test_brief_context_renders_with_full_data() -> None:
    out = render(
        "brief_context.md",
        advisor_name="Jane Doe",
        total_aum="$12,345,678.90",
        account_count=5,
        custodians=[
            {"name": "Schwab", "aum_at_custodian": "$10,000,000.00", "account_count": 3},
        ],
        top_holdings=[
            {
                "ticker": "AAPL",
                "name": "Apple Inc.",
                "market_value": "$1,000,000.00",
                "accounts_holding": 2,
            }
        ],
    )
    assert "Jane Doe" in out
    assert "$12,345,678.90" in out
    assert "Schwab" in out
    assert "AAPL" in out


def test_brief_context_handles_empty_lists() -> None:
    """Empty custodians/top_holdings should render the placeholder text."""
    out = render(
        "brief_context.md",
        advisor_name="Empty Advisor",
        total_aum="$0.00",
        account_count=0,
        custodians=[],
        top_holdings=[],
    )
    assert "no custodian relationships" in out
    assert "no holdings" in out
