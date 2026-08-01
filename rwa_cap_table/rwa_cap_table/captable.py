"""Facade entrypoint for the rwa_cap_table package.

:class:`CapTable` is the single public surface most callers touch. It is a thin
orchestration layer: all holder-set *mutation* is delegated to
:class:`rwa_cap_table.ledger.Ledger`, and all read-only ownership / dilution /
concentration *math* is delegated to :mod:`rwa_cap_table.metrics`. This is the
only module in the package that imports both, and it owns :meth:`CapTable.report`.

The facade adds no invariants of its own beyond wiring: supply validation,
over-issuance, duplicate-name, and amount checks all live in the ``Ledger``;
percentage and HHI math all live in ``metrics``. Everything here fails loud -
invalid input surfaces as the underlying :class:`ValueError` rather than being
swallowed.
"""

from __future__ import annotations

from dataclasses import asdict

from .ledger import Ledger
from .metrics import (
    class_breakdown,
    hhi,
    ownership_pct,
    ownership_rows,
    top_holders,
)
from .models import CapTableReport, Holder

__all__ = ["CapTable", "DISCLAIMER"]

#: Plain-text non-advice / scope disclaimer surfaced under ``report()['disclaimer']``.
#: Cap tables and token issuance are securities-regulated; this tool is
#: decision-support only and validates no compliance, vesting, or convertible
#: instruments. The package ``__init__`` re-exports this for top-level access.
DISCLAIMER = (
    "Informational estimate only. Not legal, tax, accounting, securities, "
    "lending, or investment advice; does not validate securities-law "
    "compliance. Models a flat single-period token balance table only - no "
    "option pools, warrants, convertibles/SAFEs, vesting, or true "
    "fully-diluted share counts. 'fully_diluted_pct' = issued / authorized "
    "supply, NOT the customary fully-diluted-equity definition. HHI is on a "
    "(0,1] fractional scale, not the 0-10000 antitrust scale. Consult a "
    "qualified securities attorney, CPA, and/or financial professional before "
    "any real-money or compliance decision."
)


class CapTable:
    """Facade for an RWA tokenized cap table.

    A ``CapTable`` is empty at construction with a fixed authorized supply.
    Supply validation is delegated to the underlying :class:`Ledger` (must be an
    ``int >= 1``; ``bool`` and ``float`` are rejected). Mutating methods return
    ``self`` for fluent chaining; read methods return plain values / dicts.
    """

    def __init__(self, total_supply: int) -> None:
        """Create an empty cap table with a fixed authorized supply.

        Args:
            total_supply: Authorized supply. Validated by :class:`Ledger`
                (``int >= 1``; ``bool`` and ``float`` rejected).

        Raises:
            ValueError: If ``total_supply`` is not an ``int >= 1``.
        """
        self._ledger: Ledger = Ledger(total_supply)

    def load(self, holders: list[Holder | dict | tuple]) -> "CapTable":
        """Bulk-load holders via :meth:`Ledger.load` (all-or-nothing).

        Args:
            holders: A list of :class:`Holder`, ``dict``, or ``tuple`` entries.

        Returns:
            ``self``, for chaining.

        Raises:
            ValueError: On duplicate names, over-issuance, or bad token values.
                The table is left unchanged on failure.
        """
        self._ledger.load(holders)
        return self

    def add_holder(
        self,
        name: str,
        tokens: int = 0,
        token_class: str = "common",
        price_cents: int | None = None,
    ) -> "CapTable":
        """Add one holder via :meth:`Ledger.add_holder`.

        Args:
            name: Holder name (registry key); must be a non-empty ``str``.
            tokens: Integer token units ``>= 0`` (default ``0``).
            token_class: Token class label (default ``'common'``).
            price_cents: Per-token price in integer cents, or ``None``.

        Returns:
            ``self``, for chaining.

        Raises:
            ValueError: On duplicate name, bad token value, or over-issuance.
        """
        self._ledger.add_holder(name, tokens, token_class, price_cents)
        return self

    def transfer(self, frm: str, to: str, amount: int) -> "CapTable":
        """Move integer tokens between holders via :meth:`Ledger.transfer`.

        Args:
            frm: Source holder name.
            to: Destination holder name.
            amount: Positive integer token quantity to move.

        Returns:
            ``self``, for chaining.

        Raises:
            ValueError: On unknown holder, ``amount < 1``, non-``int`` amount,
                or insufficient source balance.
        """
        self._ledger.transfer(frm, to, amount)
        return self

    def ownership_pct(self, name: str) -> float:
        """Issued-basis ownership percent for one holder.

        Args:
            name: Holder name.

        Returns:
            Ownership percent on the issued basis (``0..100``, 6dp).

        Raises:
            ValueError: If ``name`` is not a holder on this table.
        """
        holder = self._ledger.get(name)
        return ownership_pct(holder.tokens, self._ledger.total_issued)

    def report(self, top: int = 5) -> dict:
        """Build a full report over the current ledger as a plain ``dict``.

        Args:
            top: Number of rows to include in ``top_holders`` (default ``5``).

        Returns:
            A ``dict`` (via :func:`dataclasses.asdict`) with keys
            ``total_supply``, ``total_issued``, ``unissued``, ``holder_count``,
            ``holders``, ``classes``, ``top_holders``, ``hhi``, and
            ``disclaimer`` (the non-advice / scope note). For an empty
            table, ``holders``/``classes``/``top_holders`` are ``[]``, ``hhi``
            is ``0.0``, ``total_issued`` is ``0``, and ``unissued`` equals
            ``total_supply``.

        Raises:
            ValueError: If ``top <= 0``.
        """
        total_supply = self._ledger.total_supply
        total_issued = self._ledger.total_issued
        holders = self._ledger.holders()

        rows = ownership_rows(holders, total_issued, total_supply)
        classes = class_breakdown(holders, total_issued)
        top_rows = top_holders(rows, top)
        concentration = hhi(rows)

        report = CapTableReport(
            total_supply=total_supply,
            total_issued=total_issued,
            unissued=total_supply - total_issued,
            holder_count=len(holders),
            holders=rows,
            classes=classes,
            top_holders=top_rows,
            hhi=concentration,
        )
        result = asdict(report)
        # Always surface the non-advice / scope disclaimer with every report so
        # callers making real-money decisions cannot miss it.
        result["disclaimer"] = DISCLAIMER
        return result
