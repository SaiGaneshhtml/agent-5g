"""Checks every service again and again, and decides what is really broken. No AI here."""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from .checks import Checker, DockerOffline, Result
from .config import App, all_needs
from .diary import Diary, now

FAILS_BEFORE_ALERT = 2
OnBroken = Callable[[int], None]
log = logging.getLogger("agent5g")


class AppWatcher:
    """Remembers what is going on in one app."""

    def __init__(self, app: App, checker: Checker, diary: Diary, on_broken: OnBroken = lambda _: None):
        self.on_broken = on_broken  # called with the number of the problem
        self.app, self.checker, self.diary = app, checker, diary
        needs = {s.name: s.needs for s in app.services}
        self.needs = {s.name: all_needs(s.name, needs) for s in app.services}
        self.fails = {s.name: 0 for s in app.services}
        self.last_good: dict[str, str] = {}  # when each service last passed a check
        self.view: dict = {"name": app.name, "docker": True, "checked": None, "services": []}

    def check(self) -> None:
        began = now()
        try:
            with ThreadPoolExecutor(max_workers=8) as pool:
                answers = pool.map(lambda s: self.checker.service(self.app, s), self.app.services)
                results = {s.name: r for s, r in zip(self.app.services, answers)}
        except DockerOffline:
            # We cannot see the containers, so do not blame any of them.
            self.view = {**self.view, "docker": False, "checked": now()}
            return
        self.last_good |= {name: began for name, r in results.items() if r.health == "ok"}
        self.decide(results)

    def decide(self, results: dict[str, Result]) -> None:
        paused = self.diary.is_paused(self.app.name)
        failing = {name for name, r in results.items() if r.health == "failing"}
        services, broken = [], []
        for service in self.app.services:
            name, result = service.name, results[service.name]
            # If something it needs is failing, that is the cause. Do not blame this one.
            causes = [s for s in self.app.services if s.name in self.needs[name] & failing]
            roots = [s.label for s in causes if not self.needs[s.name] & failing]

            if result.health == "ok" or causes or paused:
                self.fails[name] = 0
            elif result.health == "failing":
                self.fails[name] += 1
            # "starting" leaves the count alone, so a crash loop is still noticed.

            if result.health == "ok":
                state = "ok"
                self.diary.close(self.app.name, name)
            elif result.health == "starting":
                state = "starting"
            elif causes:
                state = "affected"
                self.diary.close(self.app.name, name)
            elif self.fails[name] >= FAILS_BEFORE_ALERT:
                state = "broken"
                broken.append(self.diary.open(self.app.name, name, result.reason, self.last_good.get(name)))
            else:
                state = "down" if paused else "checking"

            services.append(
                {"name": name, "label": service.label, "state": state, "reason": result.reason, "because": roots if state == "affected" else []}
            )
        self.view = {"name": self.app.name, "docker": True, "checked": now(), "services": services}
        for problem_id in broken:
            self.on_broken(problem_id)


class Watcher:
    """Runs in the background, like setInterval in JavaScript."""

    def __init__(self, apps: list[App], checker: Checker, diary: Diary, seconds: float = 10, on_broken: OnBroken = lambda _: None):
        self.apps = [AppWatcher(a, checker, diary, on_broken) for a in apps]
        self.seconds = seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=15)

    def _run(self) -> None:
        while not self._stop.is_set():
            for app in self.apps:
                try:
                    app.check()
                except Exception:
                    log.exception("Checking %s failed. Trying again soon.", app.app.name)
            self._stop.wait(self.seconds)
