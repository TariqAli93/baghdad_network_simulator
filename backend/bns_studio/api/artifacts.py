"""Artifacts the studio published (bns_studio.artifacts): list them, download one by id with HTTP ranges.

Read-only: files are published by server code (reports, exports), never through this API, and a download names an
id ("<kind>-<sha256>") that only selects a record; the path is rebuilt from the record. The store's start-up check
(reconcile: staged leftovers to .orphaned/, missing files reported, nothing deleted) runs in this router's
lifespan, which FastAPI merges into the application's.
"""

from __future__ import annotations

import logging
import urllib.parse
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Any

import anyio
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from bns_studio.artifacts import Artifact, ArtifactStore
from bns_studio.errors import ApiError
from bns_studio.ranges import serve_file

log = logging.getLogger("bns_studio.artifacts")


def store(app) -> ArtifactStore:
    """The application's artifact store (one per application, under settings.data_dir)."""
    found = getattr(app.state, "artifact_store", None)
    if found is None:
        found = app.state.artifact_store = ArtifactStore(app.state.settings.data_dir)
    return found


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.artifacts_reconcile = None
    try:
        report = await anyio.to_thread.run_sync(store(app).reconcile)
        app.state.artifacts_reconcile = report
        if report.orphaned or report.missing or report.damaged or report.reindexed:
            log.warning("artifacts: %d staged leftovers moved to .orphaned, %d missing, %d damaged, %d re-indexed",
                        len(report.orphaned), len(report.missing), len(report.damaged), len(report.reindexed))
    except Exception:                       # the check never stops the server from starting
        log.exception("artifacts: start-up reconcile failed")
    yield


router = APIRouter(prefix="/api/v1", tags=["artifacts"], lifespan=lifespan)


class ArtifactOut(BaseModel):
    id: str = Field(description="<kind>-<sha256>")
    kind: str
    sha256: str
    bytes: int
    filename: str
    media_type: str
    created: str
    meta: dict[str, Any]
    url: str = Field(description="same-origin download URL (HTTP range requests)")
    available: bool = Field(description="the file is present with its recorded size")


class ReconcileOut(BaseModel):
    checked_at: str
    orphaned: list[str]
    in_progress: list[str]
    missing: list[str]
    damaged: list[str]
    reindexed: list[str]
    unrecognised: list[str]


class ArtifactList(BaseModel):
    artifacts: list[ArtifactOut]
    reconcile: ReconcileOut | None = Field(None, description="the start-up check of this server process")


def _out(s: ArtifactStore, a: Artifact) -> ArtifactOut:
    try:
        available = s.path_of(a).stat().st_size == a.bytes
    except OSError:
        available = False
    return ArtifactOut(id=a.id, kind=a.kind, sha256=a.sha256, bytes=a.bytes, filename=a.filename,
                       media_type=a.media_type, created=a.created, meta=a.meta, url=f"/api/v1/artifacts/{a.id}",
                       available=available)


@router.get("/artifacts", response_model=ArtifactList)
def list_artifacts(request: Request) -> ArtifactList:
    s = store(request.app)
    report = getattr(request.app.state, "artifacts_reconcile", None)
    return ArtifactList(artifacts=[_out(s, a) for a in s.all()],
                        reconcile=ReconcileOut(**asdict(report)) if report else None)


def content_disposition(filename: str) -> str:
    ascii_name = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "._-") else "_" for ch in filename)
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{urllib.parse.quote(filename, safe='')}"


def _download(artifact_id: str, request: Request) -> Response:
    s = store(request.app)
    artifact = s.lookup(artifact_id)                 # validates the id before anything is read
    if artifact is None:
        raise ApiError(404, "not_found", "No such artifact")
    path = s.path_of(artifact)
    if not path.is_file():
        raise ApiError(410, "artifact_missing", "The artifact is recorded but its file is missing",
                       {"id": artifact.id})
    return serve_file(request, path, artifact.media_type,
                      headers={"Content-Disposition": content_disposition(artifact.filename),
                               "Cache-Control": "private, no-cache"})


BINARY = {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}


@router.get("/artifacts/{artifact_id}", response_class=Response,
            responses={200: {"content": BINARY, "description": "the whole file (attachment)"},
                       206: {"content": BINARY, "description": "one byte range (Range: bytes=...)"},
                       404: {"description": "unknown or invalid id"}, 410: {"description": "file missing"},
                       416: {"description": "range not satisfiable"}})
def get_artifact(artifact_id: str, request: Request) -> Response:
    return _download(artifact_id, request)


@router.head("/artifacts/{artifact_id}", include_in_schema=False)
def head_artifact(artifact_id: str, request: Request) -> Response:
    return _download(artifact_id, request)
