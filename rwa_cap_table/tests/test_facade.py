"""End-to-end contract proof for rwa_cap_table.

Every test maps to one statement in the behavioral spec. Tests drive the public
entrypoint ``rwa_cap_table.captable.CapTable`` with concrete values and assert
exact results, including fail-loud (``ValueError``) cases. No mocks, no stubs.
"""

import pytest

from rwa_cap_table.captable import CapTable
from rwa_cap_table.models import Holder


# 1. ownership_pct basic
def test_ownership_pct_basic():
    ct = CapTable(1_000_000).load(
        [{"name": "Alice", "tokens": 600_000}, {"name": "Bob", "tokens": 400_000}]
    )
    assert ct.ownership_pct("Alice") == 60.0


# 2. report totals
def test_report_totals():
    ct = CapTable(1_000_000).load(
        [{"name": "Alice", "tokens": 600_000}, {"name": "Bob", "tokens": 400_000}]
    )
    r = ct.report()
    assert r["total_issued"] == 1_000_000
    assert r["unissued"] == 0
    assert r["holder_count"] == 2


# 3. hhi two equal holders
def test_hhi_two_equal():
    ct = CapTable(1_000_000).load(
        [{"name": "A", "tokens": 500_000}, {"name": "B", "tokens": 500_000}]
    )
    assert ct.report()["hhi"] == 0.5


# 4. hhi single holder owning all issued
def test_hhi_single_holder():
    ct = CapTable(1_000_000).add_holder("Solo", 1_000_000)
    assert ct.report()["hhi"] == 1.0


# 5. hhi four equal holders = 1/n
def test_hhi_four_equal():
    ct = CapTable(1_000_000).load(
        [
            {"name": "A", "tokens": 250_000},
            {"name": "B", "tokens": 250_000},
            {"name": "C", "tokens": 250_000},
            {"name": "D", "tokens": 250_000},
        ]
    )
    assert ct.report()["hhi"] == 0.25


# 6. fully diluted vs issued basis
def test_fully_diluted_vs_issued():
    ct = CapTable(1_000_000).add_holder("Alice", 500_000)
    r = ct.report()
    assert r["holders"][0]["fully_diluted_pct"] == 50.0
    assert ct.ownership_pct("Alice") == 100.0
    assert r["unissued"] == 500_000


# 7. transfer rebalances, total issued unchanged
def test_transfer_rebalances():
    ct = CapTable(1_000_000).load(
        [{"name": "Alice", "tokens": 600_000}, {"name": "Bob", "tokens": 400_000}]
    )
    ct.transfer("Alice", "Bob", 100_000)
    assert ct.report()["total_issued"] == 1_000_000
    assert ct.ownership_pct("Alice") == 50.0
    assert ct.ownership_pct("Bob") == 50.0


# 8. transfer insufficient balance raises, balances unchanged
def test_transfer_insufficient_balance():
    ct = CapTable(1_000_000).load(
        [{"name": "Alice", "tokens": 600_000}, {"name": "Bob", "tokens": 400_000}]
    )
    with pytest.raises(ValueError):
        ct.transfer("Alice", "Bob", 700_000)
    assert ct.ownership_pct("Alice") == 60.0
    assert ct.ownership_pct("Bob") == 40.0


# 9. transfer to unknown holder raises
def test_transfer_unknown_dest():
    ct = CapTable(1_000_000).load(
        [{"name": "Alice", "tokens": 600_000}, {"name": "Bob", "tokens": 400_000}]
    )
    with pytest.raises(ValueError):
        ct.transfer("Alice", "Ghost", 1)


# 10. transfer amount validation
def test_transfer_amount_validation():
    ct = CapTable(1_000_000).load(
        [{"name": "Alice", "tokens": 600_000}, {"name": "Bob", "tokens": 400_000}]
    )
    with pytest.raises(ValueError):
        ct.transfer("Alice", "Bob", 0)
    with pytest.raises(ValueError):
        ct.transfer("Alice", "Bob", 1.5)


# 11. duplicate add_holder raises
def test_add_holder_duplicate():
    ct = CapTable(1_000_000).add_holder("Alice", 100)
    with pytest.raises(ValueError):
        ct.add_holder("Alice", 1)


# 12. over-issuance via load raises and leaves table empty
def test_load_over_issuance_atomic():
    ct = CapTable(1_000_000)
    with pytest.raises(ValueError):
        ct.load(
            [{"name": "X", "tokens": 600_000}, {"name": "Y", "tokens": 600_000}]
        )
    assert ct.report()["holder_count"] == 0


# 13. invalid supply at construction
def test_invalid_supply():
    with pytest.raises(ValueError):
        CapTable(0)
    with pytest.raises(ValueError):
        CapTable(-5)


# 14. add_holder token validation: negative, float, bool
def test_add_holder_token_validation():
    with pytest.raises(ValueError):
        CapTable(1_000_000).add_holder("Z", -10)
    with pytest.raises(ValueError):
        CapTable(1_000_000).add_holder("Z", 10.0)
    with pytest.raises(ValueError):
        CapTable(1_000_000).add_holder("Z", True)


