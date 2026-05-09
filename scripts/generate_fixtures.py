"""Generate realistic fixtures for the Financial Advisor Dashboard.

Outputs four JSON files in the chosen output directory:
  - advisors.json
  - accounts.json (with embedded holdings arrays)
  - securities.json
  - valuation_events.json

Sized to ~$5B firm AUM with power-law per-advisor distribution.
Deterministic with --seed.

Usage:
    python scripts/generate_fixtures.py --seed 42 --out data/
"""

import argparse
import json
import math
import random
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from faker import Faker

# ---------------------------------------------------------------------------
# Reference data: real ticker universe with realistic metadata
# ---------------------------------------------------------------------------

# (ticker, name, asset_class, sub_asset_class, industry, geography, risk_level)
PUBLIC_EQUITIES: list[tuple[str, str, str, str, str, str, int]] = [
    # Mega-cap US tech
    ("AAPL", "Apple Inc.", "public_equity", "large_cap_us", "technology", "us", 4),
    ("MSFT", "Microsoft Corporation", "public_equity", "large_cap_us", "technology", "us", 4),
    ("GOOGL", "Alphabet Inc. Class A", "public_equity", "large_cap_us", "communications", "us", 4),
    ("AMZN", "Amazon.com Inc.", "public_equity", "large_cap_us", "consumer", "us", 4),
    ("META", "Meta Platforms Inc.", "public_equity", "large_cap_us", "communications", "us", 4),
    ("NVDA", "NVIDIA Corporation", "public_equity", "large_cap_us", "technology", "us", 5),
    ("TSLA", "Tesla Inc.", "public_equity", "large_cap_us", "consumer", "us", 5),
    ("AVGO", "Broadcom Inc.", "public_equity", "large_cap_us", "technology", "us", 4),
    ("ORCL", "Oracle Corporation", "public_equity", "large_cap_us", "technology", "us", 3),
    ("CRM", "Salesforce Inc.", "public_equity", "large_cap_us", "technology", "us", 4),
    ("ADBE", "Adobe Inc.", "public_equity", "large_cap_us", "technology", "us", 4),
    ("NFLX", "Netflix Inc.", "public_equity", "large_cap_us", "communications", "us", 4),
    ("AMD", "Advanced Micro Devices", "public_equity", "large_cap_us", "technology", "us", 5),
    ("INTC", "Intel Corporation", "public_equity", "large_cap_us", "technology", "us", 4),
    ("CSCO", "Cisco Systems", "public_equity", "large_cap_us", "technology", "us", 3),
    # Diversified large-cap US
    ("BRK.B", "Berkshire Hathaway B", "public_equity", "large_cap_us", "financials", "us", 3),
    ("JPM", "JPMorgan Chase", "public_equity", "large_cap_us", "financials", "us", 3),
    ("V", "Visa Inc.", "public_equity", "large_cap_us", "financials", "us", 3),
    ("MA", "Mastercard Inc.", "public_equity", "large_cap_us", "financials", "us", 3),
    ("BAC", "Bank of America", "public_equity", "large_cap_us", "financials", "us", 3),
    ("WFC", "Wells Fargo", "public_equity", "large_cap_us", "financials", "us", 3),
    ("GS", "Goldman Sachs", "public_equity", "large_cap_us", "financials", "us", 4),
    ("UNH", "UnitedHealth Group", "public_equity", "large_cap_us", "healthcare", "us", 3),
    ("JNJ", "Johnson & Johnson", "public_equity", "large_cap_us", "healthcare", "us", 2),
    ("PFE", "Pfizer Inc.", "public_equity", "large_cap_us", "healthcare", "us", 3),
    ("LLY", "Eli Lilly", "public_equity", "large_cap_us", "healthcare", "us", 4),
    ("MRK", "Merck & Co.", "public_equity", "large_cap_us", "healthcare", "us", 3),
    ("ABBV", "AbbVie Inc.", "public_equity", "large_cap_us", "healthcare", "us", 3),
    ("HD", "Home Depot", "public_equity", "large_cap_us", "consumer", "us", 3),
    ("WMT", "Walmart Inc.", "public_equity", "large_cap_us", "consumer", "us", 2),
    ("COST", "Costco Wholesale", "public_equity", "large_cap_us", "consumer", "us", 3),
    ("PG", "Procter & Gamble", "public_equity", "large_cap_us", "consumer", "us", 2),
    ("KO", "Coca-Cola Company", "public_equity", "large_cap_us", "consumer", "us", 2),
    ("PEP", "PepsiCo Inc.", "public_equity", "large_cap_us", "consumer", "us", 2),
    ("DIS", "Walt Disney Company", "public_equity", "large_cap_us", "communications", "us", 3),
    ("XOM", "Exxon Mobil", "public_equity", "large_cap_us", "energy", "us", 3),
    ("CVX", "Chevron Corporation", "public_equity", "large_cap_us", "energy", "us", 3),
    ("BA", "Boeing Company", "public_equity", "large_cap_us", "industrials", "us", 4),
    ("CAT", "Caterpillar Inc.", "public_equity", "large_cap_us", "industrials", "us", 3),
    ("GE", "General Electric", "public_equity", "large_cap_us", "industrials", "us", 3),
    # International
    (
        "TSM",
        "Taiwan Semiconductor (ADR)",
        "public_equity",
        "large_cap_intl",
        "technology",
        "developed_intl",
        4,
    ),
    (
        "ASML",
        "ASML Holding (ADR)",
        "public_equity",
        "large_cap_intl",
        "technology",
        "developed_intl",
        4,
    ),
    (
        "NVO",
        "Novo Nordisk (ADR)",
        "public_equity",
        "large_cap_intl",
        "healthcare",
        "developed_intl",
        3,
    ),
    ("BABA", "Alibaba Group (ADR)", "public_equity", "large_cap_intl", "consumer", "emerging", 5),
    (
        "TM",
        "Toyota Motor (ADR)",
        "public_equity",
        "large_cap_intl",
        "consumer",
        "developed_intl",
        3,
    ),
    ("SHOP", "Shopify Inc.", "public_equity", "mid_cap_intl", "technology", "developed_intl", 4),
    # Mid-cap / growth
    ("SNOW", "Snowflake Inc.", "public_equity", "mid_cap_us", "technology", "us", 5),
    ("DDOG", "Datadog Inc.", "public_equity", "mid_cap_us", "technology", "us", 4),
    ("MDB", "MongoDB Inc.", "public_equity", "mid_cap_us", "technology", "us", 5),
    ("PLTR", "Palantir Technologies", "public_equity", "mid_cap_us", "technology", "us", 5),
    ("COIN", "Coinbase Global", "public_equity", "mid_cap_us", "financials", "us", 5),
]

