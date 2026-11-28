"""Phase 3 record of the approximate placement preview: how rough it is against ray-traced runs, and how fast it is.

  uv run python backend/tools/phase3_preview_check.py [--out docs/web-studio/phase3-preview-check.json]
                                                      [--parts comparison,los,core,server]

Read-only. Nothing in the repository is written except the record (--out):

  comparison  the stations, radio values and carriers of two saved workspace runs are rebuilt by the workspace's own
              functions (ws.run_settings, ws.stations_from_run, ws.run_radio, ws.design_carriers); the preview
              (bns.analysis.approximate) is computed for them and compared cell by cell with the runs' recorded
              rx_power_dbm and sinr_db over the outdoor cells (Δ = preview - ray-traced), by the preview's LOS class
              of the serving sector, for both LOS rules. An error assessment of the preview, NOT a validation.
  los         the line-of-sight algorithms: a Shapely STRtree segment query for one antenna (the alternative that
              was not used) and the raster march with 1, 2, 4 and 8 threads on the unit test's synthetic city
  core        bns.analysis.approximate.preview on the study district, warm footprint raster, best and median of 5
  server      end to end through a real studio server (a separate process on a free loopback port, a temporary
              data folder, no legacy import): each request is a new drag position (no preview-cache hit)

The JSON holds every number of the tables in docs/web-studio/phase3-preview.md at full precision; --markdown prints
those tables as the document shows them (rounded).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np

from bns.runtime import PROJECT_ROOT

_PREFIX = "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-"
RUNS = {"demo": _PREFIX + "standard-1sites-ws-20261127T162816Z", "four": _PREFIX + "preview-4sites-ws-20261127T205522Z"}
COMPARED = {"demo": ["lte_1800", "nr_3500", "nr_28000"], "four": ["lte_1800", "nr_3500"]}
EXPERIMENTS = {"demo": "demo-research-baseline-network",
               "four": "exp-20261127T201127-acceptance-variant-bs-02-on-3-55-6662"}
PROFILES = {"preview": {"profile": "preview", "cell_size_m": 25.0, "rays_per_site": 100_000_000},
            "standard": {"profile": "standard", "cell_size_m": 10.0, "rays_per_site": 1_000_000_000}}
DRAG_REQUESTS = 15
TOKEN = "phase3-preview-check"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_dir(run_id: str) -> Path:
    found = [p for p in (PROJECT_ROOT / "outputs" / "runs").glob(f"*/{run_id}") if (p / "manifest.json").is_file()]
    if not found:
        raise SystemExit(f"run not on this computer: {run_id}")
    return found[0]


# ---------------------------------------------------------------- comparison with ray-traced runs
def context_of(folder: Path):
    from bns.app import workspace as ws
    from bns.simulation import experiment as ex

    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    s = ws.run_settings(m)
    ctx = ws.Context.from_experiment(ex.load(PROJECT_ROOT, s["area"], s["variant"], s["profile"], backend="cpu",
                                             overrides=s["overrides"]))
    stations, check = ws.stations_from_run(ctx, m)
    carriers = [c for c in ws.design_carriers(m, ws.preset_carriers(ctx)) if c.get("selected", True)]
    return m, ctx, stations, check, ws.run_radio(ctx, m), carriers


def stats(d: np.ndarray) -> dict:
    d = d[np.isfinite(d)]
    if not d.size:
        return {"n": 0}
    return {"n": int(d.size), "median": float(np.median(d)), "p5": float(np.percentile(d, 5)),
            "p95": float(np.percentile(d, 95)), "mean": float(d.mean()), "rms": float(np.sqrt((d ** 2).mean())),
            "within_6db": float((np.abs(d) <= 6).mean())}


def compare(name: str) -> dict:
    from bns.analysis import approximate as ap

    folder = run_dir(RUNS[name])
    m, ctx, stations, check, radio, carriers = context_of(folder)
    blockage = ap.blockage_for(ctx)
    recorded_scene = (m.get("area") or {}).get("scene_fingerprint")
    out = {"run_id": folder.name, "manifest_sha256": sha256(folder / "manifest.json"),
           "network_npz_sha256": sha256(folder / "network.npz"),
           "job_keys": {cid: [j["key"] for j in m.get("jobs") or [] if j.get("scenario") == cid]
                        for cid in COMPARED[name]},
           "jobs_rebuilt_exactly": bool(check["exact"]), "scene_fingerprint_recorded": recorded_scene,
           "scene_fingerprint_now": ctx.scene_fingerprint,
           "grid": {"shape": list(ctx.exp.grid.shape), "cell_size_m": ctx.exp.grid.cell_size_m},
           "stations": [{"station_id": s.station_id, "antenna_height_m": s.antenna_height_m, "mount": s.mount,
                         "own_carriers": s.carriers is not None} for s in stations if s.enabled],
           "carriers": {}}
    with np.load(folder / "network.npz") as z:
        outdoor = z["outdoor"].astype(bool)
        same = outdoor.shape == ctx.exp.outdoor.shape and bool((outdoor == ctx.exp.outdoor).all())
        out["outdoor_mask_identical"] = same
        out["outdoor_cells"] = int(outdoor.sum())
        for cid in COMPARED[name]:
            c = next(c for c in carriers if c["id"] == cid)
            traced_rx, traced_sinr = z[f"{cid}_rx_power_dbm"], z[f"{cid}_sinr_db"]
            serving_traced = z[f"{cid}_serving_site"] if f"{cid}_serving_site" in z.files else None
            res = {}
            for rule in ap.LOS_RULES:
                p = ap.preview(ctx, stations, c, radio, carriers=carriers, los_rule=rule, blockage=blockage)
                serving = p.layers["serving_sector"]
                los = np.zeros_like(outdoor)
                ok = serving >= 0
                rows, cols = np.nonzero(ok)
                los[ok] = p.los[serving[ok], rows, cols]
                reached = outdoor & np.isfinite(traced_rx)
                d_rx = p.layers["rx_power_dbm"] - traced_rx
                d_sinr = p.layers["sinr_db"] - traced_sinr
                res[rule] = {
                    "los_share": float(los[outdoor].mean()),
                    "traced_unreached_cells": int((outdoor & ~np.isfinite(traced_rx)).sum()),
                    "rx_all": stats(d_rx[reached]), "rx_los": stats(d_rx[reached & los]),
                    "rx_nlos": stats(d_rx[reached & ~los]),
                    "sinr_all": stats(d_sinr[outdoor & np.isfinite(traced_sinr)]),
                    "rx_median_traced_dbm": float(np.median(traced_rx[reached])),
                    "rx_median_preview_dbm": float(np.median(p.layers["rx_power_dbm"][reached])),
                    "serving_station_agreement": (float((p.layers["serving_station"][outdoor]
                                                         == serving_traced[outdoor]).mean())
                                                  if serving_traced is not None else None)}
            out["carriers"][cid] = res
    return out


# ---------------------------------------------------------------- line-of-sight algorithms
def strtree_baseline() -> dict:
    import shapely

    from bns.app import experiments as xp

    e = xp.load(PROJECT_ROOT, EXPERIMENTS["demo"])
    ctx = xp.context(PROJECT_ROOT, e)
    [s] = xp.stations(e)
    tree = shapely.STRtree([b.polygon for b in ctx.exp.buildings])
    out = {"experiment": e.experiment_id, "buildings": len(ctx.exp.buildings), "antenna_xy": [s.x, s.y],
           "method": "STRtree.query(segments, predicate='intersects'), every grid cell, best of 3", "grids": []}
    for cell in (25.0, 10.0):
        g = ctx.exp.area.receiver_grid(cell, 1.5)
        gx, gy = np.meshgrid(g.x_centers, g.y_centers)
        coords = np.empty((gx.size, 2, 2))
        coords[:, 0, 0], coords[:, 0, 1] = s.x, s.y
        coords[:, 1, 0], coords[:, 1, 1] = gx.ravel(), gy.ravel()
        lines = shapely.linestrings(coords)
        times = []
        for _ in range(3):
            t0 = time.perf_counter()
            pairs = tree.query(lines, predicate="intersects")
            times.append(time.perf_counter() - t0)
        out["grids"].append({"shape": list(g.shape), "segments": int(gx.size),
                             "bbox_candidates": int(tree.query(lines).shape[1]),
                             "intersecting_pairs": int(pairs.shape[1]),
                             "best_s": min(times)})
    return out


def synthetic_city_threads() -> dict:
    sys.path.insert(0, str(PROJECT_ROOT / "tests" / "unit"))
    import test_approximate as T  # the unit test's synthetic city and fixtures

    from bns.analysis import approximate as ap
    from bns.app import workspace as ws

    default = ap.WORKERS
    out = {"scene": "tests/unit/test_approximate.py synthetic_city(numpy.random.default_rng(42)), 4 rooftop stations "
                    "x 3 sectors, lte_1800, default LOS rule, best of 3", "default_workers": default, "cases": []}
    with tempfile.TemporaryDirectory(prefix="bns-preview-city-", ignore_cleanup_errors=True) as tmp:
        for profile in ("preview", "standard"):
            ctx = T.make_ctx(Path(tmp) / profile, T.synthetic_city(np.random.default_rng(42)), size_m=1000.0,
                             profile=profile, margin_m=150.0)
            template = ws.StationTemplate.baseline(ctx)
            stations = []
            for x, y in [(-250, -250), (250, -250), (-250, 250), (250, 250)]:
                stations.append(ws.place(ctx, *T.ws_point_on_a_roof(ctx, x, y), template, stations))
            blockage = ap.BlockageMap.from_buildings(ctx.exp.buildings)
            case = {"profile": profile, "shape": list(ctx.exp.grid.shape), "buildings": len(ctx.exp.buildings),
                    "outdoor_cells": int(ctx.exp.outdoor.sum()), "best_s_by_workers": {}}
            for workers in (1, 2, 4, 8):
                ap.WORKERS = workers
                if ap._POOL is not None:            # the pool is sized when first used: start a new one
                    ap._POOL.shutdown()
                    ap._POOL = None
                times = []
                for _ in range(3):
                    t0 = time.perf_counter()
                    ap.preview(ctx, stations, T.carrier(ctx), T.radio(ctx), blockage=blockage)
                    times.append(time.perf_counter() - t0)
                case["best_s_by_workers"][str(workers)] = min(times)
            out["cases"].append(case)
    ap.WORKERS = default
    if ap._POOL is not None:
        ap._POOL.shutdown()
        ap._POOL = None
    return out


# ---------------------------------------------------------------- core speed on the study district
def core_timing() -> list[dict]:
    from bns.analysis import approximate as ap
    from bns.app import workspace as ws
    from bns.simulation import experiment as ex

    out = []
    for name in ("demo", "four"):
        folder = run_dir(RUNS[name])
        m, _, stations, _, _, _ = context_of(folder)
        s = ws.run_settings(m)
        for profile in ("preview", "standard"):
            ctx = ws.Context.from_experiment(ex.load(PROJECT_ROOT, s["area"], s["variant"], profile, backend="cpu"))
            radio = ws.run_radio(ctx, m)
            carriers = [c for c in ws.design_carriers(m, ws.preset_carriers(ctx)) if c.get("selected", True)]
            t0 = time.perf_counter()
            blockage = ap.blockage_for(ctx)
            raster_s = time.perf_counter() - t0
            c = next(c for c in carriers if c["id"] == "lte_1800")
            tx = ws.transmitting(stations, "lte_1800")
            case = {"stations_of": folder.name, "profile": profile, "shape": list(ctx.exp.grid.shape),
                    "outdoor_cells": int(ctx.exp.outdoor.sum()), "stations_on_carrier": len(tx),
                    "sectors": sum(len(ws.antennas(v, ctx.exp.config.polarization)) for _, v in tx),
                    "raster_build_s": raster_s, "raster_shape": list(blockage.label.shape), "rules": {}}
            for rule in ap.LOS_RULES:
                times = []
                for _ in range(5):
                    t0 = time.perf_counter()
                    ap.preview(ctx, stations, c, radio, carriers=carriers, los_rule=rule, blockage=blockage)
                    times.append(time.perf_counter() - t0)
                case["rules"][rule] = {"best_s": min(times), "median_s": float(np.median(times))}
            out.append(case)
    return out


# ---------------------------------------------------------------- end to end through a studio server
SERVER = """
import sys
from pathlib import Path
import uvicorn
from bns_studio.main import create_app
from bns_studio.settings import Settings
tmp, port, token = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
settings = Settings(data_dir=tmp / "studio", static_dir=tmp / "dist", session_token=token, port=port)
uvicorn.run(create_app(settings), host="127.0.0.1", port=port, workers=1, log_level="warning")
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def end_to_end() -> dict:
    import httpx

    from bns.app import experiments as xp
    from bns_studio.api.common import study_area, to_wgs84

    port = free_port()
    with tempfile.TemporaryDirectory(prefix="bns-preview-server-", ignore_cleanup_errors=True) as tmp:
        env = {**os.environ, "BNS_STUDIO_AUTO_IMPORT": "0"}
        proc = subprocess.Popen([sys.executable, "-c", SERVER, tmp, str(port), TOKEN], cwd=PROJECT_ROOT, env=env)
        try:
            client = httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"x-csrf-token": TOKEN}, timeout=60)
            for _ in range(600):
                try:
                    if client.get("/api/v1/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
            else:
                raise SystemExit("the temporary studio server did not start")
            cases = []
            for name in ("demo", "four"):
                path = xp.folder(PROJECT_ROOT) / f"{EXPERIMENTS[name]}.json"
                stored = json.loads(path.read_text(encoding="utf-8"))
                for profile in ("preview", "standard"):
                    cases.append(drag(client, {**stored, **PROFILES[profile]}, name, profile, sha256(path),
                                      study_area, to_wgs84))
            cold = {**json.loads((xp.folder(PROJECT_ROOT) / f"{EXPERIMENTS['demo']}.json").read_text(encoding="utf-8")),
                    **PROFILES["preview"], "rx_height_m": 1.6}
            t0 = time.perf_counter()
            r = client.post("/api/v1/preview/grid", json={"config": cold, "carrier_id": "lte_1800"})
            cold_ms = 1000 * (time.perf_counter() - t0)
            return {"server": "uvicorn, separate process, loopback, one worker; keep-alive httpx client; gzip as the "
                              "application serves it", "port": port, "requests_per_case": DRAG_REQUESTS,
                    "cases": cases,
                    "cold_start": {"config": "demonstration, preview profile, rx_height_m 1.6 (a context not loaded "
                                             "yet: experiment load and footprint raster)", "ms": cold_ms,
                                   "status": r.status_code}}
        finally:
            proc.terminate()
            proc.wait(timeout=30)


def drag(client, config, name, profile, file_sha, study_area, to_wgs84) -> dict:
    """A drag: every request moves the first station a little further (the core snaps it to its roof)."""
    from bns.app import experiments as xp

    e = xp.Experiment.from_dict(config)
    stations = xp.stations(e)
    records = [asdict(s) for s in stations]
    [(lon, lat)] = to_wgs84(study_area(PROJECT_ROOT, e.area), [stations[0].x], [stations[0].y])
    base = {"config": config, "carrier_id": "lte_1800", "layer": "sinr_db"}
    first = client.post("/api/v1/preview/grid", json={**base, "stations": [{"station": s} for s in records]})
    assert first.status_code == 200, first.text
    single, compute, two = [], [], []
    for k in range(DRAG_REQUESTS):
        items = [{"station": records[0], "lon": lon, "lat": lat + (k + 1) * 2e-6}]
        items += [{"station": s} for s in records[1:]]
        body = {**base, "stations": items}
        t0 = time.perf_counter()
        r = client.post("/api/v1/preview/grid", json=body)
        single.append(1000 * (time.perf_counter() - t0))
        assert r.status_code == 200, r.text
        compute.append(float(r.headers["server-timing"].split("preview;dur=")[1].split(",")[0]))
        # the other flow: metadata (computes) then the grid (from the preview cache), at another position
        body2 = {**base, "stations": [{**items[0], "lat": items[0]["lat"] + 1e-6}] + items[1:]}
        t0 = time.perf_counter()
        a = client.post("/api/v1/preview", json=body2)
        b = client.post("/api/v1/preview/grid", json=body2)
        two.append(1000 * (time.perf_counter() - t0))
        assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    return {"experiment": e.experiment_id, "experiment_sha256": file_sha, "case": name, "profile": profile,
            "grid": r.headers["x-grid-shape"], "stations": len(records), "bytes": len(r.content),
            "single_post_grid_ms": {"median": float(np.median(single)), "p95": float(np.percentile(single, 95)),
                                    "min": float(min(single))},
            "server_compute_ms_median": float(np.median(compute)),
            "meta_then_grid_ms": {"median": float(np.median(two)), "p95": float(np.percentile(two, 95))}}


# ---------------------------------------------------------------- tables as the document shows them
def markdown(record: dict) -> str:
    lines = []
    f1 = "{:+.1f}".format

    def triple(s):
        return f"{f1(s['median'])} / {f1(s['p5'])} / {f1(s['p95'])}"

    for name, title in (("demo", "demonstration run"), ("four", "four stations")):
        c = record.get("comparison", {}).get(name)
        if not c:
            continue
        lines.append(f"\n{title}: {c['run_id']}")
        for cid, rules in c["carriers"].items():
            for rule, v in rules.items():
                agree = v["serving_station_agreement"]
                lines.append(
                    f"| {cid} | {rule} | {v['los_share']:.2f} | {triple(v['rx_all'])} dB "
                    f"({100 * v['rx_all']['within_6db']:.0f} %) | {triple(v['rx_los'])} ({v['rx_los']['n']:,}; "
                    f"{100 * v['rx_los'].get('within_6db', 0):.0f} %) | "
                    + (f"{triple(v['rx_nlos'])} ({v['rx_nlos']['n']:,})" if v['rx_nlos']['n'] else "(0 cells)")
                    + f" | {triple(v['sinr_all'])} | {100 * agree:.0f} % | traced {v['rx_median_traced_dbm']:.1f} dBm, "
                    f"preview {v['rx_median_preview_dbm']:.1f} dBm |")
    if "los" in record:
        for g in record["los"]["strtree"]["grids"]:
            lines.append(f"STRtree {g['shape']}: {1000 * g['best_s']:.0f} ms, {g['bbox_candidates']:,} candidates")
        for case in record["los"]["synthetic_city"]["cases"]:
            t = case["best_s_by_workers"]
            lines.append(f"city {case['profile']} {case['shape']} ({case['buildings']} bldg, "
                         f"{case['outdoor_cells']} out): " + " / ".join(f"{1000 * t[w]:.0f}" for w in t)
                         + " ms (1 / 2 / 4 / 8 threads)")
    for case in record.get("core", []):
        r = case["rules"]
        lines.append(f"| {case['shape']} {case['profile']} | {case['stations_on_carrier']} / {case['sectors']} | "
                     f"{case['outdoor_cells']:,} | {1000 * r['height_2_5d']['best_s']:.1f} ms | "
                     f"{1000 * r['footprint_2d']['best_s']:.1f} ms | raster {case['raster_build_s']:.2f} s |")
    srv = record.get("server")
    if srv:
        for c in srv["cases"]:
            s = c["single_post_grid_ms"]
            lines.append(f"| {c['case']} {c['profile']} | {c['grid']} | {s['median']:.1f} ms ({s['p95']:.1f}) | "
                         f"{c['server_compute_ms_median']:.1f} ms | {c['meta_then_grid_ms']['median']:.1f} ms |")
        lines.append(f"cold start {srv['cold_start']['ms']:.0f} ms")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "docs" / "web-studio" / "phase3-preview-check.json")
    ap.add_argument("--parts", default="comparison,los,core,server")
    ap.add_argument("--markdown", action="store_true", help="print the document's tables from --out and stop")
    args = ap.parse_args()
    if args.markdown:
        print(markdown(json.loads(args.out.read_text(encoding="utf-8"))))
        return 0
    parts = set(args.parts.split(","))
    code = ["src/bns/analysis/approximate.py", "backend/bns_studio/api/preview.py", "src/bns/app/workspace.py"]
    git = {k: subprocess.run(cmd, check=False, capture_output=True, text=True, cwd=PROJECT_ROOT).stdout.strip()
           for k, cmd in (("commit", ["git", "rev-parse", "--short", "HEAD"]),
                          ("changed_preview_files", ["git", "status", "--porcelain", "--", *code]))}
    record = {"check": "phase 3 approximate placement preview: error against ray-traced runs, speed, latency",
              "not_a_validation": "an indication of how rough the preview is; neither model is validated by it",
              "recorded_utc": datetime.now(UTC).isoformat(timespec="seconds"), "commit": git["commit"] or "unknown",
              "uncommitted_changes_in_preview_code": git["changed_preview_files"].splitlines(),
              "python": sys.version.split()[0], "platform": platform.platform(), "processor": platform.processor(),
              "logical_processors": os.cpu_count(),
              "libraries": {p: version(p) for p in ("numpy", "shapely", "fastapi", "uvicorn", "httpx")},
              "inputs": {"runs": RUNS, "compared_carriers": COMPARED, "experiments": EXPERIMENTS,
                         "profiles": PROFILES}}
    if "comparison" in parts:
        record["comparison"] = {name: compare(name) for name in RUNS}
    if "los" in parts:
        record["los"] = {"strtree": strtree_baseline(), "synthetic_city": synthetic_city_threads()}
    if "core" in parts:
        record["core"] = core_timing()
    if "server" in parts:
        record["server"] = end_to_end()
    args.out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(markdown(record))
    print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
