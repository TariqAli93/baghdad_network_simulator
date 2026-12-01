"""Analysis through the core: comparison of saved runs and the scientific-validation records. Nothing scientific is
computed here; every number is a recorded value or comes from a bns function.

    per run          bns.app.evidence.band_table; CDFs by bns.app.results.comparison_cdf (SINR floor, positive rates
                     for a log axis); network vs each site alone, additions that lowered coverage and coverage growth
                     as the run recorded them
    across runs      bns.app.results.differences (COMPARABLE), same_sites, grids_comparable; metric vs frequency from
                     the band tables; the A/B difference map by bns.app.results.difference_map, refused when the
                     receiver grids differ
    recorded         TR 38.901 comparisons, threshold x load sensitivity (bns.app.evidence.sensitivity_curves: the
                     reference threshold from the record), height sensitivity, limitations (bns.i18n)
    validation       categories kept apart: model-to-model (TR 38.901), engine experiments E1-E5, near-site
                     diagnosis, antenna placement, CPU/GPU agreement, convergence, MATLAB (export a case package in a
                     temporary folder; compare imported results by bns.validation.matlab_case); the scope of every
                     run (bns.analysis.validation_scope.run_evidence). Importing MATLAB results never marks anything
                     validated by itself.
"""

from __future__ import annotations

import io
import json
import re
import tempfile
import threading
import zipfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from bns import i18n
from bns.analysis import classification as cl
from bns.analysis import readiness
from bns.analysis import validation_scope as vs
from bns.app import evidence, results
from bns.app import workspace as ws
from bns.storage import for_root
from bns.validation import matlab_case as mc
from bns_studio.api import runs as runs_api
from bns_studio.api.common import KeyedCache, classification_out, finite, signature, stamp, study_area
from bns_studio.errors import ApiError
from bns_studio.migration.lock import ImportBusy, import_lock
from bns_studio.services import design as dz

CDF_POINTS = 512
CDF_METRICS = ("sinr_db", "rate_bps", "rate_3gpp_bps")
LIMITATION_KEYS = ("heights", "validated", "shannon", "greedy", "validation_scope", "candidate_6g", "runs_compared")
_TR = {"ar": i18n.translator("ar"), "en": i18n.translator("en")}


# ---------------------------------------------------------------- per run
def band_rows(run: results.Run) -> list[dict]:
    rows = []
    for r, sc in zip(evidence.band_table(run), run.scenarios, strict=True):
        try:
            gen = ws.generation(sc)
        except ValueError:
            gen = None
        rows.append({**finite(r)[0], "generation": gen, "candidate_6g": gen == "6g",
                     "custom": bool(sc.get("custom")), "preset": sc.get("preset", sc["id"])})
    return rows


def bands(base: Path, run_id: str) -> dict:
    run = runs_api.load(base, run_id)
    rows = band_rows(run)
    return {"run_id": run.path.name, "kind": run.kind, "rows": rows,
            "candidate_6g": any(r["candidate_6g"] for r in rows),
            "classification": classification_out(run.classification).model_dump(),
            "note": "Shannon rate = one user with the whole carrier: a theoretical link bound, not capacity or "
                    f"throughput. Unreached outdoor cells enter the SINR curve at {results.SINR_CDF_FLOOR_DB:g} dB "
                    "and the rate percentiles with 0."}


def cdf(base: Path, run_id: str, carrier: str, metric: str) -> dict:
    if metric not in CDF_METRICS:
        raise ApiError(404, "not_found", f"No comparison CDF {metric!r}", {"metrics": list(CDF_METRICS)})
    run = runs_api.load(base, run_id)
    key = runs_api.grid_key(run, carrier, metric)
    outdoor = np.asarray(runs_api.array(run, "outdoor"), dtype=bool)
    values = np.asarray(runs_api.array(run, key), dtype=float)[outdoor]
    out = results.comparison_cdf(values, metric)
    x, f = out["x"], out["f"]
    n = int(x.size)
    sub = n > CDF_POINTS
    if sub:
        idx = np.unique(np.round(np.linspace(0, n - 1, CDF_POINTS)).astype(int))
        x, f = x[idx], f[idx]
    return {"run_id": run.path.name, "carrier": carrier, "metric": metric, "unit": "dB" if metric == "sinr_db"
            else "bit/s", "x": [float(v) for v in x], "f": [float(v) for v in f], "outdoor_cells": int(outdoor.sum()),
            "points": n, "floored": out["floored"], "dropped": out["dropped"], "non_finite": out["non_finite"],
            "subsampled": sub, "rule": out["rule"],
            "method": "bns.app.results.comparison_cdf over outdoor cells"
                      + (f"; {len(x)} of {n} points at evenly spaced ranks" if sub else "")}


