"""jsonlstore — an append-only JSONL event store.

Public surface. Re-exports the facade (:class:`JsonlStore`) plus the
record codec, query helpers, and error types so callers can use the whole
package via ``import jsonlstore``.
"""

from __future__ import annotations

from jsonlstore.errors import CorruptRecordError, JsonlStoreError
from jsonlstore.query import (
    Predicate,
    count_by,
    match_all,
    match_field,
    match_since,
)
from jsonlstore.record import Record, now_ts
from jsonlstore.store import JsonlStore

__all__: list[str] = [
    "JsonlStore",
    "Record",
    "Predicate",
    "match_field",
    "match_since",
    "match_all",
    "count_by",
    "now_ts",
    "JsonlStoreError",
    "CorruptRecordError",
]
