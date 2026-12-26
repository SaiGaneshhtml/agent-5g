import pytest
from fastapi.testclient import TestClient

from agent5g.checks import Checker, DockerOffline, Result, read_state, read_states
from agent5g.config import App, load_apps
from agent5g.diary import Diary
from agent5g.main import create_app
from agent5g.watcher import AppWatcher

OK, BAD, START = Result("ok", "Running"), Result("failing", "Stopped"), Result("starting", "Starting")

SHOP = {
    "name": "Shop",
    "project": "shop",
    "services": [
        {"name": "db", "label": "Database"},
        {"name": "api", "label": "API", "needs": ["db"]},
        {"name": "page", "label": "Page", "needs": ["api"]},
    ],
}


@pytest.fixture
def shop(tmp_path):
    return AppWatcher(App.model_validate(SHOP), Checker(), Diary(str(tmp_path / "d.db")))


def step(shop, db=OK, api=OK, page=OK):
    shop.decide({"db": db, "api": api, "page": page})
    return {s["name"]: s["state"] for s in shop.view["services"]}


def test_healthy_app_gives_no_alert(shop):
    for _ in range(5):
        assert set(step(shop).values()) == {"ok"}
    assert shop.diary.recent() == []


def test_one_failure_is_not_a_problem(shop):
    assert step(shop, db=BAD)["db"] == "checking"
    step(shop)
    assert step(shop, db=BAD)["db"] == "checking"
    assert shop.diary.recent() == []


def test_only_the_root_cause_is_blamed(shop):
    for _ in range(4):
        states = step(shop, BAD, BAD, BAD)
    assert states == {"db": "broken", "api": "affected", "page": "affected"}
    assert shop.view["services"][2]["because"] == ["Database"]
    assert [p["service"] for p in shop.diary.recent()] == ["db"]


def test_api_noticed_first_is_still_not_blamed(shop):
    step(shop, api=BAD)
    step(shop, db=BAD, api=BAD)
    step(shop, db=BAD, api=BAD)
    assert [p["service"] for p in shop.diary.recent()] == ["db"]


def test_recovery_closes_the_problem(shop):
    step(shop, db=BAD), step(shop, db=BAD), step(shop)
    assert shop.diary.recent()[0]["ended"]
    assert shop.diary.open_services("Shop") == set()


def test_crash_loop_is_noticed_between_restarts(shop):
    step(shop, api=BAD), step(shop, api=START)
    assert step(shop, api=BAD)["api"] == "broken"


def test_restart_of_agent_keeps_one_open_problem(shop):
    step(shop, db=BAD), step(shop, db=BAD)
    again = AppWatcher(shop.app, shop.checker, shop.diary)
    step(again, db=BAD), step(again, db=BAD)
    assert len(shop.diary.recent()) == 1


def test_docker_offline_blames_nobody(shop):
    class Offline(Checker):
        def service(self, app, service):
            raise DockerOffline()

    shop.checker = Offline()
    shop.check(), shop.check(), shop.check()
    assert shop.view["docker"] is False
    assert shop.diary.recent() == []


@pytest.mark.parametrize(
    "state, health, words",
    [
        ({"Status": "running"}, "ok", "Running"),
        ({"Status": "running", "Health": {"Status": "starting"}}, "starting", "Starting"),
        ({"Status": "running", "Health": {"Status": "unhealthy"}}, "failing", "unhealthy"),
        ({"Status": "exited", "ExitCode": 0}, "failing", "stopped (exit code 0)"),
        ({"Status": "exited", "ExitCode": 137, "OOMKilled": True}, "failing", "out of memory"),
        ({"Status": "restarting", "ExitCode": 1}, "failing", "keeps crashing"),
        ({"Status": "paused"}, "failing", "frozen"),
    ],
)
def test_container_states(state, health, words):
    result = read_state(state)
    assert result.health == health and words in result.reason


def test_missing_container_and_one_bad_copy():
    assert read_states([]).health == "failing"
    assert read_states([{"Status": "running"}, {"Status": "exited", "ExitCode": 1}]).health == "failing"


@pytest.mark.parametrize(
    "text, message",
    [
        ("name: A\nproject: a\nservices: [{name: x, label: X, needs: [y]}]", "not in the list"),
        ("name: A\nproject: a\nservices: [{name: x, label: X, needs: [x]}]", "needing itself"),
        ("name: A\nproject: a\nservices: [{name: x, label: X, ulr: http://a}]", "ulr"),
        ("name: [", "Please fix bad.yaml"),
    ],
)
def test_mistakes_in_the_file_are_explained(tmp_path, text, message):
    (tmp_path / "bad.yaml").write_text(text)
    with pytest.raises(SystemExit, match=message):
        load_apps(tmp_path)


def test_page_status_and_wrong_host(tmp_path):
    (tmp_path / "shop.yaml").write_text("name: Shop\nproject: shop\nservices: [{name: db, label: Database}]")

    class Fine(Checker):
        def service(self, app, service):
            return OK

    api = create_app(tmp_path, str(tmp_path / "d.db"), Fine(), seconds=0.05)
    with TestClient(api, base_url="http://localhost") as client:
        assert "Agent 5G" in client.get("/").text
        assert client.get("/api/status").json()["apps"][0]["name"] == "Shop"
        assert client.get("/api/status", headers={"host": "evil.example"}).status_code == 400
        assert client.get("/api/status", headers={"host": "host.docker.internal:8500"}).status_code == 200  # a watched app in a container
