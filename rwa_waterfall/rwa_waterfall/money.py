"""Leaf money primitives for the rwa_waterfall package.

Integer-cents validation, percent-of arithmetic with no float drift,
deterministic dollar formatting, and the lp/gp Split value object.

This module has NO intra-package imports (stdlib only) so it sits at the
bottom of the dependency graph.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal

__all__ = [
    "CentsError",
    "validate_cents",
    "pct_of",
    "format_cents",
    "Split",
]


class CentsError(ValueError):
    """Raised on negative, non-int, or bool cents values."""


def validate_cents(value: object, *, field: str) -> int:
    """Return ``value`` if it is a non-negative int (bool rejected).

    ``bool`` is a subclass of ``int`` in Python, so it is explicitly
    rejected to avoid ``True``/``False`` masquerading as cent amounts.

    Raises:
        CentsError: if ``value`` is a bool, not an int, or negative.
    """
    if isinstance(value, bool):
        raise CentsError(f"{field} must be a non-negative int, got bool {value!r}")
    if not isinstance(value, int):
        raise CentsError(
            f"{field} must be a non-negative int, got {type(value).__name__} {value!r}"
        )
    if value < 0:
        raise CentsError(f"{field} must be non-negative, got {value!r}")
    return value


def pct_of(base_cents: int, rate_pct: int | float) -> int:
    """Integer floor of ``base_cents * rate_pct / 100`` with no float drift.

    ``base_cents`` must be a valid non-negative int (validated). ``rate_pct``
    may be int or float; a float rate is routed through ``Decimal`` to avoid
    binary-float rounding error. The result is floored to whole cents.

    Raises:
        CentsError: if ``base_cents`` is invalid or ``rate_pct`` is negative
            or not a real number.
    """
    base = validate_cents(base_cents, field="base_cents")

    if isinstance(rate_pct, bool) or not isinstance(rate_pct, (int, float)):
        raise CentsError(
            f"rate_pct must be a non-negative number, got "
            f"{type(rate_pct).__name__} {rate_pct!r}"
        )
    # Reject NaN/Inf before the comparison below: NaN fails ``< 0`` silently
    # (passing through to a garbage Decimal('NaN') claim) and Inf would yield a
    # nonsensical infinite claim. A non-finite rate is never valid.
    if isinstance(rate_pct, float) and not math.isfinite(rate_pct):
        raise CentsError(f"rate_pct must be a finite number, got {rate_pct!r}")
    if rate_pct < 0:
        raise CentsError(f"rate_pct must be non-negative, got {rate_pct!r}")

    if isinstance(rate_pct, int):
        # Exact integer arithmetic; floor via Python's // on non-negatives.
        return (base * rate_pct) // 100

    # Float rate: use Decimal to eliminate binary-float drift, then floor.
    rate = Decimal(str(rate_pct))
    raw = (Decimal(base) * rate) / Decimal(100)
    floored = raw.to_integral_value(rounding=ROUND_FLOOR)
    return int(floored)


def format_cents(value: int) -> str:
    """Format integer cents as a dollar string, e.g. ``123450 -> '$1,234.50'``.

    Deterministic. Negative values are formatted with a leading minus sign
    (``-123450 -> '-$1,234.50'``).

    Raises:
        CentsError: if ``value`` is not an int (bool rejected).
    """
    if isinstance(value, bool):
        raise CentsError(f"value must be an int, got bool {value!r}")
    if not isinstance(value, int):
        raise CentsError(
            f"value must be an int, got {type(value).__name__} {value!r}"
        )

    sign = "-" if value < 0 else ""
    magnitude = abs(value)
    dollars, cents = divmod(magnitude, 100)
    return f"{sign}${dollars:,}.{cents:02d}"


@dataclass(frozen=True)
class Split:
    """lp/gp split.

    ``__post_init__`` raises :class:`CentsError` unless both fields are ints
    in ``[0, 100]`` summing to ``100``. Default ``Split(80, 20)``.
    """

    lp_pct: int = 80
    gp_pct: int = 20

    def __post_init__(self) -> None:
        for name, val in (("lp_pct", self.lp_pct), ("gp_pct", self.gp_pct)):
            if isinstance(val, bool) or not isinstance(val, int):
                raise CentsError(
                    f"{name} must be an int in [0, 100], got "
                    f"{type(val).__name__} {val!r}"
                )
            if not (0 <= val <= 100):
                raise CentsError(f"{name} must be in [0, 100], got {val!r}")
        if self.lp_pct + self.gp_pct != 100:
            raise CentsError(
                f"lp_pct + gp_pct must equal 100, got "
                f"{self.lp_pct} + {self.gp_pct} = {self.lp_pct + self.gp_pct}"
            )

    def apply(self, amount_cents: int) -> tuple[int, int]:
        """Return ``(lp, gp)`` for ``amount_cents``.

        ``lp = amount * lp_pct // 100`` and ``gp = amount - lp`` so that
        ``lp + gp == amount`` exactly — the remainder cent goes to GP.

        Raises:
            CentsError: if ``amount_cents`` is not a valid non-negative int.
        """
        amount = validate_cents(amount_cents, field="amount_cents")
        lp = (amount * self.lp_pct) // 100
        gp = amount - lp
        return (lp, gp)
