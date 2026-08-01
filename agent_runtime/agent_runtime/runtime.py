"""``Runtime`` — a reusable mini agent-runtime facade.

Wires five independently published sibling packages into one end-to-end turn
loop:

* **costledger** — pre-call budget check + post-call spend record (caps block).
* **promptcache** — content-addressed lookup before billing; store after.
* **retrykit** — resilient (retrying) invocation of the injected llm callable.
* **amem** — persists each turn as a memory.
* **jsonlstore** — append-only structured event log of everything that happened.

The runtime performs **no network I/O**. The model is an injected callable
``llm(prompt, model) -> (response_text, prompt_tokens, completion_tokens)``.
This keeps the whole runtime deterministic and unit-testable.

Design / order of operations for :meth:`Runtime.turn`:

1. **Cache lookup.** A live cache hit short-circuits: it is returned WITHOUT a
   model call and WITHOUT billing (a hit costs nothing). The hit is still logged
   and remembered so observability + memory stay complete.
2. **Pre-call budget check.** ``costledger.check(estimated_cost)`` runs before
   any model call. If a cap would be breached it raises ``CapExceeded`` and the
   model is never invoked — the turn is *blocked*.
3. **Resilient model call.** The injected llm is invoked through
   ``retrykit.call`` so transient failures retry.
4. **Spend record.** Actual token usage is recorded to the ledger
   (a second cap check happens inside ``record`` and still blocks).
5. **Cache store.** The fresh response is cached for next time.
6. **Memory + event log.** The turn is remembered (amem) and logged (jsonlstore).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Tuple

# Imported from the concrete implementation module rather than the ``amem``
# top-level package: this pins the exact class this runtime is built against
# regardless of what a given ``amem`` version chooses to re-export at its
# package root.
from amem.api import AgentMemory
from costledger import CapExceeded, CostLedger, Rate, RateTable
from costledger.rates import compute_cost
from jsonlstore import JsonlStore, now_ts
from promptcache import PromptCache
from retrykit import RetryError, call as retry_call

__all__ = ["Runtime", "RuntimeConfig", "TurnResult", "CapExceeded", "RetryError"]


#: An injected model callable. Given a prompt + model name, returns the response
#: text and the (prompt_tokens, completion_tokens) actually consumed.
LLMCallable = Callable[[str, str], Tuple[str, int, int]]


@dataclass
class RuntimeConfig:
    """Configuration + on-disk wiring for a :class:`Runtime`.

    Attributes:
        rates: Per-model rate table (``{model: Rate}``) used for cost math.
        ledger_path: JSONL ledger file for costledger.
        cache_path: JSONL backing file for promptcache.
        memory_path: SQLite/db path for amem.
        events_path: JSONL event-log file for jsonlstore.
        daily_cap: Optional USD daily cap (``None`` = uncapped).
        total_cap: Optional USD total cap (``None`` = uncapped).
        cache_ttl_s: Prompt-cache TTL in seconds (``0`` = never expire).
        attempts: Max retrykit attempts per model call (``>= 1``).
        estimate_tokens: Tokens assumed for the *pre-call* budget check, as a
            ``(prompt_tokens, completion_tokens)`` pair. The check is a guard;
            the authoritative bill uses the real usage the llm reports.
    """

    rates: RateTable
    ledger_path: str
    cache_path: str
    memory_path: str
    events_path: str
    daily_cap: Optional[float] = None
    total_cap: Optional[float] = None
    cache_ttl_s: float = 0.0
    attempts: int = 3
    estimate_tokens: Tuple[int, int] = (0, 0)


@dataclass
class TurnResult:
    """Outcome of one :meth:`Runtime.turn`.

    Attributes:
        response: The model (or cached) response text.
        model: Model name used.
        cached: ``True`` if served from cache (no model call, no new bill).
        cost: USD billed for this turn (``0.0`` on a cache hit).
        prompt_tokens: Prompt tokens billed (``0`` on a cache hit).
        completion_tokens: Completion tokens billed (``0`` on a cache hit).
    """

    response: str
    model: str
    cached: bool
    cost: float
    prompt_tokens: int
    completion_tokens: int


class Runtime:
    """End-to-end agent runtime facade over the five sibling packages.

    Construct once with an injected ``llm`` callable and a :class:`RuntimeConfig`;
    call :meth:`turn` per interaction. The runtime owns its ledger, cache, memory
    and event-log handles (single-writer per file).
    """

    def __init__(self, llm: LLMCallable, config: RuntimeConfig) -> None:
        """Wire the runtime.

        Args:
            llm: Injected ``llm(prompt, model) -> (text, prompt_toks, comp_toks)``.
            config: On-disk paths, rate table, caps, and tuning.

        Raises:
            ValueError: if ``llm`` is not callable or ``attempts < 1``.
        """
        if not callable(llm):
            raise ValueError("llm must be callable")
        if config.attempts < 1:
            raise ValueError("config.attempts must be >= 1")

        self._llm = llm
        self._config = config

        self._ledger = CostLedger(
            config.ledger_path,
            config.rates,
            daily_cap=config.daily_cap,
            total_cap=config.total_cap,
        )
        self._cache = PromptCache(config.cache_path, config.cache_ttl_s)
        self._memory = AgentMemory(config.memory_path)
        self._events = JsonlStore(config.events_path)

    # -- public surface ---------------------------------------------------

    def turn(self, prompt: str, model: str) -> TurnResult:
        """Run one agent turn for ``prompt`` against ``model``.

        Cache hits are served free; budget caps block the model call; fresh
        responses are billed, cached, remembered, and logged. See the module
        docstring for the full order of operations.

        Args:
            prompt: The user/agent prompt text.
            model: Model name; must be a key in ``config.rates``.

        Returns:
            A :class:`TurnResult`.

        Raises:
            KeyError: if ``model`` is not in the rate table.
            CapExceeded: if a spend cap would be breached — the model is NOT
                called and nothing is billed.
            RetryError: if the injected llm fails every retry attempt.
        """
        if model not in self._config.rates:
            raise KeyError(f"unknown model: {model!r}")

        # 1) Cache lookup — a hit is free and never re-bills.
        cached_response = self._cache.get(model, prompt)
        if cached_response is not None:
            return self._finish_cache_hit(prompt, model, cached_response)

        # 2) Pre-call budget guard. Raises CapExceeded => model never called.
        est_prompt, est_completion = self._config.estimate_tokens
        estimated = compute_cost(
            self._config.rates[model], est_prompt, est_completion
        )
        try:
            self._ledger.check(estimated_cost=estimated)
        except CapExceeded:
            self._log_event(
                "turn_blocked",
                model=model,
                prompt=prompt,
                reason="cap_exceeded",
                estimated_cost=estimated,
            )
            raise

        # 3) Resilient model call.
        response, prompt_tokens, completion_tokens = self._call_model(prompt, model)

        # 4) Bill it. record() runs its own cap check first; a breach writes
        #    nothing and propagates as CapExceeded.
        try:
            entry = self._ledger.record(model, prompt_tokens, completion_tokens)
        except CapExceeded:
            self._log_event(
                "turn_blocked",
                model=model,
                prompt=prompt,
                reason="cap_exceeded_on_record",
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )
            raise

        # 5) Cache the fresh response for next time.
        self._cache.put(model, prompt, response)

        # 6) Memory + event log.
        self._remember_turn(prompt, response, model, cached=False)
        self._log_event(
            "turn_completed",
            model=model,
            prompt=prompt,
            response=response,
            cached=False,
            cost=entry.cost,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

        return TurnResult(
            response=response,
            model=model,
            cached=False,
            cost=entry.cost,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

    # -- observability passthroughs --------------------------------------

    def spent(self, window: str = "total") -> float:
        """USD spent over ``"today"`` or ``"total"`` (delegates to costledger)."""
        return self._ledger.spent(window)

    def cache_stats(self) -> Dict[str, int]:
        """Lifetime cache counters for this runtime instance."""
        return {
            "hits": self._cache.hits,
            "misses": self._cache.misses,
            "puts": self._cache.puts,
        }

    def event_count(self) -> int:
        """Number of records in the event log."""
        return self._events.count()

    def recall(self, query: str, k: int = 8) -> list:
        """Semantic recall over remembered turns (delegates to amem)."""
        return self._memory.recall(query, k=k)

    def close(self) -> None:
        """Release the amem store handle."""
        self._memory.close()

    def __enter__(self) -> "Runtime":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    # -- internals --------------------------------------------------------

    def _call_model(self, prompt: str, model: str) -> Tuple[str, int, int]:
        """Invoke the injected llm through retrykit, returning its 3-tuple."""
        return retry_call(
            self._llm,
            prompt,
            model,
            attempts=self._config.attempts,
            sleep=lambda _delay: None,  # deterministic: no real waiting
        )

    def _finish_cache_hit(
        self, prompt: str, model: str, response: str
    ) -> TurnResult:
        """Record memory + event for a free cache hit and build the result."""
        self._remember_turn(prompt, response, model, cached=True)
        self._log_event(
            "turn_completed",
            model=model,
            prompt=prompt,
            response=response,
            cached=True,
            cost=0.0,
            prompt_tokens=0,
            completion_tokens=0,
        )
        return TurnResult(
            response=response,
            model=model,
            cached=True,
            cost=0.0,
            prompt_tokens=0,
            completion_tokens=0,
        )

    def _remember_turn(
        self, prompt: str, response: str, model: str, *, cached: bool
    ) -> None:
        """Persist one turn to amem."""
        self._memory.remember(
            f"prompt: {prompt}\nresponse: {response}",
            kind="turn",
            metadata={"model": model, "cached": cached},
        )

    def _log_event(self, event: str, **fields: Any) -> None:
        """Append one structured record to the jsonlstore event log."""
        record: Dict[str, Any] = {"event": event, "ts": now_ts()}
        record.update(fields)
        self._events.append(record)
