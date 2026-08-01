"""Tier value-object plus dict parsing and validation for rwa_waterfall.

Normalizes loosely-typed user tier specs (plain dicts) into frozen,
validated :class:`Tier` objects. Sits one level above :mod:`money` in the
dependency graph and imports only from it (plus stdlib).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .money import CentsError, validate_cents

__all__ = [
    "TierError",
    "TIER_TYPES",
    "Tier",
    "parse_tier",
    "parse_tiers",
    "validate_tier",
]


class TierError(ValueError):
    """Raised on an invalid or unknown tier spec."""


TIER_TYPES: tuple[str, ...] = ("pref", "return_of_capital", "carry", "pro_rata")
"""The four allowed tier type strings."""


# Tier types that require a ``rate_pct`` field.
_RATE_REQUIRED: frozenset[str] = frozenset({"pref", "carry"})
# Tier types that require a ``cap`` field.
_CAP_REQUIRED: frozenset[str] = frozenset({"return_of_capital"})
# All recognized keys in a tier spec mapping.
_KNOWN_KEYS: frozenset[str] = frozenset({"name", "type", "rate_pct", "hurdle", "cap"})

# Which optional fields each tier type is allowed to carry. A field supplied on
# a type that does not honor it is rejected at parse time rather than silently
# swallowed — the engine must never drop a user-supplied ceiling (Hard Rule 2).
# Per CONTRACT: only ``pref`` uses ``hurdle``; ``rate_pct`` belongs to
# ``pref``/``carry``; ``cap`` is valid on every type.
_ALLOWED_FIELDS: dict[str, frozenset[str]] = {
    "pref": frozenset({"rate_pct", "hurdle", "cap"}),
    "return_of_capital": frozenset({"cap"}),
    "carry": frozenset({"rate_pct", "cap"}),
    "pro_rata": frozenset({"cap"}),
}


@dataclass(frozen=True)
class Tier:
    """Normalized immutable tier.

    Fields:
        name: Human-readable label for the tier.
        type: One of :data:`TIER_TYPES`.
        rate_pct: Percent rate (int or float) for ``pref``/``carry`` tiers;
            ``None`` otherwise.
        hurdle: Optional cent ceiling on the claim — valid only for ``pref``
            tiers (rejected on other types at parse time), validated as cents.
        cap: Optional cent ceiling on the claim; required for
            ``return_of_capital`` and honored on every tier type.
    """

    name: str
    type: str
    rate_pct: int | float | None = None
    hurdle: int | None = None
    cap: int | None = None


def _validate_rate_pct(value: object) -> int | float:
    """Return ``value`` if it is a real number in ``[0, 100]`` (no bool).

    A ``rate_pct`` is a percentage of a pool, so anything above ``100`` is
    almost always a user error (e.g. entering 2000 for 20%). It is rejected
    here rather than silently clamped downstream, so a fat-fingered rate fails
    loud instead of quietly distributing the whole pool. ``inf``/``nan`` are
    rejected (they are out of range / not finite).

    Raises:
        TierError: if ``value`` is a bool, not a number, NaN/Inf, negative,
            or greater than 100.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TierError(
            f"rate_pct must be a number in [0, 100], got "
            f"{type(value).__name__} {value!r}"
        )
    # Reject NaN/Inf explicitly: NaN fails every comparison (so the range check
    # below would pass it through) and Inf is out of range. Both are invalid
    # percentages and must not reach the arithmetic core.
    if isinstance(value, float) and not math.isfinite(value):
        raise TierError(f"rate_pct must be a finite number, got {value!r}")
    if value < 0:
        raise TierError(f"rate_pct must be non-negative, got {value!r}")
    if value > 100:
        raise TierError(
            f"rate_pct must be a percentage in [0, 100], got {value!r}"
        )
    return value


