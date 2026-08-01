"""End-to-end worked-example + fail-loud tests for profit_margin.

Run isolated:
    python -m pytest -q
"""
import importlib
import pkgutil

import pytest

import profit_margin
from profit_margin import (
    MarginCalc,
    InvalidInputError,
    UnsolvableError,
)


# --------------------------------------------------------------------------- #
# Import-all: every submodule imports cleanly (catches bare-import regressions)
# --------------------------------------------------------------------------- #
def test_import_all_submodules():
    names = [m.name for m in pkgutil.iter_modules(profit_margin.__path__)]
    assert {"money", "errors", "core", "facade"} <= set(names)
    for name in names:
        importlib.import_module(f"profit_margin.{name}")


# --------------------------------------------------------------------------- #
# Worked example: cost $60.00, price $100.00
#   profit  = $40.00
#   margin  = 40.00%   (40 / 100)
#   markup  = 66.6667% (40 / 60)
# --------------------------------------------------------------------------- #
def test_from_price_worked_example():
    r = MarginCalc("60.00").from_price("100.00")
    assert r["cost"] == 6000
    assert r["price"] == 10000
    assert r["profit"] == 4000
    assert r["margin_pct"] == 40.0
    assert r["markup_pct"] == 66.6667
    assert r["cost_dollars"] == "60.00"
    assert r["price_dollars"] == "100.00"
    assert r["profit_dollars"] == "40.00"


def test_from_margin_roundtrips_to_price():
    # 40% margin on $60 cost must reconstruct the $100 price exactly.
    r = MarginCalc(60).from_margin(40)
    assert r["price"] == 10000
    assert r["margin_pct"] == 40.0
    assert r["profit"] == 4000


def test_from_markup_roundtrips_to_price():
    # 66.6667% markup on $60 cost -> ~$100 (10000.002c rounds to 10000c).
    r = MarginCalc(60).from_markup("66.6667")
    assert r["price"] == 10000
    assert r["markup_pct"] == 66.6667


def test_breakeven_units():
    # $1000 fixed / $40 unit profit = 25 units exactly.
    r = MarginCalc(60).from_price(100, fixed_costs=1000)
    assert r["profit"] == 4000
    assert r["breakeven_units"] == 25


def test_breakeven_rounds_up():
    # $1010 fixed / $40 profit = 25.25 -> ceil = 26.
    r = MarginCalc(60).from_price(100, fixed_costs=1010)
    assert r["breakeven_units"] == 26


def test_integer_cents_no_float_drift():
    # 0.1 + 0.2 territory: cost $0.10, price $0.30 -> profit exactly 20c.
    r = MarginCalc(0.10).from_price(0.30)
    assert r["cost"] == 10
    assert r["price"] == 30
    assert r["profit"] == 20


def test_no_breakeven_key_when_fixed_costs_absent():
    r = MarginCalc(60).from_price(100)
    assert "breakeven_units" not in r


# --------------------------------------------------------------------------- #
# Fail-loud cases (Hard Rule 2: no silent None / no fabricated numbers)
# --------------------------------------------------------------------------- #
def test_negative_cost_rejected():
    with pytest.raises(InvalidInputError):
        MarginCalc(-5)


def test_garbage_cost_rejected():
    with pytest.raises(InvalidInputError):
        MarginCalc("not-a-number")


def test_bool_cost_rejected():
    with pytest.raises(InvalidInputError):
        MarginCalc(True)


def test_margin_100_or_more_unsolvable():
    with pytest.raises(UnsolvableError):
        MarginCalc(60).from_margin(100)
    with pytest.raises(UnsolvableError):
        MarginCalc(60).from_margin(150)


def test_markup_at_or_below_neg100_unsolvable():
    with pytest.raises(UnsolvableError):
        MarginCalc(60).from_markup(-100)


def test_breakeven_impossible_when_no_profit():
    # price == cost -> zero per-unit profit -> can't ever cover fixed costs.
    with pytest.raises(UnsolvableError):
        MarginCalc(100).from_price(100, fixed_costs=500)


def test_markup_undefined_at_zero_cost_nonzero_price():
    with pytest.raises(UnsolvableError):
        MarginCalc(0).from_price(50)


def test_negative_margin_input_rejected():
    with pytest.raises(InvalidInputError):
        MarginCalc(60).from_margin(-10)
