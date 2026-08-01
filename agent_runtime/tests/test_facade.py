"""End-to-end behavioral tests for the agent_runtime composite.

These exercise the REAL wired deps (no mocks of amem/costledger/promptcache/
retrykit/jsonlstore) with concrete expected values.
"""

from __future__ import annotations

import os
import sys

# Make the package importable when run directly (pytest rootdir or bare
# ``python tests/test_facade.py``), in addition to a normal `pip install -e .`.
_PKG_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PKG_PARENT not in sys.path:
    sys.path.insert(0, _PKG_PARENT)

import pytest

from agent_runtime import CapExceeded, Rate, Runtime, RuntimeConfig
from agent_runtime.demo_agent import (
    Lead,
    deterministic_llm,
    make_runtime,
    proposal_prompt,
    qualify,
)

MODEL = "demo-model"
RATES = {MODEL: Rate(prompt_per_1k=1.0, completion_per_1k=2.0)}


def _config(tmp_path, **overrides) -> RuntimeConfig:
    base = dict(
        rates=RATES,
        ledger_path=str(tmp_path / "ledger.jsonl"),
        cache_path=str(tmp_path / "cache.jsonl"),
        memory_path=str(tmp_path / "memory.db"),
        events_path=str(tmp_path / "events.jsonl"),
        # estimate the pre-call guard with a representative call size
        estimate_tokens=(20, 40),
    )
    base.update(overrides)
    return RuntimeConfig(**base)


def test_import_all():
    """The composite + its deps all import cleanly."""
    import agent_runtime  # noqa: F401
    import agent_runtime.runtime  # noqa: F401
    import agent_runtime.demo_agent  # noqa: F401
    import amem, costledger, promptcache, retrykit, jsonlstore  # noqa: F401


def test_qualified_lead_proposal_contains_quote_total(tmp_path):
    """A qualified (GO) lead yields a proposal containing the quote total."""
    rt = make_runtime(_config(tmp_path))
    lead = Lead(name="Acme", budget=5000.0, quote_total=3200.0)
    assert qualify(lead) == "GO"

    result = rt.turn(proposal_prompt(lead), MODEL)
    rt.close()

    assert result.cached is False
    assert "SETTLEMENT" in result.response
    assert "$3200.00" in result.response  # the quote total is present


def test_no_go_deal_has_no_settlement(tmp_path):
    """A NO_GO deal yields no settlement section."""
    rt = make_runtime(_config(tmp_path))
    lead = Lead(name="Beta", budget=1000.0, quote_total=9000.0)
    assert qualify(lead) == "NO_GO"

    result = rt.turn(proposal_prompt(lead), MODEL)
    rt.close()

    assert "SETTLEMENT" not in result.response
    assert "does not qualify" in result.response


def test_fresh_turn_bills_real_cost(tmp_path):
    """A fresh (uncached) turn records real token spend to the ledger."""
    rt = make_runtime(_config(tmp_path))
    lead = Lead(name="Acme", budget=5000.0, quote_total=3200.0)
    prompt = proposal_prompt(lead)

    result = rt.turn(prompt, MODEL)
    # cost == prompt_tokens/1000*1.0 + completion_tokens/1000*2.0
    expected = round(
        result.prompt_tokens / 1000 * 1.0 + result.completion_tokens / 1000 * 2.0,
        6,
    )
    assert result.cost == expected
    assert result.cost > 0.0
    assert rt.spent("total") == expected
    rt.close()


def test_cache_hit_does_not_rebill(tmp_path):
    """A second identical turn is served from cache and bills nothing more."""
    rt = make_runtime(_config(tmp_path))
    lead = Lead(name="Acme", budget=5000.0, quote_total=3200.0)
    prompt = proposal_prompt(lead)

    first = rt.turn(prompt, MODEL)
    spent_after_first = rt.spent("total")
    assert first.cached is False
    assert spent_after_first > 0.0

    second = rt.turn(prompt, MODEL)
    assert second.cached is True
    assert second.cost == 0.0
    assert second.response == first.response
    # No additional billing on the cache hit.
    assert rt.spent("total") == spent_after_first

    stats = rt.cache_stats()
    assert stats["hits"] == 1
    assert stats["puts"] == 1
    rt.close()


def test_budget_cap_blocks_turn(tmp_path):
    """A turn that would breach the total cap is blocked; model not billed."""
    # Cap so low even the pre-call estimate (20 prompt + 40 completion tokens
    # => 20/1000*1 + 40/1000*2 = 0.1) exceeds it.
    rt = make_runtime(_config(tmp_path, total_cap=0.05))
    lead = Lead(name="Acme", budget=5000.0, quote_total=3200.0)

    with pytest.raises(CapExceeded):
        rt.turn(proposal_prompt(lead), MODEL)

    # Nothing was billed.
    assert rt.spent("total") == 0.0
    # The block was logged as an event.
    assert rt.event_count() == 1
    rt.close()


def test_events_and_memory_recorded(tmp_path):
    """Each completed turn produces exactly one event and one memory."""
    rt = make_runtime(_config(tmp_path))
    rt.turn(proposal_prompt(Lead("A", 9000.0, 1000.0)), MODEL)
    rt.turn(proposal_prompt(Lead("B", 100.0, 9000.0)), MODEL)

    assert rt.event_count() == 2
    recalled = rt.recall("proposal", k=10)
    assert len(recalled) == 2
    rt.close()


def test_retry_recovers_transient_failure(tmp_path):
    """The retrykit-wrapped model call recovers from a transient failure."""
    calls = {"n": 0}

    def flaky_llm(prompt, model):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient")
        return deterministic_llm(prompt, model)

    rt = Runtime(flaky_llm, _config(tmp_path))
    result = rt.turn(proposal_prompt(Lead("A", 9000.0, 1000.0)), MODEL)
    rt.close()

    assert calls["n"] == 2  # one failure, one success
    assert result.cached is False
    assert "SETTLEMENT" in result.response


def test_unknown_model_raises(tmp_path):
    rt = make_runtime(_config(tmp_path))
    with pytest.raises(KeyError):
        rt.turn("hello", "no-such-model")
    rt.close()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
