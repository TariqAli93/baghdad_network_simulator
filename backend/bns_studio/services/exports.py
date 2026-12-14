"""Exports of saved runs (Phase 4, Reports & Export; A5, A14): files built from a run's recorded artifacts by `bns`
and published atomically through the artifact store (bns_studio.artifacts: staged, checksummed, os.replace).

    run_files(run)                the run folder's files that may leave the computer (never the .npz arrays)
    build_zip(store, run)         those files and EXPORT.json (classification, checksums, what was left out)
    build_statistics(store, run)  the recorded summary values per carrier as CSV or JSON
    build_stations(store, base, run)        stations / sites as GeoJSON in WGS 84 (bns.reporting.export)
    build_geotiff(store, run, grid)         one result grid as a GeoTIFF (bns.reporting.geotiff)
    build_figure(store, run, figure, fmt)   a publication figure, SVG or PNG (bns.reporting.figures)
    build_report(store, base, run, lang)    the printable HTML report as a file (bns.reporting.report)

GlobalBuildingAtlas (CC BY-NC 4.0): per-building values never leave the local files. A run whose dataset uses GBA
heights (restricted(): bns.reporting.report.gba_derived, decided from the dataset's recorded height provenance)
exports only files that carry no building heights (GBA_SAFE_PATTERNS: result tables and the result figures of
bns.reporting.report.RESULT_FIGURES; any other figure is left out); its station GeoJSON has every height emptied and
its report leaves out the recorded notes and any figure but the result figures. The scan below
(gba_reference, scan_text) is how the export check proves that no export of any run holds a GBA height.

Nothing scientific is computed here: values, grids and figures come from bns functions over recorded files.
"""

from __future__ import annotations

import csv
import fnmatch
import hashlib
import io
import json
import math
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from bns.app import results
from bns.reporting import figures as figs
from bns.reporting import geotiff as gt
from bns.reporting.export import STATISTICS_FIELDS, stations_geojson, statistics_rows
from bns.reporting.report import RESULT_FIGURES, dataset_root, gba_derived
from bns.storage import for_root
from bns_studio.artifacts import Artifact, ArtifactStore

GBA_LICENCE = ("GlobalBuildingAtlas building heights (CC BY-NC 4.0, non-commercial use only): per-building heights "
               "stay on this computer and are left out of every export (docs/licensing.md)")
# files of a GBA-derived run that hold no building height (result tables, figures, sweeps)
GBA_SAFE_PATTERNS = ("cells_*.csv", "summary.json", "sensitivity.json", "backend_agreement.json", *RESULT_FIGURES)
MEDIA = {".csv": "text/csv", ".json": "application/json", ".geojson": "application/geo+json", ".md": "text/markdown",
         ".png": "image/png", ".svg": "image/svg+xml", ".html": "text/html", ".zip": "application/zip",
         ".tif": "image/tiff", ".txt": "text/plain"}


def media_type(name: str) -> str:
    return MEDIA.get(Path(name).suffix.lower(), "application/octet-stream")


# ---------------------------------------------------------------- which recorded files leave the computer
def restricted(run: results.Run) -> bool:
    """The run's dataset uses GlobalBuildingAtlas heights: by its recorded height provenance (the run folder's
    repository root) or, conservatively, by a mention in its recorded area."""
    return gba_derived(run.manifest, dataset_root(run.path))


def run_files(run: results.Run) -> list[dict]:
    """Every regular file directly in the run folder except the arrays (.npz), with whether it may be exported.
    Sorted by name; a name is only ever matched against this listing, never joined from a request."""
    gba = restricted(run)
    out = []
    for p in sorted(run.path.iterdir(), key=lambda q: q.name):
        if not p.is_file() or p.suffix == ".npz":
            continue
        allowed = not gba or any(fnmatch.fnmatch(p.name, pat) for pat in GBA_SAFE_PATTERNS)
        if allowed and gba and p.suffix in (".json", ".csv") and _names_heights(p):
            allowed = False
        out.append({"name": p.name, "bytes": p.stat().st_size, "media_type": media_type(p.name), "path": p,
                    "exportable": allowed, "left_out_reason": None if allowed else GBA_LICENCE})
    return out


def _names_heights(path: Path) -> bool:
    text = path.read_text(encoding="utf-8", errors="replace")
    return "roof_height" in text or "height_m" in text


def exportable(run: results.Run, name: str) -> dict | None:
    return next((f for f in run_files(run) if f["name"] == name), None)


