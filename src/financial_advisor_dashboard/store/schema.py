"""Normalized DuckDB schema for the dashboard.

Schema philosophy:
  - Required fields (per spec example) are NOT NULL.
  - Enrichment fields (asset_class, risk_level, industry, geography, etc.) are
    nullable so the same code path works for spec-shape input AND our enriched
    fixtures.
  - Money is stored as DECIMAL with explicit precision/scale; never float.
"""

import duckdb

DDL_STATEMENTS: list[str] = [
    "DROP TABLE IF EXISTS valuation_events",
    "DROP TABLE IF EXISTS holdings",
    "DROP TABLE IF EXISTS accounts",
    "DROP TABLE IF EXISTS securities",
    "DROP TABLE IF EXISTS advisor_custodians",
    "DROP TABLE IF EXISTS advisors",
    """
    CREATE TABLE advisors (
        id   VARCHAR PRIMARY KEY,
        name VARCHAR NOT NULL
    )
    """,
    """
    CREATE TABLE advisor_custodians (
        advisor_id VARCHAR NOT NULL,
        custodian  VARCHAR NOT NULL,
        rep_id     VARCHAR NOT NULL,
        PRIMARY KEY (custodian, rep_id)
    )
    """,
    """
    CREATE TABLE securities (
        id              VARCHAR PRIMARY KEY,
        ticker          VARCHAR NOT NULL UNIQUE,
        name            VARCHAR NOT NULL,
        asset_class     VARCHAR,
        sub_asset_class VARCHAR,
        liquidity       VARCHAR,
        risk_level      INTEGER,
        industry        VARCHAR,
        geography       VARCHAR,
        currency        VARCHAR DEFAULT 'usd',
        issuer_company  VARCHAR,
        date_added      VARCHAR
    )
    """,
    """
    CREATE TABLE accounts (
        number    VARCHAR PRIMARY KEY,
        name      VARCHAR NOT NULL,
        rep_id    VARCHAR NOT NULL,
        custodian VARCHAR NOT NULL
    )
    """,
    """
    CREATE TABLE holdings (
        account_number VARCHAR NOT NULL,
        ticker         VARCHAR NOT NULL,
        units          DECIMAL(28, 4) NOT NULL,
        unit_price     DECIMAL(20, 4) NOT NULL
    )
    """,
    """
    CREATE TABLE valuation_events (
        id                 VARCHAR PRIMARY KEY,
        security_id        VARCHAR NOT NULL,
        event_date         VARCHAR NOT NULL,
        event_type         VARCHAR NOT NULL,
        valuation_per_unit DECIMAL(20, 6) NOT NULL,
        total_valuation    DECIMAL(28, 2),
        source             VARCHAR NOT NULL,
        notes              VARCHAR
    )
    """,
]


def apply_schema(con: duckdb.DuckDBPyConnection) -> None:
    """Apply the schema. Drops + recreates all tables. Idempotent."""
    for stmt in DDL_STATEMENTS:
        con.execute(stmt)


# =============================================================================
# ENTITY-RELATIONSHIP DIAGRAM
# =============================================================================
#
#           ┌────────────────────────────┐
#           │          advisors          │
#           │ id (PK), name              │
#           └─────────────┬──────────────┘
#                         │ 1
#                         │
#                         │ N
#           ┌─────────────┴──────────────┐
#           │     advisor_custodians     │  ← bridge table
#           │ advisor_id (FK*)           │
#           │ PK = (custodian, rep_id)   │
#           └─────────────┬──────────────┘
#                         │ 1    joined on (custodian, rep_id)
#                         │
#                         │ N
#           ┌─────────────┴──────────────┐        ┌──────────────────────────────┐
#           │          accounts          │        │          securities          │
#           │ number (PK), name,         │        │ id (PK), ticker (UNIQUE),    │
#           │ custodian, rep_id          │        │ name, asset_class, …         │
#           └─────────────┬──────────────┘        └──────┬─────────────────┬─────┘
#                         │ 1                            │ 1               │ 1
#                         │                       ticker │                 │ id
#                         │ N                            │ N               │ N
#           ┌─────────────┴──────────────┐               │      ┌──────────┴──────────────┐
#           │          holdings          │◄──────────────┘      │    valuation_events     │
#           │ account_number (FK*),      │                      │ id (PK),                │
#           │ ticker (FK*),              │                      │ security_id (FK*),      │
#           │ units, unit_price          │                      │ event_date, event_type, │
#           └────────────────────────────┘                      │ valuation_per_unit, …   │
#                                                               └─────────────────────────┘
#
#   (FK*) = logical foreign key; not declared as a DDL constraint — see below.
#
# Cardinality summary:
#   advisors            1 ── N   advisor_custodians   (advisor_id)
#   advisor_custodians  1 ── N   accounts             (custodian, rep_id)
#   accounts            1 ── N   holdings             (number → account_number)
#   securities          1 ── N   holdings             (ticker → ticker)
#   securities          1 ── N   valuation_events     (id → security_id)
#
#
# =============================================================================
# DESIGN RATIONALE
# =============================================================================
#
# Why a bridge table (advisor_custodians)?
#   In wealth management, an advisor is identified differently at each
#   custodian — a different rep_id per custodian. Accounts only carry
#   (custodian, rep_id), the custodian's identifier, never the firm's
#   advisor_id. The bridge maps every (custodian, rep_id) pair to exactly one
#   advisor while letting one advisor span many such pairs. The composite PK
#   (custodian, rep_id) enforces "one rep slot, one advisor".
#
# Why securities carries both id (PK) and ticker (UNIQUE)?
#   The two source feeds use different keys:
#     - holdings reference by ticker (the consumer / account view)
#     - valuation_events reference by id (the issuer view)
#   Carrying both natural keys lets each fact table join on its native
#   identifier without a translation step at ingest.
#
# Why no FOREIGN KEY constraints?
#   Deliberate. Real ingest produces dirty data: orphan tickers in holdings,
#   accounts whose (custodian, rep_id) no advisor claims, advisors with no
#   accounts. Surfacing these as data-quality findings
#   (see analytics.queries.data_quality) is more useful than rejecting them
#   at ingest. LEFT JOINs across the query layer keep orphans visible rather
#   than silently dropped.
#
# Why nullable enrichment columns on securities?
#   The same pipeline must accept spec-shape input (id, ticker, name only)
#   AND our enriched fixtures (asset_class, risk_level, industry, …). The
#   spec-required columns are NOT NULL; everything else is nullable so
#   reviewers can swap in minimal data without schema changes.
#
# Why DECIMAL, never FLOAT, for money?
#   Float arithmetic loses cents. DECIMAL(28,4) for units, DECIMAL(20,4) for
#   unit_price, DECIMAL(20,6) for valuation_per_unit, DECIMAL(28,2) for total
#   valuations. Wide enough for institutional position sizes, precise enough
#   that summed exposures reconcile to the cent.
#
# Why DROP statements run child → parent?
#   Reverse of CREATE order. If FOREIGN KEY constraints are ever introduced,
#   the drop ordering won't need to change.
