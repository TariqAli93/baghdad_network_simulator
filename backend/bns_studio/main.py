"""The studio's ASGI application: API under /api/v1 and the compiled Vue application, one origin.

Only frontend/dist is served as static content (never the data or outputs folders); any other
non-API path answers the application's index.html so client-side routes survive a reload.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import bns_studio
from bns_studio import errors
from bns_studio.api import jobs, system
from bns_studio.security import Guard, new_token
from bns_studio.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    token = settings.session_token or new_token()
    app = FastAPI(title="Baghdad Network Simulator — Local Web Studio", version=bns_studio.__version__,
                  openapi_url="/api/v1/openapi.json", docs_url="/api/docs", redoc_url=None)
    app.state.settings, app.state.token = settings, token
    errors.install(app)
    for module in (system, jobs):
        app.include_router(module.router)
    _spa(app, Path(settings.static_dir))
    app.add_middleware(Guard, settings=settings, token=token)
    return app


def _spa(app: FastAPI, static: Path) -> None:
    index = static / "index.html"
    if (static / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith(("api/", "tiles/", "artifacts/")):
            return JSONResponse({"error": {"code": "not_found", "message": f"No route /{path}", "details": {}}},
                                status_code=404)
        candidate = (static / path).resolve()
        # top-level files of the build (favicon, fonts manifest); never anything outside the build folder
        if path and candidate.is_file() and candidate.parent == static.resolve():
            return FileResponse(candidate)
        if index.exists():
            return FileResponse(index, headers={"cache-control": "no-cache"})
        return JSONResponse({"error": {"code": "frontend_not_built",
                                       "message": "Run build-web.ps1 to compile the application", "details": {}}},
                            status_code=503)
