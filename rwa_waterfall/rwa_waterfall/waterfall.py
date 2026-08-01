"""Facade / entrypoint for the rwa_waterfall package.

Parses loosely-typed tier specs into validated :class:`tiers.Tier` objects,
builds the lp/gp :class:`money.Split`, runs the pure :func:`engine.allocate`
algorithm, and exposes the result either as a JSON-serializable ``dict`` or as
the frozen :class:`engine.WaterfallResult` dataclass.

This is the top of the dependency graph; it imports from :mod:`money`,
:mod:`tiers`, and :mod:`engine` (plus stdlib) and performs no I/O of its own.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .money import Split, validate_cents
from .tiers import Tier, parse_tier, validate_tier
from .engine import WaterfallResult, allocate

__all__ = ["Waterfall"]


class Waterfall:
    """Facade over the parse → split → allocate pipeline.

    Construction parses and validates the tier specs and the lp/gp split once;
    :meth:`distribute` and :meth:`distribute_result` may then be called any
    number of times with different amounts. Both calls are deterministic — the
    same amount always yields an equal result.
    """

    __slots__ = ("_tiers", "_split")

    def __init__(
        self,
        tiers: Sequence[Mapping | Tier],
        *,
        lp_split: int = 80,
        gp_split: int = 20,
    ) -> None:
        """Parse ``tiers`` and build the lp/gp :class:`money.Split`.

        Each element of ``tiers`` may be either a raw mapping (parsed and
        validated via :func:`tiers.parse_tier`) or a :class:`tiers.Tier`
        instance (re-validated via :func:`tiers.validate_tier`, so a directly
        built malformed Tier raises ``TierError`` here rather than failing
        later inside the engine).

        Args:
            tiers: Ordered tier specs. Empty is allowed.
            lp_split: LP percentage of any carry/pro_rata split.
            gp_split: GP percentage; ``lp_split + gp_split`` must equal 100.

        Raises:
            TierError: if a mapping tier spec is invalid.
            CentsError: if the split is not two ints in ``[0, 100]`` summing
                to 100.
            TypeError: if ``tiers`` is not a sequence of mappings/Tiers.
        """
        if isinstance(tiers, (str, bytes, Mapping)) or not isinstance(
            tiers, Sequence
        ):
            raise TypeError(
                "tiers must be a sequence of mappings or Tier instances, got "
                f"{type(tiers).__name__}"
            )

        parsed: list[Tier] = []
        for spec in tiers:
            if isinstance(spec, Tier):
                # A directly-built Tier may have bypassed parse_tier and carry
                # malformed fields (e.g. type="bogus" or a None required
                # rate_pct). Re-validate it through the same gate so a bad Tier
                # fails loud with a TierError here, consistent with the mapping
                # path — never as a CentsError/ValueError deep in the engine.
                parsed.append(validate_tier(spec))
            else:
                # parse_tier validates the mapping and raises TierError on bad
                # input; non-mapping specs are rejected there too.
                parsed.append(parse_tier(spec))

        # Split.__post_init__ raises CentsError on a bad split (e.g. not
        # summing to 100), satisfying the fail-loud contract.
        self._split: Split = Split(lp_split, gp_split)
        self._tiers: tuple[Tier, ...] = tuple(parsed)

    def distribute_result(self, amount: int) -> WaterfallResult:
        """Run the engine and return the frozen :class:`WaterfallResult`.

        Args:
            amount: Distributable amount in integer cents (non-negative,
                bool rejected).

        Returns:
            The immutable :class:`engine.WaterfallResult` for this run.

        Raises:
            CentsError: if ``amount`` is not non-negative integer cents.
        """
        distributable = validate_cents(amount, field="amount")
        return allocate(distributable, self._tiers, self._split)

    def distribute(self, amount: int) -> dict:
        """Run the engine and return a JSON-serializable ``dict``.

        The returned shape is::

            {
                "distributable": int,
                "allocations": [
                    {
                        "name": str,
                        "type": str,
                        "amount": int,
                        "split": {"lp": int, "gp": int} | None,
                    },
                    ...
                ],
                "remainder": int,
                "summary": str,
                "disclaimer": str,
            }

        The ``disclaimer`` key carries the regulated-domain / scope-limitation
        notice (informational only, not legal/tax/securities/investment
        advice; simplified single-period model). It is also appended to
        ``summary``.

        ``split`` is ``None`` for ``pref`` and ``return_of_capital`` tiers and
        a ``{"lp", "gp"}`` mapping for ``carry`` and ``pro_rata`` tiers.

        Args:
            amount: Distributable amount in integer cents (non-negative,
                bool rejected).

        Returns:
            A plain ``dict`` of built-in types, safe for ``json.dumps``.

        Raises:
            CentsError: if ``amount`` is not non-negative integer cents.
        """
        result = self.distribute_result(amount)

        allocations: list[dict] = []
        for alloc in result.allocations:
            split = alloc.split
            allocations.append(
                {
                    "name": alloc.name,
                    "type": alloc.type,
                    "amount": alloc.amount,
                    "split": (
                        None
                        if split is None
                        else {"lp": split[0], "gp": split[1]}
                    ),
                }
            )

        return {
            "distributable": result.distributable,
            "allocations": allocations,
            "remainder": result.remainder,
            "summary": result.summary,
            "disclaimer": result.disclaimer,
        }