# ---------------------------------------------------------------- publication helpers
def _publish_bytes(store: ArtifactStore, kind: str, filename: str, data: bytes, meta: dict) -> Artifact:
    staged = store.stage(kind, filename)
    try:
        staged.write_bytes(data)
        return store.publish(staged, hashlib.sha256(data).hexdigest(), media_type=media_type(filename), meta=meta)
    except BaseException:
        store.discard(staged)
        raise


def _meta(run: results.Run, export: str, **more) -> dict:
    c = run.classification
    return {"run_id": run.path.name, "export": export, "classification": c.result, "label": c.label,
            "gba_restricted": restricted(run), **more}


def _stamp(run: results.Run) -> tuple[int, int, int, int, int, int]:
    """ZIP entry time: the run's creation time (deterministic: the same run gives the same archive)."""
    try:
        t = datetime.fromisoformat(str(run.manifest.get("created_utc")).replace("Z", "+00:00")).astimezone(UTC)
        return (max(t.year, 1980), t.month, t.day, t.hour, t.minute, t.second)
    except ValueError:
        return (1980, 1, 1, 0, 0, 0)


def build_zip(store: ArtifactStore, run: results.Run) -> Artifact:
    """The run's exportable files and EXPORT.json, written to the staging folder and published atomically."""
    files = run_files(run)
    keep = [f for f in files if f["exportable"]]
    when = _stamp(run)
    c = run.classification
    record = {"run_id": run.path.name, "recorded_run_id": run.manifest.get("run_id"),
              "classification": c.as_dict() | {"label": c.label}, "label": c.label,
              "source": f"outputs/runs/{run.path.parent.name}/{run.path.name}",
              "files": [{"name": f["name"], "bytes": f["bytes"],
                         "sha256": hashlib.sha256(f["path"].read_bytes()).hexdigest()} for f in keep],
              "left_out": [{"name": f["name"], "reason": f["left_out_reason"]} for f in files if not f["exportable"]]
              + [{"name": "*.npz", "reason": "result arrays (the API grids and the GeoTIFF export hold them)"}],
              "note": "Files as the run recorded them, unchanged. Every result is a simulation, not a measurement."}
    staged = store.stage("export", f"{run.path.name}.zip")
    try:
        with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as z:
            for f in keep:
                info = zipfile.ZipInfo(f["name"], date_time=when)
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, f["path"].read_bytes())
            info = zipfile.ZipInfo("EXPORT.json", date_time=when)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, json.dumps(record, indent=1, ensure_ascii=False))
        with zipfile.ZipFile(staged) as z:                 # verify before it becomes visible
            if z.testzip() is not None or sorted(z.namelist()) != sorted([f["name"] for f in keep] + ["EXPORT.json"]):
                raise RuntimeError("the archive did not verify")
        return store.publish(staged, media_type="application/zip",
                             meta=_meta(run, "zip", files=len(keep), left_out=len(record["left_out"]) - 1))
    except BaseException:
        store.discard(staged)
        raise


def _finite(v):
    return v if not isinstance(v, float) or math.isfinite(v) else None


def statistics_payload(run: results.Run) -> dict:
    rows = statistics_rows(run)
    replaced = [f"{r['carrier']}.{k}" for r in rows for k, v in r.items()
                if isinstance(v, float) and not math.isfinite(v)]
    c = run.classification
    return {"run_id": run.path.name, "label": c.label, "classification": c.as_dict(),
            "units": {"frequency_hz": "Hz", "bandwidth_hz": "Hz", "coverage_fraction": "fraction of outdoor cells",
                      "rx_power_dbm_median": "dBm", "rx_power_dbm_p5": "dBm", "sinr_db_median": "dB",
                      "sinr_db_p5": "dB",
                      "rate_median_bps": "bit/s", "rate_p5_bps": "bit/s", "rate_3gpp_median_bps": "bit/s",
                      "rate_3gpp_p5_bps": "bit/s",
                      "coverage_threshold": "dB (dBm when coverage_definition is rx_power_dbm)",
                      "sinr_threshold_db": "dB", "rx_power_threshold_dbm": "dBm",
                      "coverage_sinr_fraction": "fraction of outdoor cells",
                      "coverage_rx_power_fraction": "fraction of outdoor cells",
                      "coverage_combined_fraction": "fraction of outdoor cells", "sinr_interference_floor_db": "dB",
                      "rx_power_dbm_max": "dBm", "interference_limited_share": "fraction of outdoor cells",
                      "interference_over_noise_db_median": "dB", "sites_per_km2": "sites per km²"},
            "missing_note": "Empty values were not recorded by the run (older runs lack the coverage criteria and "
                            "the site density) or have no threshold set; they are never filled in.",
            "rate_note": "Shannon rates are theoretical upper bounds; rate_3gpp_* follow each band's mapping "
                         "(an NR-based approximation for candidate 6G).",
            "non_finite_as_null": replaced, "rows": [{k: _finite(v) for k, v in r.items()} for r in rows]}


