import pytest
from langchain_core.messages import AIMessage

from agent5g.checks import Checker, Result
from agent5g.config import App
from agent5g.diary import Diary

SHOP = {"name": "Shop", "project": "shop", "services": [
    {"name": "db", "label": "Database"},
    {"name": "api", "label": "API", "url": "http://localhost:1/health", "needs": ["db"]},
    {"name": "page", "label": "Page", "needs": ["api"]}]}


class FakeContainer:
    def __init__(self, world, name):
        self.world, self.name = world, name

    def start(self):
        self.world.actions.append(("start", self.name))
        if self.name not in self.world.stays_broken:
            self.world.state[self.name] = {"Status": "running"}

    def restart(self, timeout):
        self.world.actions.append(("restart", self.name))
        if self.name not in self.world.stays_broken:
            self.world.url_ok = True


class World(Checker):
    """A pretend Docker, so the tests need neither Docker nor the internet."""

    def __init__(self):
        super().__init__()
        self.state = {n: {"Status": "running"} for n in ("db", "api", "page")}
        self.log = {"db": "ready", "api": "listening", "page": "ready"}
        self.url_ok, self.actions, self.stays_broken = True, [], set()

    def containers(self, app, service):
        s = self.state.get(service.name)
        return [{"Id": service.name, "State": s, "RestartCount": 0}] if s else []

    def logs(self, app, service, lines):
        return self.log[service.name]

    def answer(self, address):
        return (Result("ok", "Answered 200"), "fine") if self.url_ok and self.state["api"]["Status"] == "running" else (Result("failing", "Answered 500"), "error")

    def client(self):
        world = self

        class Client:
            class containers:
                get = staticmethod(lambda name: FakeContainer(world, name))
        return Client

    def stop(self, name, code=0):
        self.state[name] = {"Status": "exited", "ExitCode": code}


class FakeAI:
    """Answers with a prepared list, so tests are free and always the same."""

    def __init__(self, *answers):
        self.answers, self.seen, self.calls = list(answers), [], 0

    def bind_tools(self, tools):
        self.tools = [t.name for t in tools]
        return self

    def invoke(self, messages):
        self.calls += 1
        self.seen = messages
        answer = self.answers.pop(0) if self.answers else []
        if isinstance(answer, Exception):
            raise answer
        return AIMessage("", tool_calls=[{"name": n, "args": a, "id": f"c{self.calls}-{i}"} for i, (n, a) in enumerate(answer)],
                         usage_metadata={"input_tokens": 90, "output_tokens": 10, "total_tokens": 100})


def report(**changes):
    return ("propose_fix", {"cause": "The database stopped.", "impact": "Nobody can sign in.", "confidence": "high",
                            "proof": [{"id": "E1", "quote": "status: exited"}], "action": "start", "advice": "Start it.", **changes})


@pytest.fixture
def shop():
    return App.model_validate(SHOP)


@pytest.fixture
def world():
    return World()


@pytest.fixture
def diary(tmp_path):
    return Diary(str(tmp_path / "d.db"))
