"""Data management (Phase 5): project archives (.bnsproj), station import, storage and safe cleanup, integrity and
recovery. Registered empty; the routes arrive with the Phase 5 data-management work."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1/data", tags=["data"])