def statistics_csv(run: results.Run) -> bytes:
    buf = io.StringIO()
    buf.write(f"# {run.classification.label}\n")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(STATISTICS_FIELDS)
    for r in statistics_rows(run):
        w.writerow(["" if r[k] is None else (repr(r[k]) if isinstance(r[k], float) else r[k])
                    for k in STATISTICS_FIELDS])
    return buf.getvalue().encode("utf-8")


def build_statistics(store: ArtifactStore, run: results.Run, fmt: str) -> Artifact:
    if fmt == "csv":
        return _publish_bytes(store, "table", f"statistics-{run.path.name}.csv", statistics_csv(run),
                              _meta(run, "statistics.csv"))
    data = json.dumps(statistics_payload(run), indent=1, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return _publish_bytes(store, "table", f"statistics-{run.path.name}.json", data, _meta(run, "statistics.json"))


def stations_payload(area, run: results.Run, proj: str) -> dict:
    from bns.geospatial.study_area import local_transformer

    transformer = local_transformer(area.center_lat, area.center_lon)   # the scene's own projection
    return stations_geojson(run, transformer, proj=proj, redact_heights=GBA_LICENCE if restricted(run)
                            else None)


def build_stations(store: ArtifactStore, area, run: results.Run, proj: str) -> Artifact:
    data = json.dumps(stations_payload(area, run, proj), indent=1, ensure_ascii=False, allow_nan=False).encode()
    return _publish_bytes(store, "geojson", f"stations-{run.path.name}.geojson", data, _meta(run, "stations.geojson"))


def geotiff_bytes(run: results.Run, grid: dict) -> bytes:
    """grid: bns_studio.api.runs._grid output ({payload, meta}): the API grid, written unchanged."""
    meta = grid["meta"]
    ny, nx = meta.shape
    values = np.frombuffer(grid["payload"], dtype="<f4").reshape(ny, nx)
    description = json.dumps({"run_id": run.path.name, "carrier": meta.carrier, "layer": meta.layer,
                              "unit": meta.unit, "masked": meta.masked, "nodata": meta.nodata,
                              "label": run.classification.label, "api_sha256": meta.sha256,
                              "rows": "north to south in this file; the API grid's rows run south to north"},
                             ensure_ascii=False)
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "g.tif"
        gt.write_geotiff(path, values, x0=meta.x0, y0=meta.y0, cell_size_m=meta.cell_size_m,
                         crs=gt.TransverseMercator.from_proj(meta.crs.proj), description=description,
                         nodata="nan" if meta.masked or meta.counts.nan else None)
        return path.read_bytes()


def build_geotiff(store: ArtifactStore, run: results.Run, grid: dict) -> Artifact:
    meta = grid["meta"]
    data = geotiff_bytes(run, grid)
    name = f"{run.path.name}-{meta.carrier}-{meta.layer}{'' if meta.masked else '-recorded'}.tif"
    return _publish_bytes(store, "geotiff", name, data, _meta(run, "geotiff", carrier=meta.carrier, layer=meta.layer,
                                                              masked=meta.masked, api_sha256=meta.sha256))


def build_figure(store: ArtifactStore, run: results.Run, figure_id: str, fmt: str, dpi: int) -> Artifact:
    data = figs.render(run, figure_id, fmt, dpi=dpi)
    suffix = f"-{dpi}dpi" if fmt == "png" else ""
    return _publish_bytes(store, "figure", f"{run.path.name}-{figure_id}{suffix}.{fmt}", data,
                          _meta(run, "figure", figure=figure_id, format=fmt, dpi=dpi if fmt == "png" else None))


def build_report(store: ArtifactStore, run: results.Run, html: str, lang: str) -> Artifact:
    return _publish_bytes(store, "report", f"report-{run.path.name}-{lang}.html", html.encode("utf-8"),
                          _meta(run, "report", lang=lang))


# ---------------------------------------------------------------- the GBA scan (export check, tests)
GBA_MARKERS = re.compile(r"globalbuildingatlas|gba\.lod1|dataset:gba|\bgba\b", re.IGNORECASE)
_LENGTH = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)\s?m\b")
_JSON_HEIGHT = re.compile(r"height", re.IGNORECASE)
_RECORD_SPLIT = re.compile(r"[\n;<>|]")
BUILDING_TOKEN = re.compile(r"(?<![\w/])(?:way|relation|node)/\d+(?!\d)|3d_globfp/[A-Za-z0-9_/]+")


