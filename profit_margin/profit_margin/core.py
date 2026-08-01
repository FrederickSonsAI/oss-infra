"""Pure margin/markup math on integer cents. Owning module for the solver.

Definitions (industry-standard):
  profit      = price - cost
  margin_pct  = profit / price * 100   (gross margin, on the SELL price)
  markup_pct  = profit / cost  * 100   (markup, on the COST)

Solve direction:
  from price  -> profit, margin_pct, markup_pct
  from margin -> price = cost / (1 - margin/100)   (margin in [0,100))
  from markup -> price = cost * (1 + markup/100)    (markup >= -100, > -100)

All money is int cents. Percentages are Decimal for exactness, rounded to
4 decimal places at the boundary so callers get stable, comparable numbers.

Imports: profit_margin.errors, profit_margin.money (package-qualified).
"""
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from math import ceil

from profit_margin.errors import InvalidInputError, UnsolvableError
from profit_margin.money import to_cents

_PCT_Q = Decimal("0.0001")
_HUNDRED = Decimal(100)


def _pct(value, name):
    """Coerce a percentage input to Decimal, failing loud on junk."""
    if isinstance(value, bool):
        raise InvalidInputError(f"{name} cannot be a bool: {value!r}")
    try:
        dec = Decimal(str(value)) if isinstance(value, float) else Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as e:
        raise InvalidInputError(f"{name} is not a valid number: {value!r} ({e})")
    if not dec.is_finite():
        raise InvalidInputError(f"{name} must be finite: {value!r}")
    return dec


def _round_pct(dec):
    """Round a Decimal percentage to 4 places, returned as float for the dict."""
    return float(dec.quantize(_PCT_Q, rounding=ROUND_HALF_UP))


def _round_cents(dec):
    """Round a Decimal cents value to a whole int cent (HALF_UP)."""
    return int(dec.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def price_from_margin(cost_cents, margin_pct):
    """Return price in cents given cost (cents) and a target margin percent.

    margin must be in [0, 100); 100 implies infinite price, >100 is impossible.
    """
    m = _pct(margin_pct, "target_margin_pct")
    if m < 0:
        raise InvalidInputError(f"target_margin_pct must be >= 0: {margin_pct!r}")
    if m >= _HUNDRED:
        raise UnsolvableError(
            f"target_margin_pct must be < 100 (got {margin_pct!r}); "
            "a margin of 100% or more implies an infinite price"
        )
    price = Decimal(cost_cents) / (Decimal(1) - m / _HUNDRED)
    return _round_cents(price)


def price_from_markup(cost_cents, markup_pct):
    """Return price in cents given cost (cents) and a markup percent.

    markup must be > -100 (a -100% markup means selling for zero; below that
    is a negative price, which is impossible).
    """
    k = _pct(markup_pct, "markup_pct")
    if k <= -_HUNDRED:
        raise UnsolvableError(
            f"markup_pct must be > -100 (got {markup_pct!r}); "
            "a markup of -100% or less implies a zero/negative price"
        )
    price = Decimal(cost_cents) * (Decimal(1) + k / _HUNDRED)
    return _round_cents(price)


def solve(cost_cents, price_cents, fixed_cost_cents=None):
    """Compute the full result dict from cost (cents) and price (cents).

    Returns price/cost/profit as int cents, margin_pct/markup_pct as floats,
    and breakeven_units (int) when fixed_cost_cents is provided.
    """
    if price_cents < 0:
        raise InvalidInputError(f"price cannot be negative: {price_cents}")
    profit_cents = price_cents - cost_cents

    if price_cents == 0:
        margin = Decimal(0)
    else:
        margin = Decimal(profit_cents) / Decimal(price_cents) * _HUNDRED

    if cost_cents == 0:
        # Infinite markup is not representable; surface it loudly rather than
        # emitting a fake number.
        if profit_cents == 0:
            markup = Decimal(0)
        else:
            raise UnsolvableError(
                "markup_pct is undefined when cost is 0 and price is non-zero "
                "(division by zero markup base)"
            )
    else:
        markup = Decimal(profit_cents) / Decimal(cost_cents) * _HUNDRED

    result = {
        "cost": cost_cents,
        "price": price_cents,
        "profit": profit_cents,
        "margin_pct": _round_pct(margin),
        "markup_pct": _round_pct(markup),
    }

    if fixed_cost_cents is not None:
        if fixed_cost_cents < 0:
            raise InvalidInputError(
                f"fixed_costs cannot be negative: {fixed_cost_cents}"
            )
        if profit_cents <= 0:
            raise UnsolvableError(
                "breakeven is impossible: per-unit profit is "
                f"{profit_cents} cents (must be > 0 to cover fixed costs)"
            )
        result["breakeven_units"] = ceil(fixed_cost_cents / profit_cents)

    return result


def normalize_fixed_costs(fixed_costs):
    """Convert an optional fixed_costs dollar amount to int cents (or None)."""
    if fixed_costs is None:
        return None
    return to_cents(fixed_costs)
