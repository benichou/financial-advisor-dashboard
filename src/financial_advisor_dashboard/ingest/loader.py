"""JSON → DuckDB ingest.

Permissive: skips bad single records with a warning rather than failing the
whole ingest. Whole-file failures (file not found, malformed JSON) propagate.

Two-tier schema discipline:
  - Required fields (per spec example) → KeyError if missing → record skipped
  - Enrichment fields (asset_class, risk_level, etc.) → defaulted to None / 'unknown'
"""

import json
from pathlib import Path
from typing import Any

import duckdb
from pydantic import BaseModel

from financial_advisor_dashboard.store.schema import apply_schema


class IngestSummary(BaseModel):
    advisors: int
    advisor_custodians: int
    securities: int
    accounts: int
    holdings: int
    valuation_events: int
    warnings: list[str]


def _load_json(path: Path) -> list[dict[str, Any]]:
    # File-level errors (FileNotFoundError, JSONDecodeError) are intentionally
    # NOT caught here — they propagate out of ingest_all and abort the whole
    # run. Only record-level errors (missing fields, dupes) are tolerated.
    return json.loads(path.read_text(encoding="utf-8"))


def ingest_securities(con: duckdb.DuckDBPyConnection, path: Path, warnings: list[str]) -> int:
    raw = _load_json(path)
    rows: list[tuple[Any, ...]] = []
    # In-memory dedup. Mirrors the table's PK (id) and UNIQUE (ticker)
    # constraints so we drop dupes before DuckDB can reject the whole batch.
    # First write wins; subsequent dupes become warnings.
    seen_ids: set[str] = set()
    seen_tickers: set[str] = set()
    for s in raw:
        # Two-tier field validation, part 1: REQUIRED fields use s["key"] so
        # a missing key raises KeyError → record is skipped with a warning.
        # The pipeline keeps going; one bad record never fails the whole file.
        try:
            sid = s["id"]
            ticker = s["ticker"]
            name = s["name"]
        except KeyError as e:
            warnings.append(f"securities: skipped — missing required field {e}")
            continue
        if sid in seen_ids:
            warnings.append(f"securities: duplicate id {sid} — kept first")
            continue
        if ticker in seen_tickers:
            warnings.append(f"securities: duplicate ticker {ticker} — kept first")
            continue
        seen_ids.add(sid)
        seen_tickers.add(ticker)
        # Two-tier field validation, part 2: ENRICHMENT fields use s.get(),
        # which silently defaults to None. The schema's enrichment columns
        # are nullable, so the same code path works for spec-shape input
        # (id/ticker/name only) and for our enriched fixtures.
        # Tuple is positional — order must match the INSERT below exactly.
        rows.append(
            (
                sid,
                ticker,
                name,
                s.get("asset_class"),
                s.get("sub_asset_class"),
                s.get("liquidity"),
                s.get("risk_level"),
                s.get("industry"),
                s.get("geography"),
                s.get("currency", "usd"),
                s.get("issuer_company"),
                # Tolerate both camelCase and snake_case input keys.
                s.get("dateAdded") or s.get("date_added"),
            )
        )
    if rows:
        # executemany = one batch round-trip with parameter binding. The `?`
        # placeholders are NOT string-formatted into the SQL; DuckDB binds
        # them safely (no injection risk, correct type coercion).
        con.executemany(
            "INSERT INTO securities VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def ingest_advisors(
    con: duckdb.DuckDBPyConnection, path: Path, warnings: list[str]
) -> tuple[int, int]:
    # advisors.json is *nested*: each advisor record contains a `custodians`
    # array. We flatten that into TWO tables:
    #   advisors            — one row per advisor
    #   advisor_custodians  — one row per (advisor, custodian, rep_id) pair
    # The bridge table is what later joins accounts (which only carry
    # custodian + rep_id) back to their owning advisor.
    raw = _load_json(path)
    advisor_rows: list[tuple[str, str]] = []
    cust_rows: list[tuple[str, str, str]] = []
    seen_advisors: set[str] = set()
    # seen_pairs mirrors advisor_custodians' composite PK (custodian, rep_id).
    seen_pairs: set[tuple[str, str]] = set()

    for a in raw:
        try:
            aid = a["id"]
            name = a["name"]
        except KeyError as e:
            warnings.append(f"advisors: skipped — missing required field {e}")
            continue
        if aid in seen_advisors:
            warnings.append(f"advisors: duplicate id {aid} — kept first")
            continue
        seen_advisors.add(aid)
        advisor_rows.append((aid, name))
        for c in a.get("custodians", []):
            try:
                cust_name = c["name"]
                rep_id = c["repId"]
            except KeyError as e:
                warnings.append(f"advisors[{aid}]: skipped custodian — missing field {e}")
                continue
            key = (cust_name, rep_id)
            if key in seen_pairs:
                warnings.append(
                    f"advisor_custodians: duplicate ({cust_name}, {rep_id}) — kept first"
                )
                continue
            seen_pairs.add(key)
            cust_rows.append((aid, cust_name, rep_id))

    if advisor_rows:
        con.executemany("INSERT INTO advisors VALUES (?, ?)", advisor_rows)
    if cust_rows:
        con.executemany("INSERT INTO advisor_custodians VALUES (?, ?, ?)", cust_rows)
    return len(advisor_rows), len(cust_rows)


