"""Exercise the placement handler with real station membership serialization, independent of saved scenes."""
from dataclasses import asdict, replace
from types import SimpleNamespace

import pytest

from bns.app import workspace as ws
from bns_studio.api import experiments as api
from bns_studio.services import design as dz


@pytest.mark.parametrize("membership", [None, [], ["lte_1800", "nr_3500"]])
@pytest.mark.parametrize("operation", ["add", "move", "duplicate"])
def test_placement_serializes_membership_before_validation(monkeypatch, membership, operation):
    original = ws.Station("S1", 10.0, 20.0, 14.0, ws.ROOFTOP, 43.0, "iso", 1, 0.0, 0.0,
                          building_id="roof-1", roof_height_m=12.0)
    if membership is not None:
        original = ws.with_carriers(original, membership)
    # Demonstrate that moving or copying preserves individually edited settings too.
    if original.carriers:
        original = replace(original, carriers=(replace(original.carriers[0], tx_power_dbm=40.0),
                                               *original.carriers[1:]))
    initial = [] if operation == "add" else [original]
    config = {"experiment_id": "plan", "stations": dz.station_dicts(initial)}
    e = SimpleNamespace(area="area", variant="scene", experiment_id="plan", template={},
                        carriers=[{"id": "lte_1800"}, {"id": "nr_3500"}],
                        to_dict=lambda: {**config})
    template = ws.StationTemplate(43.0, "iso", 1, 0.0, 0.0, 2.0)
    area = SimpleNamespace(transformer=lambda: SimpleNamespace(transform=lambda *_: (30.0, 40.0)))
    monkeypatch.setattr(api, "root", lambda _: None)
    monkeypatch.setattr(api, "_path", lambda *_: None)
    monkeypatch.setattr(api, "_db", lambda _: None)
    monkeypatch.setattr(api.xp, "load", lambda *_: e)
    monkeypatch.setattr(api.xp, "stations", lambda _: initial)
    monkeypatch.setattr(api.store, "require_plan_scope", lambda *_, **__: None)
    monkeypatch.setattr(api.dz, "context", lambda *_: object())
    monkeypatch.setattr(ws.StationTemplate, "baseline", classmethod(lambda cls, _: template))
    monkeypatch.setattr(api, "study_area", lambda *_: area)
    monkeypatch.setattr(api, "to_wgs84", lambda *_: [(44.0, 33.0)])
    monkeypatch.setattr(api.da, "hypothetical_height_limit", lambda _: None)
    monkeypatch.setattr(ws, "place", lambda *_: replace(original, carriers=None, x=30.0, y=40.0))
    monkeypatch.setattr(ws, "move", lambda _ctx, s, *_: replace(s, x=30.0, y=40.0))
    validated = []

    def validate(_root, candidate):
        validated.extend(candidate["stations"])
        errors = [issue for i, s in enumerate(candidate["stations"]) for issue in dz._station_types(s, i)]
        return None, errors, []

    monkeypatch.setattr(api.dz, "parse", validate)
    kwargs = ({"carrier_ids": membership} if operation == "add" else
              {"station": dz.station_dicts([original])[0]} if operation == "move" else
              {"duplicate_station_id": "S1"})
    result = api.place_station("plan", api.PlacementRequest(lon=44.0, lat=33.0, **kwargs), None)
    carriers = result.station["carriers"]
    assert carriers is None if membership is None else isinstance(carriers, list)
    if membership is not None:
        assert [c["carrier_id"] for c in carriers] == membership
    if operation != "add":
        assert carriers == dz.station_dicts([original])[0]["carriers"]
    assert result.station == validated[-1]
    assert result.station["station_id"] == ("S2" if operation == "duplicate" else "S1")
    assert len(config["stations"]) == len(initial)


def test_strict_validator_still_rejects_raw_tuple_membership():
    station = ws.Station("S1", 10.0, 20.0, 14.0, ws.ROOFTOP, 43.0, "iso", 1, 0.0, 0.0)
    station = ws.with_carriers(station, ["lte_1800"])
    assert dz._station_types(asdict(station), 0)
    assert not dz._station_types(dz.station_dicts([station])[0], 0)
