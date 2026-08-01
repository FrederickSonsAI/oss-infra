"""Plain-English summary rendering.

Owning module for `build_summary`. Reads a `YieldResult` + `RwaInputs` and
produces a single human-readable paragraph. No math beyond formatting; all
figures come pre-computed from the calculator.
"""

from __future__ import annotations

from rwa_yield_calc import money
from rwa_yield_calc.calculator import YieldResult
from rwa_yield_calc.models import RwaInputs


def build_summary(inp: RwaInputs, result: YieldResult) -> str:
    """Render a plain-English summary of the yield computation."""
    principal = money.cents_str(result.principal_cents)
    per_dist = money.cents_str(result.per_distribution_cents)
    gross = money.cents_str(result.gross_total_cents)
    net = money.cents_str(result.net_total_cents)
    fee = money.cents_str(result.fee_total_cents)

    freq_word = inp.distribution_frequency
    n = result.num_distributions
    dist_word = "distribution" if n == 1 else "distributions"

    parts = [
        f"On a ${principal} investment yielding {inp.annual_yield_pct}% per year, "
        f"paid {freq_word}, you receive ${per_dist} per distribution across "
        f"{n} {dist_word} over {inp.term_months} months.",
        f"That is ${gross} gross ({result.gross_yield_pct}% of principal).",
    ]

    if result.fee_total_cents > 0:
        parts.append(
            f"After a {inp.management_fee_pct}% management fee of ${fee}, "
            f"you net ${net} ({result.net_yield_pct}% of principal)."
        )
    else:
        parts.append(
            f"With no management fee, your net is also ${net} "
            f"({result.net_yield_pct}% of principal)."
        )

    parts.append(
        f"That works out to a simple (non-compounded) annualized return of "
        f"{result.effective_apy_pct}% on principal. This is an estimate, not "
        f"investment advice; distributions are assumed paid out, not reinvested."
    )

    return " ".join(parts)
