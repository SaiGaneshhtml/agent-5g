"""Runs a fix, but only after a signed-in person said yes. This is the only file that changes a container."""

import logging
import time
from datetime import datetime, timedelta, timezone

from .checks import Checker, DockerOffline
from .config import App, Service
from .diary import MAX_TRIES, Diary
from .explainer import Explainer
from .jobs import Jobs

YES_IS_VALID = timedelta(minutes=10)
log = logging.getLogger("agent5g")


class Refused(Exception):
    """The fix may not run. The text says why."""


class Fixer:
    def __init__(self, checker: Checker, diary: Diary, explainer: Explainer, jobs: Jobs, verify_seconds: float = 60, pause_between: float = 3):
        self.checker, self.diary, self.explainer, self.jobs = checker, diary, explainer, jobs
        self.verify_seconds, self.pause_between = verify_seconds, pause_between

    def command(self, problem: dict, action: str) -> str | None:
        """Our code writes the command, never the AI."""
        found = self.explainer.find(problem)
        return f"docker compose -p {found[0].project} {action} {found[1].name}" if found and action in ("start", "restart") else None

    def approve(self, problem_id: int, report_id: int) -> None:
        """Somebody pressed "Fix it for me". Everything is checked again before anything runs."""
        problem, report = self.diary.problem(problem_id), self.diary.report(problem_id)
        if not problem or problem["ended"]:
            raise Refused("This problem is already over.")
        if not report or report["id"] != report_id:
            raise Refused("The explanation changed. Please read it again.")
        if report["action"] not in ("start", "restart"):
            raise Refused("There is no safe action for this problem.")
        if datetime.now(timezone.utc) - datetime.fromisoformat(report["time"]) > YES_IS_VALID:
            raise Refused("This explanation is older than 10 minutes. Press Look again first.")
        found = self.explainer.find(problem)
        if not found:
            raise Refused("This service is not in the settings file.")
        if self.diary.is_paused(problem["app"]):
            raise Refused("This app is paused.")
        try:
            possible = self.checker.possible_action(*found)
        except DockerOffline:
            raise Refused("Docker does not answer. Is Docker Desktop open?") from None
        if possible != report["action"]:
            raise Refused("The situation changed. Wait for the next check, or press Look again.")
        if self.jobs.doing(problem_id):
            raise Refused("I am already working on this.")
        fix_id = self.diary.claim_fix(problem, report_id, possible)
        if fix_id is None:
            raise Refused(f"This was already tried. I stop after {MAX_TRIES} tries in 30 minutes.")
        if not self.jobs.start(problem_id, "fixing", lambda: self._fix(problem, *found, fix_id, possible)):
            self.diary.finish_fix(fix_id, "not run")
            raise Refused("I am already working on this.")

    def _fix(self, problem: dict, app: App, service: Service, fix_id: int, action: str) -> None:
        self.diary.step(problem["id"], f"You said yes. Doing: {action} {service.label}")
        try:
            for c in self.checker.containers(app, service):
                container = self.checker.client().containers.get(c["Id"])
                if action == "restart":
                    container.restart(timeout=10)
                elif c["State"]["Status"] in ("exited", "created"):
                    container.start()
            worked = self._works(app, service)
        except Exception as error:
            log.warning("The fix did not run: %s", type(error).__name__)
            worked = False
        self.diary.finish_fix(fix_id, "fixed" if worked else "failed")
        if worked:
            self.diary.step(problem["id"], f"Checked twice: {service.label} is working.")
            self.diary.close(app.name, service.name)
            return
        self.diary.step(problem["id"], f"Checked again: {service.label} is still not working. Looking for the cause again.")
        self.jobs.change(problem["id"], "looking")
        self.explainer.explain_now(problem)

    def _works(self, app: App, service: Service) -> bool:
        """Only two good checks in a row count as fixed."""
        good, until = 0, time.monotonic() + self.verify_seconds
        while time.monotonic() < until:
            good = good + 1 if self.checker.service(app, service).health == "ok" else 0
            if good == 2:
                return True
            time.sleep(self.pause_between)
        return False
