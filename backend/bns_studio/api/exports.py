"""Exports of runs and results (Phase 4, Reports & Export; A5, A14): files built by `bns` from recorded runs, never
recomputed here, and published atomically through the artifact store (bns_studio.services.exports). A POST
builds one export and answers its artifact record; the file downloads from /api/v1/artifacts/{id}. Recorded files
of a run download directly (they are immutable), by a name matched against the run folder's listing.

GlobalBuildingAtlas (CC BY-NC 4.0): a run whose dataset uses GBA heights exports no file that carries building
heights (409 `gba_restricted` for those), its station GeoJSON has the heights emptied and its report leaves the
recorded notes out. Machine-readable exports keep their English field names in both interface languages.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from bns import i18n
from bns.app import evidence, sources
from bns.reporting import figures as figs
from bns.reporting.report import build_html, gba_derived
from bns_studio.api import runs as runs_api
from bns_studio.api.artifacts import ArtifactOut, _out, content_disposition, store
from bns_studio.api.common import ClassificationOut, classification_out, proj_string, root
from bns_studio.errors import ApiError
from bns_studio.ranges import serve_file
from bns_studio.services import exports as svc

router = APIRouter(prefix="/api/v1/exports", tags=["exports"])


class RunFile(BaseModel):
    name: str
    bytes: int
    media_type: str
    exportable: bool
    left_out_reason: str | None
    url: str | None = Field(description="direct download (recorded file, unchanged); null when left out")


class FigureSpec(BaseModel):
    id: str
    kind: Literal["map", "cdf"]
    layer: str
    title: str


class GridRef(BaseModel):
    carrier: str
    layer: str


class ExportCatalog(BaseModel):
    run_id: str
    kind: str
    classification: ClassificationOut
    gba_restricted: bool = Field(description="the dataset uses GlobalBuildingAtlas heights (CC BY-NC 4.0)")
    gba_licence: str | None
    files: list[RunFile]
    figures: list[FigureSpec]
    grids: list[GridRef] = Field(description="every result layer of the run's carriers and generations (GeoTIFF)")
    figure_engine: str = "matplotlib with bns.reporting.plotstyle, redrawn from the recorded arrays (backend)"
    geotiff_note: str = ("float32 exactly as the API grid; rows north to south in the file; PixelIsPoint, tie point = "
                         "centre of the south-west cell (x0, y0); user-defined transverse Mercator of the area")


def _run(request: Request, run_id: str):
    return runs_api.load(root(request), run_id)


def _grids(run) -> list[GridRef]:
    names = runs_api.array_names(run)
    known = runs_api.carrier_ids(run) + runs_api.generation_ids(names)
    return [GridRef(carrier=c, layer=layer) for c in known for layer in runs_api.layers_of(names, c, known)[0]]


@router.get("/runs/{run_id}", response_model=ExportCatalog)
def get_run_exports(run_id: str, request: Request) -> ExportCatalog:
    """What a run can export: its recorded files (with whether each may leave the computer), the figures and the
    grids. A GBA-derived run lists its restricted files with the reason, never their content."""
    run = _run(request, run_id)
    gba = gba_derived(run.manifest)
    files = [RunFile(name=f["name"], bytes=f["bytes"], media_type=f["media_type"], exportable=f["exportable"],
                     left_out_reason=f["left_out_reason"],
                     url=f"/api/v1/exports/runs/{run.path.name}/files/{f['name']}" if f["exportable"] else None)
             for f in svc.run_files(run)]
    return ExportCatalog(run_id=run.path.name, kind=run.kind, classification=classification_out(run.classification),
                         gba_restricted=gba, gba_licence=svc.GBA_LICENCE if gba else None, files=files,
                         figures=[FigureSpec(**f) for f in figs.available(run)], grids=_grids(run))


BINARY = {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}


@router.get("/runs/{run_id}/files/{name}", response_class=Response,
            responses={200: {"content": BINARY, "description": "the recorded file, unchanged (attachment)"},
                       409: {"description": "gba_restricted: holds per-building GlobalBuildingAtlas heights"}})
def get_run_file(run_id: str, name: str, request: Request) -> Response:
    run = _run(request, run_id)
    f = svc.exportable(run, name)                     # matched against the folder listing, never joined
    if f is None:
        raise ApiError(404, "not_found", f"The run has no exportable file {name!r}")
    if not f["exportable"]:
        raise ApiError(409, "gba_restricted", f["left_out_reason"], {"name": name})
    return serve_file(request, f["path"], f["media_type"],
                      headers={"Content-Disposition": content_disposition(f["name"]),
                               "Cache-Control": "private, no-cache"})


def _created(request: Request, artifact) -> ArtifactOut:
    return _out(store(request.app), artifact)


@router.post("/runs/{run_id}/zip", status_code=201, response_model=ArtifactOut)
async def export_run_zip(run_id: str, request: Request) -> ArtifactOut:
    """The run folder without the arrays (.npz), and EXPORT.json (classification, checksums, files left out)."""
    run = _run(request, run_id)
    return _created(request, await run_in_threadpool(svc.build_zip, store(request.app), run))


@router.post("/runs/{run_id}/statistics", status_code=201, response_model=ArtifactOut)
async def export_run_statistics(run_id: str, request: Request,
                                format: Literal["csv", "json"] = Query("csv")) -> ArtifactOut:  # noqa: A002
    """The recorded summary values per carrier and generation (bns.reporting.export.statistics_rows)."""
    run = _run(request, run_id)
    return _created(request, await run_in_threadpool(svc.build_statistics, store(request.app), run, format))


@router.post("/runs/{run_id}/stations", status_code=201, response_model=ArtifactOut)
async def export_run_stations(run_id: str, request: Request) -> ArtifactOut:
    """Stations (workspace runs) or sites / candidates as GeoJSON, WGS 84 through the scene's transverse Mercator."""
    base = root(request)
    run = _run(request, run_id)
    area = runs_api._area(base, run)
    if area is None:
        raise ApiError(404, "not_found", f"The run's study area is not configured: {run.manifest.get('area')}")
    return _created(request, await run_in_threadpool(svc.build_stations, store(request.app), area, run,
                                                     proj_string(area)))


