"""Leaf value types and validation primitives for rwa_cap_table.

This module owns the immutable leaf dataclasses used throughout the package
(:class:`Holder`, :class:`OwnershipRow`, :class:`ClassBreakdown`,
:class:`CapTableReport`) plus the integer-safe validation primitives
(:func:`validate_supply`, :func:`validate_tokens`, :func:`normalize_holder`).

It has no intra-package imports - only the stdlib. Everything here is
deterministic and fails loud: invalid input raises ``ValueError`` rather than
being silently coerced. In particular ``bool`` and ``float`` are rejected
wherever an integer token/supply count is expected, because ``True == 1`` and
``100.0 == 100`` would otherwise sneak past a naive ``isinstance`` check.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "Holder",
    "OwnershipRow",
    "ClassBreakdown",
    "CapTableReport",
    "validate_supply",
    "validate_tokens",
    "normalize_holder",
]


@dataclass(frozen=True)
class Holder:
    """One cap-table holder.

    Attributes:
        name: Holder display name / registry key. Must be a non-empty string.
        tokens: Integer token units held, ``>= 0``.
        token_class: Share/token class label (e.g. ``'common'``, ``'preferred'``).
        price_cents: Per-token price in integer cents, or ``None``. Preserved as
            an ``int`` and never coerced to ``float``.
    """

    name: str
    tokens: int
    token_class: str = "common"
    price_cents: int | None = None


@dataclass(frozen=True)
class OwnershipRow:
    """Per-holder report row.

    Attributes:
        name: Holder name.
        tokens: Integer token units held.
        token_class: Holder's token class.
        ownership_pct: Ownership on the issued basis, ``0..100`` rounded 6dp.
        fully_diluted_pct: Issued-vs-authorized percent (``tokens /
            total_supply``), ``0..100`` rounded 6dp. NOTE: this is *not* the
            customary fully-diluted-equity figure (which would also include the
            unissued option pool, warrants, and convertibles); it is strictly
            issued tokens over authorized supply.
    """

    name: str
    tokens: int
    token_class: str
    ownership_pct: float
    fully_diluted_pct: float


@dataclass(frozen=True)
class ClassBreakdown:
    """Aggregated view of a single token class.

    Attributes:
        token_class: The token class label.
        tokens: Sum of issued tokens across holders in this class.
        holders: Number of holders in this class.
        ownership_pct: Issued-basis ownership percent for the class, 6dp.
    """

    token_class: str
    tokens: int
    holders: int
    ownership_pct: float


@dataclass(frozen=True)
class CapTableReport:
    """Full cap-table report aggregate.

    Attributes:
        total_supply: Authorized supply.
        total_issued: Sum of all holder balances.
        unissued: ``total_supply - total_issued``.
        holder_count: Number of holders on the table.
        holders: Per-holder rows, sorted tokens desc then name asc.
        classes: Class breakdowns, sorted tokens desc then token_class asc.
        top_holders: First ``top`` rows of ``holders``.
        hhi: Herfindahl-Hirschman Index over issued fractions; ``0.0`` if empty.
    """

    total_supply: int
    total_issued: int
    unissued: int
    holder_count: int
    holders: list[OwnershipRow]
    classes: list[ClassBreakdown]
    top_holders: list[OwnershipRow]
    hhi: float


def validate_supply(total_supply: int) -> int:
    """Return ``total_supply`` if it is an ``int >= 1``, else raise ``ValueError``.

    Rejects ``bool`` and ``float`` (even integral floats like ``5.0``).

    Args:
        total_supply: Candidate authorized supply.

    Returns:
        The validated supply.

    Raises:
        ValueError: If not an ``int``, if a ``bool``, or if ``< 1``.
    """
    if isinstance(total_supply, bool) or not isinstance(total_supply, int):
        raise ValueError(
            f"total_supply must be an int >= 1, got "
            f"{type(total_supply).__name__}: {total_supply!r}"
        )
    if total_supply < 1:
        raise ValueError(f"total_supply must be >= 1, got {total_supply!r}")
    return total_supply


def validate_tokens(tokens: int) -> int:
    """Return ``tokens`` if it is an ``int >= 0``, else raise ``ValueError``.

    Rejects ``bool``, ``float`` (even ``100.0``), ``str``, and negatives.

    Args:
        tokens: Candidate token count.

    Returns:
        The validated token count.

    Raises:
        ValueError: If not an ``int``, if a ``bool``, or if negative.
    """
    if isinstance(tokens, bool) or not isinstance(tokens, int):
        raise ValueError(
            f"tokens must be an int >= 0, got {type(tokens).__name__}: {tokens!r}"
        )
    if tokens < 0:
        raise ValueError(f"tokens must be >= 0, got {tokens!r}")
    return tokens


def _validate_name(name: object) -> str:
    """Return ``name`` if a non-empty ``str``, else raise ``ValueError``."""
    if not isinstance(name, str) or not name:
        raise ValueError(f"holder name must be a non-empty str, got {name!r}")
    return name


def _validate_token_class(token_class: object) -> str:
    """Return ``token_class`` if a ``str``, else raise ``ValueError``."""
    if not isinstance(token_class, str):
        raise ValueError(
            f"token_class must be a str, got "
            f"{type(token_class).__name__}: {token_class!r}"
        )
    return token_class


def _validate_price_cents(price_cents: object) -> int | None:
    """Return ``price_cents`` if ``None`` or a non-negative ``int``, else raise.

    Rejects ``bool`` and ``float`` so cents stay integer-exact, and rejects
    negative values: a negative per-token price is economically nonsensical for
    an RWA cap table, so it fails loud rather than being silently stored.
    """
    if price_cents is None:
        return None
    if isinstance(price_cents, bool) or not isinstance(price_cents, int):
        raise ValueError(
            f"price_cents must be an int or None, got "
            f"{type(price_cents).__name__}: {price_cents!r}"
        )
    if price_cents < 0:
        raise ValueError(f"price_cents must be >= 0, got {price_cents!r}")
    return price_cents


def normalize_holder(raw: Holder | dict | tuple) -> Holder:
    """Coerce a ``Holder``, ``dict``, or ``tuple`` into a validated ``Holder``.

    Mapping rules:
        - ``Holder``: re-validated and returned as a fresh ``Holder``.
        - ``dict``: keys ``name`` and ``tokens`` are required; ``token_class``
          (or legacy alias ``class``) defaults to ``'common'``; ``price_cents``
          defaults to ``None``.
        - ``tuple``: positional ``(name, tokens[, token_class[, price_cents]])``.

    Args:
        raw: The raw holder representation.

    Returns:
        A validated, frozen :class:`Holder`.

    Raises:
        ValueError: On missing ``name``/``tokens``, unsupported input type,
            bad token type, negative tokens, or bad ``price_cents`` type.
    """
    if isinstance(raw, Holder):
        # token_class is stored verbatim (no falsy->'common' coercion): the
        # contract defaults to 'common' only when the field is *omitted*, and
        # a Holder always carries an explicit value. This keeps the empty-string
        # rule identical across the Holder, dict, and tuple paths.
        return Holder(
            name=_validate_name(raw.name),
            tokens=validate_tokens(raw.tokens),
            token_class=_validate_token_class(raw.token_class),
            price_cents=_validate_price_cents(raw.price_cents),
        )

    if isinstance(raw, dict):
        if "name" not in raw:
            raise ValueError(f"holder dict missing required key 'name': {raw!r}")
        if "tokens" not in raw:
            raise ValueError(f"holder dict missing required key 'tokens': {raw!r}")
        token_class = raw.get("token_class", raw.get("class", "common"))
        if token_class is None:
            token_class = "common"
        return Holder(
            name=_validate_name(raw["name"]),
            tokens=validate_tokens(raw["tokens"]),
            token_class=_validate_token_class(token_class),
            price_cents=_validate_price_cents(raw.get("price_cents")),
        )

    if isinstance(raw, tuple):
        if len(raw) < 2 or len(raw) > 4:
            raise ValueError(
                "holder tuple must be "
                "(name, tokens[, token_class[, price_cents]]), "
                f"got {raw!r}"
            )
        token_class = raw[2] if len(raw) >= 3 and raw[2] is not None else "common"
        price_cents = raw[3] if len(raw) == 4 else None
        return Holder(
            name=_validate_name(raw[0]),
            tokens=validate_tokens(raw[1]),
            token_class=_validate_token_class(token_class),
            price_cents=_validate_price_cents(price_cents),
        )

    raise ValueError(
        f"cannot normalize holder from {type(raw).__name__}: {raw!r}; "
        "expected Holder, dict, or tuple"
    )
