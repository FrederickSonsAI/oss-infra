"""MarginCalc facade. Owning module for the public entrypoint.

Usage:
    MarginCalc(cost).from_price(price)        -> dict
    MarginCalc(cost).from_margin(margin_pct)  -> dict
    MarginCalc(cost).from_markup(markup_pct)  -> dict

Each accepts an optional fixed_costs to also get breakeven_units. All dollar
inputs accept int/float/str/Decimal and are converted to int cents internally.
The returned dict reports money fields as int cents and adds *_dollars string
conveniences.

Imports: profit_margin.core, profit_margin.money, profit_margin.errors
(all package-qualified, never bare — including inside methods).
"""
from profit_margin.core import (
    solve,
    price_from_margin,
    price_from_markup,
    normalize_fixed_costs,
)
from profit_margin.money import to_cents, format_dollars


class MarginCalc:
    """A cost-anchored margin/markup calculator (integer-cents-safe)."""

    def __init__(self, cost):
        self.cost_cents = to_cents(cost)

    def _finish(self, price_cents, fixed_costs):
        """Run the solver and decorate the result with dollar strings."""
        # Package-qualified imports live at module top; nothing bare here.
        fixed_cents = normalize_fixed_costs(fixed_costs)
        result = solve(self.cost_cents, price_cents, fixed_cents)
        result["cost_dollars"] = format_dollars(result["cost"])
        result["price_dollars"] = format_dollars(result["price"])
        result["profit_dollars"] = format_dollars(result["profit"])
        return result

    def from_price(self, price, fixed_costs=None):
        """Solve everything from a known sell price."""
        price_cents = to_cents(price)
        return self._finish(price_cents, fixed_costs)

    def from_margin(self, target_margin_pct, fixed_costs=None):
        """Solve everything from a target gross-margin percent."""
        price_cents = price_from_margin(self.cost_cents, target_margin_pct)
        return self._finish(price_cents, fixed_costs)

    def from_markup(self, markup_pct, fixed_costs=None):
        """Solve everything from a markup-on-cost percent."""
        price_cents = price_from_markup(self.cost_cents, markup_pct)
        return self._finish(price_cents, fixed_costs)
