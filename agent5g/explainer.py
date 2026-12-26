"""Asks the AI to explain each new problem once. If the AI cannot help, it writes a basic report."""

import logging
import threading
import time
from collections import deque

from .agent import Agent, NoAnswer
from .checks import Checker, DockerOffline
from .config import App, Service
from .diary import MAX_TRIES, Diary
from .jobs import Jobs
from .memory import Memory
from .tools import Report

AI_USES_PER_HOUR = 10  # protects the free limit if something breaks again and again
log = logging.getLogger("agent5g")


class Explainer:
    def __init__(self, apps: list[App], checker: Checker, diary: Diary, jobs: Jobs, models: list | None = None, memory: Memory | None = None):
        self.apps = {a.name: a for a in apps}
        self.checker, self.diary, self.jobs = checker, diary, jobs
        self.agent = Agent(models, checker, diary, memory) if models else None
        self._lock = threading.Lock()
        self._ai_times: deque[float] = deque()

    def find(self, problem: dict) -> tuple[App, Service] | None:
        app = self.apps.get(problem["app"])
        service = next((s for s in app.services if s.name == problem["service"]), None) if app else None
        return (app, service) if service else None

    def on_broken(self, problem_id: int) -> None:
        """The watcher calls this at every check while something is broken. Only the first call starts work."""
        if self.jobs.doing(problem_id) is None and self.diary.report(problem_id) is None:
            self.look_again(problem_id)

    def look_again(self, problem_id: int) -> bool:
        problem = self.diary.problem(problem_id)
        if not problem or problem["ended"] or not self.find(problem):
            return False
        # The AI needs some seconds, so it works in the background and the watching goes on.
        return self.jobs.start(problem_id, "looking", lambda: self.explain_now(problem))

    def explain_now(self, problem: dict) -> None:
        app, service = self.find(problem)
        if self.agent is None:
            note = "No AI key is set, so this is a basic check."
        elif not self._ai_allowed():
            note = "The AI was used many times this hour, so this is a basic check."
        else:
            try:
                report, tokens = self.agent.investigate(app, service, problem)
                self._save(problem, report, True, tokens)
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
        self._save(problem, self._basic(app, service, problem, note), False, 0)

    def _save(self, problem: dict, report: Report, by_ai: bool, tokens: int) -> None:
        content = report.model_dump()
        if self.diary.tries(problem["app"], problem["service"]) >= MAX_TRIES:
            content["action"] = "none"
            content["advice"] = f"I already ran {MAX_TRIES} fixes here in the last 30 minutes, so I stopped. A person needs to look. {report.advice}"
        self.diary.save_report(problem["id"], content, by_ai, tokens)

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
