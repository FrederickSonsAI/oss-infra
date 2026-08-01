"""Single owner of all holder-set mutation for an RWA cap table.

The :class:`Ledger` is the sole authority that creates or changes holder
balances. It enforces two hard invariants at every mutation point:

* **No over-issuance** — the sum of all holder balances may never exceed the
  authorized ``total_supply`` fixed at construction.
* **No duplicate names** — a holder name keys exactly one balance.

All read-only ownership/dilution math lives in :mod:`rwa_cap_table.metrics`;
this module never computes percentages. It imports only from
:mod:`rwa_cap_table.models` (plus the standard library), and fails loud: every
invalid input raises :class:`ValueError` rather than returning a sentinel.
"""

from __future__ import annotations

from .models import Holder, normalize_holder, validate_supply

__all__ = ["Ledger"]


def _validate_amount(amount: int) -> int:
    """Return ``amount`` if it is a positive ``int``, else raise ``ValueError``.

    Rejects ``bool`` (``True``/``False`` are ``int`` subclasses but are not a
    valid transfer quantity), non-``int`` types (including ``float`` such as
    ``1.5``), and anything ``< 1``.
    """
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise ValueError(f"transfer amount must be an int, got {type(amount).__name__}")
    if amount < 1:
        raise ValueError(f"transfer amount must be >= 1, got {amount}")
    return amount


class Ledger:
    """Mutable, insertion-ordered holder registry keyed by holder name.

    The authorized ``total_supply`` is validated once at construction and is
    immutable thereafter. The ledger starts empty. ``add_holder``, ``load`` and
    ``transfer`` are the only mutators; each preserves the no-over-issuance and
    no-duplicate-name invariants.
    """

    def __init__(self, total_supply: int) -> None:
        """Create an empty ledger with a fixed authorized supply.

        ``total_supply`` is validated via :func:`models.validate_supply` (must
        be an ``int >= 1``; ``bool`` and ``float`` are rejected).
        """
        self._total_supply: int = validate_supply(total_supply)
        # Insertion-ordered name -> Holder. dict preserves order in CPython 3.7+.
        self._holders: dict[str, Holder] = {}

    @property
    def total_supply(self) -> int:
        """Fixed authorized supply set at construction."""
        return self._total_supply

    @property
    def total_issued(self) -> int:
        """Sum of all holder token balances currently on the ledger."""
        return sum(holder.tokens for holder in self._holders.values())

    def holders(self) -> list[Holder]:
        """Return a snapshot copy of all holders, sorted tokens desc then name asc."""
        return sorted(
            self._holders.values(),
            key=lambda h: (-h.tokens, h.name),
        )

    def get(self, name: str) -> Holder:
        """Return the holder named ``name`` or raise ``ValueError`` if unknown."""
        try:
            return self._holders[name]
        except KeyError:
            raise ValueError(f"unknown holder: {name!r}") from None

    def add_holder(
        self,
        name: str,
        tokens: int,
        token_class: str = "common",
        price_cents: int | None = None,
    ) -> Holder:
        """Add a brand-new holder and return it.

        Every field is validated through the same path as :meth:`load` (via
        :func:`models.normalize_holder`), so this public entrypoint enforces the
        identical guarantees: ``name`` must be a non-empty ``str``; ``tokens``
        must be an ``int >= 0`` (``bool``/``float`` rejected); ``token_class``
        must be a ``str``; ``price_cents`` must be an ``int`` or ``None``
        (``bool``/``float`` rejected so cents stay integer-exact).

        Raises :class:`ValueError` on a duplicate name, any invalid field type
        or value, or if adding the holder would push ``total_issued`` above
        ``total_supply``.
        """
        # Normalize FIRST so type/value validation is identical to load().
        # This rejects float/bool price_cents and non-str token_class on this
        # entrypoint, closing the gap the direct-Holder construction left open.
        holder = normalize_holder(
            Holder(
                name=name,
                tokens=tokens,
                token_class=token_class,
                price_cents=price_cents,
            )
        )
        if holder.name in self._holders:
            raise ValueError(f"duplicate holder name: {holder.name!r}")
        prospective = self.total_issued + holder.tokens
        if prospective > self._total_supply:
            raise ValueError(
                f"over-issuance: adding {holder.tokens} tokens to {holder.name!r} "
                f"would make total_issued {prospective} exceed total_supply "
                f"{self._total_supply}"
            )
        self._holders[holder.name] = holder
        return holder

    def load(self, holders: list[Holder | dict | tuple]) -> None:
        """All-or-nothing bulk add of holders via :func:`models.normalize_holder`.

        The entire batch is validated first — every entry is normalized, then
        the batch is checked for in-batch and against-existing duplicate names
        and for cumulative over-issuance. Only if the whole batch is valid is it
        applied. On any failure a :class:`ValueError` is raised and the ledger
        is left exactly as it was.
        """
        normalized: list[Holder] = []
        seen: set[str] = set()
        running_issued = self.total_issued
        for raw in holders:
            holder = normalize_holder(raw)
            if holder.name in self._holders or holder.name in seen:
                raise ValueError(f"duplicate holder name: {holder.name!r}")
            seen.add(holder.name)
            running_issued += holder.tokens
            if running_issued > self._total_supply:
                raise ValueError(
                    f"over-issuance: batch would make total_issued {running_issued} "
                    f"exceed total_supply {self._total_supply}"
                )
            normalized.append(holder)
        # Whole batch validated — apply atomically.
        for holder in normalized:
            self._holders[holder.name] = holder

    def transfer(self, frm: str, to: str, amount: int) -> None:
        """Move ``amount`` integer tokens from holder ``frm`` to holder ``to``.

        Raises :class:`ValueError` if either holder is unknown, if ``amount`` is
        not a positive ``int`` (``< 1``, ``bool``, or non-``int`` such as
        ``1.5``), or if ``frm`` holds fewer than ``amount`` tokens. The total
        issued supply is unchanged. A source that drops to zero is retained on
        the ledger.
        """
        validated_amount = _validate_amount(amount)
        source = self.get(frm)
        dest = self.get(to)
        if source.tokens < validated_amount:
            raise ValueError(
                f"insufficient balance: {frm!r} holds {source.tokens}, "
                f"cannot transfer {validated_amount}"
            )
        if frm == to:
            # Self-transfer is a no-op on balances; validated above for symmetry.
            return
        self._holders[frm] = Holder(
            name=source.name,
            tokens=source.tokens - validated_amount,
            token_class=source.token_class,
            price_cents=source.price_cents,
        )
        self._holders[to] = Holder(
            name=dest.name,
            tokens=dest.tokens + validated_amount,
            token_class=dest.token_class,
            price_cents=dest.price_cents,
        )
