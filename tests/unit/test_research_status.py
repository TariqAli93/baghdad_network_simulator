"""The research status (legacy app/views/research_status.py) as one function: the study district and its dataset, the
configuration and validation state from the readiness indicators, the indicators themselves and the limitations, with
nothing derived outside bns."""

from pathlib import Path

import pytest

from bns.analysis import readiness
from bns.app import dashboard
from bns.app import design_actions as da
from bns.app import experiments as xp
from bns.app import research_status as rs

ROOT = Path(__file__).resolve().parents[2]


def ind(i, state):
    return readiness.Indicator(i, i.title(), state, f"{i} detail")


@pytest.mark.parametrize("dataset, kind", [({"available": False}, "missing"),
                                           ({"available": True, "synthetic_percent": 80.0}, "synthetic"),
                                           ({"available": True, "synthetic_percent": None, "buildings": 9}, "plain")])
def test_the_dataset_state_follows_the_dataset_record(monkeypatch, dataset, kind):
    monkeypatch.setattr(dashboard, "study_summary", lambda root: ({"name": "a", "variant": "v"}, dataset))
    monkeypatch.setattr(readiness, "indicators", lambda root: [ind("configuration", readiness.BASELINE),
                                                               ind("convergence", readiness.PENDING),
                                                               ind("matlab", readiness.COMPLETED)])
    s = rs.status(ROOT)
    assert s.dataset_state == kind and s.dataset == dataset and s.area == {"name": "a", "variant": "v"}


@pytest.mark.parametrize("convergence, matlab, done", [(readiness.COMPLETED, readiness.COMPLETED, True),
                                                       (readiness.COMPLETED, readiness.PENDING, False),
                                                       (readiness.PENDING, readiness.COMPLETED, False)])
def test_validation_is_done_only_with_convergence_and_the_matlab_comparison(monkeypatch, convergence, matlab, done):
    monkeypatch.setattr(dashboard, "study_summary", lambda root: ({"name": "a"}, {"available": False}))
    monkeypatch.setattr(readiness, "indicators", lambda root: [ind("configuration", readiness.CUSTOM),
                                                               ind("convergence", convergence), ind("matlab", matlab)])
    s = rs.status(ROOT)
    assert s.validation_done is done and s.configuration == readiness.CUSTOM
    assert [i.id for i in s.indicators] == ["configuration", "convergence", "matlab"]


def test_the_status_of_this_repository_is_the_readiness_indicators():
    s = rs.status(ROOT)
    assert [(i.id, i.state) for i in s.indicators] == [(i.id, i.state) for i in readiness.indicators(ROOT)]
    assert s.limitations == ("heights", "validated", "shannon", "greedy", "validation_scope", "candidate_6g",
                             "runs_compared")
    area, dataset = dashboard.study_summary(ROOT)
    assert s.area == area and s.dataset == dataset


def test_a_run_records_the_research_baselines_coverage_target():
    import yaml
    radio = yaml.safe_load((ROOT / "configs" / "radio_system.yaml").read_text(encoding="utf-8"))["parameters"]
    e = xp.Experiment.new("t", area="a", variant="v", profile="preview", cell_size_m=10.0, rays_per_site=10**7,
                          backend="cpu", rx_height_m=1.5, radio={}, carriers=[], stations=[])
    assert da.coverage_target(ROOT, e) == float(radio["coverage_target"]["value"])
