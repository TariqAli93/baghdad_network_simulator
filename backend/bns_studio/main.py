"""The studio's ASGI application: API under /api/v1 and the compiled Vue application, one origin.

Only frontend/dist is served as static content (never the data or outputs folders); any other
non-API path answers the application's index.html so client-side routes survive a reload.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles

import bns_studio
from bns_studio import errors
from bns_studio.api import analysis, areas, catalog, experiments, geometry, jobs, runs, storage, system
from bns_studio.security import Guard, new_token
from bns_studio.settings import Settings

# module workers (MapLibre's worker is an .mjs file) must be served as JavaScript; the Windows registry often has
# no type for .mjs, and browsers refuse a module script served as text/plain
mimetypes.add_type("text/javascript", ".mjs")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    token = settings.session_token or new_token()
    app = FastAPI(title="Baghdad Network Simulator — Local Web Studio", version=bns_studio.__version__,
                  openapi_url="/api/v1/openapi.json", docs_url="/api/docs", redoc_url=None,
                  generate_unique_id_function=operation_id)
    app.state.settings, app.state.token = settings, token
    errors.install(app)
    for module in (system, jobs, catalog, areas, experiments, runs, analysis, geometry, storage):
        app.include_router(module.router)
    _spa(app, Path(settings.static_dir))
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
    app.add_middleware(Guard, settings=settings, token=token)       # added last: the outermost layer
    return app


def operation_id(route: APIRoute) -> str:
    """The route function's name (list_runs, get_run_grid_meta): what the generated TypeScript client calls."""
    return route.name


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
