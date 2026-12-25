"""Stage 3: nothing runs without a yes, and every yes is checked again."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import yaml
from conftest import SHOP, FakeAI, report
from fastapi.testclient import TestClient

from agent5g.auth import hash_password
from agent5g.diary import Diary
from agent5g.explainer import Explainer
from agent5g.fixer import Fixer, Refused
from agent5g.jobs import Jobs
from agent5g.main import create_app
from agent5g.setup import save
from agent5g.watcher import AppWatcher

ORIGIN = {"origin": "http://localhost"}


def wait(check, seconds=5):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if value := check():
            return value
        time.sleep(0.01)
    raise AssertionError("Waited too long")


@pytest.fixture
def make(shop, world, diary):
    made = []

    def build(ai=None):
        jobs = Jobs()
        made.append(jobs)
        return Fixer(world, diary, Explainer([shop], world, diary, jobs, [ai] if ai else None), jobs, verify_seconds=0.2, pause_between=0.01)
    yield build
    for jobs in made:
        jobs.stop()


def broken(fixer, diary, world, name="db"):
    world.stop(name)
    problem = diary.open("Shop", name, "The container has stopped (exit code 0)")
    fixer.explainer.on_broken(problem)
    return problem, wait(lambda: fixer.jobs.doing(problem) is None and diary.report(problem))


def test_nothing_runs_before_a_yes(make, diary, world):
    broken(make(), diary, world)
    time.sleep(0.1)
    assert world.actions == []


def test_yes_fixes_and_checks(make, diary, world):
    fixer = make(FakeAI([("get_status", {"service": "db"})], [report()]))
    problem, rep = broken(fixer, diary, world)
    assert rep["by_ai"] and fixer.command(diary.problem(problem), "start") == "docker compose -p shop start db"
    fixer.approve(problem, rep["id"])
    wait(lambda: diary.problem(problem)["ended"])
    assert world.actions == [("start", "db")] and diary.fixes(problem)[0]["result"] == "fixed"


def test_one_yes_works_once(make, diary, world):
    fixer = make()
    world.stays_broken.add("db")
    problem, rep = broken(fixer, diary, world)
    fixer.approve(problem, rep["id"])
    with pytest.raises(Refused):
        fixer.approve(problem, rep["id"])
    wait(lambda: diary.report(problem)["id"] != rep["id"] and fixer.jobs.doing(problem) is None)
    with pytest.raises(Refused, match="changed"):
        fixer.approve(problem, rep["id"])
    assert len(world.actions) == 1


def test_stops_after_two_tries(make, diary, world):
    fixer = make()
    world.stays_broken.add("db")
    problem, rep = broken(fixer, diary, world)
    for _ in range(2):
        old = rep["id"]
        fixer.approve(problem, old)
        wait(lambda: diary.report(problem)["id"] != old and fixer.jobs.doing(problem) is None)
        rep = diary.report(problem)
    assert rep["action"] == "none" and "already ran 2 fixes" in rep["advice"]
    with pytest.raises(Refused):
        fixer.approve(problem, rep["id"])
    assert len(world.actions) == 2


def test_healthy_again_means_no_fix(make, diary, world):
    fixer = make()
    problem, rep = broken(fixer, diary, world)
    world.state["db"] = {"Status": "running"}
    with pytest.raises(Refused, match="situation changed"):
        fixer.approve(problem, rep["id"])
    assert world.actions == []


def test_paused_means_no_fix(make, diary, world):
    fixer = make()
    problem, rep = broken(fixer, diary, world)
    diary.set_paused("Shop", True)
    with pytest.raises(Refused, match="paused"):
        fixer.approve(problem, rep["id"])


def test_crash_loop_has_no_button(make, diary, world):
    world.stop("db")
    fixer = make()
    world.state["db"] = {"Status": "restarting", "ExitCode": 1}
    problem = diary.open("Shop", "db", "The container keeps crashing (exit code 1)")
    fixer.explainer.on_broken(problem)
    assert wait(lambda: diary.report(problem))["action"] == "none"


def test_yes_expires_after_ten_minutes(make, diary, world):
    fixer = make()
    problem, rep = broken(fixer, diary, world)
    diary._db.execute("UPDATE reports SET time = '2020-01-01T00:00:00+00:00'")
    with pytest.raises(Refused, match="older than 10 minutes"):
        fixer.approve(problem, rep["id"])
    assert world.actions == []


def test_ten_fast_clicks_run_one_fix(make, diary, world):
    fixer = make()
    problem, rep = broken(fixer, diary, world)

    def click(_):
        try:
            fixer.approve(problem, rep["id"])
            return 1
        except Refused:
            return 0
    with ThreadPoolExecutor(10) as pool:
        assert sum(pool.map(click, range(10))) == 1
    wait(lambda: diary.problem(problem)["ended"])
    assert world.actions == [("start", "db")]


def test_agent_stopped_during_a_fix(tmp_path):
    path = str(tmp_path / "x.db")
    diary = Diary(path)
    problem = diary.open("Shop", "db", "Stopped")
    diary.save_report(problem, {}, False, 0)
    diary.claim_fix(diary.problem(problem), 1, "start")
    again = Diary(path)
    assert again.fixes(problem)[0]["result"] == "unknown" and again.tries("Shop", "db") == 1


def test_paused_app_reports_nothing(shop, world, diary):
    watch = AppWatcher(shop, world, diary)
    diary.set_paused("Shop", True)
    world.stop("db")
    for _ in range(4):
        watch.check()
    assert watch.view["services"][0]["state"] == "down" and diary.recent() == []
    diary.set_paused("Shop", False)
    watch.check(), watch.check()
    assert len(diary.recent()) == 1


def test_setup_keeps_the_other_lines(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# note\nGOOGLE_API_KEY=abc\nAGENT_PASSWORD_HASH=old\n")
    save(env, "AGENT_PASSWORD_HASH", "new")
    assert env.read_text() == "# note\nGOOGLE_API_KEY=abc\nAGENT_PASSWORD_HASH=new\n"


@pytest.fixture
def web(tmp_path, world):
    (tmp_path / "shop.yaml").write_text(yaml.safe_dump(SHOP))
    api = create_app(tmp_path, str(tmp_path / "w.db"), world, seconds=0.02, password_hash=hash_password("test-pass-1"), verify_seconds=0.5, pause_between=0.01)
    with TestClient(api, base_url="http://localhost") as client:
        yield client


def test_whole_flow_in_the_browser(web, world):
    world.stop("db")
    seen = wait(lambda: (s := web.get("/api/status").json())["problems"] and s)
    assert "report" not in seen["problems"][0] and "reason" not in seen["problems"][0]
    assert web.post("/api/problems/1/fix", json={"report_id": 1}, headers=ORIGIN).status_code == 401
    assert web.post("/api/sign-in", json={"password": "wrong"}, headers=ORIGIN).status_code == 401
    assert web.post("/api/sign-in", json={"password": "test-pass-1"}, headers=ORIGIN).status_code == 200
    problem = wait(lambda: (p := web.get("/api/status").json()["problems"][0])["stage"] == "waiting" and p)
    assert world.actions == []
    assert web.post("/api/problems/1/later", headers=ORIGIN).status_code == 200
    assert web.post("/api/problems/1/later", headers=ORIGIN).status_code == 409
    assert web.post("/api/problems/1/fix", json={"report_id": problem["report"]["id"]}, headers=ORIGIN).status_code == 200
    done = wait(lambda: (p := web.get("/api/status").json()["problems"][0])["ended"] and p)
    assert done["fixes"][0]["result"] == "fixed" and world.actions == [("start", "db")]


def test_other_websites_cannot_press_buttons(web):
    body = {"json": {"password": "test-pass-1"}}
    assert web.post("/api/sign-in", **body).status_code == 403
    assert web.post("/api/sign-in", headers={"origin": "http://localhost:8090"}, **body).status_code == 403
    assert web.get("/api/status", headers={"host": "evil.example"}).status_code == 400


def test_password_guessing_is_slowed(web):
    codes = [web.post("/api/sign-in", json={"password": "no"}, headers=ORIGIN).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
