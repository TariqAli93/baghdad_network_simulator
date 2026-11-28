"""Exports of runs and results (Phase 4, Reports & Export): files built by `bns` from recorded runs, never recomputed
here. Registered empty; the routes arrive with the Reports & Export work."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1/exports", tags=["exports"])
