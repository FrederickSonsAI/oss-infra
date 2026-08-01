"""Integer-cents-safe money primitives.

Owning module for all dollars<->cents conversion and cent-rounding. No other
module in the package performs raw float->cents arithmetic; they call here.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def to_cents(dollars) -> int:
    """Convert a dollar amount (int/float/str/Decimal) to integer cents.

    Uses Decimal with ROUND_HALF_UP so 0.005 -> 1 cent, avoiding binary-float
    drift. Fails loud on non-numeric input (Hard Rule 2).
    """
    try:
        d = Decimal(str(dollars))
    except Exception as exc:  # noqa: BLE001 - re-raise loud
        raise ValueError(f"to_cents: not a numeric dollar amount: {dollars!r}") from exc
    cents = (d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(cents)


def to_dollars(cents: int) -> float:
    """Convert integer cents back to a float dollar amount (2 dp)."""
    if not isinstance(cents, int):
        raise TypeError(f"to_dollars: expected int cents, got {type(cents).__name__}")
    return round(cents / 100, 2)


def cents_str(cents: int) -> str:
    """Format integer cents as a fixed 2-dp dollar string (no symbol)."""
    if not isinstance(cents, int):
        raise TypeError(f"cents_str: expected int cents, got {type(cents).__name__}")
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return f"{sign}{whole}.{frac:02d}"


def split_evenly(total_cents: int, parts: int) -> list[int]:
    """Split total_cents into `parts` integer-cent shares that sum exactly.

    Remainder cents are distributed one-each to the earliest shares so no cent
    is lost or invented. Used for per-distribution amounts.
    """
    if not isinstance(total_cents, int):
        raise TypeError("split_evenly: total_cents must be int")
    if parts <= 0:
        raise ValueError(f"split_evenly: parts must be positive, got {parts}")
    base, rem = divmod(total_cents, parts)
    shares = [base + (1 if i < rem else 0) for i in range(parts)]
    assert sum(shares) == total_cents  # invariant: cents conserved
    return shares