ETFS: list[tuple[str, str, str, str, str, str, int]] = [
    # Broad market
    ("VOO", "Vanguard S&P 500 ETF", "etf", "broad_market_us", "mixed", "us", 3),
    ("VTI", "Vanguard Total Stock Market ETF", "etf", "broad_market_us", "mixed", "us", 3),
    ("SPY", "SPDR S&P 500 ETF", "etf", "broad_market_us", "mixed", "us", 3),
    ("QQQ", "Invesco QQQ Trust", "etf", "broad_market_us", "technology", "us", 4),
    ("IWM", "iShares Russell 2000 ETF", "etf", "small_cap_us", "mixed", "us", 4),
    # Geographic
    (
        "VEA",
        "Vanguard FTSE Developed Markets",
        "etf",
        "developed_intl",
        "mixed",
        "developed_intl",
        3,
    ),
    ("VWO", "Vanguard Emerging Markets", "etf", "emerging_markets", "mixed", "emerging", 4),
    ("EFA", "iShares MSCI EAFE ETF", "etf", "developed_intl", "mixed", "developed_intl", 3),
    ("IEUR", "iShares Europe ETF", "etf", "europe", "mixed", "developed_intl", 3),
    ("MCHI", "iShares MSCI China ETF", "etf", "china", "mixed", "emerging", 4),
    ("INDA", "iShares MSCI India ETF", "etf", "india", "mixed", "emerging", 4),
    # Sector
    ("XLK", "Technology Select Sector SPDR", "etf", "sector_tech", "technology", "us", 4),
    ("XLF", "Financial Select Sector SPDR", "etf", "sector_financials", "financials", "us", 3),
    ("XLV", "Health Care Select Sector SPDR", "etf", "sector_healthcare", "healthcare", "us", 3),
    ("XLE", "Energy Select Sector SPDR", "etf", "sector_energy", "energy", "us", 3),
    ("XLI", "Industrial Select Sector SPDR", "etf", "sector_industrials", "industrials", "us", 3),
    ("XLY", "Consumer Discretionary SPDR", "etf", "sector_consumer", "consumer", "us", 3),
    ("XLP", "Consumer Staples SPDR", "etf", "sector_consumer", "consumer", "us", 2),
    ("XLU", "Utilities Select Sector SPDR", "etf", "sector_utilities", "utilities", "us", 2),
    ("XLRE", "Real Estate Select Sector SPDR", "etf", "sector_real_estate", "real_estate", "us", 3),
    # Bond
    ("BND", "Vanguard Total Bond Market", "etf", "investment_grade_bond", "mixed", "us", 2),
    ("AGG", "iShares Core US Aggregate Bond", "etf", "investment_grade_bond", "mixed", "us", 2),
    ("TLT", "iShares 20+ Year Treasury Bond", "etf", "treasury_long", "mixed", "us", 2),
    ("IEF", "iShares 7-10 Year Treasury Bond", "etf", "treasury_med", "mixed", "us", 2),
    ("LQD", "iShares iBoxx IG Corporate Bond", "etf", "investment_grade_bond", "mixed", "us", 2),
    ("HYG", "iShares iBoxx High Yield Bond", "etf", "high_yield_bond", "mixed", "us", 3),
    ("TIP", "iShares TIPS Bond ETF", "etf", "treasury_tips", "mixed", "us", 2),
    # Commodity
    ("GLD", "SPDR Gold Shares", "etf", "commodity_gold", "materials", "global", 3),
    ("SLV", "iShares Silver Trust", "etf", "commodity_silver", "materials", "global", 3),
    # Thematic
    ("ARKK", "ARK Innovation ETF", "etf", "thematic_innovation", "technology", "global", 5),
    ("ICLN", "iShares Global Clean Energy", "etf", "thematic_clean_energy", "energy", "global", 4),
    (
        "SOXX",
        "iShares Semiconductor ETF",
        "etf",
        "thematic_semiconductors",
        "technology",
        "global",
        4,
    ),
    ("VNQ", "Vanguard Real Estate ETF", "etf", "real_estate_reit", "real_estate", "us", 3),
]