def network(base: Path, run_id: str) -> dict:
    """The network against each site alone, the additions that lowered coverage and the coverage growth in the given
    order, as a multi-site run recorded them."""
    run = runs_api.load(base, run_id)
    if run.kind != "multi_site":
        return {"run_id": run.path.name, "kind": run.kind, "available": False, "sites": [], "carriers": []}
    sites = [s["candidate_id"] for s in run.sites]
    carriers = []
    for sc in run.scenarios:
        r = (run.summary.get("results") or {}).get(sc["id"]) or {}
        alone = r.get("sites_alone") or []
        carriers.append({
            "carrier": sc["id"], "label": sc.get("label"), "frequency_hz": float(sc["frequency_hz"]),
            "network_coverage": (r.get("network") or {}).get("coverage_fraction"),
            "sites_alone": [{"site": sites[i] if i < len(sites) else str(i + 1),
                             "coverage": a.get("coverage_fraction") if a else None} for i, a in enumerate(alone)],
            "additions_that_lowered_coverage": finite(list(r.get("additions_that_lowered_coverage") or []))[0],
            "growth": [{"sites": list(g.get("sites") or []), "coverage": g.get("coverage_fraction")}
                       for g in r.get("grown_in_given_order") or []]})
    return {"run_id": run.path.name, "kind": run.kind, "available": len(sites) > 1, "sites": sites,
            "carriers": carriers,
            "note": "An added site is never assumed to help: every non-serving sector interferes (reuse 1)."}


# ---------------------------------------------------------------- across runs
def compare(base: Path, run_ids: list[str]) -> dict:
    if len(run_ids) < 2:
        raise ApiError(422, "need_two", "Select at least two runs to compare.")
    runs = [runs_api.load(base, r) for r in dict.fromkeys(run_ids)]
    if len(runs) < 2:
        raise ApiError(422, "need_two", "Select two different runs.")
    ref = runs[0]
    pairs = []
    for other in runs[1:]:
        diff = results.differences(ref, other)
        pairs.append({"reference": ref.path.name, "other": other.path.name, "differences": diff,
                      "comparable": not diff, "same_sites": results.same_sites(ref, other),
                      "same_grid": results.grids_comparable(ref, other)})
    return {"reference": ref.path.name, "fields": list(results.COMPARABLE), "pairs": pairs,
            "comparable": all(p["comparable"] for p in pairs),
            "runs": [{"run_id": r.path.name, "kind": r.kind, "created_utc": r.manifest.get("created_utc"),
                      "classification": classification_out(r.classification).model_dump(), "invalid": r.invalid,
                      "bands": band_rows(r)} for r in runs],
            "note": "Runs that differ in any listed field are not the same experiment: a difference between them is "
                    "the combined effect of all differing fields."}


