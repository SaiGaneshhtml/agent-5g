"""The tools the AI may use. They only read. Each result is kept as numbered proof: E1, E2, E3..."""

import re
from datetime import datetime, timedelta
from typing import Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from .checks import Checker
from .config import App, Service
from .memory import Chunk, Memory
from .redact import redact

MAX_CHARS = 8000
OLD_LINES = 15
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
    memories: list[str] = Field(default=[], description='Numbers of the memories about the same cause you give, such as "M1". Leave it empty if they are about something else')


class Tools:
    def __init__(self, app: App, checker: Checker, memory: Memory | None = None, last_good: str | None = None):
        self.app, self.checker, self.memory = app, checker, memory
        # Two seconds of room, because a check and a log line are never written at exactly the same moment.
        self.last_good = datetime.fromisoformat(last_good) - timedelta(seconds=2) if last_good else None
        self.proof: dict[str, str] = {}
        self.old: dict[str, str] = {}  # log lines from before the last good check
        self.found: dict[str, Chunk] = {}  # what search_diary returned: M1, M2...

    def _service(self, name: str) -> Service:
        for service in self.app.services:
            if service.name == name:
                return service
        raise ValueError(f"Unknown service. Use one of: {', '.join(s.name for s in self.app.services)}")

    def _clean(self, text: str) -> str:
        # Secrets are hidden first, so cutting a long line cannot leave half a password.
        text = "\n".join(line[:500] for line in redact(text).splitlines()).strip() or "(empty)"
        # Logs must not be able to pretend that the proof ends here.
        return text.replace("<proof", "(proof").replace("</proof", "(/proof")

    def _keep(self, title: str, text: str, old: str = "") -> str:
        """Hides secrets, shortens, numbers and remembers what a tool found."""
        text = self._clean(text)
        if len(text) > MAX_CHARS:
            text = "(older text removed)\n" + text[-MAX_CHARS:]
        number = f"E{len(self.proof) + 1}"
        self.proof[number] = f"{title}\n{text}"
        shown = text
        if old:
            self.old[number] = self._clean(old)
            shown = f"OLD LINES. The app still worked after these, so they are not the cause and cannot be proof:\n{self.old[number]}\nNEW LINES:\n{text}"
        return f'<proof id="{number}">\n{title}\n{shown}\n</proof>'

    def _split(self, logs: str) -> tuple[str, str]:
        """Cuts the logs at the last good check. Everything before it happened while the app worked."""
        if self.last_good is None:
            return "", logs
        old, new, is_old = [], [], False
        for line in logs.splitlines():
            try:  # Docker writes the time first: 2026-12-26T07:24:03.123456789Z
                is_old = datetime.fromisoformat(line.split(" ", 1)[0][:19] + "+00:00") < self.last_good
            except ValueError:
                pass  # no time: it belongs to the line before
            (old if is_old else new).append(line)
        return "\n".join(old[-OLD_LINES:]), "\n".join(new) or "(no new lines since the last good check)"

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
            if state["Status"] == "exited" and state.get("ExitCode") == 137 and not state.get("OOMKilled"):
                # 137 often means "out of memory", so the AI jumps to that. Docker knows better.
                lines.append("killed by: a person, a tool, or because it did not stop in time. Docker says that it was not out of memory")
        return self._keep(f"{s.name} container", "\n".join(lines))

    def read_logs(self, service: str, lines: int = 60) -> str:
        """Reads the newest log lines of a service. Ask for 10 to 200 lines."""
        s = self._service(service)
        old, new = self._split(self.checker.logs(self.app, s, max(10, min(lines, 200))))
        return self._keep(f"{s.name} logs", new, old)

    def search_diary(self, question: str) -> str:
        """Searches past problems and the developers' guides. Use the exact error words from the logs, or describe what you see."""
        answers = []
        for chunk in self.memory.search(question, self.app.name):
            number = next((n for n, c in self.found.items() if c.key == chunk.key), f"M{len(self.found) + 1}")
            self.found[number] = chunk
            # Text in a memory must not be able to pretend to be proof.
            text = re.sub(r"<(?=/?(proof|memory))", "(", chunk.full)
            answers.append(f'<memory id="{number}">\n{text}\n</memory>')
        return "\n".join(answers) or "Nothing similar was found. Go on without it."

    def problems_with(self, report: Report, possible: str) -> list[str]:
        """Code checks the AI's answer. An empty list means it is accepted."""
        wrong = []
        if not report.proof:
            wrong.append("Give at least one proof.")
        for p in report.proof:
            quote = " ".join(p.quote.split())
            if p.id in self.found:
                wrong.append(f"{p.id} is a memory, not proof about today. Quote what the other tools showed.")
            elif p.id not in self.proof:
                wrong.append(f"{p.id} does not exist.")
            elif len(quote) < 4 or quote not in " ".join(self.proof[p.id].split()):
                if len(quote) >= 4 and quote in " ".join(self.old.get(p.id, "").split()):
                    wrong.append(f"The quote for {p.id} is an old line. The app still worked after it, so it is not the cause. Look at the new lines and the status.")
                else:
                    wrong.append(f"The quote for {p.id} is not in that proof. Copy the exact words.")
        if unknown := [m for m in report.memories if m not in self.found]:
            wrong.append(f"These memories do not exist: {', '.join(unknown)}.")
        if any(COMMAND.search(t) for t in (report.cause, report.impact, report.advice)):
            wrong.append("Do not write commands. Say what to do in words.")
        if report.action not in ("none", possible):
            wrong.append(f'The action "{report.action}" is not possible now. Use "{possible}" or "none".' if possible != "none" else 'No action is possible now. Use "none".')
        return wrong

    def for_model(self) -> list:
        tools = [self.check_health, self.get_status, self.read_logs, *([self.search_diary] if self.memory else [])]
        read = [StructuredTool.from_function(f) for f in tools]
        propose = StructuredTool.from_function(
            lambda **_: "", name="propose_fix", args_schema=Report,
            description="Give the final answer: the cause, the proof and a safe action. A person decides what happens next.")
        return [*read, propose]
