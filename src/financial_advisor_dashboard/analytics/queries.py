"""All analytics queries against the DuckDB store.

One module so every SQL query is in one place — easy to grep, easy to review.
Each function returns plain dicts (or lists of dicts); the API routers wrap
those into pydantic response models.
"""

from collections import defaultdict
from decimal import Decimal
from typing import Any

import duckdb


# ---------------------------------------------------------------------------
# Q1 — Total AUM across all accounts
# ---------------------------------------------------------------------------
def total_aum(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Q1: Total firm AUM across all holdings.

    Permissive read of "advisors are managing": includes holdings in
    unassigned accounts. See README assumption #1.
    """
    row = con.execute(
        """
        SELECT
            COALESCE(SUM(units * unit_price), 0) AS total_aum,
            COUNT(*) AS holdings_count
        FROM holdings
        """
    ).fetchone()
    total = Decimal(str(row[0])) if row else Decimal("0")
    count = int(row[1]) if row else 0
    return {"total_aum": total, "holdings_count": count}


## answer should be around 5257903775.73483404 USD, number of holdings count is 7609 # go check in the duck db interactive console


# ---------------------------------------------------------------------------
# Q2 — Top securities by exposure
# ---------------------------------------------------------------------------
def top_securities(con: duckdb.DuckDBPyConnection, limit: int = 10) -> list[dict[str, Any]]:
    """Q2: Top N securities by firm-wide dollar exposure.

    Edge case: holdings whose ticker is missing from the securities feed
    aggregate normally but `name` will be NULL — surfaces orphan tickers in
    the response.
    """
    rows = con.execute(
        """
        SELECT
            h.ticker,
            s.name,
            SUM(h.units * h.unit_price) AS exposure,
            COUNT(DISTINCT h.account_number) AS accounts_holding
        FROM holdings h
        LEFT JOIN securities s ON s.ticker = h.ticker
        GROUP BY h.ticker, s.name
        ORDER BY exposure DESC
        LIMIT ?
        """,
        [limit],
    ).fetchall()
    return [
        {
            "ticker": r[0],
            "name": r[1],
            "exposure_usd": Decimal(str(r[2])),
            "accounts_holding": int(r[3]),
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Q3 — Per-custodian advisor leaderboard
# ---------------------------------------------------------------------------
def custodian_leaderboard(
    con: duckdb.DuckDBPyConnection, custodian: str | None = None
) -> list[dict[str, Any]]:
    """Q3: For each custodian, ordered list of advisors by AUM at that custodian.

    Includes advisors with $0 AUM at a custodian (registered repId, no accounts)
    at the bottom of each list.
    """
    where = "WHERE ac.custodian = ?" if custodian else ""
    params: list[Any] = [custodian] if custodian else []

    rows = con.execute(
        f"""
        WITH custodian_aum AS (
            SELECT
                ac.custodian,
                a.id   AS advisor_id,
                a.name AS advisor_name,
                COALESCE(SUM(h.units * h.unit_price), 0) AS aum
            FROM advisor_custodians ac
            JOIN advisors a ON a.id = ac.advisor_id
            LEFT JOIN accounts acc
                ON acc.custodian = ac.custodian AND acc.rep_id = ac.rep_id
            LEFT JOIN holdings h ON h.account_number = acc.number
            {where}
            GROUP BY ac.custodian, a.id, a.name
        )
        SELECT custodian, advisor_id, advisor_name, aum,
               RANK() OVER (PARTITION BY custodian ORDER BY aum DESC) AS rnk
        FROM custodian_aum
        ORDER BY custodian, rnk
        """,
        params,
    ).fetchall()

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for cust, aid, aname, aum, rnk in rows:
        grouped[cust].append(
            {
                "advisor_id": aid,
                "advisor_name": aname,
                "aum_at_custodian": Decimal(str(aum)),
                "rank": int(rnk),
            }
        )
    return [{"custodian": c, "advisors": advisors} for c, advisors in sorted(grouped.items())]


# ---------------------------------------------------------------------------
# Advisors — workload summaries (consumer-shaped /advisors)
# ---------------------------------------------------------------------------
def list_advisors(
    con: duckdb.DuckDBPyConnection, advisor_id: str | None = None
) -> list[dict[str, Any]]:
    """Return advisors with total AUM, account count, and per-custodian breakdown."""
    where_a = "WHERE a.id = ?" if advisor_id else ""
    params: list[Any] = [advisor_id] if advisor_id else []

    advisor_rows = con.execute(
        f"""
        SELECT
            a.id, a.name,
            COALESCE(SUM(h.units * h.unit_price), 0)     AS total_aum,
            COUNT(DISTINCT acc.number)                   AS account_count
        FROM advisors a
        LEFT JOIN advisor_custodians ac ON ac.advisor_id = a.id
        LEFT JOIN accounts acc
            ON acc.custodian = ac.custodian AND acc.rep_id = ac.rep_id
        LEFT JOIN holdings h ON h.account_number = acc.number
        {where_a}
        GROUP BY a.id, a.name
        ORDER BY total_aum DESC
        """,
        params,
    ).fetchall()

    advisor_map: dict[str, dict[str, Any]] = {
        r[0]: {
            "id": r[0],
            "name": r[1],
            "total_aum": Decimal(str(r[2])),
            "account_count": int(r[3]),
            "custodians": [],
        }
        for r in advisor_rows
    }

    where_b = "WHERE ac.advisor_id = ?" if advisor_id else ""
    cust_rows = con.execute(
        f"""
        SELECT
            ac.advisor_id, ac.custodian, ac.rep_id,
            COALESCE(SUM(h.units * h.unit_price), 0) AS aum,
            COUNT(DISTINCT acc.number)               AS account_count
        FROM advisor_custodians ac
        LEFT JOIN accounts acc
            ON acc.custodian = ac.custodian AND acc.rep_id = ac.rep_id
        LEFT JOIN holdings h ON h.account_number = acc.number
        {where_b}
        GROUP BY ac.advisor_id, ac.custodian, ac.rep_id
        ORDER BY ac.advisor_id, aum DESC
        """,
        params,
    ).fetchall()

    for aid, cust, rid, aum, acc_count in cust_rows:
        if aid in advisor_map:
            advisor_map[aid]["custodians"].append(
                {
                    "name": cust,
                    "rep_id": rid,
                    "aum_at_custodian": Decimal(str(aum)),
                    "account_count": int(acc_count),
                }
            )
    return list(advisor_map.values())


def top_holdings_for_advisor(
    con: duckdb.DuckDBPyConnection, advisor_id: str, limit: int = 10
) -> list[dict[str, Any]]:
    """Top N holdings (by market value) across all accounts under one advisor."""
    rows = con.execute(
        """
        SELECT
            h.ticker,
            s.name,
            SUM(h.units * h.unit_price)        AS market_value,
            COUNT(DISTINCT h.account_number)   AS accounts_holding
        FROM advisor_custodians ac
        JOIN accounts acc
            ON acc.custodian = ac.custodian AND acc.rep_id = ac.rep_id
        JOIN holdings h ON h.account_number = acc.number
        LEFT JOIN securities s ON s.ticker = h.ticker
        WHERE ac.advisor_id = ?
        GROUP BY h.ticker, s.name
        ORDER BY market_value DESC
        LIMIT ?
        """,
        [advisor_id, limit],
    ).fetchall()
    return [
        {
            "ticker": r[0],
            "name": r[1],
            "market_value": Decimal(str(r[2])),
            "accounts_holding": int(r[3]),
        }
        for r in rows
    ]


def list_advisor_accounts(con: duckdb.DuckDBPyConnection, advisor_id: str) -> list[dict[str, Any]]:
    """Return accounts under a single advisor (joined via advisor_custodians)."""
    rows = con.execute(
        """
        SELECT
            acc.number, acc.name, acc.custodian, acc.rep_id,
            COALESCE(SUM(h.units * h.unit_price), 0) AS total_value,
            COUNT(h.ticker)                           AS holdings_count
        FROM advisor_custodians ac
        JOIN accounts acc
            ON acc.custodian = ac.custodian AND acc.rep_id = ac.rep_id
        LEFT JOIN holdings h ON h.account_number = acc.number
        WHERE ac.advisor_id = ?
        GROUP BY acc.number, acc.name, acc.custodian, acc.rep_id
        ORDER BY total_value DESC
        """,
        [advisor_id],
    ).fetchall()
    return [
        {
            "number": r[0],
            "name": r[1],
            "custodian": r[2],
            "rep_id": r[3],
            "advisor_id": advisor_id,
            "advisor_name": None,
            "total_value": Decimal(str(r[4])),
            "holdings_count": int(r[5]),
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------
def list_accounts(
    con: duckdb.DuckDBPyConnection, limit: int = 50, offset: int = 0
) -> tuple[list[dict[str, Any]], int]:
    total_row = con.execute("SELECT COUNT(*) FROM accounts").fetchone()
    total = int(total_row[0]) if total_row else 0
    rows = con.execute(
        """
        SELECT
            acc.number, acc.name, acc.custodian, acc.rep_id,
            ac.advisor_id,
            a.name AS advisor_name,
            COALESCE(SUM(h.units * h.unit_price), 0) AS total_value,
            COUNT(h.ticker)                           AS holdings_count
        FROM accounts acc
        LEFT JOIN advisor_custodians ac
            ON ac.custodian = acc.custodian AND ac.rep_id = acc.rep_id
        LEFT JOIN advisors a ON a.id = ac.advisor_id
        LEFT JOIN holdings h ON h.account_number = acc.number
        GROUP BY acc.number, acc.name, acc.custodian, acc.rep_id, ac.advisor_id, a.name
        ORDER BY total_value DESC
        LIMIT ? OFFSET ?
        """,
        [limit, offset],
    ).fetchall()
    return [
        {
            "number": r[0],
            "name": r[1],
            "custodian": r[2],
            "rep_id": r[3],
            "advisor_id": r[4],
            "advisor_name": r[5],
            "total_value": Decimal(str(r[6])),
            "holdings_count": int(r[7]),
        }
        for r in rows
    ], total


def get_account_detail(con: duckdb.DuckDBPyConnection, number: str) -> dict[str, Any] | None:
    """Get account with holdings + resolved security info."""
    base = con.execute(
        """
        SELECT
            acc.number, acc.name, acc.custodian, acc.rep_id,
            ac.advisor_id, a.name AS advisor_name
        FROM accounts acc
        LEFT JOIN advisor_custodians ac
            ON ac.custodian = acc.custodian AND ac.rep_id = acc.rep_id
        LEFT JOIN advisors a ON a.id = ac.advisor_id
        WHERE acc.number = ?
        """,
        [number],
    ).fetchone()
    if base is None:
        return None

    holding_rows = con.execute(
        """
        SELECT
            h.ticker, h.units, h.unit_price,
            (h.units * h.unit_price) AS market_value,
            s.name, s.asset_class
        FROM holdings h
        LEFT JOIN securities s ON s.ticker = h.ticker
        WHERE h.account_number = ?
        ORDER BY market_value DESC
        """,
        [number],
    ).fetchall()
    holdings = [
        {
            "ticker": h[0],
            "units": Decimal(str(h[1])),
            "unit_price": Decimal(str(h[2])),
            "market_value": Decimal(str(h[3])),
            "security_name": h[4],
            "asset_class": h[5],
        }
        for h in holding_rows
    ]
    total_value = sum((h["market_value"] for h in holdings), start=Decimal("0"))
    return {
        "number": base[0],
        "name": base[1],
        "custodian": base[2],
        "rep_id": base[3],
        "advisor_id": base[4],
        "advisor_name": base[5],
        "holdings": holdings,
        "total_value": total_value,
    }


# ---------------------------------------------------------------------------
# Securities — list + detail + valuation history
# ---------------------------------------------------------------------------
def list_securities(
    con: duckdb.DuckDBPyConnection,
    limit: int = 50,
    offset: int = 0,
    asset_class: str | None = None,
    liquidity: str | None = None,
    industry: str | None = None,
    geography: str | None = None,
    risk_min: int | None = None,
    risk_max: int | None = None,
) -> tuple[list[dict[str, Any]], int]:
    where_clauses: list[str] = []
    params: list[Any] = []
    if asset_class:
        where_clauses.append("asset_class = ?")
        params.append(asset_class)
    if liquidity:
        where_clauses.append("liquidity = ?")
        params.append(liquidity)
    if industry:
        where_clauses.append("industry = ?")
        params.append(industry)
    if geography:
        where_clauses.append("geography = ?")
        params.append(geography)
    if risk_min is not None:
        where_clauses.append("risk_level >= ?")
        params.append(risk_min)
    if risk_max is not None:
        where_clauses.append("risk_level <= ?")
        params.append(risk_max)
    where = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    total_row = con.execute(f"SELECT COUNT(*) FROM securities {where}", params).fetchone()
    total = int(total_row[0]) if total_row else 0
    rows = con.execute(
        f"""
        SELECT id, ticker, name, asset_class, sub_asset_class, liquidity, risk_level,
               industry, geography, issuer_company, date_added
        FROM securities
        {where}
        ORDER BY ticker
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()
    return [
        {
            "id": r[0],
            "ticker": r[1],
            "name": r[2],
            "asset_class": r[3],
            "sub_asset_class": r[4],
            "liquidity": r[5],
            "risk_level": r[6],
            "industry": r[7],
            "geography": r[8],
            "issuer_company": r[9],
            "date_added": r[10],
        }
        for r in rows
    ], total


def get_security_detail(
    con: duckdb.DuckDBPyConnection, ticker: str, top_holders_limit: int = 10
) -> dict[str, Any] | None:
    base = con.execute(
        """
        SELECT id, ticker, name, asset_class, sub_asset_class, liquidity, risk_level,
               industry, geography, issuer_company, date_added
        FROM securities WHERE ticker = ?
        """,
        [ticker],
    ).fetchone()
    if base is None:
        return None

    exposure_row = con.execute(
        """
        SELECT
            COALESCE(SUM(units * unit_price), 0) AS exposure,
            COUNT(DISTINCT account_number) AS accounts_holding
        FROM holdings WHERE ticker = ?
        """,
        [ticker],
    ).fetchone()
    # SUM/COUNT aggregates always return one row (even if all NULLs)
    assert exposure_row is not None

    # Latest valuation event for this security
    latest_val = con.execute(
        """
        SELECT valuation_per_unit FROM valuation_events
        WHERE security_id = ?
        ORDER BY event_date DESC
        LIMIT 1
        """,
        [base[0]],
    ).fetchone()

    top_holders_rows = con.execute(
        """
        SELECT
            h.account_number, acc.name,
            h.units,
            (h.units * h.unit_price) AS market_value
        FROM holdings h
        JOIN accounts acc ON acc.number = h.account_number
        WHERE h.ticker = ?
        ORDER BY market_value DESC
        LIMIT ?
        """,
        [ticker, top_holders_limit],
    ).fetchall()

    return {
        "id": base[0],
        "ticker": base[1],
        "name": base[2],
        "asset_class": base[3],
        "sub_asset_class": base[4],
        "liquidity": base[5],
        "risk_level": base[6],
        "industry": base[7],
        "geography": base[8],
        "issuer_company": base[9],
        "date_added": base[10],
        "firm_exposure_usd": Decimal(str(exposure_row[0])),
        "accounts_holding": int(exposure_row[1]),
        "latest_valuation_per_unit": (Decimal(str(latest_val[0])) if latest_val else None),
        "top_holders": [
            {
                "account_number": h[0],
                "account_name": h[1],
                "units": Decimal(str(h[2])),
                "market_value": Decimal(str(h[3])),
            }
            for h in top_holders_rows
        ],
    }


def valuation_history(con: duckdb.DuckDBPyConnection, ticker: str) -> dict[str, Any] | None:
    base = con.execute(
        "SELECT id, ticker, name FROM securities WHERE ticker = ?", [ticker]
    ).fetchone()
    if base is None:
        return None
    sec_id, t, n = base
    events = con.execute(
        """
        SELECT event_date, event_type, valuation_per_unit, total_valuation, source, notes
        FROM valuation_events
        WHERE security_id = ?
        ORDER BY event_date ASC
        """,
        [sec_id],
    ).fetchall()
    return {
        "ticker": t,
        "name": n,
        "events": [
            {
                "event_date": e[0],
                "event_type": e[1],
                "valuation_per_unit": Decimal(str(e[2])),
                "total_valuation": Decimal(str(e[3])) if e[3] is not None else None,
                "source": e[4],
                "notes": e[5],
            }
            for e in events
        ],
    }


# ---------------------------------------------------------------------------
# Insights
# ---------------------------------------------------------------------------
def data_quality(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Surface orphan tickers, unassigned accounts, advisors with no accounts."""
    orphan_rows = con.execute(
        """
        SELECT
            h.ticker,
            COUNT(DISTINCT h.account_number) AS accounts,
            SUM(h.units)                      AS total_units,
            SUM(h.units * h.unit_price)       AS exposure
        FROM holdings h
        LEFT JOIN securities s ON s.ticker = h.ticker
        WHERE s.id IS NULL
        GROUP BY h.ticker
        ORDER BY exposure DESC
        """
    ).fetchall()
    orphans = [
        {
            "ticker": r[0],
            "accounts": int(r[1]),
            "total_units": Decimal(str(r[2])),
            "estimated_exposure_usd": Decimal(str(r[3])),
        }
        for r in orphan_rows
    ]

    unassigned_rows = con.execute(
        """
        SELECT
            acc.number, acc.name, acc.custodian, acc.rep_id,
            COALESCE(SUM(h.units * h.unit_price), 0) AS market_value
        FROM accounts acc
        LEFT JOIN advisor_custodians ac
            ON ac.custodian = acc.custodian AND ac.rep_id = acc.rep_id
        LEFT JOIN holdings h ON h.account_number = acc.number
        WHERE ac.advisor_id IS NULL
        GROUP BY acc.number, acc.name, acc.custodian, acc.rep_id
        ORDER BY market_value DESC
        """
    ).fetchall()
    unassigned = [
        {
            "number": r[0],
            "name": r[1],
            "custodian": r[2],
            "rep_id": r[3],
            "market_value": Decimal(str(r[4])),
        }
        for r in unassigned_rows
    ]

    empty_rows = con.execute(
        """
        SELECT a.id, a.name,
               COALESCE(LIST(DISTINCT ac.custodian), []) AS custodians
        FROM advisors a
        LEFT JOIN advisor_custodians ac ON ac.advisor_id = a.id
        LEFT JOIN accounts acc
            ON acc.custodian = ac.custodian AND acc.rep_id = ac.rep_id
        GROUP BY a.id, a.name
        HAVING COUNT(DISTINCT acc.number) = 0
        ORDER BY a.id
        """
    ).fetchall()
    empty_advisors = [
        {"id": r[0], "name": r[1], "custodians": list(r[2] or [])} for r in empty_rows
    ]

    return {
        "summary": {
            "orphan_tickers": len(orphans),
            "unassigned_accounts": len(unassigned),
            "empty_advisors": len(empty_advisors),
        },
        "orphan_tickers": orphans,
        "unassigned_accounts": unassigned,
        "empty_advisors": empty_advisors,
    }


def portfolio_breakdown(con: duckdb.DuckDBPyConnection, dimension: str) -> dict[str, Any]:
    """Bucket firm AUM by one of: risk_level, industry, geography, liquidity.

    Holdings whose security lacks the field land in a 'unknown' bucket — the
    graceful-degradation pattern required when reviewer's swap data has only
    spec-shape fields.
    """
    valid = {"risk_level", "industry", "geography", "liquidity"}
    if dimension not in valid:
        raise ValueError(f"Invalid dimension '{dimension}'; must be one of {valid}")

    rows = con.execute(
        f"""
        SELECT
            COALESCE(CAST(s.{dimension} AS VARCHAR), 'unknown') AS bucket,
            SUM(h.units * h.unit_price)                          AS aum
        FROM holdings h
        LEFT JOIN securities s ON s.ticker = h.ticker
        GROUP BY bucket
        ORDER BY aum DESC
        """
    ).fetchall()
    total = sum((Decimal(str(r[1])) for r in rows), start=Decimal("0"))
    by_bucket = []
    for bucket, aum in rows:
        aum_dec = Decimal(str(aum))
        pct = float(aum_dec / total) if total else 0.0
        by_bucket.append({"bucket": bucket, "aum": aum_dec, "pct": pct})
    return {"total_aum": total, "by_bucket": by_bucket}
