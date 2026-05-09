"""DuckDB connection management.

DuckDB is single-writer in its default in-process mode. At this stage,
we open one connection per process; production would use a pool / per-request
connection.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import duckdb

from financial_advisor_dashboard.config.settings import settings


def open_connection(database_path: str | None = None) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection. Caller is responsible for closing."""
    path = database_path or settings.database_path
    con = duckdb.connect(path)
    con.execute(f"SET threads = {settings.duckdb_threads}")
    return con


@contextmanager
def get_connection(database_path: str | None = None) -> Iterator[duckdb.DuckDBPyConnection]:
    """Context manager for a DuckDB connection."""
    con = open_connection(database_path)
    try:
        yield con
    finally:
        con.close()
