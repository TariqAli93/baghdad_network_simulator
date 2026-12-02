"""Regression: candidate preparation must validate the JSON form of station memberships."""
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from bns.app import workspace as ws
from bns.geospatial.sites import Candidate
from bns_studio.services import design as dz
from bns_studio.services import objective_planning as op


@pytest.mark.parametrize("existing", [False, True])
def test_prepare_normalizes_explicit_carriers_before_validation(monkeypatch, existing):
    carrier_ids = ["lte_1800", "nr_3500"]
    template = ws.StationTemplate(tx_power_dbm=43.0, pattern="iso", sectors=1, azimuth_deg=0.0,
                                  downtilt_deg=0.0, mast_height_m=2.0)
    roof = Candidate(candidate_id="roof-1", x=10.0, y=20.0, z=14.0, building_id="building-1",
                     roof_height_m=12.0, footprint_area_m2=120.0, height_category="observed")
    ctx = SimpleNamespace(building=lambda _: None)
    previous = ws.with_carriers(ws.from_candidate(ctx, roof, template, "S1"), carrier_ids)
    stations = [previous] if existing else []
    other = Candidate(candidate_id="roof-2", x=30.0, y=40.0, z=14.0, building_id="building-2",
                      roof_height_m=12.0, footprint_area_m2=120.0, height_category="observed")
    config = {"stations": dz.plain([asdict(s) for s in stations])}
    design = SimpleNamespace(ctx=ctx, stations=stations, selected=[{"id": c} for c in carrier_ids],
                             experiment=SimpleNamespace(area="area", experiment_id="plan"))
    monkeypatch.setattr(op.dz, "design", lambda *_: design)
    monkeypatch.setattr(op.experiments, "require_plan_scope", lambda *_, **__: None)
    monkeypatch.setattr(op.distribution, "eligible_roofs", lambda _: [roof, other] if existing else [roof])
    monkeypatch.setattr(op.planning, "_template", lambda _: template)
    monkeypatch.setattr(op.planning, "_lonlat", lambda *_: [(44.0, 33.0)])

    checked = []

    def validate(_base, proposal):
        checked.extend(proposal["stations"])
        errors = [issue for i, s in enumerate(proposal["stations"]) for issue in dz._station_types(s, i)]
        return None, errors, []

    monkeypatch.setattr(op.dz, "parse", validate)
    answer = op.prepare(None, None, "project", config, carrier_ids, 24, 42)
    assert len(answer["stations"]) == 1
    assert len(checked) == (2 if existing else 1)
    for station in checked:
        assert isinstance(station["carriers"], list)
        assert [c["carrier_id"] for c in station["carriers"]] == carrier_ids
        assert ws.Station.from_dict(station).carriers is not None
    assert len(config["stations"]) == int(existing)
    assert answer["stations"][0]["carriers"] == checked[-1]["carriers"]