def _difference(base: Path, a: str, carrier_a: str, b: str, carrier_b: str, layer: str) -> dict:
    if layer not in results.DIFFERENCE_LAYERS:
        raise ApiError(422, "layer_not_comparable", f"No difference map of {layer!r}: only dB layers "
                       f"({', '.join(results.DIFFERENCE_LAYERS)}) are compared as B - A.",
                       {"layers": list(results.DIFFERENCE_LAYERS)})
    ra, rb = runs_api.load(base, a), runs_api.load(base, b)
    area_a, area_b = (ra.manifest.get("area") or {}).get("name"), (rb.manifest.get("area") or {}).get("name")
    if not area_a or area_a != area_b:
        raise ApiError(409, "areas_differ", "The runs are of different study areas: their cells are different places "
                       "and are not compared cell by cell.", {"a": area_a, "b": area_b})
    if not results.cells_comparable(ra, rb):
        raise ApiError(409, "grids_differ", "The receiver grids differ (extent, cell size or receiver height): the "
                       "maps are not compared cell by cell.",
                       {"a": ra.manifest.get("grid"), "b": rb.manifest.get("grid")})
    ka, kb = runs_api.grid_key(ra, carrier_a, layer), runs_api.grid_key(rb, carrier_b, layer)
    oa = np.asarray(runs_api.array(ra, "outdoor"), dtype=bool)
    ob = np.asarray(runs_api.array(rb, "outdoor"), dtype=bool)
    if oa.shape != ob.shape:
        raise ApiError(409, "grids_differ", "The recorded arrays have different shapes.",
                       {"a": list(oa.shape), "b": list(ob.shape)})
    out = results.difference_map(runs_api.array(ra, ka), runs_api.array(rb, kb), oa & ob)
    names = runs_api.array_names(ra)
    xs = np.asarray(runs_api.array(ra, "x")) if "x" in names else ra.grid.x_centers
    ys = np.asarray(runs_api.array(ra, "y")) if "y" in names else ra.grid.y_centers
    area = runs_api._area(base, ra)
    if area is None:
        raise ApiError(409, "area_missing", "Original receiver coordinate reference is unavailable")
    g = runs_api.encode_grid(area, out["values"], oa & ob, xs, ys, float(ra.manifest["grid"]["cell_size_m"]),
                             source_id=f"difference:{ra.path.name}:{rb.path.name}", carrier=f"{carrier_a}:{carrier_b}",
                             layer=layer, key=f"{kb} - {ka}", masked=True, index_labels=None)
    return {**g, "info": {"a": ra.path.name, "b": rb.path.name, "carrier_a": carrier_a, "carrier_b": carrier_b,
                          "layer": layer, "limit": out["limit"], "finite": out["finite"], "no_path": out["no_path"],
                          "only_one": int((oa ^ ob).sum()), "differences": results.differences(ra, rb),
                          "same_sites": results.same_sites(ra, rb), "percentile": results.DIFF_PERCENTILE,
                          "min_limit": results.DIFF_MIN_LIMIT,
                          "method": "bns.app.results.difference_map: B - A on outdoor cells with a value in both"}}


_DIFF = KeyedCache(size=8)


def difference(base: Path, a: str, carrier_a: str, b: str, carrier_b: str, layer: str) -> dict:
    ra, rb = runs_api.load(base, a), runs_api.load(base, b)
    key = (stamp(runs_api.arrays_path(ra)), stamp(runs_api.arrays_path(rb)), carrier_a, carrier_b, layer)
    return _DIFF.get(key, lambda: _difference(base, a, carrier_a, b, carrier_b, layer))


# ---------------------------------------------------------------- recorded analyses
def sensitivity(base: Path) -> dict:
    out = []
    for item in evidence.sensitivity_analyses(base):
        d = item["data"]
        out.append({"run_id": item["run"], "label": d.get("label"), "loads": d["loads"],
                    "thresholds_db": d.get("thresholds_db"), "sourced": d.get("sourced"),
                    "curves": [evidence.sensitivity_curves(d, load) for load in d["loads"]],
                    "labels": {sc["id"]: sc.get("label") for sc in item["scenarios"]},
                    "markdown": blocks_of(item["markdown"]) if item["markdown"].is_file() else []})
    return {"analyses": out, "method": "scripts/run_sensitivity.py records (cached path gain, nothing traced)"}


def height_sensitivity(base: Path) -> dict:
    out = []
    for item in evidence.height_sensitivity(base):
        d = item["data"]
        args = d.get("arguments") or {}
        variants = []
        for v in d.get("variants") or []:
            model = v.get("model") or {}
            criteria = [{"max_path_loss_db": c.get("max_path_loss_db"), "share_all_sites": c.get("coverage_all_sites"),
                         "target": c.get("coverage_target"), "target_reached": c.get("target_reached"),
                         "greedy_sites": len(c.get("greedy_sites") or [])} for c in v.get("coverage") or []]
            variants.append({"model": model.get("name"), "approved": model.get("approved"),
                             "building_height_m": v.get("building_height_m"),
                             "los_fraction_any_site": v.get("los_fraction_any_site"),
                             "diffraction_only_fraction": v.get("diffraction_only_fraction"),
                             "shadow_fraction_all_sites": v.get("shadow_fraction_all_sites"),
                             "best_path_loss_db": v.get("best_path_loss_db"), "criteria": criteria})
        out.append({"name": item["name"], "area": args.get("area"), "band": args.get("band"),
                    "arguments": finite(args)[0], "note": d.get("note"), "variants": finite(variants)[0],
                    "sites": len(d.get("sites") or []),
                    "criterion": "path loss to the best site at most the threshold (recorded with the analysis): an "
                                 "illustrative geometry criterion, not the radio system's SINR coverage"})
    return {"analyses": out}


