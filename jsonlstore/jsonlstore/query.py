"""Pure predicates and selectors over decoded records.

This module is I/O-free. Every function here operates on already-decoded
:data:`~jsonlstore.record.Record` objects (plain JSON-object dicts) and either
builds a reusable predicate or folds an iterable of records into a result.
"""

from __future__ import annotations

from typing import Callable, Iterable

from jsonlstore.record import Record

__all__ = [
    "Predicate",
    "match_field",
    "match_since",
    "match_all",
    "count_by",
]

# A record filter: maps a Record to True (keep) or False (drop).
Predicate = Callable[[Record], bool]


def match_field(field: str, value: object) -> Predicate:
    """Build a predicate true when ``record.get(field) == value``.

    A record missing ``field`` yields ``record.get(field) is None`` and so
    only matches when ``value`` is also ``None``.
    """

    def _predicate(record: Record) -> bool:
        return record.get(field) == value

    return _predicate


def match_since(since: float, *, ts_field: str = "ts") -> Predicate:
    """Build a predicate true when ``float(record.get(ts_field, 0)) >= since``.

    Records without ``ts_field`` are treated as timestamp ``0`` and are
    therefore excluded for any positive ``since``.
    """

    def _predicate(record: Record) -> bool:
        return float(record.get(ts_field, 0)) >= since

    return _predicate


def match_all(*predicates: Predicate) -> Predicate:
    """AND-combine ``predicates`` into a single predicate.

    With no predicates the result is always true. Evaluation short-circuits on
    the first predicate that returns falsy.
    """

    def _predicate(record: Record) -> bool:
        return all(p(record) for p in predicates)

    return _predicate


def count_by(records: Iterable[Record], field: str) -> dict[object, int]:
    """Group ``records`` by ``record.get(field)`` and count each group.

    Records missing ``field`` are counted under key ``None``. The returned
    dict preserves the order in which distinct keys were first encountered
    (insertion-ordered).
    """

    counts: dict[object, int] = {}
    for record in records:
        key = record.get(field)
        counts[key] = counts.get(key, 0) + 1
    return counts
