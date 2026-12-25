"""The tools the AI may use. They only read. Each result is kept as numbered proof: E1, E2, E3..."""

import re
from typing import Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from .checks import Checker
from .config import App, Service
from .redact import redact

MAX_CHARS = 8000
# A person might copy a command from the advice, so the AI may not write one.
COMMAND = re.compile(
    r"docker[- ]compose\s+(-|up|down|start|stop|restart|run|exec|rm|kill|build|pull|logs)"
    r"|docker\s+(start|stop|restart|pause|unpause|run|exec|rm|kill|build|pull|logs|system|volume|container|image)\s"
    r"|\b(sudo|kubectl|systemctl|curl|rm|chmod|psql|bash)\s", re.I)


class Proof(BaseModel):
    id: str = Field(description='The proof number, such as "E2"')
    quote: str = Field(description="Words copied exactly from that proof")


class Report(BaseModel):
    """The shape every answer must have."""

    cause: str = Field(description="Why it broke, in one or two plain sentences")
    impact: str = Field(description="What people using the app notice, in one sentence")
    confidence: Literal["low", "medium", "high"]
    proof: list[Proof] = Field(description="One to four exact quotes that support the cause")
    action: Literal["start", "restart", "none"] = Field(description="A safe action, or none if a restart will not fix the cause")
    advice: str = Field(description="What the developer should do next. Never invent a password or setting value")


class Tools:
    def __init__(self, app: App, checker: Checker):
        self.app, self.checker = app, checker
        self.proof: dict[str, str] = {}

    def _service(self, name: str) -> Service:
        for service in self.app.services:
            if service.name == name:
                return service
        raise ValueError(f"Unknown service. Use one of: {', '.join(s.name for s in self.app.services)}")

    def _keep(self, title: str, text: str) -> str:
        """Hides secrets, shortens, numbers and remembers what a tool found."""
        # Secrets are hidden first, so cutting a long line cannot leave half a password.
        text = "\n".join(line[:500] for line in redact(text).splitlines()).strip() or "(empty)"
        # Logs must not be able to pretend that the proof ends here.
        text = text.replace("<proof", "(proof").replace("</proof", "(/proof")
        if len(text) > MAX_CHARS:
            text = "(older text removed)\n" + text[-MAX_CHARS:]
        number = f"E{len(self.proof) + 1}"
        self.proof[number] = f"{title}\n{text}"
        return f'<proof id="{number}">\n{title}\n{text}\n</proof>'

    def check_health(self, service: str) -> str:
        """Opens the service's address and returns what it answered."""
        s = self._service(service)
        if s.url is None:
            return self._keep(f"{s.name} address", "This service has no address to open. Use get_status.")
        result, body = self.checker.answer(str(s.url))
        return self._keep(f"{s.name} address", f"{result.reason}\n{body}")

    def get_status(self, service: str) -> str:
        """Reads the container's state from Docker: running or stopped, exit code, restarts, times."""
        s = self._service(service)
        found = self.checker.containers(self.app, s)
        if not found:
            return self._keep(f"{s.name} container", "The container does not exist")
        lines = []
        for c in found:
            state = c["State"]
            lines += [f"status: {state['Status']}", f"exit code: {state.get('ExitCode')}", f"out of memory: {state.get('OOMKilled')}",
                      f"health: {(state.get('Health') or {}).get('Status', 'not measured')}", f"restarts: {c.get('RestartCount')}",
                      f"started: {state.get('StartedAt')}", f"finished: {state.get('FinishedAt')}", f"error: {state.get('Error') or 'none'}"]
            policy = ((c.get("HostConfig") or {}).get("RestartPolicy") or {}).get("Name")
            if state["Status"] == "exited" and policy in ("always", "unless-stopped"):
                # A fact from Docker's own rules, so the AI does not have to guess.
                lines.append("stopped by: a person or a tool. Docker restarts this container by itself after a crash, so it did not stop on its own")
        return self._keep(f"{s.name} container", "\n".join(lines))

    def read_logs(self, service: str, lines: int = 60) -> str:
        """Reads the newest log lines of a service. Ask for 10 to 200 lines."""
        s = self._service(service)
        return self._keep(f"{s.name} logs", self.checker.logs(self.app, s, max(10, min(lines, 200))))

    def problems_with(self, report: Report, possible: str) -> list[str]:
        """Code checks the AI's answer. An empty list means it is accepted."""
        wrong = []
        if not report.proof:
            wrong.append("Give at least one proof.")
        for p in report.proof:
            quote = " ".join(p.quote.split())
            if p.id not in self.proof:
                wrong.append(f"{p.id} does not exist.")
            elif len(quote) < 4 or quote not in " ".join(self.proof[p.id].split()):
                wrong.append(f"The quote for {p.id} is not in that proof. Copy the exact words.")
        if any(COMMAND.search(t) for t in (report.cause, report.impact, report.advice)):
            wrong.append("Do not write commands. Say what to do in words.")
        if report.action not in ("none", possible):
            wrong.append(f'The action "{report.action}" is not possible now. Use "{possible}" or "none".' if possible != "none" else 'No action is possible now. Use "none".')
        return wrong

    def for_model(self) -> list:
        read = [StructuredTool.from_function(f) for f in (self.check_health, self.get_status, self.read_logs)]
        propose = StructuredTool.from_function(
            lambda **_: "", name="propose_fix", args_schema=Report,
            description="Give the final answer: the cause, the proof and a safe action. A person decides what happens next.")
        return [*read, propose]
