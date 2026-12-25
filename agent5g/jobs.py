"""Runs slow work in the background, one job for each problem at a time."""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger("agent5g")


class Jobs:
    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=2)
        self._now: dict[int, str] = {}  # problem number -> "looking" or "fixing"
        self._lock = threading.Lock()

    def start(self, problem_id: int, kind: str, work: Callable[[], None]) -> bool:
        """Returns False if something is already running for this problem."""
        with self._lock:
            if problem_id in self._now:
                return False
            self._now[problem_id] = kind
        self._pool.submit(self._run, problem_id, work)
        return True

    def _run(self, problem_id: int, work: Callable[[], None]) -> None:
        try:
            work()
        except Exception:
            log.exception("Work on problem %s failed.", problem_id)
        finally:
            with self._lock:
                self._now.pop(problem_id, None)

    def change(self, problem_id: int, kind: str) -> None:
        with self._lock:
            self._now[problem_id] = kind

    def doing(self, problem_id: int) -> str | None:
        with self._lock:
            return self._now.get(problem_id)

    def stop(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