PUBLIC_BONDS: list[tuple[str, str, str, str, str, str, int]] = [
    ("USFR", "WisdomTree Floating Rate Treasury", "public_bond", "treasury_short", "n/a", "us", 1),
    ("SHY", "iShares 1-3 Year Treasury Bond", "public_bond", "treasury_short", "n/a", "us", 1),
    ("MUB", "iShares National Muni Bond ETF", "public_bond", "municipal", "n/a", "us", 2),
    (
        "EMB",
        "iShares JP Morgan EM Bond",
        "public_bond",
        "emerging_market_debt",
        "n/a",
        "emerging",
        3,
    ),
]

MUTUAL_FUNDS: list[tuple[str, str, str, str, str, str, int]] = [
    ("FXAIX", "Fidelity 500 Index", "mutual_fund", "broad_market_us", "mixed", "us", 3),
    ("FZROX", "Fidelity Zero Total Market", "mutual_fund", "broad_market_us", "mixed", "us", 3),
    (
        "VTSAX",
        "Vanguard Total Stock Market Admiral",
        "mutual_fund",
        "broad_market_us",
        "mixed",
        "us",
        3,
    ),
    (
        "VFIFX",
        "Vanguard Target Retirement 2050",
        "mutual_fund",
        "target_date",
        "mixed",
        "global",
        3,
    ),
    ("VBIAX", "Vanguard Balanced Index Admiral", "mutual_fund", "balanced", "mixed", "us", 2),
    (
        "PIMIX",
        "PIMCO Income Institutional",
        "mutual_fund",
        "fixed_income_active",
        "mixed",
        "global",
        2,
    ),
    ("DODGX", "Dodge & Cox Stock Fund", "mutual_fund", "value_active", "mixed", "us", 3),
    ("HEMCX", "Delaware Ivy Crossover Credit", "mutual_fund", "high_yield_bond", "mixed", "us", 3),
]

CRYPTO: list[tuple[str, str, str, str, str, str, int]] = [
    ("BTC", "Bitcoin", "crypto", "crypto_major", "n/a", "global", 5),
    ("ETH", "Ethereum", "crypto", "crypto_major", "n/a", "global", 5),
    ("GBTC", "Grayscale Bitcoin Trust", "crypto", "crypto_etf_proxy", "n/a", "global", 5),
    ("ETHE", "Grayscale Ethereum Trust", "crypto", "crypto_etf_proxy", "n/a", "global", 5),
    ("USDC", "USD Coin", "crypto", "stablecoin", "n/a", "global", 1),
    ("SOL", "Solana", "crypto", "crypto_major", "n/a", "global", 5),
]

CASH_EQUIVALENTS: list[tuple[str, str, str, str, str, str, int]] = [
    ("USD", "US Dollar (Cash)", "cash_equivalent", "cash", "n/a", "us", 1),
    ("VMFXX", "Vanguard Federal Money Market", "cash_equivalent", "money_market", "n/a", "us", 1),
    ("SPRXX", "Fidelity Money Market", "cash_equivalent", "money_market", "n/a", "us", 1),
    ("FDLXX", "Fidelity Treasury Money Market", "cash_equivalent", "money_market", "n/a", "us", 1),
    ("USTB", "1-month T-Bills (proxy)", "cash_equivalent", "treasury_bill", "n/a", "us", 1),
]

# Synthetic private holdings — invented but plausible names for tech-employee portfolios
PRIVATE_COMPANIES = [
    ("Helios Robotics, Inc.", "private_company", "series_b_startup", "industrials", "us"),
    ("Coral AI Holdings", "private_company", "series_c_startup", "technology", "us"),
    ("Northwind Health Systems", "private_company", "series_d_startup", "healthcare", "us"),
    ("Atlas Quantum Labs", "private_company", "series_a_startup", "technology", "us"),
    ("Solstice Climate Tech", "private_company", "series_b_startup", "energy", "us"),
    ("Verdant Logistics", "private_company", "series_c_startup", "industrials", "us"),
    ("Lyra Bioscience", "private_company", "series_b_startup", "healthcare", "us"),
    ("Echo Defense Systems", "private_company", "series_d_startup", "industrials", "us"),
]

VC_FUNDS = [
    ("Meridian Ventures Fund VII", "venture_lp", "venture_fund", "technology", "us"),
    ("Cascade Ventures Growth III", "venture_lp", "venture_growth", "technology", "us"),
    ("Pacific Seed Fund 2024", "venture_lp", "venture_seed", "technology", "us"),
    ("Beacon Capital Partners IX", "venture_lp", "venture_fund", "mixed", "global"),
    ("Sequoia Trail Ventures II", "venture_lp", "venture_fund", "technology", "us"),
]

