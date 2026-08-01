"""End-to-end facade tests for rwa_waterfall.

Every behavioral-spec statement is asserted here with concrete expected
values, plus the fail-loud (raises) cases. Run with:

    pytest -q
"""

from __future__ import annotations

import os
import sys

# The package uses relative intra-package imports, so it must be imported as a
# package (``rwa_waterfall``). Put the PARENT of the package dir on sys.path so
# ``from rwa_waterfall... import ...`` resolves no matter which cwd pytest runs
# from.
_PKG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PARENT_DIR = os.path.dirname(_PKG_DIR)
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)

import pytest

from rwa_waterfall.waterfall import Waterfall
from rwa_waterfall.money import CentsError
from rwa_waterfall.tiers import Tier, TierError


# --- 1. empty waterfall ----------------------------------------------------
def test_empty_waterfall_passes_through():
    res = Waterfall([]).distribute(100000)
    assert res["remainder"] == 100000
    assert res["allocations"] == []
    assert sum(a["amount"] for a in res["allocations"]) + res["remainder"] == 100000


# --- 2. return_of_capital under funds --------------------------------------
def test_return_of_capital_under_funds():
    res = Waterfall([{"name": "RoC", "type": "return_of_capital", "cap": 60000}]).distribute(100000)
    assert res["allocations"][0]["amount"] == 60000
    assert res["allocations"][0]["split"] is None
    assert res["remainder"] == 40000


# --- 3. return_of_capital clamped to funds ---------------------------------
def test_return_of_capital_clamped():
    res = Waterfall([{"name": "RoC", "type": "return_of_capital", "cap": 150000}]).distribute(100000)
    assert res["allocations"][0]["amount"] == 100000
    assert res["remainder"] == 0


# --- 4. pref is pct of original pool ---------------------------------------
def test_pref_pct_of_original_pool():
    res = Waterfall([{"name": "Pref", "type": "pref", "rate_pct": 8}]).distribute(100000)
    assert res["allocations"][0]["amount"] == 8000
    assert res["remainder"] == 92000


# --- 5. pref hurdle caps the pref ------------------------------------------
def test_pref_hurdle_caps():
    res = Waterfall([{"name": "Pref", "type": "pref", "rate_pct": 8, "hurdle": 5000}]).distribute(100000)
    assert res["allocations"][0]["amount"] == 5000
    assert res["remainder"] == 95000


# --- 6. carry splits lp/gp -------------------------------------------------
def test_carry_split():
    res = Waterfall(
        [{"name": "Carry", "type": "carry", "rate_pct": 20}], lp_split=80, gp_split=20
    ).distribute(100000)
    assert res["allocations"][0]["amount"] == 20000
    assert res["allocations"][0]["split"] == {"lp": 16000, "gp": 4000}
    assert res["remainder"] == 80000


# --- 7. pro_rata takes the rest and splits ---------------------------------
def test_pro_rata_split():
    res = Waterfall(
        [{"name": "Split", "type": "pro_rata"}], lp_split=70, gp_split=30
    ).distribute(100000)
    assert res["allocations"][0]["amount"] == 100000
    assert res["allocations"][0]["split"] == {"lp": 70000, "gp": 30000}
    assert res["remainder"] == 0


# --- 8. three-tier cascade with clamping -----------------------------------
def test_three_tier_cascade():
    tiers = [
        {"name": "RoC", "type": "return_of_capital", "cap": 70000},
        {"name": "Pref", "type": "pref", "rate_pct": 8},
        {"name": "PR", "type": "pro_rata"},
    ]
    res = Waterfall(tiers).distribute(75000)
    amounts = [a["amount"] for a in res["allocations"]]
    assert amounts[0] == 70000          # RoC
    assert amounts[1] == 5000           # Pref: 8% of 75000 = 6000, clamped to 5000 remaining
    assert amounts[2] == 0              # pro_rata: nothing left
    assert res["remainder"] == 0
    assert sum(amounts) == 75000


