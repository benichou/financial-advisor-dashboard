"""`advisor-process` CLI entry point.

Ingests the input JSON files into DuckDB, prints the answers to the three
required spec analytics questions, and writes any ingest warnings to stdout.

Note on operator workflow: ingest happens out-of-band via this CLI — the
FastAPI server (api/app.py) does NOT load JSON at startup; it just opens
the existing dashboard.db file. To refresh data: stop the API, re-run this
CLI (which DROPs + recreates all tables via apply_schema), restart the API.
"""

import argparse
import sys
from pathlib import Path

from financial_advisor_dashboard.analytics import queries
from financial_advisor_dashboard.config.settings import settings
from financial_advisor_dashboard.ingest.loader import ingest_all
from financial_advisor_dashboard.store.connection import get_connection


def _print_q1(con) -> None:  # type: ignore[no-untyped-def]
    rec = queries.total_aum(con)
    print("\nQ1 — Total AUM across all accounts:")
    print(f"   ${rec['total_aum']:,.2f} ({rec['holdings_count']:,} holdings)")


def _print_q2(con, limit: int = 10) -> None:  # type: ignore[no-untyped-def]
    rows = queries.top_securities(con, limit=limit)
    print(f"\nQ2 — Top {limit} securities by firm-wide exposure:")
    for i, r in enumerate(rows, start=1):
        name = r["name"] or "<orphan>"
        print(
            f"   {i:>2}. {r['ticker']:<14} {name[:50]:<50} "
            f"${r['exposure_usd']:>16,.2f}   ({r['accounts_holding']} accts)"
        )


def _print_q3(con) -> None:  # type: ignore[no-untyped-def]
    grouped = queries.custodian_leaderboard(con)
    print("\nQ3 — Per-custodian advisor leaderboard:")
    for g in grouped:
        print(f"\n   {g['custodian']}:")
        for r in g["advisors"][:10]:  # top 10 per custodian
            print(f"     {r['rank']:>2}. {r['advisor_name']:<32} ${r['aum_at_custodian']:>14,.2f}")


def _print_summary(summary, q3_advisor_total: int) -> None:  # type: ignore[no-untyped-def]
    print("\n" + "=" * 60)
    print("Ingest summary")
    print("=" * 60)
    print(f"   advisors:           {summary.advisors:>6}")
    print(f"   advisor_custodians: {summary.advisor_custodians:>6}")
    print(f"   securities:         {summary.securities:>6}")
    print(f"   accounts:           {summary.accounts:>6}")
    print(f"   holdings:           {summary.holdings:>6}")
    print(f"   valuation_events:   {summary.valuation_events:>6}")

    if summary.warnings:
        print(f"\nWarnings ({len(summary.warnings)}):")
        for w in summary.warnings[:20]:
            print(f"   - {w}")
        if len(summary.warnings) > 20:
            print(f"   ... and {len(summary.warnings) - 20} more")
        print("\n   → View /api/v1/insights/data-quality for full details.")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="advisor-process",
        description="Ingest Advisor / Account / Security data into DuckDB and print the 3 required analytics answers.",
    )
    parser.add_argument("--advisors", type=Path, required=True, help="Path to advisors.json")
    parser.add_argument("--accounts", type=Path, required=True, help="Path to accounts.json")
    parser.add_argument("--securities", type=Path, required=True, help="Path to securities.json")
    parser.add_argument(
        "--valuation-events",
        type=Path,
        default=None,
        help="Path to valuation_events.json (optional — enriches private holdings)",
    )
    parser.add_argument(
        "--database-path",
        type=str,
        default=settings.database_path,
        help=f"DuckDB file path (default: {settings.database_path})",
    )
    parser.add_argument("--top-n", type=int, default=10, help="Top N securities for Q2")
    args = parser.parse_args()

    # Pre-flight checks
    for label, p in (
        ("advisors", args.advisors),
        ("accounts", args.accounts),
        ("securities", args.securities),
    ):
        if not p.exists():
            print(f"ERROR: {label} file not found: {p}", file=sys.stderr)
            return 2

    print(f"Ingesting into {args.database_path} ...")
    with get_connection(args.database_path) as con:
        summary = ingest_all(
            con,
            advisors_path=args.advisors,
            accounts_path=args.accounts,
            securities_path=args.securities,
            valuation_events_path=args.valuation_events,
        )

        _print_q1(con)
        _print_q2(con, limit=args.top_n)
        _print_q3(con)
        _print_summary(summary, q3_advisor_total=summary.advisors)

    return 0


if __name__ == "__main__":
    sys.exit(main())
