"""Saves problems in one small file with SQLite. It works even when the watched app's database is down."""

import sqlite3
import threading
from datetime import datetime, timezone


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Diary:
    def __init__(self, path: str):
        self._lock = threading.Lock()  # the watcher and the web page use it at the same time
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS problems (
                    id INTEGER PRIMARY KEY,
                    app TEXT NOT NULL,
                    service TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    started TEXT NOT NULL,
                    ended TEXT)"""
            )
            # The database itself refuses a second open problem for the same service.
            self._db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS one_open ON problems(app, service) WHERE ended IS NULL"
            )

    def open(self, app: str, service: str, reason: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO problems (app, service, reason, started) VALUES (?, ?, ?, ?)",
                (app, service, reason, now()),
            )

    def close(self, app: str, service: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE problems SET ended = ? WHERE app = ? AND service = ? AND ended IS NULL",
                (now(), app, service),
            )

    def open_services(self, app: str) -> set[str]:
        with self._lock:
            rows = self._db.execute("SELECT service FROM problems WHERE app = ? AND ended IS NULL", (app,))
            return {r["service"] for r in rows}

    def recent(self, limit: int = 20) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM problems ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows]
