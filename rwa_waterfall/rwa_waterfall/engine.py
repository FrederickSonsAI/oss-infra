"""Pure allocation algorithm for the rwa_waterfall package.

Walks an ordered sequence of tiers, clamping each tier's claim to the funds
that remain (and to any cap/hurdle), builds per-tier allocations, computes the
leftover remainder, and renders a deterministic plain-English summary.

No I/O. Pure functions over immutable value objects. The central invariant —
``sum(allocation amounts) + remainder == distributable`` — holds exactly for
any valid input because every cent is accounted for in integer arithmetic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .money import Split, format_cents, pct_of, validate_cents
from .tiers import Tier, TierError

__all__ = [
    "DISCLAIMER",
    "Allocation",
    "WaterfallResult",
    "allocate",
    "build_summary",
]

# Regulated-domain disclaimer. This tool models a SIMPLIFIED single-period
# ("European"-style) distribution waterfall: it applies tiers in declaration
# order — return of capital, then preferred return (on the original pool),
# then GP carry (on the residual), then a pro-rata residual split. It does NOT
# implement an IRR-based hurdle, a GP catch-up tier, compounding/accruing
# preferred return, or clawback, and it does not verify any deal against an
# actual limited-partnership or operating agreement. Figures are illustrative
# estimates only.
DISCLAIMER: str = (
    "DISCLAIMER: Informational and illustrative only. This is a simplified "
    "single-period distribution-waterfall estimate and is NOT legal, tax, "
    "securities, accounting, or investment advice. It does not model IRR "
    "hurdles, GP catch-up, accruing/compounding preferred return, or "
    "clawback, and it does not validate any deal against its governing "
    "limited-partnership or operating agreement — those actual terms govern. "
    "Consult qualified legal, tax, and financial professionals before making "
    "any distribution or investment decision."
)

# Tier types whose allocation carries an lp/gp split. The other two types
# (``pref`` and ``return_of_capital``) always have ``split is None``.
_SPLIT_TYPES = frozenset({"carry", "pro_rata"})

# Human-readable labels for the plain-English summary. No raw type tokens
# (e.g. ``pro_rata``) ever leak into rendered output.
_TYPE_LABELS = {
    "pref": "Preferred return",
    "return_of_capital": "Return of capital",
    "carry": "Carried interest",
    "pro_rata": "Pro-rata split",
}


@dataclass(frozen=True)
class Allocation:
    """Per-tier distribution result.

    ``split`` is the ``(lp, gp)`` pair for ``carry``/``pro_rata`` tiers and
    ``None`` for ``pref``/``return_of_capital`` tiers.
    """

    name: str
    type: str
    amount: int
    split: tuple[int, int] | None


@dataclass(frozen=True)
class WaterfallResult:
    """Full immutable distribution result.

    ``disclaimer`` carries the regulated-domain / scope-limitation notice
    (:data:`DISCLAIMER`) and is also appended to ``summary``.
    """

    distributable: int
    allocations: tuple[Allocation, ...]
    remainder: int
    summary: str
    disclaimer: str = DISCLAIMER


def _claim_for(tier: Tier, distributable: int, remaining: int) -> int:
    """Compute a tier's raw claim, before clamping to ``remaining``.

    - ``pref`` claims a percentage of the ORIGINAL pool (``distributable``),
      then is further capped by its optional ``hurdle`` AND its optional
      ``cap`` (both are absolute-cent ceilings; the lower one binds).
    - ``carry`` claims a percentage of the funds that REMAIN, then is further
      capped by its optional ``cap``.
    - ``return_of_capital`` claims its fixed ``cap`` (principal to return).
    - ``pro_rata`` claims everything that remains, capped by its optional
      ``cap`` if that is smaller (a capped sweep tier).

    The returned value is the pre-``remaining`` claim; the caller clamps it to
    ``remaining`` so no tier can ever overdraw the pool. Every branch returns a
    non-negative int (``pct_of`` floors and rejects negative rates; ``cap``/
    ``hurdle`` are validated cents upstream in ``tiers.parse_tier``).

    Raises:
        TierError: if ``tier.type`` is not a recognized type. ``parse_tier``/
            ``validate_tier`` are the gates that produce valid types, so an
            unknown type here is raised loudly (never swallowed) and as the
            same ``TierError`` the parse path uses, for a consistent failure
            type across both entry paths.
    """
    if tier.type == "pref":
        claim = pct_of(distributable, tier.rate_pct)
        # pref is bounded by BOTH hurdle and cap when either is given; the
        # tighter ceiling binds. (CONTRACT: "capped by hurdle ... and by cap".)
        if tier.hurdle is not None:
            claim = min(claim, tier.hurdle)
        if tier.cap is not None:
            claim = min(claim, tier.cap)
        return claim

    if tier.type == "return_of_capital":
        return tier.cap

    if tier.type == "carry":
        claim = pct_of(remaining, tier.rate_pct)
        if tier.cap is not None:
            claim = min(claim, tier.cap)
        return claim

    if tier.type == "pro_rata":
        # Sweeps the rest of the pool, but honors an optional cap ceiling so a
        # capped sweep tier never over-distributes. (CONTRACT: "claims the
        # entire remaining pool (or cap if smaller)".)
        if tier.cap is not None:
            return min(remaining, tier.cap)
        return remaining

    raise TierError(f"unknown tier type: {tier.type!r}")


def allocate(
    distributable: int, tiers: Sequence[Tier], split: Split
) -> WaterfallResult:
    """Core waterfall engine.

    Walks ``tiers`` in order. ``pref`` claims a percentage of the ORIGINAL
    pool; ``carry``/``pro_rata`` claim of the REMAINING funds. Each claim is
    clamped to ``min(claim, remaining[, cap/hurdle])`` so a tier can never
    overdraw. ``carry`` and ``pro_rata`` allocations carry the lp/gp ``split``.

    Guarantees ``sum(allocation amounts) + remainder == distributable`` exactly:
    each ``amount`` is subtracted from a running ``remaining`` that starts at
    ``distributable`` and never goes negative, so the final ``remaining`` is the
    remainder and the books balance.

    Args:
        distributable: total cents available to distribute (validated here).
        tiers: ordered, already-parsed Tier objects (may be empty).
        split: the lp/gp Split applied to carry/pro_rata tiers.

    Returns:
        A frozen WaterfallResult.

    Raises:
        CentsError: if ``distributable`` is not a valid non-negative int.
    """
    distributable = validate_cents(distributable, field="distributable")

    remaining = distributable
    allocations: list[Allocation] = []

    for tier in tiers:
        claim = _claim_for(tier, distributable, remaining)
        # Final clamp: never allocate more than what is left, never negative.
        amount = max(0, min(claim, remaining))

        if tier.type in _SPLIT_TYPES:
            tier_split: tuple[int, int] | None = split.apply(amount)
        else:
            tier_split = None

        allocations.append(
            Allocation(
                name=tier.name,
                type=tier.type,
                amount=amount,
                split=tier_split,
            )
        )
        remaining -= amount

    remainder = remaining
    summary = build_summary(distributable, allocations, remainder)

    return WaterfallResult(
        distributable=distributable,
        allocations=tuple(allocations),
        remainder=remainder,
        summary=summary,
    )


def build_summary(
    distributable: int,
    allocations: Sequence[Allocation],
    remainder: int,
) -> str:
    """Render a deterministic plain-English summary block.

    One readable line per tier showing its name, a human label (never a raw
    type token like ``pro_rata``), and its ``format_cents`` dollar value.
    ``carry``/``pro_rata`` lines append the LP/GP breakdown as
    ``" — LP $.., GP $.."`` (em-dash separator, per CONTRACT.md). A final line
    states the undistributed remainder. Output is fully determined by the
    inputs, so identical inputs always render identical text.

    Returns:
        A non-empty newline-joined string (header + one line per tier +
        remainder line).
    """
    lines: list[str] = [
        f"Distributing {format_cents(distributable)} across "
        f"{len(allocations)} tier(s):"
    ]

    for alloc in allocations:
        label = _TYPE_LABELS.get(alloc.type, alloc.type.replace("_", " "))
        line = f"  {alloc.name} ({label}): {format_cents(alloc.amount)}"
        if alloc.split is not None:
            lp, gp = alloc.split
            line += f" — LP {format_cents(lp)}, GP {format_cents(gp)}"
        lines.append(line)

    lines.append(f"  Remainder undistributed: {format_cents(remainder)}")
    lines.append("")
    lines.append(DISCLAIMER)
    return "\n".join(lines)
