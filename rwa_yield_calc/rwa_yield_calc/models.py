"""Input model + validation for the RWA yield calculator.

Owning module for `RwaInputs`, `FREQUENCY_PER_YEAR` mapping, and all input
validation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Owning definition: distribution frequency -> distributions per year.
FREQUENCY_PER_YEAR = {
    "monthly": 12,
    "quarterly": 4,
    "annual": 1,
}


@dataclass(frozen=True)
class RwaInputs:
    """Validated inputs for a tokenized-asset yield computation."""

    principal_invested: float
    annual_yield_pct: float
    distribution_frequency: str
    term_months: int
    management_fee_pct: float = 0.0

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        if self.principal_invested is None:
            raise ValueError("principal_invested is required")
        if isinstance(self.principal_invested, bool) or not isinstance(
            self.principal_invested, (int, float)
        ):
            raise TypeError("principal_invested must be numeric")
        if not math.isfinite(self.principal_invested):
            raise ValueError(
                f"principal_invested must be a finite number, got "
                f"{self.principal_invested}"
            )
        if self.principal_invested <= 0:
            raise ValueError(
                f"principal_invested must be > 0, got {self.principal_invested}"
            )

        if isinstance(self.annual_yield_pct, bool) or not isinstance(
            self.annual_yield_pct, (int, float)
        ):
            raise TypeError("annual_yield_pct must be numeric")
        if not math.isfinite(self.annual_yield_pct):
            raise ValueError(
                f"annual_yield_pct must be a finite number, got "
                f"{self.annual_yield_pct}"
            )
        if self.annual_yield_pct < 0:
            raise ValueError(
                f"annual_yield_pct must be >= 0, got {self.annual_yield_pct}"
            )

        freq = self.distribution_frequency
        if freq not in FREQUENCY_PER_YEAR:
            raise ValueError(
                f"distribution_frequency must be one of "
                f"{sorted(FREQUENCY_PER_YEAR)}, got {freq!r}"
            )

        if isinstance(self.term_months, bool) or not isinstance(self.term_months, int):
            raise TypeError("term_months must be an integer number of months")
        if self.term_months <= 0:
            raise ValueError(f"term_months must be > 0, got {self.term_months}")

        if isinstance(self.management_fee_pct, bool) or not isinstance(
            self.management_fee_pct, (int, float)
        ):
            raise TypeError("management_fee_pct must be numeric")
        if not math.isfinite(self.management_fee_pct):
            raise ValueError(
                f"management_fee_pct must be a finite number, got "
                f"{self.management_fee_pct}"
            )
        if not (0 <= self.management_fee_pct < 100):
            raise ValueError(
                f"management_fee_pct must be in [0, 100), got {self.management_fee_pct}"
            )

        # Term must contain at least one whole distribution period.
        months_per_dist = 12 // FREQUENCY_PER_YEAR[freq]
        if self.term_months < months_per_dist:
            raise ValueError(
                f"term_months ({self.term_months}) is shorter than one "
                f"{freq} distribution period ({months_per_dist} months)"
            )

    @property
    def per_year(self) -> int:
        """Distributions per year for this frequency."""
        return FREQUENCY_PER_YEAR[self.distribution_frequency]

    @property
    def months_per_distribution(self) -> int:
        return 12 // self.per_year

    @property
    def num_distributions(self) -> int:
        """Whole distribution periods that occur within the term."""
        return self.term_months // self.months_per_distribution


def coerce_inputs(data) -> RwaInputs:
    """Accept either an RwaInputs or a mapping and return a validated RwaInputs."""
    if isinstance(data, RwaInputs):
        return data
    if isinstance(data, dict):
        allowed = {
            "principal_invested",
            "annual_yield_pct",
            "distribution_frequency",
            "term_months",
            "management_fee_pct",
        }
        unknown = set(data) - allowed
        if unknown:
            raise ValueError(f"unknown input keys: {sorted(unknown)}")
        return RwaInputs(**data)
    raise TypeError(f"inputs must be RwaInputs or dict, got {type(data).__name__}")
