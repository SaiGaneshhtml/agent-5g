"""Looks at one service. Everything here only reads. Nothing is ever changed."""

from dataclasses import dataclass
from typing import Literal

import docker
import httpx

from .config import App, Service

Health = Literal["ok", "failing", "starting"]


class DockerOffline(Exception):
    """Docker itself does not answer, so we know nothing about the containers."""


@dataclass
class Result:
    health: Health
    reason: str


class Checker:
    def __init__(self):
        self._docker = None

    def container(self, app: App, service: Service) -> Result:
        """Finds the container by the labels Docker Compose puts on it."""
        labels = [f"com.docker.compose.project={app.project}", f"com.docker.compose.service={service.name}"]
        try:
            if self._docker is None:
                self._docker = docker.from_env(timeout=5)
            found = self._docker.api.containers(all=True, filters={"label": labels})
            # "docker compose run" makes extra one-time containers. They are not the service.
            found = [c for c in found if c["Labels"].get("com.docker.compose.oneoff") != "True"]
            states = [self._docker.api.inspect_container(c["Id"])["State"] for c in found]
        except docker.errors.NotFound:
            return Result("failing", "The container was just removed")
        except Exception as error:
            self._docker = None
            raise DockerOffline(str(error)) from error
        return read_states(states)

    def url(self, address: str) -> Result:
        try:
            code = httpx.get(address, timeout=5).status_code
        except httpx.TimeoutException:
            return Result("failing", "No answer in 5 seconds")
        except httpx.HTTPError:
            return Result("failing", "Cannot connect")
        return Result("ok" if code < 400 else "failing", f"Answered {code}")

    def service(self, app: App, service: Service) -> Result:
        """The container first. If it is running, the address must answer too."""
        result = self.container(app, service)
        if result.health == "failing" or service.url is None:
            return result
        answer = self.url(str(service.url))
        if answer.health == "failing" and result.health == "starting":
            return result
        return answer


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
