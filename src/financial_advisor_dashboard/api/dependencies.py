"""Shared FastAPI dependencies."""

from typing import Annotated

import duckdb
from fastapi import Depends, Request

from financial_advisor_dashboard.api.errors import DatabaseUnavailable, LLMUnavailableError
from financial_advisor_dashboard.llm.client import AnthropicProvider


def get_db_connection(request: Request) -> duckdb.DuckDBPyConnection:
    con = getattr(request.app.state, "db", None)
    if con is None:
        raise DatabaseUnavailable("DuckDB connection not initialized")
    return con


def get_llm_client(request: Request) -> AnthropicProvider:
    client = getattr(request.app.state, "anthropic_client", None)
    if client is None:
        raise LLMUnavailableError(
            "No LLM provider configured (set ANTHROPIC_API_KEY or USE_BEDROCK=true)"
        )
    return client


# FastAPI dependency-injection aliases.
#
# `Annotated[T, Depends(f)]` tells FastAPI: "this parameter is of type T, and at
# request time call f() to produce its value." Saving the whole Annotated[...]
# as a module-level alias means every endpoint can just declare
# `con: DBConnection` instead of repeating `Depends(get_db_connection)` and the
# concrete duckdb type on every signature.
#
# Why the type lives in `Annotated[T, ...]` instead of as a default value
# (`con: DuckDBPyConnection = Depends(...)`):
#   - Static type checkers see the real type T (not whatever Depends returns).
#   - The default-value slot stays free for actual defaults.
#   - Subsequent parameters do not need defaults of their own — important
#     because FastAPI parameters with no default must come before defaulted
#     ones in legacy syntax.
DBConnection = Annotated[duckdb.DuckDBPyConnection, Depends(get_db_connection)]
LLMClient = Annotated[AnthropicProvider, Depends(get_llm_client)]