PE_FUNDS = [
    ("Capital Bridge Partners V", "private_equity_lp", "buyout_fund", "mixed", "us"),
    ("Granite Industrial Partners III", "private_equity_lp", "buyout_fund", "industrials", "us"),
    ("Helix Healthcare Buyouts II", "private_equity_lp", "buyout_fund", "healthcare", "us"),
    ("Apex Growth Equity IV", "private_equity_lp", "growth_equity", "mixed", "us"),
    ("Anchor Real Estate Fund VI", "private_equity_lp", "real_estate_fund", "real_estate", "us"),
]

ANGEL_INVESTMENTS = [
    ("Stratosphere AI", "angel_investment", "pre_seed", "technology", "us"),
    ("BluePeak Bioinformatics", "angel_investment", "seed", "healthcare", "us"),
    ("Kinetic Logistics", "angel_investment", "seed", "industrials", "us"),
    ("Linden Robotics", "angel_investment", "pre_seed", "industrials", "us"),
    ("Marigold AI Search", "angel_investment", "seed", "technology", "us"),
]

SAFE_NOTES = [
    ("Convergence Labs (SAFE)", "safe_or_convertible", "safe_note", "technology", "us"),
    ("Northern Star Energy (SAFE)", "safe_or_convertible", "safe_note", "energy", "us"),
    ("Quartz Health (SAFE)", "safe_or_convertible", "safe_note", "healthcare", "us"),
    (
        "Polaris Edge (Convertible Note)",
        "safe_or_convertible",
        "convertible_note",
        "technology",
        "us",
    ),
]

PRIVATE_REAL_ESTATE = [
    (
        "510 Madison Holdings LLC",
        "private_real_estate",
        "commercial_real_estate",
        "real_estate",
        "us",
    ),
    (
        "Cypress Park Apartments LLC",
        "private_real_estate",
        "residential_real_estate",
        "real_estate",
        "us",
    ),
    (
        "Ridgeline Industrial Park LLC",
        "private_real_estate",
        "industrial_real_estate",
        "real_estate",
        "us",
    ),
]

PRIVATE_CREDIT = [
    ("Cornerstone Direct Lending Fund III", "private_credit", "direct_lending", "financials", "us"),
    ("Anchorpoint Senior Debt Fund II", "private_credit", "senior_debt", "financials", "us"),
]

# Custodian distribution (matches industry norms)
CUSTODIAN_WEIGHTS = {
    "Schwab": 0.55,
    "Fidelity": 0.30,
    "Pershing": 0.10,
    "BNY Mellon": 0.05,
}

# Account types and their typical scale (used for naming + holding count)
ACCOUNT_TYPES = ["401k", "IRA", "Roth IRA", "Brokerage", "Trust", "Joint", "529", "HSA"]

# Realistic price ranges per asset class (USD)
PRICE_RANGES = {
    "public_equity": (15.0, 800.0),
    "etf": (50.0, 600.0),
    "public_bond": (90.0, 110.0),
    "mutual_fund": (10.0, 200.0),
    "crypto": (0.95, 75000.0),
    "cash_equivalent": (1.0, 100.0),
    "private_company": (1.0, 250.0),
    "venture_lp": (1.0, 1.0),  # LP interests priced as units of $1 nominal
    "private_equity_lp": (1.0, 1.0),
    "angel_investment": (0.5, 50.0),
    "safe_or_convertible": (1.0, 1.0),
    "private_real_estate": (1.0, 1.0),
    "private_credit": (1.0, 1.0),
}

# Today, for valuation event dating
TODAY = date(2026, 4, 26)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@dataclass
class GenContext:
    rng: random.Random
    fake: Faker
    today: date = TODAY


def random_decimal(rng: random.Random, low: float, high: float, places: int = 4) -> str:
    """Return a JSON-serializable string for a Decimal with given precision."""
    val = rng.uniform(low, high)
    return f"{val:.{places}f}"


def lognormal(rng: random.Random, mean_ln: float, sigma: float) -> float:
    """Draw from a log-normal distribution."""
    return math.exp(rng.gauss(mean_ln, sigma))


def weighted_choice(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights.keys()), weights=list(weights.values()), k=1)[0]


def random_repid(rng: random.Random) -> str:
    return str(rng.randint(1000, 99999))


def random_account_number(rng: random.Random) -> str:
    return str(rng.randint(10_000_000, 99_999_999))


def iso_datetime(d: date) -> str:
    return datetime.combine(d, datetime.min.time()).isoformat() + "Z"


# ---------------------------------------------------------------------------
# Securities
# ---------------------------------------------------------------------------