# --- 9. integer-exact invariant over many inputs ---------------------------
def test_integer_exact_invariant():
    tiers = [
        {"name": "RoC", "type": "return_of_capital", "cap": 30000},
        {"name": "Pref", "type": "pref", "rate_pct": 7, "hurdle": 9000},
        {"name": "Carry", "type": "carry", "rate_pct": 15, "cap": 12345},
        {"name": "PR", "type": "pro_rata"},
    ]
    wf = Waterfall(tiers, lp_split=65, gp_split=35)
    for amount in [0, 1, 99, 12345, 50000, 100000, 999999, 1, 7, 333333]:
        res = wf.distribute(amount)
        assert sum(a["amount"] for a in res["allocations"]) + res["remainder"] == amount


# --- 10. odd remainder cent to GP, no cent lost ----------------------------
def test_odd_cent_goes_to_gp():
    res = Waterfall(
        [{"name": "PR", "type": "pro_rata"}], lp_split=50, gp_split=50
    ).distribute(99)
    split = res["allocations"][0]["split"]
    assert split == {"lp": 49, "gp": 50}
    assert split["lp"] + split["gp"] == 99


# --- 11. deterministic ------------------------------------------------------
def test_deterministic():
    wf = Waterfall(
        [
            {"name": "RoC", "type": "return_of_capital", "cap": 40000},
            {"name": "Carry", "type": "carry", "rate_pct": 20},
            {"name": "PR", "type": "pro_rata"},
        ]
    )
    assert wf.distribute(100000) == wf.distribute(100000)


# --- 12. negative amount rejected ------------------------------------------
def test_negative_amount_raises():
    with pytest.raises(CentsError):
        Waterfall([]).distribute(-1)


# --- 13. bool amount rejected ----------------------------------------------
def test_bool_amount_raises():
    with pytest.raises(CentsError):
        Waterfall([]).distribute(True)


# --- 14. bogus tier type rejected at construction --------------------------
def test_bogus_tier_type_raises():
    with pytest.raises(TierError):
        Waterfall([{"name": "X", "type": "bogus"}])


# --- 15. split is None iff type in {pref, return_of_capital} ----------------
def test_split_presence_by_type():
    tiers = [
        {"name": "RoC", "type": "return_of_capital", "cap": 10000},
        {"name": "Pref", "type": "pref", "rate_pct": 5},
        {"name": "Carry", "type": "carry", "rate_pct": 20},
        {"name": "PR", "type": "pro_rata"},
    ]
    res = Waterfall(tiers).distribute(100000)
    for alloc in res["allocations"]:
        if alloc["type"] in {"pref", "return_of_capital"}:
            assert alloc["split"] is None
        else:
            assert alloc["type"] in {"carry", "pro_rata"}
            assert isinstance(alloc["split"], dict)
            assert set(alloc["split"]) == {"lp", "gp"}


# --- 16. split must sum to 100 ---------------------------------------------
def test_split_must_sum_to_100():
    with pytest.raises(CentsError):
        Waterfall([], lp_split=80, gp_split=30)


# --- 17. summary is plain-English, has dollar values, no raw type tokens ----
def test_summary_plain_english():
    res = Waterfall(
        [{"name": "RoC", "type": "return_of_capital", "cap": 70000}]
    ).distribute(100000)
    summary = res["summary"]
    assert isinstance(summary, str) and summary
    assert "$700.00" in summary           # cap amount rendered as dollars
    assert "Remainder" in summary
    assert "pro_rata" not in summary
    assert "return_of_capital" not in summary
    # one line per tier + header + remainder line
    assert summary.count("\n") >= 2


def test_summary_no_raw_tokens_pro_rata():
    res = Waterfall(
        [{"name": "PR", "type": "pro_rata"}], lp_split=70, gp_split=30
    ).distribute(100000)
    assert "pro_rata" not in res["summary"]
    assert "carry" not in res["summary"].lower() or "Carried" in res["summary"]


# --- 18. carry capped below the pct claim ----------------------------------
def test_carry_capped():
    res = Waterfall(
        [{"name": "C", "type": "carry", "rate_pct": 50, "cap": 10000}]
    ).distribute(100000)
    assert res["allocations"][0]["amount"] == 10000


