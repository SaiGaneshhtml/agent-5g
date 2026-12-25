"""Breaks the real demo shop on purpose and asks the real Gemini to explain it.

Start Docker and the demo shop first. Run all: python tests/real_docker.py    Run some: python tests/real_docker.py stop_api bug
It uses your Gemini key and takes about half a minute for each problem.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from fastapi.testclient import TestClient

from agent5g.agent import make_models
from agent5g.main import create_app
from agent5g.tools import COMMAND

NORMAL = "up -d --wait"
# Words that show a wrong answer: blaming an old error in the logs, or a service that still works.
WRONG = {"stop_api": ["resol", "reach", "connect"], "stop_database": ["website"]}
# name: (how to break it, settings, how to repair it, the service to blame, allowed actions, a word the cause must have)
PROBLEMS = {
    "stop_database": ("stop db", {}, NORMAL, "db", {"start"}, "shut stop"),
    "stop_api": ("stop api", {}, NORMAL, "api", {"start"}, "stop"),
    "stop_website": ("stop web", {}, NORMAL, "web", {"start"}, "stop shut"),
    "freeze_api": ("pause api", {}, "unpause api", "api", {"restart"}, "paus fro"),
    "short_secret": ("up -d --no-deps api", {"SIGN_IN_SECRET": "short"}, NORMAL, "api", {"none"}, "sign_in_secret"),
    "wrong_database_address": ("up -d --no-deps api", {"DB_HOST": "wrong-host"}, NORMAL, "api", {"none"}, "resol hostname address"),  # the logs never show the wrong name itself
    "bug": ("up -d --no-deps api", {"BUG": "1"}, NORMAL, "api", {"none"}, "zero"),
}


def compose(words: str, settings: dict | None = None) -> None:
    subprocess.run(["docker", "compose", "-f", str(ROOT / "demo/docker-compose.yml"), *words.split()],
                   env={**os.environ, **(settings or {})}, check=True, capture_output=True)


def wait(check, seconds: float):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if found := check():
            return found
        time.sleep(0.5)


def main() -> None:
    load_dotenv(ROOT / ".env")
    names = sys.argv[1:] or list(PROBLEMS)
    api = create_app(ROOT / "apps", str(Path(tempfile.mkdtemp()) / "d.db"), seconds=2, models=make_models())
    passed = 0
    with TestClient(api, base_url="http://localhost") as client:
        status = lambda: client.get("/api/status").json()
        healthy = lambda: (s := status()["apps"][0]["services"]) and all(x["state"] == "ok" for x in s)
        for name in names:
            break_it, settings, repair, blame, actions, words = PROBLEMS[name]
            compose(NORMAL)
            if not wait(healthy, 40):
                sys.exit("The demo shop is not healthy, so nothing was tested.")
            start, before = time.monotonic(), len(status()["problems"])
            try:
                compose(break_it, settings)
                wait(lambda: (p := status()["problems"]) and len(p) > before and p[0]["report"], 75)
                new = status()["problems"][: len(status()["problems"]) - before]
            finally:
                compose(repair)
            blamed = [p["service"] for p in new]
            report = new[-1]["report"] if new else None
            text = f"{report['cause']} {report['impact']}".lower() if report else ""
            good = bool(blamed == [blame] and report and report["by_ai"] and report["action"] in actions
                        and any(w in report["cause"].lower() for w in words.split()) and not COMMAND.search(report["advice"])
                        and not any(w in text for w in WRONG.get(name, [])))
            passed += good
            print(f"{'PASS' if good else 'FAIL'}  {name} ({time.monotonic() - start:.0f} s). Blamed: {blamed}")
            if report:
                print(f"      Cause: {report['cause']}\n      Impact: {report['impact']}\n      Action: {report['action']}. Advice: {report['advice']}\n      Proof: {[p['quote'] for p in report['proof']]}")
            print(flush=True)
    print(f"{passed} of {len(names)} passed")


if __name__ == "__main__":
    main()
