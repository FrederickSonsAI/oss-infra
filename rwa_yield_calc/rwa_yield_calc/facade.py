"""Facade entrypoint for the RWA yield calculator.

Owning module for the public `RwaYield` class. Orchestrates: coerce/validate
inputs -> compute -> render summary -> assemble the public result dict.
"""

from __future__ import annotations

from rwa_yield_calc import money
from rwa_yield_calc.calculator import compute_yield
from rwa_yield_calc.models import RwaInputs, coerce_inputs
from rwa_yield_calc.summary import build_summary


class RwaYield:
    """Public facade: RwaYield(inputs).compute() -> dict.

    `inputs` may be an `RwaInputs` instance or a plain dict with keys:
      principal_invested, annual_yield_pct, distribution_frequency,
      term_months, and optional management_fee_pct.
    """

    def __init__(self, inputs) -> None:
        self.inputs: RwaInputs = coerce_inputs(inputs)

    def compute(self) -> dict:
        """Run the full computation and return the public result dict."""
        result = compute_yield(self.inputs)
        summary = build_summary(self.inputs, result)

        return {
            "principal_invested": money.to_dollars(result.principal_cents),
            "annual_yield_pct": self.inputs.annual_yield_pct,
            "distribution_frequency": self.inputs.distribution_frequency,
            "term_months": self.inputs.term_months,
            "management_fee_pct": self.inputs.management_fee_pct,
            "distributions_per_year": self.inputs.per_year,
            "total_distributions": result.num_distributions,
            "per_distribution": money.to_dollars(result.per_distribution_cents),
            "per_distribution_cents": result.per_distribution_cents,
            "gross_total": money.to_dollars(result.gross_total_cents),
            "gross_total_cents": result.gross_total_cents,
            "management_fee_total": money.to_dollars(result.fee_total_cents),
            "management_fee_total_cents": result.fee_total_cents,
            "net_total": money.to_dollars(result.net_total_cents),
            "net_total_cents": result.net_total_cents,
            "gross_yield_pct": result.gross_yield_pct,
            "net_yield_pct": result.net_yield_pct,
            "effective_apy_pct": result.effective_apy_pct,
            "summary": summary,
        }
