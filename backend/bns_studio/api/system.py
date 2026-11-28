"""Health and session: what the browser needs before anything else."""

from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

import bns_studio
from bns import runtime

router = APIRouter(prefix="/api/v1", tags=["system"])


class Health(BaseModel):
    status: str
    studio_version: str
    engine: dict[str, str]
    llvm_found: bool
    gpu: str | None
    data_dir_writable: bool
    database: dict[str, object] = Field(default_factory=dict, description="schema revision and journal mode")


class Session(BaseModel):
    csrf_token: str
    port: int


@lru_cache(maxsize=1)
def _engine() -> tuple[dict, bool, str | None]:
    # package metadata only: importing the engine here would load Dr.Jit into the server process
    return runtime.versions(), runtime._find_llvm_optional() is not None, runtime.gpu_description()


@router.get("/health", response_model=Health)
def get_health(request: Request) -> Health:
    settings = request.app.state.settings
    versions, llvm, gpu = _engine()
    try:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        probe = settings.data_dir / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        writable = True
    except OSError:
        writable = False
    database: dict[str, object] = {}
    db = getattr(request.app.state, "db", None)
    if db is not None:
        try:
            from bns_studio.database.engine import current_revision
            with db.engine.connect() as conn:
                mode = conn.exec_driver_sql("PRAGMA journal_mode").scalar()
            database = {"revision": current_revision(db), "journal_mode": mode}
        except Exception as exc:          # reported, never hidden
            database = {"error": str(exc)}
            writable = False
    return Health(status="ok" if writable else "degraded", studio_version=bns_studio.__version__,
                  engine={k: str(v) for k, v in versions.items()}, llvm_found=llvm, gpu=gpu,
                  data_dir_writable=writable, database=database)


@router.get("/session", response_model=Session)
def get_session(request: Request) -> Session:
    """The token state-changing requests must carry (readable only from this origin: no CORS)."""
    return Session(csrf_token=request.app.state.token, port=request.app.state.settings.port)
