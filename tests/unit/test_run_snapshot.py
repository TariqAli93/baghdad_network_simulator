"""Input identity and historical coordinate reference (test fixtures only)."""
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from bns.app import run_snapshot
from bns.geospatial.study_area import StudyArea


@dataclass
class Value:
    value: int


def test_snapshot_refuses_changed_input_and_retains_geometry(tmp_path):
    scene = tmp_path / "scene"
    scene.mkdir()
    (scene / "scene.xml").write_text("<scene/>")
    config = tmp_path / "configs"
    config.mkdir()
    (config / "radio_system.yaml").write_text("radio: 1")
    area = StudyArea("test", "development fixture", False, 33.3, 44.4, (100, 100), 20)
    exp = SimpleNamespace(area=area, scene_dir=scene, grid=Value(1), profile=Value(2),
                          config=SimpleNamespace(mechanisms=Value(3), seeds=[42]))
    ctx = SimpleNamespace(exp=exp, scene_fingerprint="fingerprint", engine={"variant": "test"})
    design = {"area": "test", "variant": "v", "stations": []}
    snapshot = run_snapshot.capture(tmp_path, ctx, design, ["c"], .8, {"project_id": "p"})
    run_snapshot.verify(tmp_path, ctx, design, ["c"], .8, snapshot)
    assert run_snapshot.recorded_area({"execution_snapshot": snapshot}) == area
    (config / "radio_system.yaml").write_text("radio: 2")
    with pytest.raises(ValueError, match="research_configuration"):
        run_snapshot.verify(tmp_path, ctx, design, ["c"], .8, snapshot)