def build_security(
    ctx: GenContext,
    ticker: str,
    name: str,
    asset_class: str,
    sub_asset_class: str,
    industry: str,
    geography: str,
    risk_level: int,
    *,
    issuer_company: str | None = None,
    date_added_year_range: tuple[int, int] = (2001, 2025),
) -> dict[str, Any]:
    liquidity_map = {
        "public_equity": "liquid",
        "etf": "liquid",
        "public_bond": "liquid",
        "mutual_fund": "liquid",
        "crypto": "liquid",
        "cash_equivalent": "liquid",
        "private_company": "illiquid",
        "venture_lp": "illiquid",
        "private_equity_lp": "illiquid",
        "angel_investment": "illiquid",
        "safe_or_convertible": "illiquid",
        "private_real_estate": "illiquid",
        "private_credit": "illiquid",
    }
    year_lo, year_hi = date_added_year_range
    added = date(
        ctx.rng.randint(year_lo, year_hi),
        ctx.rng.randint(1, 12),
        ctx.rng.randint(1, 28),
    )
    return {
        "id": str(uuid.UUID(int=ctx.rng.getrandbits(128))),
        "ticker": ticker,
        "name": name,
        "asset_class": asset_class,
        "sub_asset_class": sub_asset_class,
        "liquidity": liquidity_map[asset_class],
        "risk_level": risk_level,
        "industry": industry,
        "geography": geography,
        "currency": "usd",
        "issuer_company": issuer_company,
        "dateAdded": iso_datetime(added),
    }


def generate_securities(ctx: GenContext) -> list[dict[str, Any]]:
    securities: list[dict[str, Any]] = []
    # Public liquid
    for t, n, ac, sac, ind, geo, risk in (
        PUBLIC_EQUITIES + ETFS + PUBLIC_BONDS + MUTUAL_FUNDS + CRYPTO + CASH_EQUIVALENTS
    ):
        securities.append(build_security(ctx, t, n, ac, sac, ind, geo, risk))

    # Private illiquid — risk_level by class
    illiquid_risk = {
        "private_company": 5,
        "venture_lp": 5,
        "private_equity_lp": 4,
        "angel_investment": 5,
        "safe_or_convertible": 5,
        "private_real_estate": 3,
        "private_credit": 3,
    }
    used_tickers: set[str] = set()
    for collection in (
        PRIVATE_COMPANIES,
        VC_FUNDS,
        PE_FUNDS,
        ANGEL_INVESTMENTS,
        SAFE_NOTES,
        PRIVATE_REAL_ESTATE,
        PRIVATE_CREDIT,
    ):
        for name, ac, sac, ind, geo in collection:
            base = "PRV-" + name.split()[0].upper()[:6]
            ticker = base
            suffix = 2
            while ticker in used_tickers:
                ticker = f"{base}{suffix}"
                suffix += 1
            used_tickers.add(ticker)
            securities.append(
                build_security(
                    ctx,
                    ticker,
                    name,
                    ac,
                    sac,
                    ind,
                    geo,
                    illiquid_risk[ac],
                    issuer_company=name,
                    date_added_year_range=(2018, 2024),
                )
            )

    return securities


# ---------------------------------------------------------------------------
# Advisors
# ---------------------------------------------------------------------------


def generate_advisors(ctx: GenContext, n: int = 75) -> list[dict[str, Any]]:
    advisors: list[dict[str, Any]] = []
    used_repids: set[tuple[str, str]] = set()
    for i in range(n):
        # 1–3 custodians per advisor, weighted
        num_custodians = ctx.rng.choices([1, 2, 3], weights=[0.30, 0.55, 0.15], k=1)[0]
        chosen: list[str] = []
        # Sample without replacement, weighted
        remaining = dict(CUSTODIAN_WEIGHTS)
        for _ in range(num_custodians):
            if not remaining:
                break
            pick = weighted_choice(ctx.rng, remaining)
            chosen.append(pick)
            remaining.pop(pick)

        custodians = []
        for cust in chosen:
            # Ensure rep_id unique within the custodian
            while True:
                rid = random_repid(ctx.rng)
                if (cust, rid) not in used_repids:
                    used_repids.add((cust, rid))
                    break
            custodians.append({"name": cust, "repId": rid})

        advisors.append(
            {
                "id": str(i + 1),
                "name": ctx.fake.name(),
                "custodians": custodians,
            }
        )

    return advisors


# ---------------------------------------------------------------------------
# Households + Accounts + Holdings
# ---------------------------------------------------------------------------


def generate_household_names(ctx: GenContext, n: int) -> list[str]:
    """Generate N unique 'FirstName LastName' household names."""
    names: set[str] = set()
    while len(names) < n:
        names.add(ctx.fake.name())
    return list(names)