def limitations() -> dict:
    return {"items": [{"key": k, "ar": _TR["ar"](f"limitations.general.{k}"),
                       "en": _TR["en"](f"limitations.general.{k}")} for k in LIMITATION_KEYS]}


# ---------------------------------------------------------------- recorded Markdown as blocks
_TABLE_SEP = re.compile(r"^\|?\s*:?-{2,}")


def markdown_blocks(text: str) -> list[dict]:
    """A recorded Markdown note as display blocks (heading, paragraph, list, table), historical approval labels
    replaced by the result class they stand for (bns.analysis.classification.display_text)."""
    lines = cl.display_text(text).splitlines()
    out, para, items, i = [], [], [], 0

    def flush():
        nonlocal para, items
        if para:
            out.append({"kind": "paragraph", "text": " ".join(s.strip() for s in para)})
        if items:
            out.append({"kind": "list", "items": items})
        para, items = [], []

    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln.strip():
            flush()
        elif ln.startswith("#"):
            flush()
            level = len(ln) - len(ln.lstrip("#"))
            out.append({"kind": "heading", "level": level, "text": ln[level:].strip()})
        elif ln.lstrip().startswith("|") and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1].strip()):
            flush()
            head = [c.strip() for c in ln.strip().strip("|").split("|")]
            rows, i = [], i + 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            out.append({"kind": "table", "header": head, "rows": rows})
            continue
        elif ln.lstrip().startswith(("- ", "* ")):
            if para:
                out.append({"kind": "paragraph", "text": " ".join(s.strip() for s in para)})
                para = []
            items.append(ln.lstrip()[2:].strip())
        else:
            if items:
                out.append({"kind": "list", "items": items})
                items = []
            para.append(ln)
        i += 1
    flush()
    return out


def blocks_of(path: Path) -> list[dict]:
    return markdown_blocks(Path(path).read_text(encoding="utf-8"))


def _rel(base: Path, path: Path) -> str:
    try:
        return Path(path).resolve().relative_to(Path(base).resolve()).as_posix()
    except ValueError:
        return Path(path).name


# ---------------------------------------------------------------- validation records
def engine(base: Path) -> dict:
    return {"experiments": evidence.engine_experiments(base),
            "note": "Phase 0 engine experiments (outputs/runs/phase0): analytical references and convergence of the "
                    "engine itself; recorded notes are English."}


def records(base: Path) -> dict:
    notes = evidence.recorded_notes(base)
    out = {}
    for kind, paths in notes.items():
        out[kind] = [{"path": _rel(base, p), "folder": p.parent.name, "file": p.name, "blocks": blocks_of(p)}
                     for p in paths]
    return out


def tr38901_cells(base: Path, folder: str) -> dict:
    found = {f.name: f for f in results.list_validations(base)}
    if folder not in found:
        raise ApiError(404, "not_found", f"No TR 38.901 comparison {folder!r}", {"folders": sorted(found)})
    if not (found[folder] / "cells.csv").is_file():
        raise ApiError(404, "not_found", "This comparison has no cells.csv", {"folder": folder})
    return {"folder": folder, "groups": evidence.tr38901_cells(found[folder]),
            "note": "Traced (ray tracing) and TR 38.901 path loss per outdoor cell against the 2D distance: a "
                    "model-to-model comparison (category 2), not a validation against measurements."}


_SCOPES = KeyedCache(size=4)


