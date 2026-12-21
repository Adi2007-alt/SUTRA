"""Lightweight, thread-safe SQLite TTL cache for external database lookups.

The SQLite database file is created lazily on the first read/write/stats call
so importing this package never creates stray runtime artifacts on disk.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

DEFAULT_CACHE_TTL_SECONDS = 86400  # 24 hours
DEFAULT_CACHE_PATH = "data/sutra_cache.sqlite3"


def resolve_default_cache_path() -> Path:
    return Path(os.environ.get("SUTRA_DB_CACHE_PATH", DEFAULT_CACHE_PATH))


class DatabaseCache:
    """Thread-safe SQLite key-value cache with per-entry TTL expiration."""

    def __init__(
        self,
        db_path: Optional[str | Path] = None,
        default_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
    ) -> None:
        self._db_path = Path(db_path) if db_path is not None else resolve_default_cache_path()
        self.default_ttl_seconds = max(1, int(default_ttl_seconds))
        self._lock = threading.Lock()
        self._initialized = False

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=10.0, check_same_thread=False)
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        if not self._initialized:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS db_cache (
                    provider TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    fetched_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    PRIMARY KEY (provider, cache_key)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_db_cache_expires ON db_cache(expires_at)"
            )
            conn.commit()
            self._initialized = True
        return conn

    def get(self, provider: str, key: str) -> Optional[dict[str, Any]]:
        now = time.time()
        with self._lock:
            if not self._db_path.exists():
                return None
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT payload_json, expires_at FROM db_cache WHERE provider = ? AND cache_key = ?",
                    (provider, key),
                ).fetchone()
                if row is None:
                    return None
                payload_json, expires_at = row
                if expires_at <= now:
                    conn.execute(
                        "DELETE FROM db_cache WHERE provider = ? AND cache_key = ?",
                        (provider, key),
                    )
                    conn.commit()
                    return None
                return json.loads(payload_json)
            finally:
                conn.close()

    def set(
        self,
        provider: str,
        key: str,
        payload: dict[str, Any],
        ttl_seconds: Optional[int] = None,
    ) -> None:
        now = time.time()
        ttl = self.default_ttl_seconds if ttl_seconds is None else max(1, int(ttl_seconds))
        expires_at = now + ttl
        serialized = json.dumps(payload, allow_nan=False)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO db_cache (provider, cache_key, payload_json, fetched_at, expires_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(provider, cache_key) DO UPDATE SET
                        payload_json = excluded.payload_json,
                        fetched_at = excluded.fetched_at,
                        expires_at = excluded.expires_at
                    """,
                    (provider, key, serialized, now, expires_at),
                )
                conn.commit()
            finally:
                conn.close()

    def stats(self) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            if not self._db_path.exists():
                return {
                    "cache_path": str(self._db_path),
                    "exists": False,
                    "total_entries": 0,
                    "active_entries": 0,
                    "expired_entries": 0,
                    "by_provider": {},
                    "default_ttl_seconds": self.default_ttl_seconds,
                }
            conn = self._connect()
            try:
                total = conn.execute("SELECT COUNT(*) FROM db_cache").fetchone()[0]
                active = conn.execute(
                    "SELECT COUNT(*) FROM db_cache WHERE expires_at > ?", (now,)
                ).fetchone()[0]
                rows = conn.execute(
                    "SELECT provider, COUNT(*) FROM db_cache WHERE expires_at > ? GROUP BY provider",
                    (now,),
                ).fetchall()
                by_provider = {p: c for p, c in rows}
                return {
                    "cache_path": str(self._db_path),
                    "exists": True,
                    "total_entries": total,
                    "active_entries": active,
                    "expired_entries": max(0, total - active),
                    "by_provider": by_provider,
                    "default_ttl_seconds": self.default_ttl_seconds,
                }
            finally:
                conn.close()

    def clear(self) -> int:
        with self._lock:
            if not self._db_path.exists():
                return 0
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM db_cache")
                conn.commit()
                return cur.rowcount or 0
            finally:
                conn.close()


_DEFAULT_CACHE: Optional[DatabaseCache] = None
_DEFAULT_CACHE_LOCK = threading.Lock()


def get_default_cache() -> DatabaseCache:
    """Return the process-wide default DatabaseCache instance."""
    global _DEFAULT_CACHE
    with _DEFAULT_CACHE_LOCK:
        target = resolve_default_cache_path()
        if _DEFAULT_CACHE is None or _DEFAULT_CACHE.db_path != target:
            _DEFAULT_CACHE = DatabaseCache(db_path=target)
        return _DEFAULT_CACHE
