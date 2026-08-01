"""End-to-end tests for rwa_yield_calc through the public facade.

Run with:  pytest -q
"""

import importlib
import pkgutil

import pytest

import rwa_yield_calc
from rwa_yield_calc import RwaYield, RwaInputs


# --------------------------------------------------------------------------- #
# Import-all: every submodule imports clean (catches bare-import / cycle bugs) #
# --------------------------------------------------------------------------- #
def test_import_all_submodules():
    pkg = rwa_yield_calc
    found = []
    for mod in pkgutil.iter_modules(pkg.__path__):
        full = f"{pkg.__name__}.{mod.name}"
        importlib.import_module(full)
        found.append(mod.name)
    # money, models, calculator, summary, facade all present
    for expected in ("money", "models", "calculator", "summary", "facade"):
        assert expected in found, f"missing submodule {expected}"


# --------------------------------------------------------------------------- #
# Worked example: $10,000 @ 8%/yr, quarterly, 12 months, 1% mgmt fee          #
# --------------------------------------------------------------------------- #
def test_worked_example_quarterly_with_fee():
    out = RwaYield(
        {
            "principal_invested": 10000,
            "annual_yield_pct": 8.0,
            "distribution_frequency": "quarterly",
            "term_months": 12,
            "management_fee_pct": 1.0,
        }
    ).compute()

    assert out["distributions_per_year"] == 4
    assert out["total_distributions"] == 4
    # 1,000,000c * 0.02 = 20,000c = $200.00 per quarter
    assert out["per_distribution_cents"] == 20000
    assert out["per_distribution"] == 200.00
    # 4 * 20,000 = 80,000c = $800.00 gross
    assert out["gross_total_cents"] == 80000
    assert out["gross_total"] == 800.00
    # 1% of 80,000c = 800c = $8.00 fee
    assert out["management_fee_total_cents"] == 800
    assert out["management_fee_total"] == 8.00
    # net = 80,000 - 800 = 79,200c = $792.00
    assert out["net_total_cents"] == 79200
    assert out["net_total"] == 792.00
    assert out["gross_yield_pct"] == 8.0
    assert out["net_yield_pct"] == 7.92
    # 12-month term -> effective APY equals net yield
    assert out["effective_apy_pct"] == 7.92
    assert "$200.00 per distribution" in out["summary"]
    assert "annualized return of 7.92%" in out["summary"]
    assert "not investment advice" in out["summary"]


# --------------------------------------------------------------------------- #
# Worked example: monthly, no fee, 24-month term                              #
# --------------------------------------------------------------------------- #
def test_worked_example_monthly_no_fee_two_years():
    out = RwaYield(
        {
            "principal_invested": 50000,
            "annual_yield_pct": 6.0,
            "distribution_frequency": "monthly",
            "term_months": 24,
        }
    ).compute()

    assert out["management_fee_pct"] == 0.0
    assert out["distributions_per_year"] == 12
    assert out["total_distributions"] == 24
    # 5,000,000c * (0.06/12) = 5,000,000 * 0.005 = 25,000c = $250.00/mo
    assert out["per_distribution_cents"] == 25000
    assert out["per_distribution"] == 250.00
    # 24 * 25,000 = 600,000c = $6,000.00
    assert out["gross_total_cents"] == 600000
    assert out["gross_total"] == 6000.00
    assert out["management_fee_total_cents"] == 0
    assert out["net_total_cents"] == 600000
    # gross yield over 2 yr = 600,000/5,000,000 = 12%
    assert out["gross_yield_pct"] == 12.0
    assert out["net_yield_pct"] == 12.0
    # effective APY annualizes: 12% over 24mo -> 6%/yr
    assert out["effective_apy_pct"] == 6.0
    assert "no management fee" in out["summary"]


# --------------------------------------------------------------------------- #
# Annual frequency, single distribution                                       #
# --------------------------------------------------------------------------- #
def test_annual_single_distribution():
    out = RwaYield(
        {
            "principal_invested": 1000,
            "annual_yield_pct": 5.0,
            "distribution_frequency": "annual",
            "term_months": 12,
        }
    ).compute()
    assert out["total_distributions"] == 1
    # 100,000c * 0.05 = 5,000c = $50.00
    assert out["per_distribution_cents"] == 5000
    assert out["gross_total_cents"] == 5000
    assert out["net_total_cents"] == 5000
    assert out["effective_apy_pct"] == 5.0
    assert "1 distribution " in out["summary"]


# --------------------------------------------------------------------------- #
# Integer-cents safety: cents fields sum/reconcile exactly                     #
# --------------------------------------------------------------------------- #
def test_cents_reconcile_exactly():
    out = RwaYield(
        {
            "principal_invested": 3333.33,
            "annual_yield_pct": 7.3,
            "distribution_frequency": "quarterly",
            "term_months": 18,
            "management_fee_pct": 2.5,
        }
    ).compute()
    # gross = per_dist * n ; net = gross - fee ; all ints
    assert isinstance(out["per_distribution_cents"], int)
    assert isinstance(out["gross_total_cents"], int)
    assert isinstance(out["net_total_cents"], int)
    assert (
        out["gross_total_cents"]
        == out["per_distribution_cents"] * out["total_distributions"]
    )
    assert (
        out["net_total_cents"]
        == out["gross_total_cents"] - out["management_fee_total_cents"]
    )


