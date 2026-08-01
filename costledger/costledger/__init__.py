"""costledger — append-only LLM cost ledger with budget caps.

Public re-export surface. This module contains no logic of its own; it merely
exposes the package's stable API drawn from the implementation modules.
"""

from .api import CostLedger
from .models import CapExceeded, Entry
from .rates import Rate, RateTable, compute_cost

__all__ = [
    "CostLedger",
    "Entry",
    "CapExceeded",
    "Rate",
    "RateTable",
    "compute_cost",
]
