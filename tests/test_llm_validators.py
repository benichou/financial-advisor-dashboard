"""Tests for the money-safety figure validator."""

from decimal import Decimal

import pytest

from financial_advisor_dashboard.api.errors import LLMUnverifiedFigureError
from financial_advisor_dashboard.llm.validators import verify_figures_grounded


def test_no_figures_in_narrative_passes() -> None:
    verify_figures_grounded("The advisor manages a diversified book.", [])


def test_exact_match_passes() -> None:
    trace = [{"total_aum": Decimal("1234567.89")}]
    verify_figures_grounded("Total AUM is $1,234,567.89.", trace)


def test_trailing_zero_difference_passes() -> None:
    """DuckDB DECIMAL arithmetic returns 1234567.8900 — narrative drops the zeros."""
    trace = [{"total_aum": Decimal("1234567.8900")}]
    verify_figures_grounded("Total AUM is $1,234,567.89.", trace)


def test_cents_rounding_passes() -> None:
    """Real bug: SUM(units*unit_price) yields long-precision Decimal; Claude
    rounds to cents in the narrative. That's reformatting, not fabrication."""
    trace = [{"aum_at_custodian": Decimal("318948092.76328447")}]
    verify_figures_grounded("Schwab holds $318,948,092.76 across 6 accounts.", trace)


def test_cents_rounding_with_round_up_passes() -> None:
    """A narrative figure that ROUNDS UP a long-precision trace value
    (.76328447 → .76 by ROUND_HALF_EVEN) still matches."""
    trace = [{"v": Decimal("100.005")}]
    verify_figures_grounded("Total: $100.00.", trace)  # banker's rounding


def test_fabricated_figure_fails() -> None:
    trace = [{"total_aum": Decimal("1234567.89")}]
    with pytest.raises(LLMUnverifiedFigureError, match="not present"):
        verify_figures_grounded("Total AUM is $99,999,999.99.", trace)


def test_fabricated_figure_close_but_not_within_cents_fails() -> None:
    """Fabrication slightly off from a real trace value is still fabrication —
    cents tolerance is exact equality at 2 decimal places, not fuzzy matching."""
    trace = [{"v": Decimal("1234567.89")}]
    with pytest.raises(LLMUnverifiedFigureError):
        verify_figures_grounded("Total: $1,234,567.99.", trace)


def test_bare_2_3_digit_integers_skipped() -> None:
    """Counts/percentages/years aren't money-shaped → not validated."""
    # No $ prefix, no commas, no decimal — these should not trigger the regex.
    trace = []
    verify_figures_grounded("Spans 23 accounts across 60% of the book in 2024.", trace)


def test_dollar_prefix_with_no_comma_validates() -> None:
    """`$1234567` (4+ digits, $-prefix) is money-shaped → validated."""
    trace = [{"v": Decimal("1234567")}]
    verify_figures_grounded("Total $1234567.", trace)


def test_dollar_prefix_with_no_comma_fabricated_fails() -> None:
    trace = [{"v": Decimal("1234567")}]
    with pytest.raises(LLMUnverifiedFigureError):
        verify_figures_grounded("Total $9999999.", trace)


def test_percentage_with_two_decimals_skipped() -> None:
    """`95.65%` is a derived percentage — not a fabricated dollar figure.

    The validator's `_FIGURE_RE` carries a `(?!%)` negative lookahead so
    `XX.XX%` slips through without tripping the money check. Without this,
    `portfolio_breakdown`-driven `/ask` answers like "95.65% of AUM is liquid"
    would 502 even though no dollar amount was fabricated.
    """
    trace = []  # intentionally empty — the percentage shouldn't be checked
    verify_figures_grounded("95.65% of AUM is in liquid assets.", trace)


def test_percentage_in_mixed_narrative_skipped() -> None:
    """Mix of dollar amount (validated) + percentage (skipped) in one sentence."""
    trace = [{"total_aum": Decimal("5263000000.00")}]
    verify_figures_grounded(
        "Total AUM of $5,263,000,000.00 splits 95.65% liquid / 4.35% illiquid.",
        trace,
    )
