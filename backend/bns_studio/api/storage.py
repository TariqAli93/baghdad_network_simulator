"""Disk use of the legacy data and caches (read-only: nothing is cleaned or moved here)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from bns_studio.api.common import root
from bns_studio.migration.discover import discover
from bns_studio.services.storage import folder_size

router = APIRouter(prefix="/api/v1", tags=["storage"])
FOLDERS = ("data/cache/pathgain", "data/cache/drjit", "outputs/runs")


class FolderSize(BaseModel):
    path: str
    exists: bool
    bytes: int
    files: int


class Storage(BaseModel):
    inventory: dict[str, Any] = Field(description="bns_studio.migration.discover(root).summary()")
    folders: list[FolderSize]
    warnings: list[str]


@router.get("/storage", response_model=Storage)
def get_storage(request: Request) -> Storage:
    base = root(request)
    inv = discover(base, checksums=False)          # counts only: checksums are the import's business
    folders = []
    for rel in FOLDERS:
        p = base / rel
        size, files = folder_size(p) if p.is_dir() else (0, 0)
        folders.append(FolderSize(path=rel, exists=p.is_dir(), bytes=size, files=files))
    return Storage(inventory=inv.summary(), folders=folders, warnings=list(inv.warnings))
