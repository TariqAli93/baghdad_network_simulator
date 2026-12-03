"""Compare saved alternatives under one current scientific context; no writes or tracing."""
from __future__ import annotations

from hashlib import sha256

from sqlalchemy import select

from bns.app import experiments as xp
from bns.app import objective_planning, plan_comparison
from bns.app import workspace as ws
from bns_studio.database import models as m
from bns_studio.errors import ApiError
from bns_studio.services import design as dz
from bns_studio.services import experiments


def compare(base, db, project_id, ids, settings):
    if len(ids) < 2 or len(set(ids)) != len(ids):
        raise ApiError(422, "need_two", "Choose distinct saved plans")
    with db.session() as s:
        owned = set(s.scalars(select(m.Experiment.legacy_id).where(
            m.Experiment.project_id == project_id, m.Experiment.deleted.is_(False))))
    if not set(ids) <= owned:
        raise ApiError(404, "not_found", "A selected plan is not in this project")
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted((base / "configs").glob("*.yaml"))}
    rows, designs = [], []
    for eid in ids:
        e = xp.load(base, eid)
        experiments.require_plan_scope(db, e.area, project_id=project_id, experiment_id=eid)
        d = dz.design(base, e.to_dict())
        if not d.selected:
            raise ApiError(422, "no_carrier", "Every compared plan must select a carrier")
        identity = dz.plain(plan_comparison.scope(d.ctx, e.area, e.variant, d.selected, d.radio, hashes))
        rows.append({"id": eid, "name": e.name, "scope": identity, "metrics": None,
                     "stations": sum(s.enabled for s in d.stations),
                     "violations": plan_comparison.constraints(d.ctx, d.stations, d.selected, settings)})
        designs.append(d)
    for row in rows:
        row["differences"] = plan_comparison.differences(rows[0]["scope"], row["scope"])
    comparable = not any(row["differences"] for row in rows)
    if comparable:
        for row, d in zip(rows, designs, strict=True):
            enabled = [s for s in d.stations if s.enabled]
            try:
                _, full, _ = objective_planning.evaluate_factory(d.ctx, enabled, d.selected, d.radio,
                                                                dz.trace_cache(base), 1, lambda: False)
                row["metrics"] = full(tuple(range(len(enabled))))
                if settings and settings.get("target") is not None and row["metrics"]["coverage"] < settings["target"]:
                    row["violations"].append("coverage_target")
            except (objective_planning.CacheMissing, ws.MissingTraces) as exc:
                row["unavailable"] = str(exc)
    return dz.plain({"comparable": comparable, "plans": rows,
                     "source": "full-grid evaluation of cached ray-traced path gains, not recorded simulation results",
                     "note": "No metrics compared across incompatible scopes. No new tracing."})
