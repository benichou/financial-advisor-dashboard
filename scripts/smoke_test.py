"""Smoke test for the Financial Advisor Dashboard API.

Hits every public endpoint in sequence, prints a colored pass/skip/fail line
for each, and exits non-zero on any failure. Designed for fast (< 30s)
sanity-checking after a deploy or pull.

LLM endpoints (`POST /ask`, `GET /advisors/{id}/brief`) are gracefully
**skipped** (not failed) if the API returns 503, which happens when no
provider is configured — the script remains useful in environments without
ANTHROPIC_API_KEY or AWS Bedrock access.

Usage:
    # 1. In one terminal — start the server
    uv run uvicorn financial_advisor_dashboard.api.app:app --reload

    # 2. In another terminal — run the smoke test
    uv run python scripts/smoke_test.py

    # Optional flags:
    uv run python scripts/smoke_test.py --base-url http://staging.example.com
    uv run python scripts/smoke_test.py --timeout 120   # for slow LLM calls
"""

import argparse
import sys
from collections.abc import Callable
from typing import Any

import httpx

# --- ANSI colors --------------------------------------------------------------
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"


class Counters:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0
        self.skipped = 0

    @property
    def total(self) -> int:
        return self.passed + self.failed + self.skipped


# Shared mutable counter — passed to `check()`. Cleaner than nonlocal closures.
_counters = Counters()


def _check(
    client: httpx.Client,
    method: str,
    path: str,
    summarize: Callable[[Any], str] | None = None,
    body: dict[str, Any] | None = None,
    allow_skip_status: int | None = None,
) -> Any:
    """Invoke one endpoint and print a one-line result. Returns response JSON
    on success (so the caller can extract IDs for chained calls), None otherwise.
    """
    label = f"{method:<5}{path}"
    try:
        resp = client.request(method, path, json=body)
    except httpx.RequestError as e:
        print(f"  {RED}✗{RESET} {label:<58} {RED}ERR{RESET}  {type(e).__name__}: {e}")
        _counters.failed += 1
        return None

    status = resp.status_code

    if allow_skip_status is not None and status == allow_skip_status:
        try:
            detail = resp.json().get("detail", "")
        except Exception:
            detail = ""
        print(
            f"  {YELLOW}~{RESET} {label:<58} "
            f"{YELLOW}{status}{RESET}  {DIM}skipped — {detail}{RESET}"
        )
        _counters.skipped += 1
        return None

    if status != 200:
        snippet = resp.text[:120].replace("\n", " ")
        print(f"  {RED}✗{RESET} {label:<58} {RED}{status}{RESET}  {snippet}")
        _counters.failed += 1
        return None

    try:
        body_json = resp.json()
    except Exception:
        body_json = None

    summary_str = ""
    if summarize and body_json is not None:
        try:
            summary_str = summarize(body_json)
        except Exception as e:
            summary_str = f"(summary error: {type(e).__name__})"

    print(f"  {GREEN}✓{RESET} {label:<58} {GREEN}{status}{RESET}  {DIM}{summary_str}{RESET}")
    _counters.passed += 1
    return body_json


def _section(title: str) -> None:
    print(f"\n{BOLD}{title}{RESET}")


def _ensure_server_up(client: httpx.Client) -> None:
    """Fail fast with a clear message if uvicorn isn't running."""
    try:
        resp = client.get("/healthz")
    except httpx.RequestError:
        print(
            f"{RED}Cannot reach the server at {client.base_url}{RESET}\n"
            "Start it with:\n"
            "    uv run uvicorn financial_advisor_dashboard.api.app:app --reload"
        )
        sys.exit(2)
    if resp.status_code != 200:
        print(
            f"{RED}Server at {client.base_url} returned "
            f"{resp.status_code} on /healthz — aborting{RESET}"
        )
        sys.exit(2)