def generate_accounts_and_holdings(
    ctx: GenContext,
    advisors: list[dict[str, Any]],
    securities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Generate accounts with embedded holdings.

    Power-law: most advisors have 5–8 accounts, top advisors have 12+.
    Total firm AUM target: $5.0–5.3B.
    """
    accounts: list[dict[str, Any]] = []

    # Pre-build pools by liquidity for picking holdings
    public_securities = [s for s in securities if s["liquidity"] == "liquid"]
    private_securities = [s for s in securities if s["liquidity"] == "illiquid"]

    # Household name pool — ~1.5x advisors count (some advisors share clients)
    household_names = generate_household_names(ctx, len(advisors) * 4)
    name_iter = iter(household_names)

    for advisor_idx, advisor in enumerate(advisors):
        # Power-law: lognormal book size, mean ln(7), sigma 0.5 → median ~7, top ~25
        n_accounts = max(1, min(30, int(lognormal(ctx.rng, math.log(7), 0.5))))

        # Top 5 advisors (by index, just for variation) get bigger books — ultra-HNW clients
        is_mega_advisor = advisor_idx < 5
        n_accounts += ctx.rng.randint(0, 8) if is_mega_advisor else 0

        for _ in range(n_accounts):
            # Each account belongs to one custodian-advisor pair
            cust_pair = ctx.rng.choice(advisor["custodians"])
            household_name = next(name_iter, ctx.fake.name())
            account_type = ctx.rng.choice(ACCOUNT_TYPES)

            # Account size: lognormal in dollars; tuned to ~$5B firm total.
            # mega:    median ~$16M → mean ~$42M (sigma 1.4)
            # regular: median ~$3.3M → mean ~$6M (sigma 1.1)
            mean_ln = math.log(16_000_000) if is_mega_advisor else math.log(3_300_000)
            sigma = 1.4 if is_mega_advisor else 1.1
            target_account_value = lognormal(ctx.rng, mean_ln, sigma)

            holdings = generate_holdings_for_account(
                ctx,
                target_account_value,
                public_securities,
                private_securities,
                allow_private=is_mega_advisor or ctx.rng.random() < 0.25,
            )

            accounts.append(
                {
                    "name": f"{household_name} - {account_type}",
                    "number": random_account_number(ctx.rng),
                    "repId": cust_pair["repId"],
                    "custodian": cust_pair["name"],
                    "holdings": holdings,
                }
            )

    return accounts


def generate_holdings_for_account(
    ctx: GenContext,
    target_value: float,
    public_securities: list[dict[str, Any]],
    private_securities: list[dict[str, Any]],
    *,
    allow_private: bool,
) -> list[dict[str, Any]]:
    """Generate 5–20 holdings per account that roughly sum to target_value."""
    n_holdings = ctx.rng.randint(5, 20)

    # Pick securities; include 0–2 private holdings if allowed
    n_private = ctx.rng.randint(0, 2) if allow_private else 0
    n_public = n_holdings - n_private

    chosen: list[dict[str, Any]] = []
    chosen.extend(ctx.rng.sample(public_securities, min(n_public, len(public_securities))))
    if n_private > 0 and private_securities:
        chosen.extend(ctx.rng.sample(private_securities, min(n_private, len(private_securities))))

    # Distribute target_value across chosen holdings using a Dirichlet-like split
    weights = [ctx.rng.expovariate(1.0) for _ in chosen]
    total_w = sum(weights) or 1.0
    allocations = [target_value * w / total_w for w in weights]

    holdings = []
    for sec, alloc in zip(chosen, allocations, strict=True):
        ac = sec["asset_class"]
        price_lo, price_hi = PRICE_RANGES.get(ac, (10.0, 1000.0))
        unit_price = ctx.rng.uniform(price_lo, price_hi)
        units = max(0.0001, alloc / unit_price)
        holdings.append(
            {
                "ticker": sec["ticker"],
                "units": round(units, 4),
                "unitPrice": round(unit_price, 4),
            }
        )
    return holdings


# ---------------------------------------------------------------------------
# Valuation events
# ---------------------------------------------------------------------------


def generate_valuation_events(
    ctx: GenContext,
    securities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Event chains for private holdings; sparse snapshots for crypto."""
    events: list[dict[str, Any]] = []

    for sec in securities:
        ac = sec["asset_class"]
        sec_id = sec["id"]

        if ac == "private_company":
            events.extend(_event_chain_startup(ctx, sec_id, sec["name"]))
        elif ac == "venture_lp":
            events.extend(_event_chain_vc_fund(ctx, sec_id))
        elif ac == "private_equity_lp":
            events.extend(_event_chain_pe_fund(ctx, sec_id))
        elif ac == "angel_investment":
            events.extend(_event_chain_angel(ctx, sec_id))
        elif ac == "safe_or_convertible":
            events.extend(_event_chain_safe(ctx, sec_id))
        elif ac == "private_real_estate":
            events.extend(_event_chain_real_estate(ctx, sec_id))
        elif ac == "private_credit":
            events.extend(_event_chain_pe_fund(ctx, sec_id))  # similar to PE
        elif ac == "crypto":
            events.extend(_event_chain_crypto(ctx, sec_id))

    return events


def _event(
    sec_id: str,
    d: date,
    event_type: str,
    vpu: float,
    source: str,
    *,
    total: float | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    e = {
        "id": str(uuid.uuid4()),
        "security_id": sec_id,
        "event_date": d.isoformat(),
        "event_type": event_type,
        "valuation_per_unit": f"{vpu:.6f}",
        "source": source,
    }
    if total is not None:
        e["total_valuation"] = f"{total:.2f}"
    if notes:
        e["notes"] = notes
    return e


def _event_chain_startup(ctx: GenContext, sec_id: str, name: str) -> list[dict[str, Any]]:
    """SAFE → Series A → Series B → tender_offer → 409a → optional ipo or down_round."""
    base_date = TODAY - timedelta(days=ctx.rng.randint(900, 1500))
    chain: list[dict[str, Any]] = []
    vpu = ctx.rng.uniform(0.5, 2.0)
    chain.append(_event(sec_id, base_date, "series_round", vpu, "cap_table", notes="Series A"))

    base_date += timedelta(days=ctx.rng.randint(300, 500))
    vpu *= ctx.rng.uniform(1.8, 3.5)
    chain.append(_event(sec_id, base_date, "series_round", vpu, "cap_table", notes="Series B"))

    base_date += timedelta(days=ctx.rng.randint(180, 360))
    vpu *= ctx.rng.uniform(0.95, 1.4)
    chain.append(
        _event(sec_id, base_date, "tender_offer", vpu, "broker_quote", notes="Employee tender")
    )

    base_date += timedelta(days=ctx.rng.randint(90, 180))
    chain.append(_event(sec_id, base_date, "409a", vpu * ctx.rng.uniform(0.85, 1.05), "audit"))

    # 25% chance of down round; 15% chance of IPO; 10% chance of acquisition
    fork = ctx.rng.random()
    if fork < 0.25:
        base_date += timedelta(days=ctx.rng.randint(180, 365))
        chain.append(
            _event(
                sec_id,
                base_date,
                "down_round",
                vpu * ctx.rng.uniform(0.4, 0.7),
                "cap_table",
                notes="Series C — down round",
            )
        )
    elif fork < 0.40:
        base_date += timedelta(days=ctx.rng.randint(180, 365))
        chain.append(
            _event(
                sec_id,
                base_date,
                "ipo",
                vpu * ctx.rng.uniform(1.5, 3.0),
                "market",
                notes=f"{name} IPO",
            )
        )
    elif fork < 0.50:
        base_date += timedelta(days=ctx.rng.randint(180, 365))
        chain.append(
            _event(
                sec_id,
                base_date,
                "acquisition",
                vpu * ctx.rng.uniform(1.2, 2.5),
                "cap_table",
                notes=f"{name} acquired",
            )
        )

    return chain


def _event_chain_vc_fund(ctx: GenContext, sec_id: str) -> list[dict[str, Any]]:
    """Quarterly NAV reports for ~3 years + 1 distribution."""
    base_date = TODAY - timedelta(days=365 * 3)
    chain: list[dict[str, Any]] = []
    vpu = 1.0
    for _ in range(12):
        base_date += timedelta(days=90)
        vpu *= ctx.rng.uniform(0.97, 1.12)  # mostly up
        chain.append(_event(sec_id, base_date, "fund_nav", vpu, "self_reported"))
    if ctx.rng.random() < 0.6:
        base_date -= timedelta(days=200)
        chain.append(
            _event(
                sec_id,
                base_date,
                "distribution",
                vpu * ctx.rng.uniform(0.05, 0.2),
                "self_reported",
                notes="Quarterly distribution",
            )
        )
    return chain


def _event_chain_pe_fund(ctx: GenContext, sec_id: str) -> list[dict[str, Any]]:
    """Semi-annual NAV + 1 distribution."""
    base_date = TODAY - timedelta(days=365 * 3)
    chain: list[dict[str, Any]] = []
    vpu = 1.0
    for _ in range(6):
        base_date += timedelta(days=180)
        vpu *= ctx.rng.uniform(0.99, 1.10)
        chain.append(_event(sec_id, base_date, "fund_nav", vpu, "self_reported"))
    if ctx.rng.random() < 0.7:
        base_date -= timedelta(days=200)
        chain.append(
            _event(
                sec_id,
                base_date,
                "distribution",
                vpu * ctx.rng.uniform(0.10, 0.30),
                "self_reported",
            )
        )
    return chain


def _event_chain_angel(ctx: GenContext, sec_id: str) -> list[dict[str, Any]]:
    """Initial investment + occasional mark_to_market."""
    base_date = TODAY - timedelta(days=ctx.rng.randint(400, 1200))
    chain: list[dict[str, Any]] = []
    vpu = ctx.rng.uniform(0.5, 5.0)
    chain.append(_event(sec_id, base_date, "series_round", vpu, "cap_table", notes="Seed/Pre-seed"))
    if ctx.rng.random() < 0.5:
        base_date += timedelta(days=ctx.rng.randint(300, 700))
        chain.append(
            _event(
                sec_id,
                base_date,
                "mark_to_market",
                vpu * ctx.rng.uniform(0.7, 2.0),
                "self_reported",
            )
        )
    return chain


def _event_chain_safe(ctx: GenContext, sec_id: str) -> list[dict[str, Any]]:
    """SAFE → eventual conversion (mark)."""
    base_date = TODAY - timedelta(days=ctx.rng.randint(180, 720))
    chain = [
        _event(
            sec_id, base_date, "series_round", 1.0, "cap_table", notes="SAFE issued at $1 nominal"
        )
    ]
    if ctx.rng.random() < 0.4:
        base_date += timedelta(days=ctx.rng.randint(180, 540))
        chain.append(
            _event(
                sec_id,
                base_date,
                "mark_to_market",
                ctx.rng.uniform(1.2, 3.0),
                "audit",
                notes="Marked at next round",
            )
        )
    return chain


def _event_chain_real_estate(ctx: GenContext, sec_id: str) -> list[dict[str, Any]]:
    """Annual mark_to_market valuations."""
    base_date = TODAY - timedelta(days=365 * 3)
    chain: list[dict[str, Any]] = []
    vpu = 1.0
    for _ in range(3):
        base_date += timedelta(days=365)
        vpu *= ctx.rng.uniform(1.02, 1.08)
        chain.append(
            _event(sec_id, base_date, "mark_to_market", vpu, "audit", notes="Annual valuation")
        )
    return chain


def _event_chain_crypto(ctx: GenContext, sec_id: str) -> list[dict[str, Any]]:
    """Recent monthly market closes."""
    base_date = TODAY - timedelta(days=30 * 6)
    chain: list[dict[str, Any]] = []
    vpu = ctx.rng.uniform(50, 70000)
    for _ in range(6):
        base_date += timedelta(days=30)
        vpu *= ctx.rng.uniform(0.85, 1.15)  # crypto volatility
        chain.append(_event(sec_id, base_date, "market_close", vpu, "market"))
    return chain


# ---------------------------------------------------------------------------
# Edge case injection
# ---------------------------------------------------------------------------


def inject_edge_cases(
    ctx: GenContext,
    advisors: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
    securities: list[dict[str, Any]],
) -> None:
    """Mutate fixtures in-place to inject deliberate edge cases."""
    # 1. Orphan tickers: 2-3 holdings reference tickers absent from securities
    orphan_tickers = ["ZZZX-ORPHAN", "ABCDX-OLD", "DELISTED-Q"]
    sample_accounts = ctx.rng.sample(accounts, min(3, len(accounts)))
    for orphan, acc in zip(orphan_tickers, sample_accounts, strict=False):
        acc["holdings"].append(
            {
                "ticker": orphan,
                "units": round(ctx.rng.uniform(50, 500), 4),
                "unitPrice": round(ctx.rng.uniform(20, 200), 4),
            }
        )

    # 2. Unassigned accounts: 1-2 accounts whose (custodian, repId) doesn't match any advisor
    for _ in range(2):
        accounts.append(
            {
                "name": f"{ctx.fake.name()} - Brokerage",
                "number": random_account_number(ctx.rng),
                "repId": str(ctx.rng.randint(900_000, 999_999)),  # high, unlikely to collide
                "custodian": ctx.rng.choice(list(CUSTODIAN_WEIGHTS.keys())),
                "holdings": generate_holdings_for_account(
                    ctx,
                    250_000.0,
                    [s for s in securities if s["liquidity"] == "liquid"],
                    [],
                    allow_private=False,
                ),
            }
        )

    # 3. Empty advisor: 1 advisor with custodians but no accounts.
    # By construction, we add an extra advisor and never associate accounts with them.
    next_id = str(int(advisors[-1]["id"]) + 1)
    advisors.append(
        {
            "id": next_id,
            "name": ctx.fake.name() + " (no book yet)",
            "custodians": [
                {"name": "Schwab", "repId": str(ctx.rng.randint(900_000, 999_999))},
            ],
        }
    )


# ---------------------------------------------------------------------------
# Top-level
# ---------------------------------------------------------------------------


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def total_aum_estimate(accounts: list[dict[str, Any]]) -> float:
    total = 0.0
    for acc in accounts:
        for h in acc["holdings"]:
            total += float(h["units"]) * float(h["unitPrice"])
    return total


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate realistic fixtures for the Financial Advisor Dashboard."
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility")
    parser.add_argument("--out", type=Path, default=Path("data/"), help="Output directory")
    parser.add_argument("--num-advisors", type=int, default=75)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    fake = Faker()
    fake.seed_instance(args.seed)
    ctx = GenContext(rng=rng, fake=fake)

    print(f"Generating fixtures with seed={args.seed}, advisors={args.num_advisors}")

    securities = generate_securities(ctx)
    print(f"  ✓ {len(securities)} securities generated")

    advisors = generate_advisors(ctx, n=args.num_advisors)
    print(f"  ✓ {len(advisors)} advisors generated")

    accounts = generate_accounts_and_holdings(ctx, advisors, securities)
    print(f"  ✓ {len(accounts)} accounts generated")

    inject_edge_cases(ctx, advisors, accounts, securities)
    print("  ✓ Edge cases injected (orphans, unassigned accounts, empty advisor)")

    valuation_events = generate_valuation_events(ctx, securities)
    print(f"  ✓ {len(valuation_events)} valuation events generated")

    total_holdings = sum(len(a["holdings"]) for a in accounts)
    total_aum = total_aum_estimate(accounts)
    print(f"  ✓ {total_holdings} total holdings; estimated firm AUM: ${total_aum / 1e9:.2f}B")

    out_dir = args.out
    write_json(out_dir / "advisors.json", advisors)
    write_json(out_dir / "accounts.json", accounts)
    write_json(out_dir / "securities.json", securities)
    write_json(out_dir / "valuation_events.json", valuation_events)

    print(f"\n✓ Fixtures written to {out_dir.resolve()}")


if __name__ == "__main__":
    main()
