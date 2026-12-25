"""Reads the files in apps/. One file describes one app to watch."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, model_validator


class Service(BaseModel):
    # extra="forbid" turns a spelling mistake in the file into a clear error.
    model_config = ConfigDict(extra="forbid")

    name: str  # the service name in docker-compose.yml
    label: str  # the name people see, such as "Database"
    url: HttpUrl | None = None  # an address that should answer
    needs: list[str] = []  # services this one cannot work without


class App(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    project: str  # the Docker Compose project name
    services: list[Service] = Field(min_length=1)

    @model_validator(mode="after")
    def check_needs(self):
        names = [s.name for s in self.services]
        if len(names) != len(set(names)):
            raise ValueError("two services have the same name")
        needs = {s.name: s.needs for s in self.services}
        for name, wanted in needs.items():
            for other in wanted:
                if other not in needs:
                    raise ValueError(f'"{name}" needs "{other}", which is not in the list')
            if name in all_needs(name, needs):
                raise ValueError(f'"{name}" ends up needing itself')
        return self


def all_needs(name: str, needs: dict[str, list[str]]) -> set[str]:
    """Everything a service depends on, directly or through another service."""
    found: set[str] = set()
    todo = list(needs[name])
    while todo:
        other = todo.pop()
        if other not in found:
            found.add(other)
            todo.extend(needs.get(other, []))
    return found


def load_apps(folder: Path) -> list[App]:
    apps = []
    for file in sorted(folder.glob("*.yaml")):
        try:
            apps.append(App.model_validate(yaml.safe_load(file.read_text(encoding="utf-8"))))
        except (ValidationError, yaml.YAMLError) as error:
            raise SystemExit(f"Please fix {file.name}:\n{error}")
    if not apps:
        raise SystemExit(f"No apps to watch. Add a .yaml file to {folder}.")
    if len({a.name for a in apps}) != len(apps):
        raise SystemExit("Two files in apps/ use the same app name.")
    return apps
