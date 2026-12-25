"""The web server: one page and one address that returns the current state."""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .checks import Checker
from .config import load_apps
from .diary import Diary
from .explainer import Explainer
from .watcher import Watcher

ROOT = Path(__file__).parent.parent
PORT = 8500


def create_app(apps_folder: Path, diary_path: str, checker: Checker | None = None, seconds: float = 10, models: list | None = None) -> FastAPI:
    apps, checker, diary = load_apps(apps_folder), checker or Checker(), Diary(diary_path)
    explainer = Explainer(apps, checker, diary, models)
    watcher = Watcher(apps, checker, diary, seconds, explainer.on_broken)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        watcher.start()
        yield
        watcher.stop()
        explainer.stop()

    api = FastAPI(title="Agent 5G", lifespan=lifespan)
    # Only answer requests meant for this computer.
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @api.get("/api/status")
    def status() -> dict:
        problems = [{**p, "report": diary.report(p["id"]), "steps": diary.steps(p["id"])} for p in diary.recent()]
        return {"apps": [a.view for a in watcher.apps], "problems": problems, "ai": bool(models)}

    @api.get("/")
    def page() -> FileResponse:
        return FileResponse(Path(__file__).parent / "page.html")

    return api


def main() -> None:
    import uvicorn
    from dotenv import load_dotenv

    from .agent import make_models

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    load_dotenv(ROOT / ".env")
    models = make_models() if os.environ.get("GOOGLE_API_KEY") else None

    folder = Path(os.environ.get("AGENT_APPS", ROOT / "apps"))
    app = create_app(folder, os.environ.get("AGENT_DIARY", str(ROOT / "diary.db")), models=models)
    print(f"Agent 5G is watching. Open http://localhost:{PORT}")
    if not models:
        print("No AI key found, so you will get basic reports only. See .env.example.")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
