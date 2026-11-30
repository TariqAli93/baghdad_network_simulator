"""The studio's ASGI application: API under /api/v1 and the compiled Vue application, one origin.

Only frontend/dist is served as static content (never the data or outputs folders); any other
non-API path answers the application's index.html so client-side routes survive a reload.

Static files are served by exact name from a listing of the build folder: a request path is never handed to
the filesystem. On Windows, resolving a path such as "//host/share/x" opens an SMB connection to that host
(a page on any site could make the browser send that GET and leak the user's NTLM credentials).
"""

from __future__ import annotations

import mimetypes
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute

import bns_studio
from bns_studio import errors
from bns_studio.api import (
    analysis,
    areas,
    artifacts,
    catalog,
    data,
    events,
    experiments,
    exports,
    geometry,
    jobs,
    migration,
    preview,
    projects,
    runs,
    storage,
    system,
    tiles,
)
from bns_studio.database import Database, upgrade
from bns_studio.security import Guard, new_token
from bns_studio.settings import Settings

# module workers (MapLibre's worker is an .mjs file) must be served as JavaScript; the Windows registry often has
# no type for .mjs, and browsers refuse a module script served as text/plain
mimetypes.add_type("text/javascript", ".mjs")


ROUTERS = (system, jobs, events, projects, migration, catalog, areas, experiments, runs, analysis, geometry, storage,
           artifacts, tiles, preview, exports, data)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    token = settings.session_token or new_token()
    # no Swagger page: it loads from a CDN (an external dependency the CSP refuses); the contract is the JSON
    db = Database(settings.database_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # schema first (a backup is taken before migrating an existing database), then the services; never under
        # another live server that uses this database (it would run on a schema it does not know)
        from bns_studio.database.engine import current_revision, head_revision
        from bns_studio.jobs.supervisor import server_holding

        if current_revision(db) != head_revision() and (holder := server_holding(db)) is not None:
            raise RuntimeError(f"another studio server (process {holder.get('pid')}) uses {settings.database_path}"
                               " with an older schema: stop it before starting this version")
        app.state.migration = upgrade(db, settings.data_dir / "backups")
        for start in app.state.on_start:
            start(app)
        try:
            yield
        finally:
            for stop in reversed(app.state.on_stop):
                stop(app)
            db.dispose()

    app = FastAPI(title="Baghdad Network Simulator — Local Web Studio", version=bns_studio.__version__,
                  openapi_url="/api/v1/openapi.json", docs_url=None, redoc_url=None,
                  generate_unique_id_function=operation_id, lifespan=lifespan)
    app.state.settings, app.state.token, app.state.db = settings, token, db
    # services register start/stop hooks (job supervisor, artifact reconciliation) on these lists
    app.state.on_start, app.state.on_stop = [], []
    errors.install(app)
    for module in ROUTERS:
        app.include_router(module.router)
        if hasattr(module, "install"):          # services of a module: start/stop hooks, state
            module.install(app)
    _spa(app, Path(settings.static_dir))
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
    app.add_middleware(Guard, settings=settings, token=token)       # added last: the outermost layer
    return app


def operation_id(route: APIRoute) -> str:
    """The route function's name (list_runs, get_run_grid_meta): what the generated TypeScript client calls."""
    return route.name


SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,200}")
IMMUTABLE = {"cache-control": "public, max-age=31536000, immutable"}    # hashed build file names


def _names(folder: Path) -> dict[str, Path]:
    """Files directly in a fixed folder of the build, by exact name (listing a fixed folder is safe)."""
    try:
        return {p.name: p for p in folder.iterdir() if p.is_file()}
    except OSError:
        return {}


def _spa(app: FastAPI, static: Path) -> None:
    index = static / "index.html"
    assets = static / "assets"

    def not_found(_path: str) -> JSONResponse:
        return JSONResponse({"error": {"code": "not_found", "message": "No such file", "details": {}}},
                            status_code=404)

    @app.get("/assets/{name}", include_in_schema=False)
    def asset(name: str):
        # names are matched against a fresh listing (a rebuild changes them); never joined from the request
        found = _names(assets).get(name) if SAFE_NAME.fullmatch(name) else None
        return FileResponse(found, headers=IMMUTABLE) if found else not_found(name)

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith(("api/", "tiles/", "artifacts/", "assets/")):
            return not_found(path)
        # top-level files of the build (favicon) by exact name; anything else is a client-side route
        if SAFE_NAME.fullmatch(path) and path != "index.html":
            found = _names(static).get(path)
            if found:
                return FileResponse(found)
        if index.exists():
            return FileResponse(index, headers={"cache-control": "no-cache"})
        return JSONResponse({"error": {"code": "frontend_not_built",
                                       "message": "Build the interface: \"Baghdad Network Simulator.bat\" --build",
                                       "details": {}}},
                            status_code=503)