def ingest_accounts(
    con: duckdb.DuckDBPyConnection, path: Path, warnings: list[str]
) -> tuple[int, int]:
    raw = _load_json(path)
    account_rows: list[tuple[str, str, str, str]] = []
    holding_rows: list[tuple[str, str, str, str]] = []
    seen_numbers: set[str] = set()

    for a in raw:
        try:
            number = a["number"]
            acc_name = a["name"]
            rep_id = a["repId"]
            custodian = a["custodian"]
        except KeyError as e:
            warnings.append(f"accounts: skipped — missing required field {e}")
            continue
        if number in seen_numbers:
            warnings.append(f"accounts: duplicate number {number} — kept first")
            continue
        seen_numbers.add(number)
        account_rows.append((number, acc_name, rep_id, custodian))

        for h in a.get("holdings", []):
            try:
                ticker = h["ticker"]
                units = h["units"]
                unit_price = h["unitPrice"]
            except KeyError as e:
                warnings.append(f"accounts[{number}]: skipped holding — missing field {e}")
                continue
            # Money-as-string trick. `units` and `unit_price` come out of
            # json.loads as Python float, which has binary-fraction error
            # (Decimal(0.1) ≠ 0.1). Casting to str lets DuckDB parse the
            # value directly into a clean DECIMAL — no precision drift, so
            # summed exposures reconcile to the cent. Required because the
            # target columns are DECIMAL(28,4) / DECIMAL(20,4).
            holding_rows.append((number, ticker, str(units), str(unit_price)))

    if account_rows:
        con.executemany("INSERT INTO accounts VALUES (?, ?, ?, ?)", account_rows)
    if holding_rows:
        con.executemany("INSERT INTO holdings VALUES (?, ?, ?, ?)", holding_rows)
    return len(account_rows), len(holding_rows)


def ingest_valuation_events(con: duckdb.DuckDBPyConnection, path: Path, warnings: list[str]) -> int:
    if not path.exists():
        return 0
    raw = _load_json(path)
    rows: list[tuple[Any, ...]] = []
    for e in raw:
        try:
            rows.append(
                (
                    e["id"],
                    e["security_id"],
                    e["event_date"],
                    e["event_type"],
                    str(e["valuation_per_unit"]),
                    str(e["total_valuation"]) if e.get("total_valuation") is not None else None,
                    e["source"],
                    e.get("notes"),
                )
            )
        except KeyError as ex:
            warnings.append(f"valuation_events: skipped — missing field {ex}")
    if rows:
        con.executemany(
            "INSERT INTO valuation_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def ingest_all(
    con: duckdb.DuckDBPyConnection,
    advisors_path: Path,
    accounts_path: Path,
    securities_path: Path,
    valuation_events_path: Path | None = None,
) -> IngestSummary:
    """Apply schema (fresh) and load all inputs. Returns a summary."""
    # Fresh-rebuild pipeline: apply_schema DROPs and recreates every table,
    # so re-running the CLI is idempotent ("same inputs → same DB").
    apply_schema(con)
    # Shared list every ingest function appends to. Bad records → warnings,
    # not exceptions. Surfaced via the IngestSummary and (at runtime) via
    # the /api/v1/insights/data-quality endpoint.
    warnings: list[str] = []

    # Ingest order matches logical FK dependencies, even though we declare
    # no FK constraints (see schema.py rationale): securities first because
    # holdings reference tickers and valuation_events reference security ids;
    # advisors before accounts because accounts join via the bridge table.
    sec_count = ingest_securities(con, securities_path, warnings)
    adv_count, adv_cust_count = ingest_advisors(con, advisors_path, warnings)
    acc_count, hold_count = ingest_accounts(con, accounts_path, warnings)
    val_count = (
        ingest_valuation_events(con, valuation_events_path, warnings)
        if valuation_events_path is not None
        else 0
    )

    return IngestSummary(
        advisors=adv_count,
        advisor_custodians=adv_cust_count,
        securities=sec_count,
        accounts=acc_count,
        holdings=hold_count,
        valuation_events=val_count,
        warnings=warnings,
    )
