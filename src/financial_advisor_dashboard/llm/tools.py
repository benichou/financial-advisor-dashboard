"""Tool definitions exposed to Claude for the /ask agentic loop.

Each tool maps 1:1 to an analytics function. Tool input schemas are
hand-written (not derived from response models) so the LLM-facing surface
stays explicit and tightly bounded.

The list is sorted alphabetically by tool name. Order is part of the cached
prefix — never reorder dynamically.
"""

from decimal import Decimal
from typing import Any

import duckdb

from financial_advisor_dashboard.analytics import queries

# ---------------------------------------------------------------------------
# Tool input schemas (Anthropic tool-use format)
# ---------------------------------------------------------------------------

_CUSTODIAN_LEADERBOARD: dict[str, Any] = {
    "name": "custodian_leaderboard",  # the function-like identifier the model "calls"
    "description": (
        "For each custodian, returns advisors ranked by AUM at that custodian "
        "(descending). Includes advisors with $0 AUM at a custodian (registered "
        "rep_id but no accounts) at the bottom of each list. Pass `custodian` to "
        "filter to a single custodian; omit it to get the full per-custodian "
        "leaderboard. All AUM values are USD."
    ),  # natural-language docs that teach the model when to use it
    "input_schema": {
        "type": "object",
        "properties": {
            "custodian": {
                "type": "string",
                "description": "Custodian name to filter to (e.g. 'Schwab'). "
                "Omit for all custodians.",
            },
        },
        "additionalProperties": False,  # JSON Schema for the arguments the model must produce
    },
}

_DATA_QUALITY: dict[str, Any] = {
    "name": "data_quality",
    "description": (
        "Returns a data-hygiene report: orphan tickers (held in accounts but "
        "missing from the securities feed), unassigned accounts (no advisor "
        "claims the account's custodian + rep_id pair), and empty advisors "
        "(advisors with no accounts under management). Use this when asked "
        "about data quality, orphan holdings, unassigned accounts, or empty "
        "books."
    ),
    "input_schema": {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
}

_LIST_ADVISORS: dict[str, Any] = {
    "name": "list_advisors",
    "description": (
        "Returns advisors with their total AUM, account count, and per-custodian "
        "breakdown. Pass `advisor_id` to fetch a single advisor; omit it to "
        "list all advisors (sorted by total AUM descending). Use this when "
        "asked about advisor workloads, top advisors by AUM, or how an "
        "advisor's book is split across custodians."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "advisor_id": {
                "type": "string",
                "description": "Advisor id (e.g. '4'). Omit to list all advisors.",
            },
        },
        "additionalProperties": False,
    },
}

_LIST_SECURITIES: dict[str, Any] = {
    "name": "list_securities",
    "description": (
        "Returns paginated securities with optional filtering by asset class, "
        "liquidity, industry, geography, or risk level (1-5). Use this when "
        "asked about specific market segments (e.g. 'show me illiquid private "
        "equity holdings' → liquidity='illiquid', asset_class='private_equity'). "
        "Note: enrichment fields (asset_class, industry, etc.) may be null for "
        "securities loaded from minimal-shape data."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "asset_class": {"type": "string"},
            "liquidity": {"type": "string"},
            "industry": {"type": "string"},
            "geography": {"type": "string"},
            "risk_min": {"type": "integer", "minimum": 1, "maximum": 5},
            "risk_max": {"type": "integer", "minimum": 1, "maximum": 5},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
            "offset": {"type": "integer", "minimum": 0, "default": 0},
        },
        "additionalProperties": False,
    },
}

_PORTFOLIO_BREAKDOWN: dict[str, Any] = {
    "name": "portfolio_breakdown",
    "description": (
        "Returns firm-wide AUM bucketed by one of: risk_level, industry, "
        "geography, liquidity. Each bucket includes its AUM (USD) and "
        "percentage of firm total. Holdings whose security lacks the dimension "
        "land in an 'unknown' bucket. Use this for concentration/exposure "
        "questions ('what's our exposure to tech?', 'how much of AUM is "
        "illiquid?')."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "dimension": {
                "type": "string",
                "enum": ["risk_level", "industry", "geography", "liquidity"],
                "description": "Which dimension to bucket by.",
            },
        },
        "required": ["dimension"],
        "additionalProperties": False,
    },
}

