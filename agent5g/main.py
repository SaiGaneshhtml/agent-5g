"""The web server: one page and one address that returns the current state."""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .checks import Checker
from .config import load_apps
from .diary import Diary
from .watcher import Watcher

ROOT = Path(__file__).parent.parent
PORT = 8500


def create_app(apps_folder: Path, diary_path: str, checker: Checker | None = None, seconds: float = 10) -> FastAPI:
    diary = Diary(diary_path)
    watcher = Watcher(load_apps(apps_folder), checker or Checker(), diary, seconds)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        watcher.start()
        yield
        watcher.stop()

    api = FastAPI(title="Agent 5G", lifespan=lifespan)
    # Only answer requests meant for this computer.
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @api.get("/api/status")
    def status() -> dict:
        return {"apps": [a.view for a in watcher.apps], "problems": diary.recent()}

    @api.get("/")
    def page() -> FileResponse:
        return FileResponse(Path(__file__).parent / "page.html")

    return api


def main() -> None:
    import uvicorn

    folder = Path(os.environ.get("AGENT_APPS", ROOT / "apps"))
    app = create_app(folder, os.environ.get("AGENT_DIARY", str(ROOT / "diary.db")))
    print(f"Agent 5G is watching. Open http://localhost:{PORT}")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
