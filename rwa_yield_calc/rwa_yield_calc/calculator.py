"""Core yield math for the RWA calculator.

Owning module for the `YieldResult` value object and `compute_yield`. All money
is carried as integer cents; conversion is delegated to `rwa_yield_calc.money`.

Model (simple/non-compounding income distributions, the standard for tokenized
fixed-income RWAs):

  per_period_rate = (annual_yield_pct / 100) / distributions_per_year
  gross_per_distribution = round(principal_cents * per_period_rate)
  gross_total            = gross_per_distribution * num_distributions
  fee_total              = round(gross_total * management_fee_pct / 100)
  net_total              = gross_total - fee_total

Effective APY here is the *net annualized simple return on principal* over the
realized term:

  effective_apy_pct = (net_total / principal_cents) * (12 / term_months) * 100
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from rwa_yield_calc import money
from rwa_yield_calc.models import RwaInputs


@dataclass(frozen=True)
class YieldResult:
    """Computed yield, all monetary fields in integer cents."""

    principal_cents: int
    per_distribution_cents: int
    num_distributions: int
    gross_total_cents: int
    fee_total_cents: int
    net_total_cents: int
    gross_yield_pct: float
    net_yield_pct: float
    effective_apy_pct: float


def _round_cents(value: Decimal) -> int:
    """Round a Decimal cent quantity to a whole integer cent, HALF_UP."""
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_yield(inp: RwaInputs) -> YieldResult:
    """Compute the full yield breakdown from validated inputs."""
    principal_cents = money.to_cents(inp.principal_invested)
    if principal_cents <= 0:
        # A positive but sub-half-cent principal rounds to 0 cents; the
        # cents-based engine cannot represent it. Fail loud (Hard Rule 2)
        # instead of dividing by zero in the yield-percent calculations.
        raise ValueError(
            f"principal_invested ({inp.principal_invested}) is below the "
            f"$0.01 minimum the calculator can represent"
        )

    per_year = inp.per_year
    num_dist = inp.num_distributions
    if num_dist <= 0:
        # Defensive: models validation already guarantees >= 1.
        raise ValueError(
            f"term ({inp.term_months}mo) yields no whole "
            f"{inp.distribution_frequency} distributions"
        )

    annual_rate = Decimal(str(inp.annual_yield_pct)) / Decimal(100)
    per_period_rate = annual_rate / Decimal(per_year)

    gross_per_dist = _round_cents(Decimal(principal_cents) * per_period_rate)
    gross_total = gross_per_dist * num_dist

    fee_pct = Decimal(str(inp.management_fee_pct)) / Decimal(100)
    fee_total = _round_cents(Decimal(gross_total) * fee_pct)
    net_total = gross_total - fee_total

    # Yields as percentage of principal over the realized term.
    gross_yield_pct = float(
        (Decimal(gross_total) / Decimal(principal_cents) * Decimal(100))
    )
    net_yield_pct = float(
        (Decimal(net_total) / Decimal(principal_cents) * Decimal(100))
    )

    # Net annualized simple return on principal over the realized term length.
    term_years = Decimal(inp.term_months) / Decimal(12)
    effective_apy_pct = float(
        (Decimal(net_total) / Decimal(principal_cents) / term_years * Decimal(100))
    )

    return YieldResult(
        principal_cents=principal_cents,
        per_distribution_cents=gross_per_dist,
        num_distributions=num_dist,
        gross_total_cents=gross_total,
        fee_total_cents=fee_total,
        net_total_cents=net_total,
        gross_yield_pct=round(gross_yield_pct, 6),
        net_yield_pct=round(net_yield_pct, 6),
        effective_apy_pct=round(effective_apy_pct, 6),
    )
