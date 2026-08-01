"""Content-addressed SQLite cache for ChatResult objects.

Thread-safe for single-process use via a global lock. Schema stores the
ChatResult fields plus a timestamp for potential TTL policies later.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from zerocost_gateway.base import ChatResult


@dataclass(slots=True)
class _CacheConfig:
    path: Path


def _resolve_path() -> Path:
    env = os.getenv("ZGW_CACHE_PATH")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".zgw" / "cache.db"


class Cache:
    """SQLite-backed cache keyed by message hash (content-addressed)."""

    _lock = threading.RLock()
    _local = threading.local()

    def __init__(self, path: Optional[Path] = None) -> None:
        self._config = _CacheConfig(path or _resolve_path())
        self._config.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._init_db()

    def _conn(self) -> sqlite3.Connection:
        """Get or create a thread-local connection."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(
                self._config.path,
                check_same_thread=False,
            )
            self._local.conn.execute("PRAGMA journal_mode=WAL;")
            self._local.conn.execute("PRAGMA busy_timeout=5000;")
        return self._local.conn

    def _init_db(self) -> None:
        conn = self._conn()
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY,
                text TEXT NOT NULL,
                usage TEXT NOT NULL,
                cost_usd REAL NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                created_at REAL NOT NULL DEFAULT (strftime('%s', 'now'))
            )
            """
        )
        conn.commit()

    def get(self, key: str) -> Optional[ChatResult]:
        """Retrieve a cached ChatResult by key, or None if missing."""
        with self._lock:
            conn = self._conn()
            cur = conn.execute(
                "SELECT text, usage, cost_usd, provider, model FROM cache WHERE key = ?",
                (key,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            text, usage_json, cost_usd, provider, model = row
            import json
            usage = json.loads(usage_json)
            return ChatResult(
                text=text,
                usage=usage,
                cost_usd=cost_usd,
                provider=provider,
                model=model,
            )

    def put(self, key: str, result: ChatResult) -> None:
        """Store a ChatResult under the given key (upsert)."""
        import json
        with self._lock:
            conn = self._conn()
            conn.execute(
                """
                INSERT INTO cache (key, text, usage, cost_usd, provider, model)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    text = excluded.text,
                    usage = excluded.usage,
                    cost_usd = excluded.cost_usd,
                    provider = excluded.provider,
                    model = excluded.model,
                    created_at = strftime('%s', 'now')
                """,
                (
                    key,
                    result.text,
                    json.dumps(result.usage),
                    result.cost_usd,
                    result.provider,
                    result.model,
                ),
            )
            conn.commit()

    def close(self) -> None:
        """Close the thread-local connection if open."""
        with self._lock:
            if hasattr(self._local, "conn") and self._local.conn is not None:
                self._local.conn.close()
                self._local.conn = None
