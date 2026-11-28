"""Phase 4 evidence, Network Planning and Analysis (read-only: nothing in the repository is written, nothing traced).

(a) Re-evaluation from the cache: every saved site plan (scripts/plan_sites.py), every band, re-evaluated through the
    studio API with its recorded selection and values, reproduces the recorded final coverage and SINR exactly (every
    recorded number of the final network compared), or the plan is refused with the reason (a trace missing).
(b) Automatic planning: for every saved plan and band, a Studio design made of the plan's candidates (the core's
    stations_from_run, checked to rebuild exactly the plan's recorded job keys) is planned through the API
    (POST /planning/auto, the workspace greedy from the cache); the selection, coverage after each addition and stop
    reason are compared with the plan's recorded selection_history.csv and summary. scripts/plan_sites.py itself is
    not run: it always writes a run folder into outputs/runs (scripts/plan_sites.py:184-185), which this check must
    not do; the recorded plan is its output.
(c) Comparison metrics: the band table the Analysis screen shows for every saved run equals the run's recorded
    summary (coverage, median and 5th-percentile SINR, median received power, Shannon and mapped rates).

    uv run python backend/tools/phase4_planning_check.py [--out docs/web-studio/phase4-planning-check.json]
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "tests"))           # plan_design: the design of a plan, through the core

H = {"x-csrf-token": "phase4-planning-check"}
# shown field, recorded summary key, divisor (bit/s -> Mbit/s as the band table divides: compared exactly)
METRICS = (("coverage", "coverage_fraction", 1.0), ("sinr_median_db", "sinr_db_median", 1.0),
           ("sinr_p5_db", "sinr_db_p5", 1.0), ("rx_power_median_dbm", "rx_power_dbm_median", 1.0),
           ("rate_p5_mbps", "rate_p5_bps", 1e6), ("rate_median_mbps", "rate_median_bps", 1e6),
           ("rate_3gpp_p5_mbps", "rate_3gpp_p5_bps", 1e6), ("rate_3gpp_median_mbps", "rate_3gpp_median_bps", 1e6))


def selected_history(folder: Path, scenario: str) -> list[dict]:
    with open(folder / "selection_history.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(ln for ln in f if not ln.startswith("#")))
    return [r for r in rows if r["scenario"] == scenario and r["selected"] == "1"]


def check(client) -> dict:
    from plan_design import design_of_plan, plan_folder

    from bns.app import results

    # every saved plan, invalidated ones included (kept for reproducibility; the planning screen leaves them out)
    plans = [{"run_id": r.path.name, "invalid": r.invalid, "bands": [{"scenario_id": sc["id"]} for sc in r.scenarios]}
             for r in results.list_runs(ROOT) if r.kind == "site_plan"]
    a_rows, b_rows, b2_rows, b3_rows = [], [], [], []

    def core_plan(config, sid, rec, folder, sites) -> dict:
        from bns.app import planning as core
        from bns.app import workspace as ws
        from bns_studio.services import design as dz

        e = dz.xp.Experiment.from_dict(config)
        ctx = dz.context(ROOT, e)
        stations = [ws.Station.from_dict(s) for s in config["stations"]]
        radio = ws.RadioSettings(**e.radio)
        carriers = [c for c in dz.carriers_of(ROOT, e) if c.get("selected", True) or c["id"] == sid]
        carrier = next(c for c in carriers if c["id"] == sid)
        p = core.plan_design(ctx, stations, carrier, radio, dz.trace_cache(ROOT), target=rec["target"],
                             carriers=carriers)
        chosen = [sites[int(s[1:]) - 1] for s in p.selected]
        hist = selected_history(folder, sid)
        return {"run": folder.name, "band": sid, "invalid": True, "through": "bns.app.planning.plan_design",
                "studio_selection": chosen, "recorded_selection": rec["selected"],
                "same_selection": chosen == rec["selected"] == [h["candidate"] for h in hist],
                "same_coverage_after": p.coverage_after == rec["coverage_after"],
                "same_stop_reason": p.stopped_because == rec["stopped_because"], "steps": len(chosen)}

    for plan in plans:
        folder = plan_folder(ROOT, plan["run_id"])
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        sites = [s["candidate_id"] for s in manifest["sites"]]
        for band in plan["bands"]:
            sid = band["scenario_id"]
            rec = summary["results"][sid]
            # (a) re-evaluation with the recorded values
            t0 = time.perf_counter()
            d = client.get(f"/api/v1/planning/runs/{plan['run_id']}/reevaluation/{sid}")
            if d.status_code != 200:
                a_rows.append({"run": plan["run_id"], "band": sid, "refused": True,
                               "reason": d.json()["error"]["message"]})
            else:
                dv = d.json()
                r = client.post("/api/v1/planning/reevaluate", headers=H, json={
                    "run_id": plan["run_id"], "scenario": sid, "sites": dv["selected"], "target": dv["target"],
                    "interference_activity": dv["interference_activity"],
                    "coverage_threshold": dv["coverage_threshold"]}).json()
                net = r["network"]
                a_rows.append({"run": plan["run_id"], "band": sid, "refused": False, "invalid": plan["invalid"],
                               "selected": dv["selected"], "load": dv["interference_activity"],
                               "threshold_db": dv["coverage_threshold"], "target": dv["target"],
                               "recorded_coverage": rec["final"]["coverage_fraction"],
                               "reevaluated_coverage": net["coverage_fraction"],
                               "recorded_sinr_median_db": rec["final"]["sinr_db_median"],
                               "reevaluated_sinr_median_db": net["sinr_db_median"],
                               "coverage_exact": net["coverage_fraction"] == rec["final"]["coverage_fraction"],
                               "sinr_exact": net["sinr_db_median"] == rec["final"]["sinr_db_median"],
                               "all_recorded_numbers_exact": dv["reproduction"]["exact"],
                               "numbers_compared": len(dv["reproduction"]["compared"]),
                               "greedy_same_as_recorded": r["greedy"]["selected"] == rec["selected"]
                               and r["greedy"]["coverage_after"] == rec["coverage_after"],
                               "sensitivity_label": r["sensitivity"], "parameter_changes": dv["parameter_changes"],
                               "seconds": round(time.perf_counter() - t0, 3)})
            # (b) automatic planning of a design made of the plan's candidates
            t0 = time.perf_counter()
            config, jobs = design_of_plan(ROOT, plan["run_id"], sid)
            reply = client.post("/api/v1/planning/auto/status", headers=H, json={"config": config, "carrier": sid})
            row = {"run": plan["run_id"], "band": sid, "invalid": plan["invalid"],
                   "jobs_rebuilt_exactly": jobs["exact"], "recorded_jobs": jobs["recorded"]}
            status = reply.json() if reply.status_code == 200 else {}
            if reply.status_code != 200:            # e.g. candidates on monuments: the design is refused by the core
                err = reply.json()["error"]
                row.update(refused=True, reason=f"{err['code']}: " + "; ".join(
                    sorted({e["code"] for e in err.get("details", {}).get("errors", [])})) or err["message"])
            elif status["complete"]:
                row.update(traces=status["jobs"], missing=status["missing"])
                p = client.post("/api/v1/planning/auto", headers=H,
                                json={"config": config, "carrier": sid, "target": rec["target"]}).json()
                chosen = [sites[int(s[1:]) - 1] for s in p["selected"]]
                hist = selected_history(folder, sid)
                row.update(target=rec["target"], studio_selection=chosen, recorded_selection=rec["selected"],
                           history_selection=[h["candidate"] for h in hist],
                           same_selection=chosen == rec["selected"] == [h["candidate"] for h in hist],
                           same_coverage_after=p["coverage_after"] == rec["coverage_after"],
                           same_coverage_as_history=[round(v, 5) for v in p["coverage_after"]]
                           == [float(h["coverage_if_added"]) for h in hist],
                           same_stop_reason=p["stopped_because"] == rec["stopped_because"],
                           stopped_because=p["stopped_because"])
            else:
                row.update(refused=True, reason="traces missing in the cache", traces=status["jobs"],
                           missing=status["missing"])
            row["seconds"] = round(time.perf_counter() - t0, 3)
            b_rows.append(row)
            if reply.status_code != 200:
                # (b2) the API refuses this design (stations on monuments: why the plan is invalidated); the same core
                # function the endpoint calls still shows the greedy is plan_sites.py's (equivalence, not a result)
                b2_rows.append(core_plan(config, sid, rec, folder, sites))
            elif status.get("complete"):
                # (b3) a target the plan did not record (1.0, a sensitivity value): the Studio planning against the
                # re-evaluation greedy over the plan's cached stacks (plan_sites.py's evaluation), multi-step
                dv = client.get(f"/api/v1/planning/runs/{plan['run_id']}/reevaluation/{sid}").json()
                p = client.post("/api/v1/planning/auto", headers=H,
                                json={"config": config, "carrier": sid, "target": 1.0}).json()
                r = client.post("/api/v1/planning/reevaluate", headers=H, json={
                    "run_id": plan["run_id"], "scenario": sid, "sites": dv["selected"], "target": 1.0,
                    "interference_activity": dv["interference_activity"],
                    "coverage_threshold": dv["coverage_threshold"]}).json()
                chosen = [sites[int(s[1:]) - 1] for s in p["selected"]]
                b3_rows.append({"run": plan["run_id"], "band": sid, "target": 1.0, "studio_selection": chosen,
                                "reevaluation_selection": r["greedy"]["selected"],
                                "same_selection": chosen == r["greedy"]["selected"],
                                "same_coverage_after": p["coverage_after"] == r["greedy"]["coverage_after"],
                                "steps": len(chosen), "stopped_because": p["stopped_because"]})

    # (c) comparison metrics = recorded summaries, read here from summary.json itself (not through the API's code)
    c_rows = []
    for run in results.list_runs(ROOT):
        if run.invalid:
            continue
        raw = json.loads((run.path / "summary.json").read_text(encoding="utf-8"))["results"]
        kind = json.loads((run.path / "manifest.json").read_text(encoding="utf-8")).get("kind", "single_site")
        body = client.get(f"/api/v1/analysis/runs/{run.path.name}/bands").json()
        mismatches = []
        for row in body["rows"]:
            r = raw[row["scenario_id"]]
            s = r["network"] if kind == "multi_site" else (r.get("final") or {}) if kind == "site_plan" else r
            for shown, recorded, scale in METRICS:
                want = s.get(recorded) if scale == 1.0 or s.get(recorded) is None else s[recorded] / scale
                if row[shown] != want:
                    mismatches.append(f"{row['scenario_id']}.{shown}")
        c_rows.append({"run": run.path.name, "kind": kind, "carriers": len(body["rows"]),
                       "values": len(body["rows"]) * len(METRICS), "mismatches": mismatches})

    done_a = [r for r in a_rows if not r["refused"]]
    done_b = [r for r in b_rows if not r.get("refused")]
    return {
        "a_reevaluation": {"plans": len(plans), "invalidated_plans": sum(bool(p["invalid"]) for p in plans),
                           "bands": len(a_rows), "reevaluated": len(done_a),
                           "refused": len(a_rows) - len(done_a),
                           "exact_coverage_and_sinr": sum(r["coverage_exact"] and r["sinr_exact"] for r in done_a),
                           "all_recorded_numbers_exact": sum(r["all_recorded_numbers_exact"] for r in done_a),
                           "greedy_reproduced": sum(r["greedy_same_as_recorded"] for r in done_a),
                           "rows": a_rows},
        "b_automatic_planning": {"bands": len(b_rows), "planned": len(done_b),
                                 "refused": len(b_rows) - len(done_b),
                                 "same_selection": sum(r["same_selection"] for r in done_b),
                                 "same_coverage_after": sum(r["same_coverage_after"] for r in done_b),
                                 "same_stop_reason": sum(r["same_stop_reason"] for r in done_b),
                                 "cli": "scripts/plan_sites.py not run: it always writes outputs/runs/<mode>/<run id> "
                                        "(lines 184-185); compared with the recorded plans (selection_history.csv, "
                                        "summary.json) instead",
                                 "rows": b_rows},
        "b2_invalidated_plans_core": {
            "note": "the API refuses designs with stations on monuments (why these plans are invalidated); the core "
                    "function the endpoint calls (bns.app.planning.plan_design) on the same stations and cache, "
                    "compared with the recorded selection: greedy equivalence only, never a result",
            "bands": len(b2_rows), "same_selection": sum(r["same_selection"] for r in b2_rows),
            "same_coverage_after": sum(r["same_coverage_after"] for r in b2_rows),
            "multi_step": sum(r["steps"] > 1 for r in b2_rows), "rows": b2_rows},
        "b3_target_one": {
            "note": "target 1.0 (a sensitivity value) on the valid plans: POST /planning/auto (workspace greedy over "
                    "the design) against POST /planning/reevaluate (bns.app.planning.greedy over the run's cached "
                    "stacks, plan_sites.py's evaluation)",
            "bands": len(b3_rows), "same_selection": sum(r["same_selection"] for r in b3_rows),
            "same_coverage_after": sum(r["same_coverage_after"] for r in b3_rows),
            "multi_step": sum(r["steps"] > 1 for r in b3_rows), "rows": b3_rows},
        "c_comparison_metrics": {"runs": len(c_rows), "values": sum(r["values"] for r in c_rows),
                                 "runs_with_mismatches": sum(bool(r["mismatches"]) for r in c_rows), "rows": c_rows}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "web-studio" / "phase4-planning-check.json")
    args = ap.parse_args()
    from fastapi.testclient import TestClient

    from bns_studio.main import create_app
    from bns_studio.settings import Settings

    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="bns-phase4-planning-") as tmp:
        settings = Settings(data_dir=Path(tmp) / "studio", static_dir=Path(tmp) / "dist",
                            session_token=H["x-csrf-token"])
        with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as client:
            result = check(client)
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                            text=True, check=False).stdout.strip()
    record = {"check": "phase4-planning-analysis", "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
              "commit": commit, "python": platform.python_version(), "platform": platform.platform(),
              "read_only": "the real outputs/runs, data/cache and configs were read, never written; nothing traced",
              "wall_seconds": round(time.perf_counter() - t0, 1), **result}
    a, b, c = result["a_reevaluation"], result["b_automatic_planning"], result["c_comparison_metrics"]
    b2, b3 = result["b2_invalidated_plans_core"], result["b3_target_one"]
    ok = (a["reevaluated"] and a["exact_coverage_and_sinr"] == a["reevaluated"] == a["all_recorded_numbers_exact"]
          and b["planned"] and b["same_selection"] == b["planned"] == b["same_coverage_after"]
          and b2["same_selection"] == b2["bands"] == b2["same_coverage_after"]
          and b3["same_selection"] == b3["bands"] == b3["same_coverage_after"]
          and c["runs"] and not c["runs_with_mismatches"])
    record["passed"] = bool(ok)
    args.out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"(a) {a['exact_coverage_and_sinr']}/{a['reevaluated']} bands exact ({a['refused']} refused); "
          f"(b) {b['same_selection']}/{b['planned']} same selection ({b['refused']} refused); "
          f"(b2) {b2['same_selection']}/{b2['bands']} via the core ({b2['multi_step']} multi-step); "
          f"(b3) {b3['same_selection']}/{b3['bands']} at target 1 ({b3['multi_step']} multi-step); "
          f"(c) {c['runs'] - c['runs_with_mismatches']}/{c['runs']} runs equal their summaries -> "
          f"{'PASSED' if ok else 'FAILED'}; {args.out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
