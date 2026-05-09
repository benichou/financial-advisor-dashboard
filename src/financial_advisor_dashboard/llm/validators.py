"""Money-safety validator: assert every numeric figure in the LLM's narrative
appears in the tool-call results.

The system prompt instructs Claude to quote figures verbatim from tool output.
This validator is the runtime guard that catches violations.
"""

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from financial_advisor_dashboard.api.errors import LLMUnverifiedFigureError

# The boundary we enforce is specifically "the LLM never fabricates
# DOLLAR FIGURES." Bare integers (counts, ranks, years, percentages) aren't
# dollar figures — Claude legitimately derives those from data. So we only
# validate strings that *look like money*:
#   - $-prefixed:          $1   $1,234.56   $0.50
#   - comma-grouped:       1,234   12,345,678.90
#   - decimal-with-2-plus: 1234.56   0.50
# Each rule has a negative-lookahead `(?!%)` so percentages like "95.65%" don't
# trip the validator — those are derived ratios, not fabricated dollar figures.
# This also skips bare 2-3 digit ints ("23 accounts", "60% in tech") to avoid
# the validator over-firing on legitimate counts.
_FIGURE_RE = re.compile(
    r"\$\d[\d,]*(?:\.\d+)?(?!%)"  # $-prefixed (excluding $X% — never a thing)
    r"|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!%)\b"  # comma-grouped (excluding 12,345%)
    r"|\b\d+\.\d{2,}(?!%)\b"  # decimal-with-cents (excluding 95.65%)
)

# Match any positive numeric literal (with optional decimal) inside the trace.
_NUMERIC_RE = re.compile(r"\d+(?:\.\d+)?")


def _to_decimal(s: str) -> Decimal | None:
    """Parse a normalized figure string to Decimal, or None on failure."""
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _normalize(figure: str) -> str:
    """Strip $ and thousands separators so figures match regardless of formatting."""
    return figure.lstrip("$").replace(",", "")


_CENTS = Decimal("0.01")


def _quantize_cents(d: Decimal) -> Decimal:
    """Round a Decimal to 2 fractional digits (cents). ROUND_HALF_EVEN by default."""
    return d.quantize(_CENTS)


def verify_figures_grounded(narrative: str, tool_trace: list[Any]) -> None:
    """Raise `LLMUnverifiedFigureError` if the narrative contains a money-shaped
    number that doesn't equal any number present in the tool trace.

    Comparison is **numeric**, with **cent-level tolerance**:
      - Exact `Decimal` equality first (handles trailing-zero differences:
        `Decimal('787193961.22') == Decimal('787193961.2200')`).
      - Else compare both sides quantized to 2 decimal places — DuckDB-side
        numbers like `Decimal('318948092.76328447')` (full precision from
        `units * unit_price` arithmetic) match a narrative-side
        `$318,948,092.76` without flagging legitimate rounding-to-cents,
        which is normal financial-narrative practice.

    The boundary we promised is "the LLM never *fabricates* dollar figures."
    Rounding 8 fractional digits down to cents is reformatting, not
    fabrication — so we don't flag it. Magnitude changes ("$318.9M",
    "$318 million") still fail because the regex requires money-shaped
    strings (commas/decimals/$-prefix), and a fabricated value won't match
    the cents-quantized trace either.

    No-op if `narrative` contains no money-shaped figures.
    """
    figures = _FIGURE_RE.findall(narrative)
    if not figures:
        return

    # Extract every numeric literal from the JSON-stringified trace into two
    # parallel sets: full-precision Decimals AND their cents-quantized form.
    trace_blob = json.dumps(tool_trace, default=str)
    trace_numbers: set[Decimal] = set()
    trace_numbers_cents: set[Decimal] = set()
    for match in _NUMERIC_RE.finditer(trace_blob):
        d = _to_decimal(match.group())
        if d is None:
            continue
        trace_numbers.add(d)
        trace_numbers_cents.add(_quantize_cents(d))

    for fig in figures:
        fig_decimal = _to_decimal(_normalize(fig))
        if fig_decimal is None:
            raise LLMUnverifiedFigureError(
                f"Narrative contains figure '{fig}' that could not be parsed as a number"
            )
        if fig_decimal in trace_numbers:
            continue  # exact (or trailing-zero) match
        if _quantize_cents(fig_decimal) in trace_numbers_cents:
            continue  # cents-rounded match (e.g. $318,948,092.76 vs 318948092.76328447)
        raise LLMUnverifiedFigureError(
            f"Narrative contains figure '{fig}' that is not present in any tool result"
        )
