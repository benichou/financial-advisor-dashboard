"""Ingest tests — verify the JSON → DuckDB pipeline handles required + missing fields."""

import json
from pathlib import Path

import duckdb

from financial_advisor_dashboard.ingest.loader import ingest_all


def test_ingest_round_trip_counts(seeded_db: duckdb.DuckDBPyConnection):
    """The seeded fixtures load cleanly into all 6 normalized tables."""
    counts = {
        "advisors": seeded_db.execute("SELECT COUNT(*) FROM advisors").fetchone()[0],
        "advisor_custodians": seeded_db.execute(
            "SELECT COUNT(*) FROM advisor_custodians"
        ).fetchone()[0],
        "securities": seeded_db.execute("SELECT COUNT(*) FROM securities").fetchone()[0],
        "accounts": seeded_db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0],
        "holdings": seeded_db.execute("SELECT COUNT(*) FROM holdings").fetchone()[0],
        "valuation_events": seeded_db.execute("SELECT COUNT(*) FROM valuation_events").fetchone()[
            0
        ],
    }
    # Volumes from seed=42; allow some drift if generator changes
    assert counts["advisors"] == 76
    assert counts["securities"] == 139
    assert counts["accounts"] == 608
    assert counts["holdings"] == 7609
    assert counts["valuation_events"] == 201


def test_ingest_handles_minimal_spec_shape_data(tmp_path: Path):
    """Strip enrichment fields; verify ingest still works (reviewer's swap-data flow)."""
    minimal_advisors = [
        {"id": "1", "name": "Test Advisor", "custodians": [{"name": "Schwab", "repId": "1234"}]}
    ]
    minimal_accounts = [
        {
            "name": "Test Client - Brokerage",
            "number": "555000",
            "repId": "1234",
            "custodian": "Schwab",
            "holdings": [{"ticker": "AAPL", "units": 10, "unitPrice": 200.0}],
        }
    ]
    minimal_securities = [
        {
            "id": "abc-123",
            "ticker": "AAPL",
            "name": "Apple Inc.",
            "dateAdded": "2001-06-07T11:12:56.205Z",
        }
    ]

    (tmp_path / "advisors.json").write_text(json.dumps(minimal_advisors))
    (tmp_path / "accounts.json").write_text(json.dumps(minimal_accounts))
    (tmp_path / "securities.json").write_text(json.dumps(minimal_securities))

    con = duckdb.connect(":memory:")
    summary = ingest_all(
        con,
        advisors_path=tmp_path / "advisors.json",
        accounts_path=tmp_path / "accounts.json",
        securities_path=tmp_path / "securities.json",
        valuation_events_path=None,  # optional file absent
    )

    assert summary.advisors == 1
    assert summary.securities == 1
    assert summary.accounts == 1
    assert summary.holdings == 1
    assert summary.valuation_events == 0

    # Enrichment columns are NULL but query path works
    row = con.execute("SELECT asset_class, risk_level FROM securities").fetchone()
    assert row[0] is None
    assert row[1] is None
    con.close()


def test_ingest_skips_records_with_missing_required_fields(tmp_path: Path):
    """Bad records are skipped with a warning; good records still load."""
    bad_advisors = [
        {"id": "1", "name": "Good Advisor", "custodians": []},
        {"id": "2"},  # missing 'name' — should be skipped
        {"name": "No ID Advisor", "custodians": []},  # missing 'id' — skipped
    ]
    minimal_accounts: list[dict] = []
    minimal_securities: list[dict] = []

    (tmp_path / "advisors.json").write_text(json.dumps(bad_advisors))
    (tmp_path / "accounts.json").write_text(json.dumps(minimal_accounts))
    (tmp_path / "securities.json").write_text(json.dumps(minimal_securities))

    con = duckdb.connect(":memory:")
    summary = ingest_all(
        con,
        advisors_path=tmp_path / "advisors.json",
        accounts_path=tmp_path / "accounts.json",
        securities_path=tmp_path / "securities.json",
    )
    assert summary.advisors == 1
    assert len(summary.warnings) >= 2
    con.close()