# --------------------------------------------------------------------------- #
# Term truncates to whole distribution periods                                #
# --------------------------------------------------------------------------- #
def test_partial_period_truncates():
    # 14 months quarterly -> 4 whole quarters (12mo), last 2mo dropped
    out = RwaYield(
        {
            "principal_invested": 10000,
            "annual_yield_pct": 8.0,
            "distribution_frequency": "quarterly",
            "term_months": 14,
        }
    ).compute()
    assert out["total_distributions"] == 4


# --------------------------------------------------------------------------- #
# Facade also accepts a prebuilt RwaInputs                                     #
# --------------------------------------------------------------------------- #
def test_accepts_rwainputs_instance():
    inp = RwaInputs(
        principal_invested=10000,
        annual_yield_pct=8.0,
        distribution_frequency="quarterly",
        term_months=12,
        management_fee_pct=1.0,
    )
    out = RwaYield(inp).compute()
    assert out["net_total_cents"] == 79200


# --------------------------------------------------------------------------- #
# Fail-loud validation (Hard Rule 2): bad inputs raise, never silently pass    #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "bad",
    [
        {"principal_invested": 0, "annual_yield_pct": 8.0,
         "distribution_frequency": "monthly", "term_months": 12},
        {"principal_invested": -100, "annual_yield_pct": 8.0,
         "distribution_frequency": "monthly", "term_months": 12},
        {"principal_invested": 1000, "annual_yield_pct": -1,
         "distribution_frequency": "monthly", "term_months": 12},
        {"principal_invested": 1000, "annual_yield_pct": 8.0,
         "distribution_frequency": "weekly", "term_months": 12},
        {"principal_invested": 1000, "annual_yield_pct": 8.0,
         "distribution_frequency": "monthly", "term_months": 0},
        {"principal_invested": 1000, "annual_yield_pct": 8.0,
         "distribution_frequency": "quarterly", "term_months": 2},
        {"principal_invested": 1000, "annual_yield_pct": 8.0,
         "distribution_frequency": "monthly", "term_months": 12,
         "management_fee_pct": 100},
        {"principal_invested": 1000, "annual_yield_pct": 8.0,
         "distribution_frequency": "monthly", "term_months": 12,
         "management_fee_pct": -5},
    ],
)
def test_invalid_inputs_raise(bad):
    with pytest.raises((ValueError, TypeError)):
        RwaYield(bad).compute()


@pytest.mark.parametrize(
    "bad",
    [
        {"principal_invested": float("nan"), "annual_yield_pct": 8.0,
         "distribution_frequency": "monthly", "term_months": 12},
        {"principal_invested": float("inf"), "annual_yield_pct": 8.0,
         "distribution_frequency": "monthly", "term_months": 12},
        {"principal_invested": 1000, "annual_yield_pct": float("nan"),
         "distribution_frequency": "monthly", "term_months": 12},
        {"principal_invested": 1000, "annual_yield_pct": float("inf"),
         "distribution_frequency": "monthly", "term_months": 12},
        {"principal_invested": 1000, "annual_yield_pct": 8.0,
         "distribution_frequency": "monthly", "term_months": 12,
         "management_fee_pct": float("inf")},
    ],
)
def test_non_finite_inputs_raise(bad):
    # Fail-loud at the validation boundary, not deep in decimal arithmetic.
    with pytest.raises(ValueError):
        RwaYield(bad).compute()


def test_sub_cent_principal_raises():
    # Positive but below $0.01: rounds to 0 cents -> must fail loud, not
    # divide by zero deep in the yield-percent math.
    with pytest.raises(ValueError):
        RwaYield(
            {
                "principal_invested": 0.004,
                "annual_yield_pct": 8.0,
                "distribution_frequency": "monthly",
                "term_months": 12,
            }
        ).compute()


def test_unknown_key_raises():
    with pytest.raises(ValueError):
        RwaYield(
            {
                "principal_invested": 1000,
                "annual_yield_pct": 8.0,
                "distribution_frequency": "monthly",
                "term_months": 12,
                "bogus_key": 1,
            }
        ).compute()


def test_wrong_input_type_raises():
    with pytest.raises(TypeError):
        RwaYield(["not", "a", "mapping"]).compute()


def test_term_months_must_be_int():
    with pytest.raises(TypeError):
        RwaYield(
            {
                "principal_invested": 1000,
                "annual_yield_pct": 8.0,
                "distribution_frequency": "monthly",
                "term_months": 12.5,
            }
        ).compute()