def parse_tier(spec: Mapping[str, object]) -> Tier:
    """Validate and normalize one tier dict into a frozen :class:`Tier`.

    Required fields per type:
        * ``rate_pct`` for ``pref`` and ``carry``
        * ``cap`` for ``return_of_capital``

    ``hurdle`` and ``cap``, when present, are validated as non-negative
    integer cents via :func:`money.validate_cents`. Unknown keys are
    rejected to fail loud on typos.

    Raises:
        TierError: for a non-mapping spec, a missing/blank ``name``, an
            unknown ``type``, an unknown key, a missing required field, or
            an invalid ``rate_pct``/``hurdle``/``cap``.
    """
    if not isinstance(spec, Mapping):
        raise TierError(
            f"tier spec must be a mapping, got {type(spec).__name__} {spec!r}"
        )

    unknown = set(spec.keys()) - _KNOWN_KEYS
    if unknown:
        raise TierError(f"tier spec has unknown key(s): {sorted(unknown)!r}")

    name = spec.get("name")
    if not isinstance(name, str) or not name:
        raise TierError(f"tier 'name' must be a non-empty str, got {name!r}")

    tier_type = spec.get("type")
    if tier_type not in TIER_TYPES:
        raise TierError(
            f"tier 'type' must be one of {TIER_TYPES!r}, got {tier_type!r}"
        )

    # Reject any optional field this type does not honor. ``name``/``type`` are
    # always allowed; everything else must be in the type's allowed set, and a
    # disallowed field that is actually present (non-None) fails loud here so a
    # user-supplied ceiling is never silently ignored downstream. Example: a
    # ``hurdle`` on a ``carry`` tier (carry honors only ``cap``).
    allowed = _ALLOWED_FIELDS[tier_type]
    for field in ("rate_pct", "hurdle", "cap"):
        if field not in allowed and spec.get(field) is not None:
            raise TierError(
                f"tier type {tier_type!r} does not support field {field!r}; "
                f"allowed optional fields: {sorted(allowed)!r}"
            )

    rate_pct: int | float | None = None
    if "rate_pct" in spec:
        rate_pct = _validate_rate_pct(spec["rate_pct"])
    if tier_type in _RATE_REQUIRED and rate_pct is None:
        raise TierError(f"tier type {tier_type!r} requires 'rate_pct'")

    hurdle: int | None = None
    if "hurdle" in spec and spec["hurdle"] is not None:
        try:
            hurdle = validate_cents(spec["hurdle"], field="hurdle")
        except CentsError as exc:
            raise TierError(str(exc)) from exc

    cap: int | None = None
    if "cap" in spec and spec["cap"] is not None:
        try:
            cap = validate_cents(spec["cap"], field="cap")
        except CentsError as exc:
            raise TierError(str(exc)) from exc
    if tier_type in _CAP_REQUIRED and cap is None:
        raise TierError(f"tier type {tier_type!r} requires 'cap'")

    return Tier(
        name=name,
        type=tier_type,
        rate_pct=rate_pct,
        hurdle=hurdle,
        cap=cap,
    )


def validate_tier(tier: Tier) -> Tier:
    """Re-validate an already-constructed :class:`Tier` through the parse gate.

    A :class:`Tier` can be built directly (bypassing :func:`parse_tier`), which
    leaves its fields unchecked — e.g. ``Tier(type="bogus")`` or
    ``Tier(type="pref", rate_pct=None)``. This routes such an instance back
    through the single validation gate so a malformed tier fails loud with a
    :class:`TierError` (the same type :func:`parse_tier` raises), rather than
    surfacing later as a ``CentsError`` or a bare ``ValueError`` from the engine.

    Only the optional fields that the tier's type actually honors are forwarded,
    so a re-validated Tier never trips the "type does not support field" check
    on a default-``None`` field. The returned Tier is the normalized result.

    Raises:
        TierError: if ``tier`` is not a :class:`Tier`, or its fields are
            invalid (unknown type, missing required field, out-of-range
            ``rate_pct``, non-cents ``hurdle``/``cap``, etc.).
    """
    if not isinstance(tier, Tier):
        raise TierError(
            f"expected a Tier instance, got {type(tier).__name__} {tier!r}"
        )

    spec: dict[str, object] = {"name": tier.name, "type": tier.type}
    # Only forward optional fields this type honors (and only when set), so a
    # stray default-None on a field the type rejects does not falsely fail.
    allowed = _ALLOWED_FIELDS.get(tier.type)
    if allowed is None:
        # Unknown type — let parse_tier raise the canonical TierError for it.
        return parse_tier(spec)
    if "rate_pct" in allowed and tier.rate_pct is not None:
        spec["rate_pct"] = tier.rate_pct
    if "hurdle" in allowed and tier.hurdle is not None:
        spec["hurdle"] = tier.hurdle
    if "cap" in allowed and tier.cap is not None:
        spec["cap"] = tier.cap
    return parse_tier(spec)


def parse_tiers(specs: Sequence[Mapping[str, object]]) -> list[Tier]:
    """Map :func:`parse_tier` over ``specs`` preserving order; empty allowed.

    Raises:
        TierError: if ``specs`` is not a sequence, or any element is invalid.
    """
    if isinstance(specs, (str, bytes)) or not isinstance(specs, Sequence):
        raise TierError(
            f"tiers must be a sequence of mappings, got {type(specs).__name__}"
        )
    return [parse_tier(spec) for spec in specs]
