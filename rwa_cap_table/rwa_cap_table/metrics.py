"""Read-only ownership, dilution, and concentration math for rwa_cap_table.

This module is the single owner of cap-table *read* math: it turns an
immutable snapshot of holders into ownership percentages, fully-diluted
percentages, per-class aggregates, top-holder slices, and the
Herfindahl-Hirschman concentration index.

Every function here is pure - it never mutates its inputs and never touches
external state. Mutation of the holder set lives in :mod:`rwa_cap_table.ledger`;
this module only reads. All ordering is deterministic (tokens descending, then
the relevant string ascending) so identical inputs always yield identical
output. The only intra-package import is :mod:`rwa_cap_table.models`.
"""

from __future__ import annotations

from .models import ClassBreakdown, Holder, OwnershipRow

__all__ = [
    "ownership_pct",
    "fully_diluted_pct",
    "ownership_rows",
    "class_breakdown",
    "top_holders",
    "hhi",
]

# Number of decimal places percentages are rounded to, per the contract.
_PCT_PRECISION = 6


def ownership_pct(tokens: int, total_issued: int) -> float:
    """Return issued-basis ownership percent, ``0..100`` rounded 6dp.

    Computes ``100.0 * tokens / total_issued``. When ``total_issued`` is ``0``
    (an empty table) there is no issued basis, so ownership is ``0.0``.

    Args:
        tokens: Integer token units held by the holder.
        total_issued: Sum of all issued token balances.

    Returns:
        Ownership percent on the issued basis, rounded to 6 decimal places.
    """
    if total_issued == 0:
        return 0.0
    return round(100.0 * tokens / total_issued, _PCT_PRECISION)


def fully_diluted_pct(tokens: int, total_supply: int) -> float:
    """Return the issued-vs-authorized ownership percent, ``0..100`` rounded 6dp.

    Computes ``100.0 * tokens / total_supply`` on the authorized-supply basis.

    .. warning::
        This is **NOT** the customary corporate fully-diluted-equity figure.
        The conventional fully-diluted denominator also includes the unissued
        option/warrant pool, convertible notes, and SAFEs. This function's
        denominator is strictly the authorized token supply, so the result is
        better read as "issued tokens / authorized supply". Do not treat it as
        a substitute for a real fully-diluted cap-table analysis.

    Args:
        tokens: Integer token units held by the holder.
        total_supply: Authorized total supply (always ``>= 1`` by construction).

    Returns:
        Fully-diluted ownership percent, rounded to 6 decimal places.
    """
    return round(100.0 * tokens / total_supply, _PCT_PRECISION)


def _holder_sort_key(holder: Holder) -> tuple[int, str]:
    """Sort key: tokens descending, then name ascending.

    Negating ``tokens`` gives descending order while keeping the name in plain
    ascending order, so equal-token holders break ties by name (e.g. ``'Anna'``
    before ``'Zed'``).
    """
    return (-holder.tokens, holder.name)


def ownership_rows(
    holders: list[Holder], total_issued: int, total_supply: int
) -> list[OwnershipRow]:
    """Build one :class:`OwnershipRow` per holder, deterministically sorted.

    Each row carries both the issued-basis ``ownership_pct`` and the
    ``fully_diluted_pct`` on the authorized-supply basis. Rows are sorted by
    tokens descending then name ascending.

    Args:
        holders: Snapshot of holders to report on (not mutated).
        total_issued: Sum of all issued token balances.
        total_supply: Authorized total supply.

    Returns:
        A new list of :class:`OwnershipRow`, sorted tokens desc then name asc.
    """
    ordered = sorted(holders, key=_holder_sort_key)
    return [
        OwnershipRow(
            name=holder.name,
            tokens=holder.tokens,
            token_class=holder.token_class,
            ownership_pct=ownership_pct(holder.tokens, total_issued),
            fully_diluted_pct=fully_diluted_pct(holder.tokens, total_supply),
        )
        for holder in ordered
    ]


def class_breakdown(
    holders: list[Holder], total_issued: int
) -> list[ClassBreakdown]:
    """Aggregate holders into per-token-class breakdowns.

    Sums issued tokens and counts holders per ``token_class``, then computes
    the issued-basis ownership percent for each class. Results are sorted by
    tokens descending then ``token_class`` ascending.

    Args:
        holders: Snapshot of holders to aggregate (not mutated).
        total_issued: Sum of all issued token balances.

    Returns:
        A new list of :class:`ClassBreakdown`, sorted tokens desc then
        token_class ascending.
    """
    tokens_by_class: dict[str, int] = {}
    count_by_class: dict[str, int] = {}
    for holder in holders:
        tokens_by_class[holder.token_class] = (
            tokens_by_class.get(holder.token_class, 0) + holder.tokens
        )
        count_by_class[holder.token_class] = (
            count_by_class.get(holder.token_class, 0) + 1
        )

    breakdowns = [
        ClassBreakdown(
            token_class=token_class,
            tokens=tokens,
            holders=count_by_class[token_class],
            ownership_pct=ownership_pct(tokens, total_issued),
        )
        for token_class, tokens in tokens_by_class.items()
    ]
    breakdowns.sort(key=lambda cb: (-cb.tokens, cb.token_class))
    return breakdowns


def top_holders(rows: list[OwnershipRow], n: int) -> list[OwnershipRow]:
    """Return the first ``n`` rows of an already-sorted ownership-row list.

    The input is expected to come from :func:`ownership_rows` and therefore be
    pre-sorted (tokens desc, name asc); this function does not re-sort.

    Args:
        rows: An already-sorted list of :class:`OwnershipRow`.
        n: Number of leading rows to return. Must be ``>= 1``.

    Returns:
        A new list with the first ``n`` rows (all rows if ``n`` exceeds count).

    Raises:
        ValueError: If ``n <= 0``.
    """
    if n <= 0:
        raise ValueError(f"n must be >= 1, got {n!r}")
    return list(rows[:n])


def hhi(rows: list[OwnershipRow]) -> float:
    """Herfindahl-Hirschman Index over issued ownership fractions.

    Computes ``sum((row.ownership_pct / 100) ** 2)`` across rows. The result
    ranges over ``(0, 1]`` for a non-empty table (``1.0`` when one holder owns
    everything issued, ``1/n`` for ``n`` equal holders) and is ``0.0`` for an
    empty list. The value is intentionally **not** rounded.

    .. note::
        This HHI is on a fractional ``(0, 1]`` scale (squared ownership
        *fractions*). The conventional antitrust/economics HHI is reported on a
        ``0-10000`` scale (squared *percentage points*); multiply this value by
        ``10000`` to convert. The fractional scale is internally consistent but
        unconventional - flagged so a domain professional is not surprised by
        ``0.34`` where they expected ``3400``.

    Args:
        rows: Per-holder ownership rows (typically from :func:`ownership_rows`).

    Returns:
        The HHI as a float; ``0.0`` for an empty list.
    """
    if not rows:
        return 0.0
    return sum((row.ownership_pct / 100.0) ** 2 for row in rows)
