"""rwa_yield_calc — stdlib-only tokenized-asset (RWA) yield calculator.

Public facade:

    from rwa_yield_calc import RwaYield
    result = RwaYield({
        "principal_invested": 10000,
        "annual_yield_pct": 8.0,
        "distribution_frequency": "quarterly",
        "term_months": 12,
        "management_fee_pct": 1.0,
    }).compute()
"""

from rwa_yield_calc.facade import RwaYield
from rwa_yield_calc.models import RwaInputs

__all__ = ["RwaYield", "RwaInputs"]
__version__ = "1.0.0"
