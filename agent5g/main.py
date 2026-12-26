"""The web server: a small API and the page."""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .auth import HOURS, SignIn
from .checks import Checker
from .config import load_apps
from .diary import MAX_TRIES, Diary
from .explainer import Explainer
from .fixer import Fixer, Refused
from .jobs import Jobs
from .memory import Memory
from .watcher import Watcher

ROOT = Path(__file__).parent.parent
PAGE = Path(__file__).parent / "page"
PORT = 8500
COOKIE = "agent5g"


class Password(BaseModel):
    password: str


class Yes(BaseModel):
    report_id: int


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=300)


def create_app(apps_folder: Path, diary_path: str, checker: Checker | None = None, seconds: float = 10,
               models: list | None = None, password_hash: str | None = None, guides: Path | None = None, embedder=None, **fixer_options) -> FastAPI:
    apps, checker, diary = load_apps(apps_folder), checker or Checker(), Diary(diary_path)
    jobs, sign = Jobs(), SignIn(password_hash)
    memory = Memory(diary, guides, embedder)
    explainer = Explainer(apps, checker, diary, jobs, models, memory)
    fixer = Fixer(checker, diary, explainer, jobs, **fixer_options)
    watcher = Watcher(apps, checker, diary, seconds, explainer.on_broken)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        watcher.start()
        yield
        watcher.stop()
        jobs.stop()

    api = FastAPI(title="Agent 5G", lifespan=lifespan)
    # Only answer requests meant for this computer. The third name is what containers on it use, so a watched app may show its health.
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "host.docker.internal"])

    @api.middleware("http")
    async def only_our_page(request: Request, call_next):
        """Another website open in your browser must not be able to press the buttons."""
        if request.method != "GET" and request.headers.get("origin") != f"http://{request.headers.get('host')}":
            return PlainTextResponse("Not allowed.", status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        return response

    def signed_in(request: Request) -> bool:
        return sign.valid(request.cookies.get(COOKIE))

    def must_sign_in(request: Request) -> None:
        if not signed_in(request):
            raise HTTPException(401, "Please sign in.")

    def stage(problem: dict, report: dict | None) -> str:
        if problem["ended"]:
            return "done"
        if doing := jobs.doing(problem["id"]):
            return doing
        if report is None:
            return "looking"
        return "help" if diary.tries(problem["app"], problem["service"]) >= MAX_TRIES else "waiting"

    def show(problem: dict, full: bool) -> dict:
        """Without sign-in you see that something is broken, but not the logs or the reason."""
        found, report = explainer.find(problem), diary.report(problem["id"])
        view = {key: problem[key] for key in ("id", "app", "service", "started", "ended")}
        view |= {"label": found[1].label if found else problem["service"], "stage": stage(problem, report)}
        if not full:
            return view
        if report:
            report["command"] = fixer.command(problem, report["action"])
        return view | {"reason": problem["reason"], "report": report, "steps": diary.steps(problem["id"]),
                       "fixes": diary.fixes(problem["id"]), "remind_at": diary.remind_at(problem["id"])}

    @api.get("/api/status")
    def status(request: Request) -> dict:
        full = signed_in(request)
        return {"signed_in": full, "password_ready": sign.ready, "ai": bool(models),
                "apps": [{**w.view, "paused": diary.is_paused(w.app.name)} for w in watcher.apps],
                "problems": [show(p, full) for p in diary.recent()]}

    @api.post("/api/sign-in")
    def sign_in(body: Password, response: Response) -> dict:
        if not sign.ready:
            raise HTTPException(409, "No password is set. Run: python -m agent5g.setup")
        if sign.too_many():
            raise HTTPException(429, "Too many tries. Wait a minute.")
        token = sign.sign_in(body.password)
        if not token:
            raise HTTPException(401, "That password is not right.")
        # httponly: code on the page cannot read it. samesite: other websites cannot use it.
        response.set_cookie(COOKIE, token, max_age=HOURS * 3600, httponly=True, samesite="strict")
        return {"ok": True}

    @api.post("/api/sign-out")
    def sign_out(request: Request, response: Response) -> dict:
        sign.sign_out(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @api.post("/api/problems/{problem_id}/fix", dependencies=[Depends(must_sign_in)])
    def fix(problem_id: int, body: Yes) -> dict:
        try:
            fixer.approve(problem_id, body.report_id)
        except Refused as reason:
            raise HTTPException(409, str(reason)) from None
        return {"ok": True}

    @api.post("/api/problems/{problem_id}/look-again", dependencies=[Depends(must_sign_in)])
    def look_again(problem_id: int) -> dict:
        if not explainer.look_again(problem_id):
            raise HTTPException(409, "I am already working on this, or it is over.")
        return {"ok": True}

    @api.post("/api/problems/{problem_id}/later", dependencies=[Depends(must_sign_in)])
    def later(problem_id: int) -> dict:
        problem = diary.problem(problem_id)
        if not problem or problem["ended"] or not diary.later(problem_id):
            raise HTTPException(409, "I remind you only once, and only while it is broken.")
        return {"ok": True}

    @api.post("/api/search", dependencies=[Depends(must_sign_in)])
    def search(question: Question) -> list[dict]:
        return [{"title": c.title, "text": c.text} for c in memory.search(question.text, limit=5)]

    @api.post("/api/apps/{name}/{what}", dependencies=[Depends(must_sign_in)])
    def pause(name: str, what: str) -> dict:
        if name not in explainer.apps or what not in ("pause", "resume"):
            raise HTTPException(404, "Not found.")
        diary.set_paused(name, what == "pause")
        return {"ok": True}

    if PAGE.exists():
        api.mount("/", StaticFiles(directory=PAGE, html=True))
    else:
        @api.get("/")
        def not_built() -> PlainTextResponse:
            return PlainTextResponse("Agent 5G is running, but its page is not built yet. In the web folder run: npm install, then npm run build")
    return api


def main() -> None:
    import uvicorn
    from dotenv import load_dotenv

    from .agent import make_models
    from .memory import make_embedder

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    load_dotenv(ROOT / ".env")
    models = make_models() if os.environ.get("GOOGLE_API_KEY") else None
    password_hash = os.environ.get("AGENT_PASSWORD_HASH")
    folder = Path(os.environ.get("AGENT_APPS", ROOT / "apps"))
    app = create_app(folder, os.environ.get("AGENT_DIARY", str(ROOT / "diary.db")), models=models, password_hash=password_hash,
                     guides=Path(os.environ.get("AGENT_GUIDES", ROOT / "guides")), embedder=make_embedder() if models else None)
    print(f"Agent 5G is watching. Open http://localhost:{PORT}")
    if models is None:
        print("No AI key found, so you will get basic reports only. See .env.example.")
    if not password_hash:
        print("No password is set, so nobody can fix anything. Run: python -m agent5g.setup")
    # Only this computer may connect. Inside a container the port mapping in docker-compose.yml takes care of that.
    uvicorn.run(app, host=os.environ.get("AGENT_HOST", "127.0.0.1"), port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