def run_smoke(client: httpx.Client) -> int:
    print(f"{BLUE}{BOLD}Financial Advisor Dashboard — smoke test{RESET}")
    print(f"{DIM}base = {client.base_url}{RESET}")
    print(f"{DIM}{'─' * 80}{RESET}")

    _ensure_server_up(client)

    # ---- Health -------------------------------------------------------------
    _section("Health")
    _check(client, "GET", "/healthz", lambda j: f"status={j.get('status')}")
    _check(
        client,
        "GET",
        "/readyz",
        lambda j: f"status={j.get('status')}, db={j.get('checks', {}).get('db', '?')}",
    )

    # ---- Required statistics (Q1 / Q2 / Q3) ---------------------------------
    _section("Required statistics")
    _check(
        client,
        "GET",
        "/api/v1/stats/total-aum",
        lambda j: f"${j.get('total_aum')} across {j.get('holdings_count')} holdings",
    )
    _check(
        client,
        "GET",
        "/api/v1/stats/top-securities?limit=3",
        lambda j: (
            f"{len(j.get('securities', []))} securities — "
            f"top: {j['securities'][0]['ticker']} ${j['securities'][0]['exposure_usd']}"
            if j.get("securities")
            else "0 securities"
        ),
    )
    leaderboard = _check(
        client,
        "GET",
        "/api/v1/stats/custodians/leaderboard",
        lambda j: f"{len(j.get('custodians', []))} custodians",
    )
    if leaderboard and leaderboard.get("custodians"):
        first_cust = leaderboard["custodians"][0]["custodian"]
        _check(
            client,
            "GET",
            f"/api/v1/stats/custodians/{first_cust}/leaderboard",
            lambda j: (
                f"{j.get('custodian')} — "
                f"top advisor: {j['advisors'][0]['advisor_name'] if j.get('advisors') else 'n/a'}"
            ),
        )

    # ---- Advisors -----------------------------------------------------------
    _section("Advisors")
    advisors = _check(
        client,
        "GET",
        "/api/v1/advisors",
        lambda j: f"{len(j.get('advisors', []))} advisors",
    )
    if advisors and advisors.get("advisors"):
        aid = advisors["advisors"][0]["id"]
        _check(
            client,
            "GET",
            f"/api/v1/advisors/{aid}",
            lambda j: f"{j.get('name')} — ${j.get('total_aum')}, {j.get('account_count')} accounts",
        )
        _check(
            client,
            "GET",
            f"/api/v1/advisors/{aid}/accounts",
            lambda j: f"{len(j) if isinstance(j, list) else 0} accounts",
        )
        _check(
            client,
            "GET",
            f"/api/v1/advisors/{aid}/brief",
            summarize=lambda j: (
                f"{j.get('advisor_name')} — narrative {len(j.get('narrative', ''))} chars, "
                f"model={j.get('model', '?')}"
            ),
            allow_skip_status=503,
        )

    # ---- Accounts -----------------------------------------------------------
    _section("Accounts")
    accounts = _check(
        client,
        "GET",
        "/api/v1/accounts?limit=5",
        lambda j: f"{len(j.get('accounts', []))} accounts on page (total={j.get('total')})",
    )
    if accounts and accounts.get("accounts"):
        number = accounts["accounts"][0]["number"]
        _check(
            client,
            "GET",
            f"/api/v1/accounts/{number}",
            lambda j: (
                f"{j.get('name')} — ${j.get('total_value')}, {len(j.get('holdings', []))} holdings"
            ),
        )

    # ---- Securities ---------------------------------------------------------
    _section("Securities")
    securities = _check(
        client,
        "GET",
        "/api/v1/securities?limit=5",
        lambda j: f"{len(j.get('securities', []))} securities on page (total={j.get('total')})",
    )
    if securities and securities.get("securities"):
        ticker = securities["securities"][0]["ticker"]
        _check(
            client,
            "GET",
            f"/api/v1/securities/{ticker}",
            lambda j: (
                f"{j.get('ticker')} — exposure ${j.get('firm_exposure_usd')}, "
                f"{j.get('accounts_holding')} holders"
            ),
        )
        _check(
            client,
            "GET",
            f"/api/v1/securities/{ticker}/valuation-history",
            lambda j: f"{len(j.get('events', []))} valuation events",
        )

    # ---- Insights -----------------------------------------------------------
    _section("Insights")
    _check(
        client,
        "GET",
        "/api/v1/insights/data-quality",
        lambda j: (
            f"orphans={len(j.get('orphan_tickers', []))}, "
            f"unassigned={len(j.get('unassigned_accounts', []))}, "
            f"empty_advisors={len(j.get('empty_advisors', []))}"
        ),
    )
    for dim in ("risk", "industry", "geography", "liquidity"):
        _check(
            client,
            "GET",
            f"/api/v1/insights/portfolio-by-{dim}",
            lambda j: f"{len(j.get('by_bucket', []))} buckets, total ${j.get('total_aum')}",
        )

    # ---- AI features --------------------------------------------------------
    _section("AI features (skipped if no provider configured)")
    _check(
        client,
        "POST",
        "/api/v1/ask",
        body={"question": "What is the firm's total AUM?"},
        summarize=lambda j: (
            f"{j.get('iterations')} iterations, {len(j.get('tool_calls', []))} tool calls, "
            f"answer {len(j.get('answer', ''))} chars"
        ),
        allow_skip_status=503,
    )

    # ---- Summary ------------------------------------------------------------
    print(f"\n{DIM}{'─' * 80}{RESET}")
    if _counters.failed == 0:
        print(
            f"{GREEN}{BOLD}{_counters.passed}/{_counters.total} passed{RESET}"
            f"  ({_counters.skipped} skipped, {_counters.failed} failed)"
        )
    else:
        print(
            f"{RED}{BOLD}{_counters.failed} failed{RESET} "
            f"({_counters.passed} passed, {_counters.skipped} skipped)"
        )
    return 0 if _counters.failed == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="smoke_test",
        description=__doc__.split("\n")[0],
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Server base URL (default: %(default)s)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Per-request timeout in seconds (default: %(default)s; LLM calls can be slow)",
    )
    args = parser.parse_args()

    with httpx.Client(base_url=args.base_url, timeout=args.timeout) as client:
        return run_smoke(client)


if __name__ == "__main__":
    sys.exit(main())
