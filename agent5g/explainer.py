"""Asks the AI to explain each new problem once. If the AI cannot help, it writes a basic report."""

import logging
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

from .agent import Agent, NoAnswer
from .checks import Checker, DockerOffline
from .config import App, Service
from .diary import Diary
from .tools import Report

AI_USES_PER_HOUR = 10  # protects the free limit if something breaks again and again
log = logging.getLogger("agent5g")


class Explainer:
    def __init__(self, apps: list[App], checker: Checker, diary: Diary, models: list | None = None):
        self.apps = {a.name: a for a in apps}
        self.checker, self.diary = checker, diary
        self.agent = Agent(models, checker, diary) if models else None
        self._pool = ThreadPoolExecutor(max_workers=2)
        self._busy: set[int] = set()
        self._lock = threading.Lock()
        self._ai_times: deque[float] = deque()

    def stop(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def on_broken(self, problem_id: int) -> None:
        """The watcher calls this at every check while something is broken. Only the first call starts work."""
        with self._lock:
            if problem_id in self._busy or self.diary.report(problem_id):
                return
            self._busy.add(problem_id)
        # The AI needs some seconds, so it works in the background and the watching goes on.
        self._pool.submit(self._run, problem_id)

    def _run(self, problem_id: int) -> None:
        try:
            self._explain(self.diary.problem(problem_id))
        except Exception:
            log.exception("Explaining problem %s failed.", problem_id)
        finally:
            with self._lock:
                self._busy.discard(problem_id)

    def _explain(self, problem: dict) -> None:
        app = self.apps[problem["app"]]
        service = next(s for s in app.services if s.name == problem["service"])
        if self.agent is None:
            note = "No AI key is set, so this is a basic check."
        elif not self._ai_allowed():
            note = "The AI was used many times this hour, so this is a basic check."
        else:
            try:
                report, tokens = self.agent.investigate(app, service, problem)
                self.diary.save_report(problem["id"], report.model_dump(), True, tokens)
                return
            except NoAnswer:
                note = "The AI was not sure, so this is a basic check."
            except DockerOffline:
                note = "Docker stopped answering, so this is a basic check."
            except Exception as error:
                # The error text could contain a key, so only its type is written down.
                log.warning("The AI is not available: %s", type(error).__name__)
                note = "The AI is not available right now, so this is a basic check."
        self.diary.step(problem["id"], note)
        self.diary.save_report(problem["id"], self._basic(app, service, problem, note).model_dump(), False, 0)

    def _ai_allowed(self) -> bool:
        with self._lock:
            while self._ai_times and self._ai_times[0] < time.monotonic() - 3600:
                self._ai_times.popleft()
            if len(self._ai_times) >= AI_USES_PER_HOUR:
                return False
            self._ai_times.append(time.monotonic())
            return True

    def _basic(self, app: App, service: Service, problem: dict, note: str) -> Report:
        try:
            action = self.checker.possible_action(app, service)
        except DockerOffline:
            action = "none"
        advice = "Read its logs to find the cause." if action == "none" else f"A {action} may help. If it breaks again, read its logs."
        return Report(cause=f"{problem['reason']}. {note}", impact=f"{service.label} is not working.", confidence="low", proof=[], action=action, advice=advice)
