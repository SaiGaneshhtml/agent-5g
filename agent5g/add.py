"""Writes the settings file for your app by looking at Docker. Run: python -m agent5g.add"""

import os
import sys
from collections import defaultdict
from pathlib import Path

import yaml

from .checks import Checker, DockerOffline
from .config import App

APPS = Path(os.environ.get("AGENT_APPS", Path(__file__).parent.parent / "apps"))
OURSELVES = "agent-5g"
# Databases and queues do not speak HTTP, and some write a warning when somebody tries.
NOT_WEB = {1433, 1521, 3306, 5432, 5672, 6379, 9042, 9092, 11211, 27017}
HEALTH_PATHS = ("/health", "/healthz", "/api/health")
PREFIX = "com.docker.compose."


def find_apps(checker: Checker) -> dict[str, list[dict]]:
    """All containers, grouped by their Docker Compose project."""
    apps = defaultdict(list)
    try:
        for c in checker.client().api.containers(all=True):
            project = c["Labels"].get(PREFIX + "project")
            if project and project != OURSELVES and c["Labels"].get(PREFIX + "oneoff") != "True":
                apps[project].append(c)
    except Exception as error:
        raise DockerOffline(str(error)) from error
    return dict(sorted(apps.items()))


def find_address(checker: Checker, container: dict) -> str | None:
    """Tries the ports that are open on this computer. The main page first, then the usual health addresses."""
    ports = {p["PublicPort"] for p in container.get("Ports", []) if p.get("PublicPort") and p["PrivatePort"] not in NOT_WEB}
    for port in sorted(ports):
        base = f"http://localhost:{port}"
        if checker.answer(base)[0].health == "ok":
            return base
        for path in HEALTH_PATHS:
            if checker.answer(base + path)[0].health == "ok":
                return base + path
    return None


def describe(checker: Checker, project: str, containers: list[dict]) -> tuple[dict, list[str]]:
    """Returns the settings and the names of the services that were left out."""
    found, left_out = {}, []
    for c in sorted(containers, key=lambda c: c["Created"]):
        name = c["Labels"][PREFIX + "service"]
        if name in found or name in left_out:
            continue  # another copy of the same service
        if c["State"] == "exited" and c["Status"].startswith("Exited (0)"):
            left_out.append(name)  # a job that ran once, such as a database migration
            continue
        found[name] = c
    services = []
    for name, c in found.items():
        service = {"name": name, "label": name.replace("-", " ").replace("_", " ").capitalize()}
        if address := find_address(checker, c):
            service["url"] = address
        # Docker writes it like this: "db:service_healthy:false,cache:service_started:false"
        needs = [n.split(":")[0] for n in c["Labels"].get(PREFIX + "depends_on", "").split(",") if n]
        if needs := [n for n in needs if n in found]:
            service["needs"] = needs
        services.append(service)
    return {"name": project.replace("-", " ").replace("_", " ").capitalize(), "project": project, "services": services}, left_out


def write(settings: dict, folder: Path) -> Path:
    App.model_validate(settings)  # the same check as when the agent starts
    file = folder / f"{settings['project']}.yaml"
    # "x" refuses to replace a file that somebody already changed by hand.
    with file.open("x", encoding="utf-8") as out:
        out.write("# Written by agent5g.add. Change the names, add an address, or add what a service needs.\n")
        yaml.safe_dump(settings, out, sort_keys=False, allow_unicode=True)
    return file


def choose(apps: dict) -> str:
    print("Apps that Docker knows:")
    for number, (project, containers) in enumerate(apps.items(), 1):
        running = sum(c["State"] == "running" for c in containers)
        print(f"  {number}. {project} ({running} of {len(containers)} containers running)")
    answer = input("Which one should I watch? Number: ").strip()
    if not answer.isdigit() or not 1 <= int(answer) <= len(apps):
        raise SystemExit("That is not a number from the list. Nothing was changed.")
    return list(apps)[int(answer) - 1]


def main() -> None:
    checker = Checker()
    try:
        apps = find_apps(checker)
    except DockerOffline:
        raise SystemExit("Docker does not answer. Is Docker Desktop open?") from None
    if not apps:
        raise SystemExit("I found no Docker Compose app. Start your app first, then run this again.")
    project = sys.argv[1] if len(sys.argv) > 1 else choose(apps)
    if project not in apps:
        raise SystemExit(f"I cannot find {project}. I know: {', '.join(apps)}")
    if not any(c["State"] == "running" for c in apps[project]):
        raise SystemExit(f"{project} is not running. Start it first, so I can see how it looks when it is healthy.")
    settings, left_out = describe(checker, project, apps[project])
    try:
        file = write(settings, APPS)
    except FileExistsError:
        raise SystemExit(f"apps/{project}.yaml already exists. Change it by hand, or delete it first.") from None
    print(f"\nSaved apps/{file.name}:\n\n{file.read_text(encoding='utf-8')}")
    if left_out:
        print(f"Left out, because they ran once and finished: {', '.join(left_out)}")
    print("Please check it, then restart Agent 5G to start watching.")


if __name__ == "__main__":
    main()
