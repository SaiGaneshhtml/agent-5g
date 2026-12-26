"""Stage 6: the settings file is written from what Docker says, and works inside a container too."""

import pytest
from conftest import World

from agent5g.add import describe, find_apps, write
from agent5g.checks import Checker, Result
from agent5g.config import load_apps

LABEL = "com.docker.compose."


def container(name, state="running", status="Up 2 minutes", ports=(), needs="", project="book-shop", created=1, **labels):
    return {"Labels": {LABEL + "project": project, LABEL + "service": name, LABEL + "depends_on": needs, LABEL + "oneoff": "False", **labels},
            "State": state, "Status": status, "Created": created, "Ports": [{"PrivatePort": a, "PublicPort": b} for a, b in ports]}


class Web(World):
    def __init__(self, *working):
        super().__init__()
        self.working, self.asked = working, []

    def answer(self, address):
        self.asked.append(address)
        return Result("ok" if address in self.working else "failing", ""), ""


SHOP = [container("db", ports=[(5432, 5433)]), container("migrate", "exited", "Exited (0) 2 minutes ago", needs="db:service_started:false", created=2),
        container("api", ports=[(3000, 4000)], needs="db:service_healthy:false,migrate:service_completed_successfully:false", created=3),
        container("api", created=4), container("web-page", ports=[(80, 8080), (80, 8080)], needs="api:service_started:false", created=5)]


def test_the_settings_come_from_docker(tmp_path):
    world = Web("http://localhost:4000/health", "http://localhost:8080", "http://localhost:8080/health")
    settings, left_out = describe(world, "book-shop", SHOP)
    assert settings == {"name": "Book shop", "project": "book-shop", "services": [
        {"name": "db", "label": "Db"},
        {"name": "api", "label": "Api", "url": "http://localhost:4000/health", "needs": ["db"]},
        {"name": "web-page", "label": "Web page", "url": "http://localhost:8080", "needs": ["api"]}]}
    assert left_out == ["migrate"] and not any("5433" in a for a in world.asked)
    write(settings, tmp_path)
    assert load_apps(tmp_path)[0].services[1].needs == ["db"]


def test_a_file_changed_by_hand_is_never_replaced(tmp_path):
    settings, _ = describe(Web(), "book-shop", SHOP)
    file = write(settings, tmp_path)
    file.write_text("mine")
    with pytest.raises(FileExistsError):
        write(settings, tmp_path)
    assert file.read_text() == "mine"


def test_a_crashed_container_is_not_mistaken_for_a_finished_job():
    settings, left_out = describe(Web(), "x", [container("db", "exited", "Exited (1) 1 minute ago")])
    assert [s["name"] for s in settings["services"]] == ["db"] and left_out == []


def test_the_agent_does_not_offer_to_watch_itself(world, monkeypatch):
    found = [container("a"), container("agent", project="agent-5g"), container("run", project="other", **{LABEL + "oneoff": "True"}), {"Labels": {}}]
    monkeypatch.setattr(world, "client", lambda: type("C", (), {"api": type("A", (), {"containers": staticmethod(lambda all: found)})}))
    assert list(find_apps(world)) == ["book-shop"]


def test_localhost_means_the_computer_when_the_agent_runs_in_docker(monkeypatch):
    route = lambda a: str(Checker._route(a))
    assert route("http://localhost:8090/api") == "http://localhost:8090/api"
    monkeypatch.setenv("AGENT_LOCALHOST", "host.docker.internal")
    assert route("http://localhost:8090/api") == "http://host.docker.internal:8090/api"
    assert route("https://example.com/x") == "https://example.com/x"
