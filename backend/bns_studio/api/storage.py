"""Disk use of the legacy data and caches (read-only: nothing is cleaned or moved here)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from bns_studio.api.common import root
from bns_studio.migration.discover import discover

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


def folder_size(path: Path) -> tuple[int, int]:
    """(bytes, files) under path, without following links."""
    total = count = 0
    stack = [str(path)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for e in entries:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    elif e.is_file(follow_symlinks=False):
                        total += e.stat(follow_symlinks=False).st_size
                        count += 1
        except OSError:
            continue
    return total, count


@router.get("/storage", response_model=Storage)
def get_storage(request: Request) -> Storage:
    base = root(request)
    inv = discover(base)
    folders = []
    for rel in FOLDERS:
        p = base / rel
        size, files = folder_size(p) if p.is_dir() else (0, 0)
        folders.append(FolderSize(path=rel, exists=p.is_dir(), bytes=size, files=files))
    return Storage(inventory=inv.summary(), folders=folders, warnings=list(inv.warnings))
