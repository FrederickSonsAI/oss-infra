"""SQLite-backed MemoryStore for durable, cross-session agent memory.

This module provides a thread-safe (single-process) persistence layer for Memory
objects using the standard library `sqlite3`. Vectors are stored as JSON text.
All public methods are typed and raise informative exceptions on misuse.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Optional

from amem.base import Memory, cosine, l2_normalize


class MemoryStore:
    """Persistent key-value store for Memory objects with SQLite backend.

    Schema:
        CREATE TABLE memories (
            id       TEXT PRIMARY KEY,
            kind     TEXT NOT NULL,
            text     TEXT NOT NULL,
            metadata TEXT NOT NULL,  -- JSON dict
            ts       REAL NOT NULL,   -- unix epoch
            salience REAL NOT NULL,
            vector   TEXT             -- JSON list[float] or NULL
        );
        CREATE INDEX idx_kind ON memories(kind);
        CREATE INDEX idx_ts ON memories(ts);
        CREATE INDEX idx_salience ON memories(salience);
    """

    _SCHEMA = """
    CREATE TABLE IF NOT EXISTS memories (
        id       TEXT PRIMARY KEY,
        kind     TEXT NOT NULL,
        text     TEXT NOT NULL,
        metadata TEXT NOT NULL,
        ts       REAL NOT NULL,
        salience REAL NOT NULL,
        vector   TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_kind ON memories(kind);
    CREATE INDEX IF NOT EXISTS idx_ts ON memories(ts);
    CREATE INDEX IF NOT EXISTS idx_salience ON memories(salience);
    """

    def __init__(self, db_path: str | Path) -> None:
        """Open (or create) the SQLite database at *db_path*.

        Args:
            db_path: Filesystem path for the SQLite database. Parent directories
                are created if they don't exist.

        Raises:
            OSError: If the database cannot be opened or created.
        """
        self._path = Path(db_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._init_db()

    # --------------------------------------------------------------------- #
    # Connection management
    # --------------------------------------------------------------------- #
    def _get_conn(self) -> sqlite3.Connection:
        """Return a thread-local connection with row_factory=sqlite3.Row."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            conn = sqlite3.connect(self._path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            self._local.conn = conn
        return self._local.conn

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Cursor]:
        """Yield a cursor inside a transaction; commit on success, rollback on error."""
        conn = self._get_conn()
        cur = conn.cursor()
        try:
            yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def _init_db(self) -> None:
        with self._tx() as cur:
            cur.executescript(self._SCHEMA)

    # --------------------------------------------------------------------- #
    # Public API
    # --------------------------------------------------------------------- #
    def add(self, memory: Memory) -> Memory:
        """Insert or replace *memory* in the store and return it.

        Assigns a UUID id and creation timestamp when the caller leaves them
        blank (api.AgentMemory.remember relies on this — without it every memory
        shares PK "" and collides on ON CONFLICT(id), so only the last survives).

        Args:
            memory: Memory instance to persist. Vector is JSON-serialised.
        """
        if not memory.id:
            memory.id = uuid.uuid4().hex
        if not memory.ts:
            memory.ts = time.time()
        vector_json = json.dumps(memory.vector) if memory.vector is not None else None
        with self._tx() as cur:
            cur.execute(
                """
                INSERT INTO memories (id, kind, text, metadata, ts, salience, vector)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    kind=excluded.kind,
                    text=excluded.text,
                    metadata=excluded.metadata,
                    ts=excluded.ts,
                    salience=excluded.salience,
                    vector=excluded.vector
                """,
                (
                    memory.id,
                    memory.kind,
                    memory.text,
                    json.dumps(memory.metadata),
                    memory.ts,
                    memory.salience,
                    vector_json,
                ),
            )
        return memory

    def get(self, id: str) -> Optional[Memory]:
        """Retrieve a single Memory by *id*.

        Returns:
            Memory if found, else None.
        """
        with self._tx() as cur:
            cur.execute("SELECT * FROM memories WHERE id = ?", (id,))
            row = cur.fetchone()
        return self._row_to_memory(row) if row else None

    def all(self) -> List[Memory]:
        """Return all memories ordered by timestamp ascending."""
        with self._tx() as cur:
            cur.execute("SELECT * FROM memories ORDER BY ts ASC")
            rows = cur.fetchall()
        return [self._row_to_memory(r) for r in rows]

    def by_kind(self, kind: str) -> List[Memory]:
        """Return memories of a specific *kind*, ordered by timestamp ascending."""
        with self._tx() as cur:
            cur.execute("SELECT * FROM memories WHERE kind = ? ORDER BY ts ASC", (kind,))
            rows = cur.fetchall()
        return [self._row_to_memory(r) for r in rows]

    def delete(self, id: str) -> bool:
        """Delete a memory by *id*.

        Returns:
            True if a row was deleted, False if *id* did not exist.
        """
        with self._tx() as cur:
            cur.execute("DELETE FROM memories WHERE id = ?", (id,))
            return cur.rowcount > 0

    def prune(self, max_n: int) -> int:
        """Remove lowest-salience memories until at most *max_n* remain.

        Args:
            max_n: Maximum number of memories to keep. Must be >= 0.

        Returns:
            Number of memories actually deleted.
        """
        if max_n < 0:
            raise ValueError("max_n must be non-negative")
        with self._tx() as cur:
            cur.execute("SELECT COUNT(*) FROM memories")
            total = cur.fetchone()[0]
            if total <= max_n:
                return 0
            to_delete = total - max_n
            cur.execute(
                "DELETE FROM memories WHERE id IN (SELECT id FROM memories ORDER BY salience ASC LIMIT ?)",
                (to_delete,),
            )
            return cur.rowcount

    def close(self) -> None:
        """Close the thread-local connection if open."""
        if hasattr(self._local, "conn") and self._local.conn is not None:
            self._local.conn.close()
            self._local.conn = None

    def __enter__(self) -> MemoryStore:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    # --------------------------------------------------------------------- #
    # Helpers
    # --------------------------------------------------------------------- #
    @staticmethod
    def _row_to_memory(row: sqlite3.Row) -> Memory:
        vector = json.loads(row["vector"]) if row["vector"] is not None else None
        return Memory(
            id=row["id"],
            kind=row["kind"],
            text=row["text"],
            metadata=json.loads(row["metadata"]),
            ts=row["ts"],
            salience=row["salience"],
            vector=vector,
        )