# --- 19. pro_rata cap bounds the sweep (was silently ignored) --------------
# Auditor's CONTRACT-correct value: a capped sweep tier takes only `cap`,
# leaving the rest as remainder, instead of over-distributing the whole pool.
def test_pro_rata_cap_bounds_sweep():
    res = Waterfall(
        [{"name": "PR", "type": "pro_rata", "cap": 5000}]
    ).distribute(100000)
    assert res["allocations"][0]["amount"] == 5000
    assert res["remainder"] == 95000
    # cap >= remaining: sweep still takes only what's left, no over-claim.
    res2 = Waterfall(
        [{"name": "PR", "type": "pro_rata", "cap": 999999}]
    ).distribute(100000)
    assert res2["allocations"][0]["amount"] == 100000
    assert res2["remainder"] == 0


# --- 20. pref cap bounds the claim (was silently ignored) ------------------
# Auditor's CONTRACT-correct value: pref 50% of 100000 = 50000, but cap 3000
# binds, so amount == 3000.
def test_pref_cap_bounds_claim():
    res = Waterfall(
        [{"name": "P", "type": "pref", "rate_pct": 50, "cap": 3000}]
    ).distribute(100000)
    assert res["allocations"][0]["amount"] == 3000
    assert res["remainder"] == 97000


# --- 21. pref bounded by the TIGHTER of hurdle and cap ---------------------
def test_pref_hurdle_and_cap_tighter_binds():
    # 8% of 100000 = 8000; hurdle 6000, cap 4000 -> cap (4000) binds.
    res = Waterfall(
        [{"name": "P", "type": "pref", "rate_pct": 8, "hurdle": 6000, "cap": 4000}]
    ).distribute(100000)
    assert res["allocations"][0]["amount"] == 4000
    # hurdle tighter than cap -> hurdle binds.
    res2 = Waterfall(
        [{"name": "P", "type": "pref", "rate_pct": 8, "hurdle": 3000, "cap": 7000}]
    ).distribute(100000)
    assert res2["allocations"][0]["amount"] == 3000


# --- 22. hurdle on carry is rejected (was silently swallowed) --------------
# Auditor: silently dropping a user-supplied ceiling violates Hard Rule 2.
# carry honors only `cap`, so a `hurdle` on carry must fail loud at parse time.
def test_carry_hurdle_rejected():
    with pytest.raises(TierError):
        Waterfall([{"name": "C", "type": "carry", "rate_pct": 50, "hurdle": 1000}])


# --- 23. hurdle rejected on every non-pref type ----------------------------
def test_hurdle_rejected_on_non_pref_types():
    with pytest.raises(TierError):
        Waterfall([{"name": "PR", "type": "pro_rata", "hurdle": 1000}])
    with pytest.raises(TierError):
        Waterfall(
            [{"name": "RoC", "type": "return_of_capital", "cap": 1, "hurdle": 1000}]
        )


# --- 24. rate_pct above 100 is rejected (fat-finger guard) -----------------
def test_rate_pct_over_100_rejected():
    with pytest.raises(TierError):
        Waterfall([{"name": "P", "type": "pref", "rate_pct": 150}])
    with pytest.raises(TierError):
        Waterfall([{"name": "C", "type": "carry", "rate_pct": 2000}])
    # boundary: exactly 100 is allowed.
    res = Waterfall([{"name": "P", "type": "pref", "rate_pct": 100}]).distribute(100000)
    assert res["allocations"][0]["amount"] == 100000


# --- 25. non-finite rate_pct rejected (NaN / Inf) --------------------------
def test_rate_pct_nan_inf_rejected():
    with pytest.raises(TierError):
        Waterfall([{"name": "P", "type": "pref", "rate_pct": float("nan")}])
    with pytest.raises(TierError):
        Waterfall([{"name": "P", "type": "pref", "rate_pct": float("inf")}])