def _scope_row(base: Path, run: results.Run) -> dict:
    e = vs.run_evidence(base, run.manifest)
    return {"run_id": run.path.name, "kind": run.kind, "created_utc": run.manifest.get("created_utc"),
            "key": e["key"], "has_scope": e["scope"] is not None, "validation": e["validation"],
            "recorded_validation": e["recorded_validation"], "validated": e["validated"],
            "result": run.classification.result, "missing": e["missing"],
            "matlab_same_scope": [m["case"] for m in e["matlab"] if m["same_scope"]],
            "convergence_same_scope": e["convergence"]["same_scope"], "profile": e["convergence"]["profile"]}


def scopes(base: Path) -> dict:
    """The validation scope and evidence of every saved run (bns.analysis.validation_scope.run_evidence)."""
    runs = results.list_runs(base)
    sig = (signature([r.path / "manifest.json" for r in runs]),
           signature([*(Path(base) / "validation").glob("**/comparison.json"),
                      *(for_root(base).validation).glob("**/comparison.json"),
                      Path(base) / "configs" / "simulation.yaml", Path(base) / "configs" / "approvals.yaml"]))
    rows = _SCOPES.get((str(base), sig), lambda: [_scope_row(base, r) for r in runs])
    return {"runs": rows, "note": "Evidence applies only to runs with the same scene, grid, rays, engine, antennas, "
                                  "mechanisms and seeds (docs/validation.md section 11); radio-only changes keep it."}


def scope(base: Path, run_id: str) -> dict:
    run = runs_api.load(base, run_id)
    e = vs.run_evidence(base, run.manifest)
    return {"run_id": run.path.name, **finite(e)[0], "result": run.classification.result,
            "classification": classification_out(run.classification).model_dump()}


# ---------------------------------------------------------------- MATLAB cross-check
CASE = re.compile(r"[a-z0-9][a-z0-9_.+-]{0,160}")


def matlab_export(base: Path, folder: str, scenario: str, per_class: int) -> tuple[str, bytes]:
    """The case package of a saved TR 38.901 comparison, built in a temporary folder, as a ZIP (nothing is written
    into the repository)."""
    found = {f.name: f for f in results.list_validations(base)}
    if folder not in found:
        raise ApiError(404, "not_found", f"No TR 38.901 comparison {folder!r}", {"folders": sorted(found)})
    with tempfile.TemporaryDirectory(prefix="bns-matlab-") as tmp:
        try:
            out = mc.export_case(base, found[folder], Path(tmp), scenario, per_class)
        except FileNotFoundError as exc:
            raise ApiError(409, "traces_missing", dz.relative(base, str(exc)), {"folder": folder}) from exc
        except (KeyError, ValueError) as exc:
            raise ApiError(422, "export_refused", dz.relative(base, str(exc)),
                           {"folder": folder, "scenario": scenario}) from exc
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(out.iterdir()):
                z.write(p, f"{out.name}/{p.name}")
        return out.name, buf.getvalue()


def _case_dir(base: Path, case: str) -> Path:
    if not CASE.fullmatch(case) or ".." in case:
        raise ApiError(404, "not_found", f"No MATLAB case {case!r}")
    parent = (Path(base) / "validation" / "matlab").resolve()
    folder = (parent / case).resolve()
    if folder.parent != parent or not (folder / "case.json").is_file():
        raise ApiError(404, "not_found", f"No MATLAB case {case!r}")
    return folder


RECORD_FILES = ("matlab_results.csv", "comparison.md", "comparison.json")    # comparison.json last: the evidence
LOCK_WAIT_SECONDS = 5.0
_CASE_GUARD = threading.Lock()
_CASE_LOCKS: dict[str, threading.Lock] = {}


def lock_base(base: Path, case: str) -> Path:
    """Where a case's record lock lives: the studio's folder of the repository (outputs/studio/locks), never inside
    validation/matlab; every server on this repository uses the same path."""
    return for_root(base).studio_dir / "locks" / f"matlab-{case}"


@contextmanager
def case_lock(base: Path, case: str):
    """One writer of a case's comparison at a time: a thread lock (threads of this server) and the OS lock of
    bns_studio.migration.lock (other processes; released by the OS when a holder dies). 409 busy otherwise."""
    path = lock_base(base, case)
    key = str(path.resolve()).lower()
    with _CASE_GUARD:
        local = _CASE_LOCKS.setdefault(key, threading.Lock())
    if not local.acquire(timeout=LOCK_WAIT_SECONDS):
        raise ApiError(409, "busy", "Another comparison of this case is being recorded.", {"case": case})
    try:
        with import_lock(path, wait=LOCK_WAIT_SECONDS):
            yield
    except ImportBusy as exc:
        raise ApiError(409, "busy", "Another process is recording a comparison of this case.", {"case": case}) from exc
    finally:
        local.release()


