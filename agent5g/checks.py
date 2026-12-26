"""Looks at the watched app. Everything here only reads. Nothing is ever changed."""

import os
from dataclasses import dataclass
from typing import Literal

import docker
import httpx

from .config import App, Service

Health = Literal["ok", "failing", "starting"]
Action = Literal["start", "restart", "none"]


class DockerOffline(Exception):
    """Docker itself does not answer, so we know nothing about the containers."""


@dataclass
class Result:
    health: Health
    reason: str


class Checker:
    def __init__(self):
        self._docker = None

    def client(self):
        if self._docker is None:
            self._docker = docker.from_env(timeout=5)
        return self._docker

    def containers(self, app: App, service: Service) -> list[dict]:
        """Finds the containers by the labels Docker Compose puts on them."""
        labels = [f"com.docker.compose.project={app.project}", f"com.docker.compose.service={service.name}"]
        try:
            found = self.client().api.containers(all=True, filters={"label": labels})
            # "docker compose run" makes extra one-time containers. They are not the service.
            found = [c for c in found if c["Labels"].get("com.docker.compose.oneoff") != "True"]
            return [self._docker.api.inspect_container(c["Id"]) for c in found]
        except docker.errors.NotFound:
            return []  # it was removed while we were looking
        except Exception as error:
            self._docker = None
            raise DockerOffline(str(error)) from error

    def logs(self, app: App, service: Service, lines: int) -> str:
        parts = []
        for c in self.containers(app, service):
            try:
                raw = self._docker.api.logs(c["Id"], tail=lines, timestamps=True)
            except Exception as error:
                raise DockerOffline(str(error)) from error
            parts.append(raw.decode("utf-8", "replace"))
        return "\n".join(parts)

    @staticmethod
    def _route(address: str) -> httpx.URL:
        """Inside a container, "localhost" is the container itself. So this goes to the computer around it."""
        url, computer = httpx.URL(address), os.environ.get("AGENT_LOCALHOST")
        return url.copy_with(host=computer) if computer and url.host in ("localhost", "127.0.0.1") else url

    def answer(self, address: str) -> tuple[Result, str]:
        """Opens an address. Returns the result and the start of the text it sent back."""
        try:
            response = httpx.get(self._route(address), headers={"Host": httpx.URL(address).netloc.decode()}, timeout=5)
        except httpx.TimeoutException:
            return Result("failing", "No answer in 5 seconds"), ""
        except httpx.HTTPError:
            return Result("failing", "Cannot connect"), ""
        code = response.status_code
        return Result("ok" if code < 400 else "failing", f"Answered {code}"), response.text[:2000]

    def service(self, app: App, service: Service) -> Result:
        """The container first. If it is running, the address must answer too."""
        result = read_states([c["State"] for c in self.containers(app, service)])
        if result.health == "failing" or service.url is None:
            return result
        answer, _ = self.answer(str(service.url))
        if answer.health == "failing" and result.health == "starting":
            return result
        return answer

    def possible_action(self, app: App, service: Service) -> Action:
        """The only fix that makes sense right now. Code decides this, not the AI."""
        found = [c["State"]["Status"] for c in self.containers(app, service)]
        if not found or "restarting" in found:
            return "none"  # nothing to start, or Docker is already restarting it again and again
        if any(s in ("exited", "created") for s in found):
            return "start"
        return "restart" if self.service(app, service).health == "failing" else "none"


def read_states(states: list[dict]) -> Result:
    """Turns what Docker says into one simple answer. The worst copy wins."""
    if not states:
        return Result("failing", "The container does not exist")
    results = [read_state(s) for s in states]
    order = {"failing": 0, "starting": 1, "ok": 2}
    return min(results, key=lambda r: order[r.health])


def read_state(state: dict) -> Result:
    status = state["Status"]
    code = state.get("ExitCode")
    if status == "restarting":
        return Result("failing", f"The container keeps crashing (exit code {code})")
    if status == "paused":
        return Result("failing", "The container is frozen")
    if status != "running":
        memory = ", out of memory" if state.get("OOMKilled") else ""
        return Result("failing", f"The container has stopped (exit code {code}{memory})")
    health = (state.get("Health") or {}).get("Status")
    if health == "unhealthy":
        return Result("failing", "Docker says it is unhealthy")
    if health == "starting":
        return Result("starting", "Starting")
    return Result("ok", "Running")
