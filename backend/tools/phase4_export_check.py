"""Phase 4 evidence for Reports & Export: every export of every saved run checked against the run's own files.

  uv run python backend/tools/phase4_export_check.py [--out docs/web-studio/phase4-export-check.json]

A studio on the REAL repository root (read only) with a temporary data folder (the artifact store; deleted
afterwards) and no legacy import. Checks:
  (a) GeoTIFF: one grid per carrier (sinr_db) of the demonstration run and of the mixed-network run, exported and
      read back with Pillow (independent reader) and bns.reporting.geotiff: float32 bits identical to the API grid,
      tie point and pixel scale equal to the grid's x0, y0 and cell size, GeoKeys decoded to the grid's projection
      (pyproj CRS equality with the meta's crs.proj);
  (b) ZIP and CSV: every complete run's ZIP holds exactly its exportable files byte for byte (plus EXPORT.json),
      the recorded cell CSVs download unchanged, and the statistics CSV holds the summary.json values;
  (c) GlobalBuildingAtlas: every exportable file and every generated export of every run scanned for per-building
      GBA heights (bns_studio.services.exports.scan_text against every GBA value held locally), plus the positive
      control on a temporary GBA run (the scan finds the planted value in the run folder, in no export);
  (d) report numbers: every carrier, generation and plan cell of every report (Arabic and English) equals the
      run's summary.json value, and its printed text is that value formatted.
No simulation, nothing written outside the temporary folder and --out.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from bns.runtime import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "backend" / "tests"))

from export_tree import GBA_RUN, gba_root  # noqa: E402

TOKEN = "phase4-export-check"
H = {"X-CSRF-Token": TOKEN}
DEMO = "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-20261127T162816Z"
MIXED = "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-4sites-ws-20261127T205522Z"


def client_for(root: Path, data: Path):
    from fastapi.testclient import TestClient

    from bns_studio.main import create_app
    from bns_studio.settings import Settings

    settings = Settings(root=root, data_dir=data, static_dir=data / "dist", session_token=TOKEN)
    return TestClient(create_app(settings), base_url="http://127.0.0.1:8600")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def post(c, url: str, **params) -> tuple[dict, bytes]:
    r = c.post(url, headers=H, params=params)
    r.raise_for_status()
    a = r.json()
    body = c.get(a["url"]).content
    assert sha(body) == a["sha256"]
    return a, body


# ---------------------------------------------------------------- (a) GeoTIFF read-back
def geotiff_check(c, run_ids: list[str]) -> dict:
    from PIL import Image
    from pyproj import CRS

    from bns.reporting import geotiff as gt

    rows = []
    for run_id in run_ids:
        detail = c.get(f"/api/v1/runs/{run_id}").json()
        carriers = [x["id"] for x in detail["carriers"]] + [g["grid_carrier"] for g in detail["generations"]]
        for carrier in carriers:
            meta = c.get(f"/api/v1/runs/{run_id}/grids/{carrier}/sinr_db/meta").json()
            api = c.get(f"/api/v1/runs/{run_id}/grids/{carrier}/sinr_db").content
            a, tif = post(c, f"/api/v1/exports/runs/{run_id}/geotiff/{carrier}/sinr_db")
            ny, nx = meta["shape"]
            expected = np.frombuffer(api, dtype="<f4").reshape(ny, nx)
            with Image.open(io.BytesIO(tif)) as im:
                pixels = np.asarray(im, dtype=np.float32)
                tags = dict(im.tag_v2)
            with tempfile.NamedTemporaryFile(suffix=".tif", delete=False) as f:
                f.write(tif)
            try:
                back = gt.read_geotiff(Path(f.name))
            finally:
                os.unlink(f.name)
            tie = list(tags[gt.MODEL_TIEPOINT])
            scale = list(tags[gt.MODEL_PIXEL_SCALE])
            keys = gt.decode_geokeys(tags[gt.GEO_KEY_DIRECTORY], tags[gt.GEO_DOUBLE_PARAMS], tags[gt.GEO_ASCII_PARAMS])
            decoded = gt.crs_from_geokeys(keys)
            rows.append({
                "run_id": run_id, "carrier": carrier, "layer": "sinr_db", "shape": [ny, nx], "masked": meta["masked"],
                "api_sha256": meta["sha256"], "geotiff_sha256": a["sha256"], "geotiff_bytes": a["bytes"],
                "pillow_bits_identical": pixels[::-1].tobytes() == expected.tobytes(),
                "bns_reader_bits_identical": back.values.tobytes() == expected.tobytes(),
                "nan_cells": int(np.isnan(expected).sum()), "neg_inf_cells": int(np.isneginf(expected).sum()),
                "tie_point": tie, "pixel_scale": scale,
                "grid_x0_y0_cell": [meta["x0"], meta["y0"], meta["cell_size_m"]],
                "tie_point_equal": tie == [0.0, float(ny - 1), 0.0, meta["x0"], meta["y0"], 0.0],
                "pixel_scale_equal": scale == [meta["cell_size_m"], meta["cell_size_m"], 0.0],
                "geokeys": {"model_type": keys[gt.GT_MODEL_TYPE], "raster_type": keys[gt.GT_RASTER_TYPE],
                            "projected_cs": keys[gt.PROJECTED_CS_TYPE], "coord_trans": keys[gt.PROJ_COORD_TRANS],
                            "nat_origin_lat": keys[gt.PROJ_NAT_ORIGIN_LAT],
                            "nat_origin_lon": keys[gt.PROJ_NAT_ORIGIN_LONG],
                            "scale": keys[gt.PROJ_SCALE_AT_NAT_ORIGIN], "false_easting": keys[gt.PROJ_FALSE_EASTING],
                            "false_northing": keys[gt.PROJ_FALSE_NORTHING], "geographic": keys[gt.GEOGRAPHIC_TYPE]},
                "grid_proj": meta["crs"]["proj"],
                "projection_equal": CRS(decoded.proj_string()).equals(CRS(meta["crs"]["proj"])),
                "origin_equal_area_centre": (keys[gt.PROJ_NAT_ORIGIN_LAT], keys[gt.PROJ_NAT_ORIGIN_LONG])
                == (meta["crs"]["center_lat"], meta["crs"]["center_lon"])})
    keys = ("pillow_bits_identical", "bns_reader_bits_identical", "tie_point_equal", "pixel_scale_equal",
            "projection_equal", "origin_equal_area_centre")
    return {"grids": rows, "all_pass": all(r[k] for r in rows for k in keys), "checked": len(rows),
            "reader": "Pillow (pixels and tags, independent of the writer) and bns.reporting.geotiff.read_geotiff; "
                      "projection compared with pyproj CRS.equals"}


# ---------------------------------------------------------------- (b) ZIP and CSV
def zip_csv_check(c, base: Path, runs: list[dict]) -> dict:
    from bns.app import results
    from bns.reporting.export import statistics_rows
    from bns_studio.services import exports as svc

    out, problems = [], []
    for item in runs:
        run_id = item["run_id"]
        run = results.load_run(next(p for p in (base / "outputs" / "runs" / m / run_id
                                                for m in ("research", "development")) if p.exists()))
        files = [f for f in svc.run_files(run) if f["exportable"]]
        _, data = post(c, f"/api/v1/exports/runs/{run_id}/zip")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = sorted(z.namelist())
            same = all(z.read(f["name"]) == f["path"].read_bytes() for f in files)
            record = json.loads(z.read("EXPORT.json"))
        names_ok = names == sorted([f["name"] for f in files] + ["EXPORT.json"])
        checksums_ok = {f["name"]: f["sha256"] for f in record["files"]} == {
            f["name"]: sha(f["path"].read_bytes()) for f in files}
        cells = [f for f in files if f["name"].startswith("cells_") and f["name"].endswith(".csv")]
        cells_ok = all(c.get(f"/api/v1/exports/runs/{run_id}/files/{f['name']}").content == f["path"].read_bytes()
                       for f in cells)
        _, stat = post(c, f"/api/v1/exports/runs/{run_id}/statistics", format="csv")
        lines = stat.decode("utf-8").splitlines()
        rows = list(csv.DictReader(lines[1:]))
        expected = statistics_rows(run)
        compared, mismatched = 0, []
        for row, exp in zip(rows, expected, strict=True):
            for key in ("coverage_fraction", "rx_power_dbm_median", "sinr_db_median", "sinr_db_p5", "rate_p5_bps",
                        "rate_median_bps", "rate_3gpp_p5_bps"):
                compared += 1
                got = float(row[key]) if row[key] else None
                both_nan = got is not None and exp[key] is not None and np.isnan(got) and np.isnan(exp[key])
                if got != exp[key] and not both_nan:
                    mismatched.append(f"{row['carrier']}.{key}")
        label_ok = lines[0] == f"# {run.classification.label}"
        ok = (names_ok and same and checksums_ok and cells_ok and not mismatched and label_ok
              and len(rows) == len(expected))
        if not ok:
            problems.append(run_id)
        out.append({"run_id": run_id, "zip_entries": len(names), "files_identical": same, "names_equal": names_ok,
                    "checksums_equal": checksums_ok, "cell_csvs": len(cells), "cell_csvs_identical": cells_ok,
                    "statistics_rows": len(rows), "statistics_values_compared": compared,
                    "statistics_mismatches": mismatched, "classification_line": label_ok})
    return {"runs": out, "checked": len(out), "failing_runs": problems, "all_pass": not problems}


# ---------------------------------------------------------------- (c) GlobalBuildingAtlas scan
def chunk_texts(png: bytes) -> list[bytes]:
    """The text chunks (tEXt, iTXt, zTXt) of a PNG file: the only text a PNG carries."""
    import struct

    out, i = [], 8
    while i + 8 <= len(png):
        (n,), kind = struct.unpack(">I", png[i:i + 4]), png[i + 4:i + 8]
        if kind in (b"tEXt", b"iTXt", b"zTXt"):
            out.append(png[i + 8:i + 8 + n])
        i += 12 + n
    return out


def gba_check(c, base: Path, runs: list[dict], tmp: Path) -> dict:
    from bns.app import results
    from bns_studio.services import exports as svc

    ref = svc.gba_reference(base)
    values = sum(len(v) for v in ref.values())
    per_run, leaks, mentions, files_scanned, bytes_scanned, binary = [], [], 0, 0, 0, 0
    for item in runs:
        run_id = item["run_id"]
        run = results.load_run(next(p for p in (base / "outputs" / "runs" / m / run_id
                                                for m in ("research", "development")) if p.exists()))
        own = svc.own_heights(base, run.manifest)
        texts: dict[str, bytes] = {}
        _, data = post(c, f"/api/v1/exports/runs/{run_id}/zip")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                texts[f"zip/{n}"] = z.read(n)
        exports = [("stations.geojson", "/stations", {}), ("statistics.json", "/statistics", {"format": "json"}),
                   ("statistics.csv", "/statistics", {"format": "csv"})]
        if run.kind in ("single_site", "multi_site", "site_plan"):
            exports += [("report-en.html", "/report", {"lang": "en"}), ("report-ar.html", "/report", {"lang": "ar"})]
        for name, path, params in exports:
            texts[name] = post(c, f"/api/v1/exports/runs/{run_id}{path}", **params)[1]
        _, tif = post(c, f"/api/v1/exports/runs/{run_id}/geotiff/{run.scenarios[0]['id']}/sinr_db")
        texts["geotiff-description"] = re.search(rb"\{\"run_id\".*?\}", tif).group(0)
        run_leaks, run_mentions = [], 0
        for name, raw in texts.items():
            bytes_scanned += len(raw)
            if name.endswith(".png"):
                binary += 1                       # renderings of the arrays: no text record to scan
                text = b" ".join(chunk_texts(raw)).decode("latin-1")
                run_mentions += len(svc.GBA_MARKERS.findall(text))
                continue
            files_scanned += 1
            res = svc.scan_text(raw.decode("utf-8"), ref, own)
            run_mentions += res["mentions"]
            run_leaks += [{**x, "file": name} for x in res["leaks"]]
        leaks += [{**x, "run_id": run_id} for x in run_leaks]
        mentions += run_mentions
        per_run.append({"run_id": run_id, "gba_derived": svc.gba_derived(run.manifest), "exports_scanned": len(texts),
                        "leaks": len(run_leaks), "gba_mentions": run_mentions})
    # positive control: a temporary run made into a GBA run (its folder holds the GBA height)
    root, planted = gba_root(tmp / "gba-control")
    folder = root / "outputs" / "runs" / "development" / GBA_RUN
    cref = svc.gba_reference(root)
    in_folder = {p.name: len(svc.scan_text(p.read_text(encoding="utf-8"), cref, {})["leaks"])
                 for p in folder.iterdir() if p.suffix in (".json", ".geojson", ".md", ".csv")}
    with client_for(root, tmp / "gba-control" / "studio") as cc:
        control_texts = {}
        _, data = post(cc, f"/api/v1/exports/runs/{GBA_RUN}/zip")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            control_texts.update({f"zip/{n}": z.read(n) for n in z.namelist() if not n.endswith(".png")})
            left_out = json.loads(z.read("EXPORT.json"))["left_out"]
        for name, path, params in (("stations.geojson", "/stations", {}), ("statistics.json", "/statistics",
                                   {"format": "json"}), ("report-en.html", "/report", {"lang": "en"}),
                                   ("report-ar.html", "/report", {"lang": "ar"})):
            control_texts[name] = post(cc, f"/api/v1/exports/runs/{GBA_RUN}{path}", **params)[1]
        refused = cc.get(f"/api/v1/exports/runs/{GBA_RUN}/files/manifest.json").status_code
    control_leaks = {n: len(svc.scan_text(t.decode("utf-8"), cref, {})["leaks"]) for n, t in control_texts.items()}
    return {
        "method": ("Reference: every GlobalBuildingAtlas height held on this computer (data/raw/heights/gba/*.json, "
                   "outputs/datasets/*/gba_buildings.csv, GBA-sourced heights and alternatives of every scene "
                   "variant), by building id. Scanned: every file of each run's ZIP (= every exportable recorded "
                   "file), the station GeoJSON, the statistics CSV and JSON, the Arabic and English reports and the "
                   "GeoTIFF description. A leak is a GBA building id paired, in the same JSON record (height fields, "
                   "antenna heights excepted) or text record (a line, table cell, HTML element text or '; ' part; "
                   "lengths in m), with a value equal to one of its GBA heights "
                   "at the written precision and not equal to the height of that building in the run's own dataset "
                   "variant. Mentions count the words GlobalBuildingAtlas / GBA (allowed: licence notices). PNG files "
                   "are binary renderings of arrays: only their text chunks are scanned (for markers)."),
        "reference_buildings": len(ref), "reference_values": values, "runs_scanned": len(per_run),
        "text_files_scanned": files_scanned, "binary_files_scanned": binary, "bytes_scanned": bytes_scanned,
        "gba_derived_runs": sum(r["gba_derived"] for r in per_run), "leaks": leaks, "leak_count": len(leaks),
        "gba_mentions": mentions, "runs": per_run,
        "positive_control": {"run": GBA_RUN, "planted_height_m": planted, "leaks_in_run_folder": in_folder,
                             "found_in_folder": sum(in_folder.values()) > 0, "leaks_in_exports": control_leaks,
                             "exports_clean": not any(control_leaks.values()), "zip_left_out": left_out,
                             "manifest_download_status": refused},
        "all_pass": not leaks and sum(in_folder.values()) > 0 and not any(control_leaks.values()) and refused == 409}


# ---------------------------------------------------------------- (d) report numbers = summary
CELL = re.compile(r"<td class='num ltr' data-key='(\w+)' data-value='([^']*)'>([^<]*)</td>")


def report_check(c, base: Path, runs: list[dict]) -> dict:
    from bns.app import results
    from bns.reporting.report import STAT_COLUMNS, _carrier_summary, _fmt

    kinds = {k: kind for k, _, kind in STAT_COLUMNS} | {"sites": "count", "coverage_after": "share",
                                                       "uncovered_outdoor_cells": "count",
                                                       "site_density_per_km2": "density"}
    out, failing, total = [], [], 0
    for item in runs:
        run_id = item["run_id"]
        run = results.load_run(next(p for p in (base / "outputs" / "runs" / m / run_id
                                                for m in ("research", "development")) if p.exists()))
        if run.kind not in ("single_site", "multi_site", "site_plan"):
            continue
        mismatches, cells = [], 0
        for lang in ("en", "ar"):
            page = c.get(f"/api/v1/runs/{run_id}/report", params={"lang": lang}).text
            for attr, source in (("data-carrier", "carrier"), ("data-generation", "generation"),
                                 ("data-plan", "plan")):
                for m in re.finditer(rf"<tr {attr}='([^']+)'>(.*?)</tr>", page, re.S):
                    key_id, row = m.group(1), m.group(2)
                    if source == "carrier":
                        rec = _carrier_summary(run.manifest, run.summary, key_id)
                    elif source == "generation":
                        rec = (run.summary.get("generations") or {}).get(key_id) or {}
                    else:
                        r = (run.summary.get("results") or {}).get(key_id) or {}
                        rec = {**r, "coverage_after": (r.get("coverage_after") or [None])[-1]}
                    for key, value, text in CELL.findall(row):
                        cells += 1
                        recorded = rec.get(key)
                        got = float(value) if value else None
                        equal = (got == recorded) or (got is not None and recorded is not None
                                                      and np.isnan(got) and np.isnan(float(recorded)))
                        if not equal or text != html.escape(_fmt(recorded, kinds[key])):
                            mismatches.append({"lang": lang, "row": key_id, "key": key, "report": value, "text": text,
                                               "summary": recorded})
        total += cells
        if mismatches or not cells:
            failing.append(run_id)
        out.append({"run_id": run_id, "kind": run.kind, "cells_checked": cells, "mismatches": mismatches})
    return {"runs": out, "reports_checked": len(out), "cells_checked": total, "failing_runs": failing,
            "all_pass": not failing}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "docs" / "web-studio" / "phase4-export-check.json")
    args = ap.parse_args()
    os.environ["BNS_STUDIO_AUTO_IMPORT"] = "0"
    with tempfile.TemporaryDirectory(prefix="bns-export-check-", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        with client_for(PROJECT_ROOT, tmp / "studio") as c:
            runs = [r for r in c.get("/api/v1/runs").json()]
            ids = [r["run_id"] for r in runs]
            grid_runs = [r for r in (DEMO, MIXED) if r in ids]
            record = {"geotiff": geotiff_check(c, grid_runs), "zip_csv": zip_csv_check(c, PROJECT_ROOT, runs),
                      "gba": gba_check(c, PROJECT_ROOT, runs, tmp),
                      "report_numbers": report_check(c, PROJECT_ROOT, runs)}
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], check=False, capture_output=True, text=True,
                            cwd=PROJECT_ROOT).stdout.strip()
    verdict = {k: v["all_pass"] for k, v in record.items()}
    record = {"check": "phase 4 reports and exports against the runs' own files",
              "recorded_utc": datetime.now(UTC).isoformat(timespec="seconds"), "commit": commit or "unknown",
              "working_tree": "uncommitted changes of the Phase 4 reports-and-export work",
              "python": sys.version.split()[0], "platform": platform.platform(), "runs_listed": len(runs),
              "verdict": verdict, **record}
    args.out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({**verdict, "geotiff_grids": record["geotiff"]["checked"],
                      "zip_runs": record["zip_csv"]["checked"],
                      "gba_leaks": record["gba"]["leak_count"], "gba_text_files": record["gba"]["text_files_scanned"],
                      "report_cells": record["report_numbers"]["cells_checked"]}, indent=2))
    print(f"written: {args.out}")
    return 0 if all(verdict.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