def _record(base: Path, folder: Path, case: str, files: list[tuple[str, bytes]]) -> None:
    """Write the comparison files of a case, each created exclusively, under the case lock; refused (409) when any of
    them exists: recorded evidence is never overwritten, and a partial attempt is removed again."""
    with case_lock(base, case):
        existing = [n for n in RECORD_FILES if (folder / n).exists()]
        if existing:
            raise ApiError(409, "comparison_exists", "This case already has recorded MATLAB results or a comparison; "
                           "they are never overwritten.", {"case": case, "files": existing})
        written: list[Path] = []
        try:
            for name, data in files:
                with open(folder / name, "xb") as f:
                    written.append(folder / name)
                    f.write(data)
        except FileExistsError as exc:
            for w in written:
                w.unlink(missing_ok=True)
            raise ApiError(409, "comparison_exists", "This case already has a recorded comparison.",
                           {"case": case}) from exc
        except OSError:
            for w in written:
                w.unlink(missing_ok=True)
            raise


def _shown_path(base: Path, text: str | None) -> str | None:
    """A recorded path as shown: relative to the repository, forward slashes; a path outside it by its name only."""
    if not text:
        return None
    path = Path(str(text).replace("\\", "/"))
    if not path.is_absolute():
        return path.as_posix()
    try:
        return path.resolve().relative_to(Path(base).resolve()).as_posix()
    except ValueError:
        return path.name


def matlab_compare(base: Path, case: str, text: str, record: bool) -> dict:
    """MATLAB results of a case compared with the Sionna values it was exported with (bns.validation.matlab_case),
    the B1 check and the scope of the source run. With record=True the comparison is written into the case folder
    as scripts/compare_matlab.py writes it (refused when one exists: recorded evidence is never overwritten). A
    comparison marks nothing validated by itself: that needs B1 in every band, the same scope and convergence."""
    folder = _case_dir(base, case)
    spec = json.loads((folder / "case.json").read_text(encoding="utf-8"))
    receivers = mc.read_receivers(folder)
    checksum = mc.package_checksum(folder)
    try:
        rows = mc.read_results(text, spec, receivers, package=checksum)
        comparison, lines = mc.compare(spec, receivers, rows)
        body = json.dumps(comparison, indent=2, allow_nan=False)       # strict JSON: no NaN or Infinity
    except ValueError as exc:
        raise ApiError(422, "results_invalid", str(exc), {"case": case}) from exc
    verified = mc.results_package(rows) == checksum
    tol = readiness.b1_tolerance(base)
    passes, failing = readiness.b1_check(comparison, tol)
    source = Path(base) / str(spec.get("source_run") or "").replace("\\", "/") / "manifest.json"
    src_scope = vs.from_manifest(json.loads(source.read_text(encoding="utf-8"))) if source.is_file() else None
    recorded = False
    if record:
        if not verified:
            raise ApiError(422, "package_unverified", "These results do not name their package (package_sha256): "
                           "they can be compared but not recorded. Export a new package and run its run_case.m.",
                           {"case": case})
        _record(base, folder, case, [("matlab_results.csv", text.encode("utf-8")),
                                     ("comparison.md", ("\n".join(lines) + "\n").encode("utf-8")),
                                     ("comparison.json", body.encode("utf-8"))])
        recorded = True
    return {"case": spec.get("case", case), "rows": len(rows), "comparison": finite(comparison)[0],
            "markdown": markdown_blocks("\n".join(lines)), "b1": {"tolerance_db": tol, "passes": passes,
                                                                    "failing": failing},
            "source_run": _shown_path(base, spec.get("source_run")), "scope_key": vs.key(src_scope),
            "has_scope": src_scope is not None, "package_verified": verified, "recorded": recorded,
            "statement": "A MATLAB comparison is model-to-model evidence for the source run's propagation scope only. "
                         "It marks nothing validated by itself: Validated Research Results also need the research "
                         "baseline, a complete dataset and an accepted final-scene convergence for the same scope."}
