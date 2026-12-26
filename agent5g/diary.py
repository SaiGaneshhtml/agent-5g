"""Saves problems and their explanations in one small file with SQLite. It works even when the watched app's database is down."""

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

MAX_TRIES = 2
TRY_WINDOW = timedelta(minutes=30)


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
            # The last good check before a problem began.
            self._db.execute("CREATE TABLE IF NOT EXISTS last_good (problem_id INTEGER PRIMARY KEY REFERENCES problems(id), time TEXT NOT NULL)")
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
            # UNIQUE means that one yes can never run two fixes.
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS fixes (
                    id INTEGER PRIMARY KEY,
                    problem_id INTEGER NOT NULL REFERENCES problems(id),
                    report_id INTEGER NOT NULL UNIQUE REFERENCES reports(id),
                    app TEXT NOT NULL,
                    service TEXT NOT NULL,
                    action TEXT NOT NULL,
                    time TEXT NOT NULL,
                    result TEXT NOT NULL)"""
            )
            self._db.execute("CREATE TABLE IF NOT EXISTS paused (app TEXT PRIMARY KEY)")
            # "Later" was pressed. One reminder for each problem.
            self._db.execute("CREATE TABLE IF NOT EXISTS reminders (problem_id INTEGER PRIMARY KEY, at TEXT NOT NULL)")
            # The numbers of each searchable text, see memory.py. They can always be made again.
            self._db.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, mark TEXT NOT NULL, numbers BLOB NOT NULL)")
            # A fix that was cut off when the agent stopped must not look like it is still running.
            self._db.execute("UPDATE fixes SET result = 'unknown' WHERE result = 'running'")

    def open(self, app: str, service: str, reason: str, last_good: str | None = None) -> int:
        """Saves a problem, or finds the one that is already open. Returns its number."""
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO problems (app, service, reason, started) VALUES (?, ?, ?, ?)",
                (app, service, reason, now()),
            )
            row = self._db.execute(
                "SELECT id FROM problems WHERE app = ? AND service = ? AND ended IS NULL", (app, service)
            ).fetchone()
            if last_good:
                self._db.execute("INSERT OR IGNORE INTO last_good VALUES (?, ?)", (row["id"], last_good))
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

    def problem(self, problem_id: int) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT p.*, g.time AS last_good FROM problems p LEFT JOIN last_good g ON g.problem_id = p.id WHERE p.id = ?", (problem_id,)).fetchone()
        return dict(row) if row else None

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
        if row is None:
            return None
        return {**json.loads(row["content"]), "id": row["id"], "time": row["time"], "by_ai": bool(row["by_ai"]), "tokens": row["tokens"]}

    def recent(self, limit: int = 20) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM problems ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows]

    def explained(self, limit: int = 200) -> list[dict]:
        """Problems that are over, with their last AI explanation and their fixes. The newest come first."""
        with self._lock:
            rows = self._db.execute(
                """SELECT p.*, r.content FROM problems p JOIN reports r
                   ON r.id = (SELECT MAX(id) FROM reports WHERE problem_id = p.id AND by_ai = 1)
                   WHERE p.ended IS NOT NULL ORDER BY p.id DESC LIMIT ?""", (limit,)).fetchall()
        return [{**{k: r[k] for k in ("id", "app", "service", "reason", "started")}, **{k: v for k, v in json.loads(r["content"]).items() if k in ("cause", "advice")},
                 "fixes": self.fixes(r["id"])} for r in rows]

    def vectors(self) -> dict[str, tuple[str, bytes]]:
        with self._lock:
            return {r["key"]: (r["mark"], r["numbers"]) for r in self._db.execute("SELECT * FROM vectors")}

    def save_vectors(self, rows: list[tuple[str, str, bytes]]) -> None:
        with self._lock, self._db:
            self._db.executemany("INSERT OR REPLACE INTO vectors VALUES (?, ?, ?)", rows)

    def forget_vectors(self, keys: set[str]) -> None:
        with self._lock, self._db:
            self._db.executemany("DELETE FROM vectors WHERE key = ?", [(k,) for k in keys])

    def tries(self, app: str, service: str) -> int:
        """How many fixes ran for this service in the last 30 minutes."""
        since = (datetime.now(timezone.utc) - TRY_WINDOW).isoformat(timespec="seconds")
        with self._lock:
            return self._db.execute(
                "SELECT COUNT(*) FROM fixes WHERE app = ? AND service = ? AND time >= ?", (app, service, since)
            ).fetchone()[0]

    def claim_fix(self, problem: dict, report_id: int, action: str) -> int | None:
        """Uses up one yes. Returns None if it was already used, or after two tries."""
        with self._lock, self._db:
            since = (datetime.now(timezone.utc) - TRY_WINDOW).isoformat(timespec="seconds")
            # Counting and saving happen in one statement, so two fast clicks cannot both pass.
            row = self._db.execute(
                """INSERT OR IGNORE INTO fixes (problem_id, report_id, app, service, action, time, result)
                   SELECT ?, ?, ?, ?, ?, ?, 'running'
                   WHERE (SELECT COUNT(*) FROM fixes WHERE app = ? AND service = ? AND time >= ?) < ?""",
                (problem["id"], report_id, problem["app"], problem["service"], action, now(),
                 problem["app"], problem["service"], since, MAX_TRIES),
            )
            return row.lastrowid if row.rowcount == 1 else None

    def finish_fix(self, fix_id: int, result: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE fixes SET result = ? WHERE id = ?", (result, fix_id))

    def fixes(self, problem_id: int) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT action, time, result FROM fixes WHERE problem_id = ? ORDER BY id", (problem_id,))
            return [dict(r) for r in rows]

    def later(self, problem_id: int, minutes: int = 10) -> bool:
        """Reminds once. A second "later" for the same problem is refused."""
        at = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")
        with self._lock, self._db:
            return self._db.execute("INSERT OR IGNORE INTO reminders VALUES (?, ?)", (problem_id, at)).rowcount == 1

    def remind_at(self, problem_id: int) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT at FROM reminders WHERE problem_id = ?", (problem_id,)).fetchone()
        return row["at"] if row else None

    def set_paused(self, app: str, paused: bool) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO paused VALUES (?)" if paused else "DELETE FROM paused WHERE app = ?", (app,))

    def is_paused(self, app: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM paused WHERE app = ?", (app,)).fetchone() is not None