# 15. class breakdown ordering and aggregation
def test_class_breakdown():
    ct = CapTable(1_000_000).load(
        [
            {"name": "Alice", "tokens": 300_000, "class": "common"},
            {"name": "Bob", "tokens": 300_000, "class": "common"},
            {"name": "Carol", "tokens": 400_000, "class": "preferred"},
        ]
    )
    assert ct.report()["classes"] == [
        {
            "token_class": "common",
            "tokens": 600_000,
            "holders": 2,
            "ownership_pct": 60.0,
        },
        {
            "token_class": "preferred",
            "tokens": 400_000,
            "holders": 1,
            "ownership_pct": 40.0,
        },
    ]


# 16. report(top=2) returns exactly the two largest, sorted desc
def test_report_top_n():
    ct = CapTable(1_000_000).load(
        [
            {"name": "Alice", "tokens": 500_000},
            {"name": "Bob", "tokens": 300_000},
            {"name": "Carol", "tokens": 200_000},
        ]
    )
    top = ct.report(top=2)["top_holders"]
    assert len(top) == 2
    assert [h["name"] for h in top] == ["Alice", "Bob"]
    assert top[0]["tokens"] >= top[1]["tokens"]


# 17. report(top=0) raises
def test_report_top_zero():
    ct = CapTable(1_000_000).add_holder("Alice", 100)
    with pytest.raises(ValueError):
        ct.report(top=0)


# 18. omitted class defaults to 'common'
def test_default_token_class():
    ct = CapTable(1_000_000).load([{"name": "Alice", "tokens": 100}])
    assert ct.report()["holders"][0]["token_class"] == "common"


# 19. empty cap table report
def test_empty_report():
    r = CapTable(1_000_000).report()
    assert r["holders"] == []
    assert r["classes"] == []
    assert r["top_holders"] == []
    assert r["hhi"] == 0.0
    assert r["total_issued"] == 0
    assert r["unissued"] == 1_000_000


# 20. ownership_pct unknown holder raises
def test_ownership_pct_unknown():
    ct = CapTable(1_000_000).add_holder("Alice", 100)
    with pytest.raises(ValueError):
        ct.ownership_pct("Nobody")


# 21. holder dropped to zero still appears
def test_zero_holder_retained():
    ct = CapTable(1_000_000).load(
        [{"name": "Alice", "tokens": 600_000}, {"name": "Bob", "tokens": 400_000}]
    )
    ct.transfer("Alice", "Bob", 600_000)
    rows = ct.report()["holders"]
    alice = [h for h in rows if h["name"] == "Alice"]
    assert len(alice) == 1
    assert alice[0]["tokens"] == 0
    assert alice[0]["ownership_pct"] == 0.0


# 22. determinism: equal-token holders sort by name ascending
def test_determinism_name_tiebreak():
    ct = CapTable(1_000_000).load(
        [{"name": "Zed", "tokens": 500_000}, {"name": "Anna", "tokens": 500_000}]
    )
    names = [h["name"] for h in ct.report()["holders"]]
    assert names == ["Anna", "Zed"]
    top_names = [h["name"] for h in ct.report(top=2)["top_holders"]]
    assert top_names == ["Anna", "Zed"]


# 23. price_cents preserved as int, never coerced to float
def test_price_cents_int_preserved():
    ct = CapTable(1_000_000).load(
        [{"name": "Alice", "tokens": 100, "price_cents": 250}]
    )
    holder = ct._ledger.get("Alice")
    assert holder.price_cents == 250
    assert type(holder.price_cents) is int


# ---------------------------------------------------------------------------
# Audit-fix regression tests (AUDIT-2026-06-06: rwa_cap_table FIX verdict).
# Independently-derived correct values, not the prior buggy behavior.
# ---------------------------------------------------------------------------


# 24. Documented top-level re-export must succeed (CONTRACT.md lines 22-23).
def test_toplevel_reexport_succeeds():
    import rwa_cap_table

    # The exact documented import the contract promises.
    from rwa_cap_table import CapTable as TopCapTable
    from rwa_cap_table import Holder as TopHolder
    from rwa_cap_table import (
        CapTableReport,
        ClassBreakdown,
        OwnershipRow,
    )

    # Re-exported CapTable is the same object as the deep-path one.
    assert TopCapTable is CapTable
    assert TopHolder is Holder
    for name in (
        "CapTable",
        "Holder",
        "OwnershipRow",
        "ClassBreakdown",
        "CapTableReport",
    ):
        assert name in rwa_cap_table.__all__
    # The dataclasses are importable and usable.
    assert TopCapTable(10).report()["holder_count"] == 0
    _ = (CapTableReport, ClassBreakdown, OwnershipRow)


# 25. add_holder MUST reject float price_cents (integer-cents guarantee).
def test_add_holder_rejects_float_price_cents():
    with pytest.raises(ValueError):
        CapTable(1_000_000).add_holder("A", 10, price_cents=2.5)


