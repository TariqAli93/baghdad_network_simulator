"""A Studio design built from a saved site plan through the core (shared by the planning tests and
backend/tools/phase4_planning_check.py): the plan's candidates as stations (bns.app.workspace.stations_from_run),
its carriers and its recorded radio values, so the automatic planning of the design can be compared with the
greedy scripts/plan_sites.py recorded. Nothing is written."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from bns.app import carriers as ca
from bns.app import results
from bns.app import workspace as ws
from bns_studio.services import design as dz


def plan_folder(root: Path, run_id: str) -> Path:
    return next(p for p in (Path(root) / "outputs" / "runs" / m / run_id for m in ("research", "development"))
                if p.is_dir())


def design_of_plan(root: Path, run_id: str, carrier: str) -> tuple[dict, dict]:
    """(experiment configuration, job check of the rebuilt stations against the plan's recorded jobs)."""
    run = results.load_run(plan_folder(root, run_id))
    m = run.manifest
    st = ws.run_settings(m)
    e = dz.baseline_config(root, f"plan {run_id[-16:]}", st["area"], st["variant"], st["profile"])
    e.backend = st["backend"]
    ctx = dz.context(root, e)
    stations, check = ws.stations_from_run(ctx, m, run.summary, carrier)
    e.stations = dz.plain([asdict(s) for s in stations])
    e.carriers = ws.design_carriers(m, ca.presets(root))
    e.radio = asdict(ws.run_radio(ctx, m))
    return e.to_dict(), check
