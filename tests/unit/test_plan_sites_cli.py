"""scripts/plan_sites.py: the full rule pool by default, a truncated pool recorded as a deviation, and the area
behind the site density named beside it (no ray tracing)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def plan_sites():
    spec = importlib.util.spec_from_file_location("plan_sites_test", ROOT / "scripts" / "plan_sites.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_whole_rule_pool_is_used_unless_a_cap_is_given(plan_sites):
    args = plan_sites.build_parser().parse_args(["--area", "x"])
    assert args.max_candidates is None
    assert plan_sites.build_parser().parse_args(["--area", "x", "--max-candidates", "20"]).max_candidates == 20


def test_a_cap_that_truncates_the_pool_is_a_deviation(plan_sites):
    assert plan_sites.candidate_cap_deviation(None, 33) is None
    assert plan_sites.candidate_cap_deviation(40, 33) is None                    # the cap removed nothing
    dev = plan_sites.candidate_cap_deviation(20, 33)
    assert "20" in dev and "33" in dev


def test_the_density_area_is_defined_and_the_outdoor_area_is_beside_it(plan_sites):
    d = plan_sites.density_record(sites=4, receiver_size_m=(1000.0, 500.0), outdoor_cells=2000, cell_size_m=5.0)
    assert d["site_density_per_km2"] == pytest.approx(8.0)                     # 4 sites / 0.5 km2 receiver box
    assert d["receiver_area_km2"] == pytest.approx(0.5)
    assert d["outdoor_area_km2"] == pytest.approx(0.05)                        # 2000 x 25 m2
    assert d["density_area_definition"] == "receiver box, gross, incl. buildings"
