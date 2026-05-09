"""Analytics tests — verify the 3 required spec questions return correct values.

Numbers asserted are the byte-deterministic outputs of seed=42 fixtures.
"""

from decimal import Decimal

from financial_advisor_dashboard.analytics import queries


def test_q1_total_aum_matches_seed42_fixture(seeded_db):
    rec = queries.total_aum(seeded_db)
    # ~$5.26B for our seed-42 fixtures
    assert rec["total_aum"] > Decimal("5_000_000_000")
    assert rec["total_aum"] < Decimal("5_500_000_000")
    assert rec["holdings_count"] == 7609


def test_q2_top_securities_returns_descending_exposure(seeded_db):
    rows = queries.top_securities(seeded_db, limit=10)
    assert len(rows) == 10
    # Strictly non-increasing by exposure
    exposures = [r["exposure_usd"] for r in rows]
    assert exposures == sorted(exposures, reverse=True)
    # All have ticker; some may have NULL name (orphans)
    for r in rows:
        assert r["ticker"]
        assert isinstance(r["exposure_usd"], Decimal)


def test_q3_custodian_leaderboard_has_all_4_custodians(seeded_db):
    grouped = queries.custodian_leaderboard(seeded_db)
    custodian_names = {g["custodian"] for g in grouped}
    assert custodian_names == {"Schwab", "Fidelity", "Pershing", "BNY Mellon"}
    # Each custodian's advisors are ranked descending
    for g in grouped:
        ranks = [r["rank"] for r in g["advisors"]]
        assert ranks == sorted(ranks)
        aums = [r["aum_at_custodian"] for r in g["advisors"]]
        assert aums == sorted(aums, reverse=True)


def test_q3_single_custodian_filter(seeded_db):
    grouped = queries.custodian_leaderboard(seeded_db, custodian="Schwab")
    assert len(grouped) == 1
    assert grouped[0]["custodian"] == "Schwab"


def test_data_quality_surfaces_injected_edge_cases(seeded_db):
    rec = queries.data_quality(seeded_db)
    # Generator deliberately injects 3 orphan tickers, 2 unassigned accounts, 1 empty advisor
    assert rec["summary"]["orphan_tickers"] == 3
    assert rec["summary"]["unassigned_accounts"] == 2
    assert rec["summary"]["empty_advisors"] == 1
    orphan_tickers = {o["ticker"] for o in rec["orphan_tickers"]}
    assert orphan_tickers == {"ZZZX-ORPHAN", "ABCDX-OLD", "DELISTED-Q"}


def test_advisor_summary_includes_custodian_breakdown(seeded_db):
    advisors = queries.list_advisors(seeded_db)
    assert len(advisors) == 76  # 75 + 1 empty advisor
    # Top advisor has positive AUM; empty advisor has 0
    assert advisors[0]["total_aum"] > 0
    last = advisors[-1]
    assert last["account_count"] == 0
    # Every advisor has at least one custodian record
    for a in advisors:
        assert a["custodians"], f"Advisor {a['id']} has no custodians"


def test_portfolio_breakdown_by_liquidity_sums_to_total(seeded_db):
    rec = queries.portfolio_breakdown(seeded_db, "liquidity")
    bucket_sum = sum((b["aum"] for b in rec["by_bucket"]), start=Decimal("0"))
    assert bucket_sum == rec["total_aum"]
    # Buckets should include 'liquid' and 'illiquid'
    buckets = {b["bucket"] for b in rec["by_bucket"]}
    assert "liquid" in buckets
    assert "illiquid" in buckets


def test_aum_reconciles_across_endpoints(seeded_db):
    """Cross-endpoint reconciliation invariant.

    Q1 (`total_aum`) sums AUM across **all** holdings — including those
    in unassigned accounts (LEFT JOIN on advisor_custodians). Q3
    (`custodian_leaderboard`) sums per-advisor AUM only over accounts
    where `(custodian, rep_id)` matches an advisor. The difference must
    exactly equal the unassigned-account market value surfaced by
    `/insights/data-quality`.

    This test pins down the documented "permissive Q1" interpretation
    (README assumption #1) — if any future change drops or doubles
    holdings, this assertion fails loudly. It's the single test that
    proves the three required answers reconcile.
    """
    q1_total = Decimal(str(queries.total_aum(seeded_db)["total_aum"]))

    # Q3: sum across every (custodian, advisor) leaderboard cell
    q3_assigned = sum(
        (
            Decimal(str(advisor["aum_at_custodian"]))
            for g in queries.custodian_leaderboard(seeded_db)
            for advisor in g["advisors"]
        ),
        start=Decimal("0"),
    )

    # Holdings under accounts no advisor claims (the documented Q1 gap)
    unassigned = sum(
        (
            Decimal(str(a["market_value"]))
            for a in queries.data_quality(seeded_db)["unassigned_accounts"]
        ),
        start=Decimal("0"),
    )

    assert q3_assigned + unassigned == q1_total, (
        f"AUM reconciliation broken: "
        f"Q3 assigned ({q3_assigned}) + unassigned ({unassigned}) "
        f"!= Q1 total ({q1_total})"
    )