_TOP_SECURITIES: dict[str, Any] = {
    "name": "top_securities",
    "description": (
        "Returns the top N securities by firm-wide dollar exposure (units * "
        "current price), descending. Includes ticker, security name, exposure "
        "in USD, and number of accounts holding the security. Holdings whose "
        "ticker is missing from the securities feed are included with a null "
        "name (orphans). Use this for concentration/risk-exposure questions."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 50,
                "default": 10,
                "description": "How many top securities to return.",
            },
        },
        "additionalProperties": False,
    },
}

_TOTAL_AUM: dict[str, Any] = {
    "name": "total_aum",
    "description": (
        "Returns the firm's total assets under management (USD) across all "
        "holdings, plus the holdings count. Includes holdings in unassigned "
        "accounts. Use this for the headline 'how big is the firm?' question."
    ),
    "input_schema": {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
}

# Sorted alphabetically by name. Order is part of the cached prefix — do not
# reorder dynamically.
TOOLS: list[dict[str, Any]] = [
    _CUSTODIAN_LEADERBOARD,
    _DATA_QUALITY,
    _LIST_ADVISORS,
    _LIST_SECURITIES,
    _PORTFOLIO_BREAKDOWN,
    _TOP_SECURITIES,
    _TOTAL_AUM,
]


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


def _to_json_safe(obj: Any) -> Any:
    """Recursively convert Decimal → str so the result is json.dumps-able.

    Mirrors the `_Base` model's serialization (Decimals as strings) so the
    LLM sees money values verbatim.
    """
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_to_json_safe(v) for v in obj]
    return obj


class UnknownToolError(ValueError):
    """Raised when the LLM calls a tool name not in TOOLS."""


def dispatch(name: str, tool_input: dict[str, Any], con: duckdb.DuckDBPyConnection) -> Any:
    """Dispatch a tool call to the corresponding analytics function.

    Returns a JSON-safe Python object (Decimals already stringified). The
    caller is responsible for json.dumps-ing it before sending as a
    tool_result content block.
    """
    if name == "total_aum":
        result = queries.total_aum(con)
    elif name == "top_securities":
        limit = int(tool_input.get("limit", 10))
        result = queries.top_securities(con, limit=limit)
    elif name == "custodian_leaderboard":
        custodian = tool_input.get("custodian")
        result = queries.custodian_leaderboard(con, custodian=custodian)
    elif name == "list_advisors":
        advisor_id = tool_input.get("advisor_id")
        result = queries.list_advisors(con, advisor_id=advisor_id)
    elif name == "data_quality":
        result = queries.data_quality(con)
    elif name == "portfolio_breakdown":
        dimension = tool_input["dimension"]
        result = queries.portfolio_breakdown(con, dimension=dimension)
    elif name == "list_securities":
        rows, total = queries.list_securities(
            con,
            limit=int(tool_input.get("limit", 25)),
            offset=int(tool_input.get("offset", 0)),
            asset_class=tool_input.get("asset_class"),
            liquidity=tool_input.get("liquidity"),
            industry=tool_input.get("industry"),
            geography=tool_input.get("geography"),
            risk_min=tool_input.get("risk_min"),
            risk_max=tool_input.get("risk_max"),
        )
        result = {"securities": rows, "total": total}
    else:
        raise UnknownToolError(name)

    return _to_json_safe(result)


def result_row_count(result: Any) -> int:
    """Best-effort count for audit logging (no PII in logs).

    Returns 1 for scalars/dicts, len() for lists.
    """
    if isinstance(result, list):
        return len(result)
    if isinstance(result, dict):
        for k in ("securities", "advisors", "events", "by_bucket"):
            if k in result and isinstance(result[k], list):
                return len(result[k])
        return 1
    return 1
