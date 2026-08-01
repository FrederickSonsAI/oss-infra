"""Public PromptCache facade.

This is the only class application code should construct. It composes the pure
key-hashing module (:mod:`promptcache.keys`), the record/stats types
(:mod:`promptcache.models`), and the append-only JSONL persistence layer
(:mod:`promptcache.store`) into a small content-addressed prompt/response cache.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, Optional

from promptcache.keys import make_key
from promptcache.models import CacheStats, Record
from promptcache.store import JsonlStore

__all__ = ["PromptCache"]


class PromptCache:
    """Content-addressed prompt/response cache facade.

    A thin orchestration layer over an internal :class:`JsonlStore`. Keys are
    derived from ``(model, system, prompt, params)`` via
    :func:`promptcache.keys.make_key`, so logically identical requests map to
    the same on-disk record regardless of dict ordering, process, or host.

    TTL semantics: ``ttl_s`` is the lifetime in seconds. ``ttl_s == 0`` means
    records never expire; ``ttl_s < 0`` is invalid. No disk I/O occurs until the
    first cache operation, so constructing against a nonexistent path is cheap
    and side-effect free.
    """

    def __init__(self, path: str, ttl_s: float) -> None:
        """Initialize the cache.

        Args:
            path: Filesystem path of the backing JSONL store (created lazily).
            ttl_s: Record time-to-live in seconds; ``0`` means never expire.

        Raises:
            ValueError: if ``ttl_s`` is negative.
        """
        if ttl_s < 0:
            raise ValueError("ttl_s must be >= 0")
        self._store = JsonlStore(path)
        self._ttl_s: float = ttl_s
        self.hits: int = 0
        self.misses: int = 0
        self.puts: int = 0

    @staticmethod
    def _now(now_s: Optional[float]) -> float:
        """Return ``now_s`` if provided, else the current epoch seconds."""
        return time.time() if now_s is None else now_s

    def key_for(
        self,
        model: str,
        prompt: str,
        system: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Return the cache key for a request without touching disk.

        Pure passthrough to :func:`promptcache.keys.make_key`; identical to the
        key :meth:`get` and :meth:`put` use internally. Performs no I/O, so it
        is safe to call against a nonexistent path.
        """
        return make_key(model, system, prompt, params)

    def get(
        self,
        model: str,
        prompt: str,
        system: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
        now_s: Optional[float] = None,
    ) -> Optional[str]:
        """Return the cached live response for a request, or ``None`` on miss.

        Increments :attr:`hits` on a live hit and :attr:`misses` otherwise
        (including expired records). Does not create the backing file when it is
        absent.
        """
        key = make_key(model, system, prompt, params)
        record = self._store.get(key, self._ttl_s, self._now(now_s))
        if record is None:
            self.misses += 1
            return None
        self.hits += 1
        return record.response

    def put(
        self,
        model: str,
        prompt: str,
        response: str,
        system: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
        now_s: Optional[float] = None,
    ) -> str:
        """Store a response for a request and return its cache key.

        Appends a new :class:`Record` (last-line-wins), increments :attr:`puts`,
        and resets the TTL clock to ``created_s`` (``now_s`` or current time).
        """
        key = make_key(model, system, prompt, params)
        record = Record(
            key=key,
            model=model,
            system=system,
            prompt=prompt,
            params=params or {},
            response=response,
            created_s=self._now(now_s),
        )
        self._store.append(record)
        self.puts += 1
        return key

    def get_or_set(
        self,
        model: str,
        prompt: str,
        producer: Callable[[], str],
        system: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
        now_s: Optional[float] = None,
    ) -> str:
        """Return the cached response, or produce, store, and return it.

        On a live hit, returns the cached value without calling ``producer``. On
        a miss, calls ``producer`` exactly once, stores the result, and returns
        it. The same ``now_s`` is used for both the lookup and the subsequent
        write so behavior is deterministic when a clock is injected.
        """
        now = self._now(now_s)
        cached = self.get(model, prompt, system=system, params=params, now_s=now)
        if cached is not None:
            return cached
        value = producer()
        self.put(model, prompt, value, system=system, params=params, now_s=now)
        return value

    def stats(self, now_s: Optional[float] = None) -> CacheStats:
        """Return a :class:`CacheStats` snapshot at ``now_s``.

        Lifetime ``hits``/``misses``/``puts`` come from this instance; the
        ``live_entries``/``expired_entries``/``corrupt_lines`` describe the
        on-disk store as it stands now.
        """
        now = self._now(now_s)
        records, corrupt_lines = self._store.load()
        live, expired = self._store.count_live_expired(self._ttl_s, now)
        # count_live_expired is the authoritative source for store health; the
        # load() call above provides corrupt_lines without a second full parse.
        del records
        return CacheStats(
            hits=self.hits,
            misses=self.misses,
            puts=self.puts,
            live_entries=live,
            expired_entries=expired,
            corrupt_lines=corrupt_lines,
        )

    def purge_expired(self, now_s: Optional[float] = None) -> int:
        """Compact the store, dropping expired and superseded records.

        Delegates to :meth:`JsonlStore.compact`, which keeps the newest
        non-expired record per key. Returns the number of records dropped. Live
        entries are unaffected; the on-disk line count shrinks.
        """
        return self._store.compact(self._ttl_s, self._now(now_s))
