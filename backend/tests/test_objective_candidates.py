"""Automatic planning's candidate sites (services/objective_planning.prepare): the candidates join only the chosen
carriers, and the proposal with those explicit memberships passes the configuration checks as the experiment stores
it (a station's carriers are a list of carriers; a tuple used to be refused, so preparing candidates always failed)."""

from __future__ import annotations

import json

import pinned
import pytest
from studio_data import SCENE, needs

from bns.runtime import PROJECT_ROOT
from bns_studio.database import Database, upgrade
from bns_studio.services import design as dz
from bns_studio.services import objective_planning as op


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "bns.sqlite")
    upgrade(d)
    yield d
    d.dispose()


def test_candidates_join_only_the_chosen_carriers_and_validate(db):
    needs(SCENE, "the study district's scene")
    config = json.loads(pinned.demo_file().read_text(encoding="utf-8"))
    out = op.prepare(PROJECT_ROOT, db, None, config, ["lte_1800"], 3, 42)
    added = out["stations"]
    assert 0 < len(added) <= 3 and out["eligible_roofs"] >= len(added)
    for s in added:
        assert isinstance(s["carriers"], list)
        assert [c["carrier_id"] for c in s["carriers"]] == ["lte_1800"]
    # the candidates, added to the plan as the Studio does, are a valid configuration
    _, errors, _ = dz.parse(PROJECT_ROOT, {**config, "stations": [*config["stations"], *added]})
    assert errors == []
