"""Local SQLite store: profile, response cache and run history. Writes are atomic."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (
    ns TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    etag TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY (ns, key)
);
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    data TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    command TEXT NOT NULL,
    started_at REAL NOT NULL,
    data TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path))
        self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    # cache -----------------------------------------------------------------
    def cache_get(self, ns: str, key: str, max_age: float | None = None) -> tuple[str, str | None] | None:
        row = self._conn.execute(
            "SELECT value, etag, created_at FROM cache WHERE ns = ? AND key = ?", (ns, key)
        ).fetchone()
        if row is None:
            return None
        if max_age is not None and time.time() - row[2] > max_age:
            return None
        return row[0], row[1]

    def cache_get_any_age(self, ns: str, key: str) -> tuple[str, str | None] | None:
        return self.cache_get(ns, key, max_age=None)

    def cache_put(self, ns: str, key: str, value: str, etag: str | None = None) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO cache (ns, key, value, etag, created_at) VALUES (?, ?, ?, ?, ?)",
                (ns, key, value, etag, time.time()),
            )

    def cache_touch(self, ns: str, key: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE cache SET created_at = ? WHERE ns = ? AND key = ?", (time.time(), ns, key))

    # profile ---------------------------------------------------------------
    def save_profile(self, data: dict[str, Any]) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO profile (id, data, updated_at) VALUES (1, ?, ?)",
                (json.dumps(data, sort_keys=True), time.time()),
            )

    def load_profile(self) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT data FROM profile WHERE id = 1").fetchone()
        return None if row is None else dict(json.loads(row[0]))

    # runs ------------------------------------------------------------------
    def record_run(self, command: str, data: dict[str, Any]) -> int:
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO runs (command, started_at, data) VALUES (?, ?, ?)",
                (command, time.time(), json.dumps(data, default=str)),
            )
        return int(cur.lastrowid or 0)
