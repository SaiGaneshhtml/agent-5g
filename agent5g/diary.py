"""Saves problems and their explanations in one small file with SQLite. It works even when the watched app's database is down."""

import json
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
            # What the agent did, one line at a time.
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS steps (
                    id INTEGER PRIMARY KEY,
                    problem_id INTEGER NOT NULL REFERENCES problems(id),
                    time TEXT NOT NULL,
                    text TEXT NOT NULL)"""
            )
            # The explanation, saved as JSON.
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY,
                    problem_id INTEGER NOT NULL REFERENCES problems(id),
                    time TEXT NOT NULL,
                    by_ai INTEGER NOT NULL,
                    tokens INTEGER NOT NULL,
                    content TEXT NOT NULL)"""
            )

    def open(self, app: str, service: str, reason: str) -> int:
        """Saves a problem, or finds the one that is already open. Returns its number."""
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO problems (app, service, reason, started) VALUES (?, ?, ?, ?)",
                (app, service, reason, now()),
            )
            row = self._db.execute(
                "SELECT id FROM problems WHERE app = ? AND service = ? AND ended IS NULL", (app, service)
            ).fetchone()
            return row["id"]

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

    def problem(self, problem_id: int) -> dict:
        with self._lock:
            return dict(self._db.execute("SELECT * FROM problems WHERE id = ?", (problem_id,)).fetchone())

    def step(self, problem_id: int, text: str) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO steps (problem_id, time, text) VALUES (?, ?, ?)", (problem_id, now(), text))

    def steps(self, problem_id: int) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT time, text FROM steps WHERE problem_id = ? ORDER BY id", (problem_id,))
            return [dict(r) for r in rows]

    def save_report(self, problem_id: int, content: dict, by_ai: bool, tokens: int) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO reports (problem_id, time, by_ai, tokens, content) VALUES (?, ?, ?, ?, ?)",
                (problem_id, now(), by_ai, tokens, json.dumps(content)),
            )

    def report(self, problem_id: int) -> dict | None:
        """The newest explanation of a problem."""
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM reports WHERE problem_id = ? ORDER BY id DESC LIMIT 1", (problem_id,)
            ).fetchone()
        return {**json.loads(row["content"]), "by_ai": bool(row["by_ai"]), "tokens": row["tokens"]} if row else None

    def recent(self, limit: int = 20) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM problems ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows]
