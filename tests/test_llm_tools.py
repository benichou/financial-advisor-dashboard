"""Tests for the 7 tool definitions and the dispatcher."""

import pytest

from financial_advisor_dashboard.llm.tools import TOOLS, UnknownToolError, dispatch


def test_tools_list_is_alphabetical() -> None:
    """Order is part of the cached prefix — must be deterministic."""
    names = [t["name"] for t in TOOLS]
    assert names == sorted(names)


def test_tools_have_required_anthropic_fields() -> None:
    for t in TOOLS:
        assert "name" in t
        assert "description" in t
        assert "input_schema" in t
        schema = t["input_schema"]
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False


def test_tool_names_cover_the_seven() -> None:
    expected = {
        "custodian_leaderboard",
        "data_quality",
        "list_advisors",
        "list_securities",
        "portfolio_breakdown",
        "top_securities",
        "total_aum",
    }
    assert {t["name"] for t in TOOLS} == expected


def test_dispatch_total_aum(seeded_db) -> None:  # type: ignore[no-untyped-def]
    result = dispatch("total_aum", {}, seeded_db)
    assert "total_aum" in result
    assert "holdings_count" in result
    # Decimals must be stringified
    assert isinstance(result["total_aum"], str)


def test_dispatch_top_securities_default_limit(seeded_db) -> None:  # type: ignore[no-untyped-def]
    result = dispatch("top_securities", {}, seeded_db)
    assert isinstance(result, list)
    assert len(result) <= 10


def test_dispatch_top_securities_custom_limit(seeded_db) -> None:  # type: ignore[no-untyped-def]
    result = dispatch("top_securities", {"limit": 3}, seeded_db)
    assert len(result) <= 3


def test_dispatch_custodian_leaderboard_no_filter(seeded_db) -> None:  # type: ignore[no-untyped-def]
    result = dispatch("custodian_leaderboard", {}, seeded_db)
    assert isinstance(result, list)
    if result:
        assert "custodian" in result[0]
        assert "advisors" in result[0]


def test_dispatch_list_advisors_all(seeded_db) -> None:  # type: ignore[no-untyped-def]
    result = dispatch("list_advisors", {}, seeded_db)
    assert isinstance(result, list)
    assert len(result) > 0
    assert "id" in result[0]
    assert "total_aum" in result[0]


def test_dispatch_data_quality(seeded_db) -> None:  # type: ignore[no-untyped-def]
    result = dispatch("data_quality", {}, seeded_db)
    assert "summary" in result
    assert "orphan_tickers" in result
    assert "unassigned_accounts" in result
    assert "empty_advisors" in result


def test_dispatch_portfolio_breakdown_each_dimension(seeded_db) -> None:  # type: ignore[no-untyped-def]
    for dim in ["risk_level", "industry", "geography", "liquidity"]:
        result = dispatch("portfolio_breakdown", {"dimension": dim}, seeded_db)
        assert "total_aum" in result
        assert "by_bucket" in result


def test_dispatch_list_securities_paginated(seeded_db) -> None:  # type: ignore[no-untyped-def]
    result = dispatch("list_securities", {"limit": 5, "offset": 0}, seeded_db)
    assert "securities" in result
    assert "total" in result
    assert len(result["securities"]) <= 5


def test_dispatch_unknown_tool_raises(seeded_db) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(UnknownToolError):
        dispatch("nonexistent_tool", {}, seeded_db)


def test_dispatch_decimals_become_strings(seeded_db) -> None:  # type: ignore[no-untyped-def]
    """The dispatcher must serialize Decimal -> str everywhere so the LLM
    sees money values as strings (no precision loss)."""
    result = dispatch("total_aum", {}, seeded_db)
    assert isinstance(result["total_aum"], str)

    advisors = dispatch("list_advisors", {}, seeded_db)
    for adv in advisors:
        assert isinstance(adv["total_aum"], str)
        for c in adv["custodians"]:
            assert isinstance(c["aum_at_custodian"], str)