def gba_reference(base: Path) -> dict[str, list[float]]:
    """building id -> every GlobalBuildingAtlas height held locally: the raw extracts (data/raw/heights/gba), the
    evaluation tables (outputs/datasets/*/gba_buildings.csv) and GBA-sourced heights of any scene variant."""
    ref: dict[str, set[float]] = {}
    for p in sorted((base / "data" / "raw" / "heights" / "gba").glob("*.json")):
        if p.name.endswith(".meta.json"):
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        for bid, entries in (data or {}).items():
            for e in entries if isinstance(entries, list) else [entries]:
                if isinstance(e, dict) and isinstance(e.get("height"), (int, float)):
                    ref.setdefault(str(bid), set()).add(float(e["height"]))
    for p in sorted((for_root(base).datasets).glob("*/gba_buildings.csv")):
        with p.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(line for line in f if not line.startswith("#")):
                v = row.get("gba_height_m")
                if v not in (None, ""):
                    ref.setdefault(row["building_id"], set()).add(float(v))
    for p in sorted((for_root(base).scenes).glob("*/*/buildings.geojson")):
        text = p.read_text(encoding="utf-8")
        if not GBA_MARKERS.search(text):
            continue
        for feat in json.loads(text).get("features") or []:
            props = feat.get("properties") or {}
            entries = [props] + [a for a in props.get("height_alternatives") or [] if isinstance(a, dict)]
            for e in entries:
                src = str(e.get("height_source") or e.get("source") or "")
                if GBA_MARKERS.search(src) and isinstance(e.get("height_m"), (int, float)):
                    ref.setdefault(str(props.get("building_id")), set()).add(float(e["height_m"]))
    return {k: sorted(v) for k, v in ref.items()}


def own_heights(base: Path, manifest: dict) -> dict[str, float]:
    """Heights the run's own dataset variant holds, from sources other than GBA (the legitimate values)."""
    area = manifest.get("area") or {}
    path = for_root(base).scenes / str(area.get("name")) / str(area.get("variant")) / "buildings.geojson"
    if not area.get("name") or not path.is_file():
        return {}
    out = {}
    for feat in json.loads(path.read_text(encoding="utf-8")).get("features") or []:
        p = feat.get("properties") or {}
        if p.get("height_m") is not None and not GBA_MARKERS.search(str(p.get("height_source") or "")):
            out[str(p.get("building_id"))] = float(p["height_m"])
    return out


def _decimals(text: str) -> int:
    return len(text.split(".")[1]) if "." in text else 0


def _matches(value_text: str, gba: list[float], own: float | None) -> bool:
    v = float(value_text)
    if own is not None and abs(v - own) < 1e-6:
        return False                                  # the run's own (non-GBA) height of that building
    tol = 0.5 * 10 ** -_decimals(value_text) + 1e-9
    return any(abs(v - g) <= tol for g in gba)


def scan_text(text: str, ref: dict[str, list[float]], own: dict[str, float]) -> dict:
    """Mentions of GBA (markers) and leaks: a building id of the GBA table paired, in the same JSON record or text
    record (a line, table cell, HTML element text or '; '-separated part), with a length equal (to the written
    precision) to one of its GBA heights and not to that building's height in the run's own dataset."""
    leaks, mentions = [], len(GBA_MARKERS.findall(text))
    ids = sorted(set(BUILDING_TOKEN.findall(text)) & set(ref))
    if not ids:
        return {"mentions": mentions, "leaks": leaks, "ids_seen": 0}
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if data is not None:
        def walk(obj):
            if isinstance(obj, dict):
                bid = obj.get("building_id")
                if isinstance(bid, str) and bid in ref:
                    for k, v in obj.items():
                        if _JSON_HEIGHT.search(k) and isinstance(v, (int, float)) and not isinstance(v, bool) \
                                and "antenna" not in k and _matches(repr(float(v)), ref[bid], own.get(bid)):
                            leaks.append({"building_id": bid, "field": k, "value": v})
                for v in obj.values():
                    walk(v)
            elif isinstance(obj, list):
                for v in obj:
                    walk(v)
        walk(data)
    else:
        for line in _RECORD_SPLIT.split(text):          # one record: a line, cell, list item or "; " part
            for bid in set(BUILDING_TOKEN.findall(line)) & set(ids):
                for m in _LENGTH.finditer(line):
                    if line[max(0, m.start() - 8):m.start()].strip().endswith("antenna"):
                        continue
                    if _matches(m.group(1), ref[bid], own.get(bid)):
                        leaks.append({"building_id": bid, "field": "text", "value": m.group(1)})
    return {"mentions": mentions, "leaks": leaks, "ids_seen": len(ids)}
