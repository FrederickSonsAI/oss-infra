"""Integer-cents money primitives. Owning module for cents <-> dollars.

Money is represented as an int number of cents throughout the package. This
avoids binary float rounding error on currency. Dollar-string formatting and
parsing happen only at the edges (here).

Imports: profit_margin.errors (package-qualified, never bare).
"""
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

from profit_margin.errors import InvalidInputError

_CENTS = Decimal("0.01")


def to_cents(value):
    """Convert a dollar amount (int/float/str/Decimal) to an int number of cents.

    Uses Decimal with banker-safe ROUND_HALF_UP at the cent. Rejects negatives
    and non-finite / unparseable inputs loudly (Hard Rule 2: fail loud).
    """
    if isinstance(value, bool):
        # bool is an int subclass; never a valid money amount.
        raise InvalidInputError(f"money amount cannot be a bool: {value!r}")
    try:
        if isinstance(value, float):
            # Route through str so 0.1 + 0.2 style artifacts don't leak in.
            dec = Decimal(str(value))
        else:
            dec = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as e:
        raise InvalidInputError(f"not a valid money amount: {value!r} ({e})")
    if not dec.is_finite():
        raise InvalidInputError(f"money amount must be finite: {value!r}")
    if dec < 0:
        raise InvalidInputError(f"money amount must be >= 0: {value!r}")
    cents = (dec / Decimal(1)).quantize(_CENTS, rounding=ROUND_HALF_UP)
    return int((cents * 100).to_integral_value(rounding=ROUND_HALF_UP))


def from_cents(cents):
    """Convert an int number of cents to a Decimal dollar amount (2 places)."""
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise InvalidInputError(f"cents must be an int: {cents!r}")
    return (Decimal(cents) / Decimal(100)).quantize(_CENTS)


def format_dollars(cents):
    """Format an int number of cents as a plain dollar string, e.g. '12.50'."""
    return f"{from_cents(cents):.2f}"