@router.post("/runs/{run_id}/geotiff/{carrier}/{layer}", status_code=201, response_model=ArtifactOut)
async def export_run_geotiff(run_id: str, carrier: str, layer: str, request: Request,
                             masked: bool = runs_api.MASKED) -> ArtifactOut:
    """One result grid as a GeoTIFF: the float32 values of GET /runs/{id}/grids/{carrier}/{layer} unchanged, in the
    grid's own local transverse Mercator (the meta's crs.proj)."""
    base = root(request)
    run = _run(request, run_id)
    grid = runs_api._grid(base, run, carrier, layer, masked)
    return _created(request, await run_in_threadpool(svc.build_geotiff, store(request.app), run, grid))


@router.post("/runs/{run_id}/figures/{figure_id}", status_code=201, response_model=ArtifactOut)
async def export_run_figure(run_id: str, figure_id: str, request: Request,
                            format: Literal["svg", "png"] = Query("svg"),  # noqa: A002
                            dpi: int = Query(300, ge=figs.MIN_DPI, le=figs.MAX_DPI)) -> ArtifactOut:
    run = _run(request, run_id)
    if figure_id not in {f["id"] for f in figs.available(run)}:
        raise ApiError(404, "not_found", f"No figure {figure_id!r} for this run")
    return _created(request, await run_in_threadpool(svc.build_figure, store(request.app), run, figure_id, format, dpi))


def report_html(base, run, lang: str) -> str:
    """The printable report as GET /runs/{id}/report serves it: the latest TR 38.901 summary appended (as
    app/views/reports.py does) and the cited sources named from the registry."""
    validation = evidence.validation_summary(base)
    note = validation["folder"] / "summary.md" if validation else None
    extra = ({i18n.translate(lang, "report.validation_extra"): note.read_text(encoding="utf-8")}
             if note is not None and note.is_file() else {})
    return build_html(run.path, extra_markdown=extra, invalid_reason=run.invalid, lang=lang,
                      references=sources.registry(base))


@router.post("/runs/{run_id}/report", status_code=201, response_model=ArtifactOut)
async def export_run_report(run_id: str, request: Request, lang: Literal["ar", "en"] = "ar") -> ArtifactOut:
    """The printable report as a self-contained HTML file (print it to PDF from the browser)."""
    base = root(request)
    run = _run(request, run_id)
    if run.kind not in ("single_site", "multi_site", "site_plan"):
        raise ApiError(404, "not_found", f"No report for run {run_id!r}")
    html = await run_in_threadpool(report_html, base, run, lang)
    return _created(request, await run_in_threadpool(svc.build_report, store(request.app), run, html, lang))
