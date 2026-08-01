"""The :class:`CostLedger` facade — the only class callers instantiate.

This module composes the leaf concerns of the package:

* :mod:`costledger.rates` — per-model rate table and the pure cost calculation.
* :mod:`costledger.models` — the persisted :class:`~costledger.models.Entry`
  record and the :class:`~costledger.models.CapExceeded` budget exception.
* :mod:`costledger.store` — append-only JSONL persistence.

The facade owns all budget logic. Persistence is delegated to an internal
:class:`~costledger.store.LedgerStore`, and cost math to
:func:`~costledger.rates.compute_cost`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, Optional

from costledger.models import CapExceeded, Entry
from costledger.rates import RateTable, compute_cost
from costledger.store import LedgerStore

__all__ = ["CostLedger"]


class CostLedger:
    """Facade over rate lookup, cost computation, budget caps, and persistence.

    A single :class:`CostLedger` instance is bound to one JSONL ledger file and
    one rate table. Any entries already present in the ledger file count toward
    spend, so spend totals round-trip across process restarts and across
    multiple :class:`CostLedger` instances pointed at the same path.

    Caps are optional. A cap of ``None`` means "no cap" for that dimension.
    """

    def __init__(
        self,
        ledger_path: str,
        rates: RateTable,
        daily_cap: Optional[float] = None,
        total_cap: Optional[float] = None,
    ) -> None:
        """Build a ledger facade.

        Args:
            ledger_path: Path to the JSONL ledger file. The file is not created
                or read on construction; existing contents (if any) count
                toward spend once read.
            rates: Mapping of model name -> :class:`~costledger.rates.Rate`.
            daily_cap: Maximum USD spend allowed for the current UTC day, or
                ``None`` for no daily cap.
            total_cap: Maximum USD spend allowed across the whole ledger, or
                ``None`` for no total cap.
        """
        self._store = LedgerStore(ledger_path)
        self._rates = rates
        self._daily_cap = daily_cap
        self._total_cap = total_cap

    def record(
        self, model: str, prompt_tokens: int, completion_tokens: int
    ) -> Entry:
        """Compute, budget-check, persist, and return one ledger entry.

        The cost is computed from ``rates[model]``. The budget check runs
        *before* any write: if it raises :class:`~costledger.models.CapExceeded`
        nothing is appended to the ledger. Only on success is the entry written
        and returned. The timestamp is the moment of recording, in UTC with an
        explicit offset.

        Args:
            model: Model name; must be a key in the rate table.
            prompt_tokens: Number of prompt tokens (non-negative).
            completion_tokens: Number of completion tokens (non-negative).

        Returns:
            The persisted :class:`~costledger.models.Entry`.

        Raises:
            KeyError: If ``model`` is not present in the rate table.
            ValueError: If either token count is negative.
            CapExceeded: If recording would breach a configured cap; in this
                case no ledger line is written.
        """
        rate = self._rates[model]
        cost = compute_cost(rate, prompt_tokens, completion_tokens)

        # Budget check happens FIRST — a breach writes nothing.
        self.check(estimated_cost=cost)

        entry = Entry(
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost=cost,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
        self._store.append(entry)
        return entry

    def spent(self, window: str = "total") -> float:
        """Return summed cost over a window, rounded to 6 decimal places.

        Args:
            window: Either ``"today"`` (entries timestamped on the current UTC
                date) or ``"total"`` (all entries).

        Returns:
            The summed cost of matching entries, rounded to 6 dp. ``0.0`` for an
            empty (or wholly non-matching) ledger.

        Raises:
            ValueError: If ``window`` is anything other than ``"today"`` or
                ``"total"``.
        """
        if window not in ("today", "total"):
            raise ValueError(
                f"window must be 'today' or 'total', got {window!r}"
            )

        entries = self._store.read_all()
        if window == "today":
            today = datetime.now(timezone.utc).date().isoformat()
            total = sum(
                e.cost
                for e in entries
                if self._entry_date(e.timestamp) == today
            )
        else:
            total = sum(e.cost for e in entries)
        return round(total, 6)

    def check(self, estimated_cost: float = 0.0) -> None:
        """Raise if recording ``estimated_cost`` more would breach a cap.

        The daily cap is checked before the total cap. A cap that is ``None`` is
        skipped. Returns ``None`` when spend stays within all configured caps.

        Args:
            estimated_cost: USD cost of the prospective call (non-negative).

        Raises:
            ValueError: If ``estimated_cost`` is negative.
            CapExceeded: If ``spent('today') + estimated_cost`` exceeds
                ``daily_cap``, or ``spent('total') + estimated_cost`` exceeds
                ``total_cap`` (daily checked first).
        """
        if estimated_cost < 0:
            raise ValueError(
                f"estimated_cost must be non-negative, got {estimated_cost}"
            )

        if self._daily_cap is not None:
            current = self.spent("today")
            projected = round(current + estimated_cost, 6)
            if projected > self._daily_cap:
                raise CapExceeded("daily", self._daily_cap, current, projected)

        if self._total_cap is not None:
            current = self.spent("total")
            projected = round(current + estimated_cost, 6)
            if projected > self._total_cap:
                raise CapExceeded("total", self._total_cap, current, projected)

    def by_model(self) -> Dict[str, float]:
        """Return per-model summed cost over the whole ledger.

        Returns:
            A mapping ``{model: summed_cost}`` with each value rounded to 6 dp.
            An empty ledger yields ``{}``.
        """
        totals: Dict[str, float] = {}
        for entry in self._store.read_all():
            totals[entry.model] = totals.get(entry.model, 0.0) + entry.cost
        return {model: round(value, 6) for model, value in totals.items()}

    @staticmethod
    def _entry_date(timestamp: str) -> str:
        """Return the UTC calendar date (``YYYY-MM-DD``) of an ISO timestamp.

        Timestamps are normalized to UTC before the date is extracted, so a
        recorded offset (e.g. ``+00:00``) is honored consistently.
        """
        parsed = datetime.fromisoformat(timestamp)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc)
        return parsed.date().isoformat()