# 26. add_holder MUST reject bool price_cents (True==1 must not sneak through).
def test_add_holder_rejects_bool_price_cents():
    with pytest.raises(ValueError):
        CapTable(1_000_000).add_holder("A", 10, price_cents=True)


# 27. add_holder MUST reject non-str token_class.
def test_add_holder_rejects_nonstr_token_class():
    with pytest.raises(ValueError):
        CapTable(1_000_000).add_holder("A", 10, token_class=123)


# 28. add_holder still preserves a valid integer price_cents exactly.
def test_add_holder_preserves_int_price_cents():
    ct = CapTable(1_000_000).add_holder("A", 10, price_cents=250)
    holder = ct._ledger.get("A")
    assert holder.price_cents == 250
    assert type(holder.price_cents) is int


# 29. Empty-string token_class is stored VERBATIM and IDENTICALLY across all
#     three input paths (add_holder, Holder load, dict load). Previously the
#     Holder path coerced '' -> 'common' while the others stored ''.
def test_empty_token_class_uniform_across_paths():
    # add_holder path
    ct1 = CapTable(1_000_000).add_holder("A", 10, token_class="")
    assert ct1._ledger.get("A").token_class == ""
    # Holder load path
    ct2 = CapTable(1_000_000).load([Holder("B", 10, "")])
    assert ct2._ledger.get("B").token_class == ""
    # dict load path
    ct3 = CapTable(1_000_000).load([{"name": "C", "tokens": 10, "class": ""}])
    assert ct3._ledger.get("C").token_class == ""
    # All three agree.
    assert (
        ct1._ledger.get("A").token_class
        == ct2._ledger.get("B").token_class
        == ct3._ledger.get("C").token_class
        == ""
    )


# 30. Omitted token_class still defaults to 'common' on every path
#     (omission != empty string).
def test_omitted_token_class_defaults_common_uniform():
    ct_dict = CapTable(1_000_000).load([{"name": "A", "tokens": 10}])
    assert ct_dict._ledger.get("A").token_class == "common"
    ct_tuple = CapTable(1_000_000).load([("B", 10)])
    assert ct_tuple._ledger.get("B").token_class == "common"
    ct_add = CapTable(1_000_000).add_holder("C", 10)
    assert ct_add._ledger.get("C").token_class == "common"


# 31. Negative price_cents fails loud (no silent acceptance of a nonsensical
#     negative per-token price).
def test_negative_price_cents_rejected():
    with pytest.raises(ValueError):
        CapTable(1_000_000).add_holder("A", 10, price_cents=-500)
    with pytest.raises(ValueError):
        CapTable(1_000_000).load(
            [{"name": "B", "tokens": 10, "price_cents": -1}]
        )


# 32. report() always carries the non-advice / scope disclaimer.
def test_report_carries_disclaimer():
    from rwa_cap_table import DISCLAIMER

    r = CapTable(1_000_000).add_holder("A", 10).report()
    assert "disclaimer" in r
    assert r["disclaimer"] == DISCLAIMER
    text = r["disclaimer"].lower()
    # Must actually disclaim advice and name the regulated domain.
    assert "not legal" in text
    assert "securities" in text
    assert "advice" in text
    assert "consult" in text
    # Empty table also carries it.
    assert "disclaimer" in CapTable(1_000_000).report()


# 33. fully_diluted_pct independently re-derived: Alice 500k of 1,000,000
#     authorized -> 50.0; issued-basis ownership -> 100.0; unissued 500000.
def test_fully_diluted_independent_value():
    ct = CapTable(1_000_000).add_holder("Alice", 500_000)
    r = ct.report()
    assert r["holders"][0]["fully_diluted_pct"] == 50.0
    assert ct.ownership_pct("Alice") == 100.0
    assert r["unissued"] == 500_000


# 34. HHI three equal holders of 333333 each: independently 3*(1/3)^2 = 1/3,
#     with the documented 6dp-rounding drift. Assert it tracks 1/3 closely and
#     is on the (0,1] fractional scale (NOT 0-10000).
def test_hhi_three_equal_fractional_scale():
    ct = CapTable(1_000_000).load(
        [
            {"name": "A", "tokens": 333_333},
            {"name": "B", "tokens": 333_333},
            {"name": "C", "tokens": 333_333},
        ]
    )
    h = ct.report()["hhi"]
    assert abs(h - (1.0 / 3.0)) < 1e-5
    assert 0.0 < h <= 1.0  # fractional scale, not 0-10000


# 35. add_holder over-issuance boundary: issued == supply accepted,
#     supply+1 rejected (no off-by-one), validation runs before the check.
def test_add_holder_over_issuance_boundary():
    ct = CapTable(1_000)
    ct.add_holder("A", 1_000)  # exactly authorized -> OK
    assert ct.report()["total_issued"] == 1_000
    with pytest.raises(ValueError):
        ct.add_holder("B", 1)  # one over -> reject
