"""Breaks the real demo apps on purpose and asks the real Gemini to explain it. If a fix is possible, it says yes and checks the result.

Start Docker first. Run all: python tests/real_docker.py shop    Run some: python tests/real_docker.py shop stop_api bug
The second app: python tests/real_docker.py notes    It has no guide, and its settings file is written by agent5g.add.
It uses your Gemini key and takes about half a minute for each problem.
"""

import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from fastapi.testclient import TestClient

from agent5g import add
from agent5g.agent import make_models
from agent5g.auth import hash_password
from agent5g.checks import Checker
from agent5g.main import create_app
from agent5g.memory import make_embedder
from agent5g.tools import COMMAND

NORMAL = "up -d --wait"
# Words that show a wrong answer: blaming an old error in the logs, or a service that still works.
WRONG = {"kill_cache": ["memory limit", "ran out", "exceeded"], "stop_api": ["resol", "reach", "connect"], "stop_database": ["website"]}
# name: (how to break it, settings, how to repair it, the service to blame, allowed actions, a word the cause must have)
# A guide about a setting has nothing to do with a container that was only stopped or frozen.
NOT_HELPED = ["DB_HOST", "SIGN_IN_SECRET", "BUG"]
SHOP = {
    # These come first, before the two-try limit could remove the action and hide a wrong answer.
    "short_secret": ("up -d --no-deps api", {"SIGN_IN_SECRET": "short"}, NORMAL, "api", {"none"}, "sign_in_secret"),
    "wrong_database_address": ("up -d --no-deps api", {"DB_HOST": "wrong-host"}, NORMAL, "api", {"none"}, "resol hostname address"),  # the logs never show the wrong name itself
    "bug": ("up -d --no-deps api", {"BUG": "1"}, NORMAL, "api", {"none"}, "zero"),
    "stop_database": ("stop db", {}, NORMAL, "db", {"start"}, "shut stop"),
    "stop_api": ("stop api", {}, NORMAL, "api", {"start"}, "stop"),
    "stop_website": ("stop web", {}, NORMAL, "web", {"start"}, "stop shut"),
    "freeze_api": ("pause api", {}, "restart api", "api", {"restart"}, "paus fro"),
}


NOTES = {
    "wrong_number": ("up -d --no-deps notes", {"NOTES_LIMIT": "many"}, NORMAL, "notes", {"none"}, "notes_limit"),
    "full_cache": ("up -d --no-deps cache", {"CACHE_MEMORY": "100kb"}, NORMAL, "notes", {"none", "restart"}, "memory"),
    "kill_cache": ("kill cache", {}, NORMAL, "cache", {"start"}, "137 kill"),
    "stop_worker": ("stop worker", {}, NORMAL, "worker", {"start"}, "stop ask"),
}


def compose(words: str, settings: dict | None = None) -> None:
    subprocess.run(["docker", "compose", "-f", str(ROOT / FOLDER / "docker-compose.yml"), *words.split()],
                   env={**os.environ, **(settings or {})}, check=True, capture_output=True)


def wait(check, seconds: float):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if found := check():
            return found
        time.sleep(0.5)


def main() -> None:
    load_dotenv(ROOT / ".env")
    global FOLDER
    which = sys.argv[1] if len(sys.argv) > 1 else ""
    if which not in ("shop", "notes"):
        sys.exit("Say which app: shop or notes")
    FOLDER, problems, apps = ("demo", SHOP, ROOT / "apps") if which == "shop" else ("demo-notes", NOTES, Path(tempfile.mkdtemp()))
    names = sys.argv[2:] or list(problems)
    if which == "notes":
        compose(NORMAL)
        checker = Checker()
        add.write(add.describe(checker, "agent5g-notes", add.find_apps(checker)["agent5g-notes"])[0], apps)
    password = secrets.token_urlsafe(16)  # only for this run
    api = create_app(apps, str(Path(tempfile.mkdtemp()) / "d.db"), seconds=2, models=make_models(), password_hash=hash_password(password),
                     guides=ROOT / "guides", embedder=make_embedder())
    passed = 0
    with TestClient(api, base_url="http://localhost", headers={"origin": "http://localhost"}) as client:
        client.post("/api/sign-in", json={"password": password}).raise_for_status()
        status = lambda: client.get("/api/status").json()
        healthy = lambda: (s := status()["apps"][0]["services"]) and all(x["state"] == "ok" for x in s)
        for name in names:
            break_it, settings, repair, blame, actions, words = problems[name]
            compose(NORMAL)
            if not wait(healthy, 40):
                sys.exit("The demo app is not healthy, so nothing was tested.")
            start, before = time.monotonic(), len(status()["problems"])
            try:
                compose(break_it, settings)
                wait(lambda: (p := status()["problems"]) and len(p) > before and p[0]["report"], 75)
                new = status()["problems"][: len(status()["problems"]) - before]
                fixed = "not possible"
                if new and new[0]["report"] and new[0]["report"]["action"] != "none":
                    client.post(f"/api/problems/{new[0]['id']}/fix", json={"report_id": new[0]["report"]["id"]}).raise_for_status()
                    after = wait(lambda: (p := status()["problems"][0])["fixes"] and p["fixes"][-1]["result"] != "running" and p, 75)
                    fixed = after["fixes"][-1]["result"] if after else "no result"
            finally:
                compose(repair)
            blamed = [p["service"] for p in new]
            report = new[-1]["report"] if new else None
            text = f"{report['cause']} {report['impact']}".lower() if report else ""
            good = bool(fixed in ("fixed", "not possible") and blamed == [blame] and report and report["by_ai"] and report["action"] in actions
                        and any(w in report["cause"].lower() for w in words.split()) and not COMMAND.search(report["advice"])
                        and not any(w in text for w in WRONG.get(name, []))
                        and not (settings == {} and any(w in m for w in NOT_HELPED for m in report["memories"])))
            passed += good
            print(f"{'PASS' if good else 'FAIL'}  {name} ({time.monotonic() - start:.0f} s). Blamed: {blamed}. Fix: {fixed}")
            if report:
                print(f"      Cause: {report['cause']}\n      Impact: {report['impact']}\n      Action: {report['action']}. Advice: {report['advice']}\n      Proof: {[p['quote'] for p in report['proof']]}\n      Helped by: {report['memories']}. Tokens: {report['tokens']}")
            print(flush=True)
    print(f"{passed} of {len(names)} passed")


if __name__ == "__main__":
    main()