# --- 26. negative cap / hurdle / float cap rejected ------------------------
def test_negative_and_float_ceilings_rejected():
    with pytest.raises(TierError):
        Waterfall([{"name": "PR", "type": "pro_rata", "cap": -1}])
    with pytest.raises(TierError):
        Waterfall([{"name": "P", "type": "pref", "rate_pct": 8, "hurdle": -1}])
    with pytest.raises(TierError):
        Waterfall([{"name": "PR", "type": "pro_rata", "cap": 5000.0}])


# --- 27. disclaimer present on dict, result, and summary -------------------
def test_disclaimer_present_and_not_advice():
    from rwa_waterfall.engine import DISCLAIMER

    res = Waterfall([{"name": "PR", "type": "pro_rata"}]).distribute(100000)
    assert res["disclaimer"] == DISCLAIMER
    # Regulated-domain language is present.
    low = res["disclaimer"].lower()
    assert "not legal" in low
    assert "advice" in low
    assert "consult" in low
    assert "estimate" in low or "illustrative" in low
    # Disclaimer is also folded into the human summary.
    assert DISCLAIMER in res["summary"]
    # Scope limitation is stated (simplified single-period model).
    assert "simplified" in low and "single-period" in low


# --- 28. disclaimer leaks no raw type tokens into the summary --------------
def test_disclaimer_no_raw_type_tokens():
    res = Waterfall([{"name": "PR", "type": "pro_rata"}]).distribute(100000)
    assert "pro_rata" not in res["summary"]
    assert "return_of_capital" not in res["summary"]


# --- 29. capped sweep keeps the sum invariant ------------------------------
def test_capped_sweep_sum_invariant():
    res = Waterfall(
        [
            {"name": "RoC", "type": "return_of_capital", "cap": 30000},
            {"name": "PR", "type": "pro_rata", "cap": 40000},
        ]
    ).distribute(100000)
    amounts = [a["amount"] for a in res["allocations"]]
    assert amounts == [30000, 40000]
    assert res["remainder"] == 30000
    assert sum(amounts) + res["remainder"] == 100000


# --- 30. summary separator is the contract's em-dash form ------------------
# Pins CONTRACT.md:155: carry/pro_rata lines append " — LP $.., GP $..".
# Guards against a regression to the parenthesized "(LP .., GP ..)" form.
def test_summary_split_separator_is_em_dash():
    res = Waterfall(
        [{"name": "C", "type": "carry", "rate_pct": 50}],
        lp_split=80,
        gp_split=20,
    ).distribute(100000)
    summary = res["summary"]
    # Exact contract-specified rendering of the carry split line.
    assert " — LP $400.00, GP $100.00" in summary
    # The old parenthesized form must NOT appear.
    assert "(LP $400.00, GP $100.00)" not in summary


# --- 31. directly-built malformed Tier fails loud with TierError -----------
# A Tier constructed directly bypasses parse_tier; Waterfall.__init__ must
# re-validate it and raise the same TierError the mapping path raises, not a
# CentsError or bare ValueError deep in the engine.
def test_direct_malformed_tier_raises_tier_error():
    # Unknown type.
    with pytest.raises(TierError):
        Waterfall([Tier(name="X", type="bogus")])
    # pref with no rate_pct (required field missing).
    with pytest.raises(TierError):
        Waterfall([Tier(name="P", type="pref", rate_pct=None)])
    # return_of_capital with no cap (required field missing).
    with pytest.raises(TierError):
        Waterfall([Tier(name="R", type="return_of_capital", cap=None)])
    # Malformed cap on a directly-built Tier (negative cents).
    with pytest.raises(TierError):
        Waterfall([Tier(name="R", type="return_of_capital", cap=-1)])


# --- 32. a valid directly-built Tier still passes through and works ---------
def test_direct_valid_tier_passes_through():
    res = Waterfall(
        [Tier(name="RoC", type="return_of_capital", cap=60000)]
    ).distribute(100000)
    assert res["allocations"][0]["amount"] == 60000
    assert res["allocations"][0]["split"] is None
    assert res["remainder"] == 40000
