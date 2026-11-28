"""Site plans read and re-evaluated from the cache (bns.app.planning): what the Network Planning screen shows.

Moved out of the legacy Site planning page (app/views/planning.py:56-107) so the studio takes it from the core:
the uncovered map, the recorded defaults of a re-evaluation (selection, target, load, threshold; never a
hard-coded value), how a changed value is labelled (a sensitivity case), and the automatic planning of a design
over its own stations (the workspace greedy, cache only).
"""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import yaml
from shapely.geometry import box

from bns.analysis import classification as cl
from bns.analysis.radio_system import RadioSystem
from bns.app import planning, results
from bns.app import workspace as ws
from bns.geospatial.grid import outdoor_mask
from bns.geospatial.heights import Building, HeightRecord
from bns.geospatial.study_area import StudyArea
from bns.optimization.greedy import greedy_sinr_site_selection
from bns.propagation import atmosphere as atm
from bns.simulation import experiment as ex
from bns.simulation.setup import SimulationConfig, sector_antennas

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- a saved plan, written by hand
def plan_run(tmp_path, *, overrides=None, params=None, kind="site_plan", recorded_uncovered=True):
    covered = np.array([[True, False, True], [False, False, True]])
    outdoor = np.array([[True, True, False], [True, True, True]])
    arrays = {"outdoor": outdoor, "nr_3500_covered": covered, "nr_3500_sinr_db": np.zeros((2, 3))}
    if recorded_uncovered:
        arrays["nr_3500_uncovered"] = outdoor & ~covered
    folder = tmp_path / "run"
    folder.mkdir()
    np.savez(folder / results.ARRAYS[kind], **arrays)
    params = params if params is not None else {"coverage_threshold": {"value": -10.0, "status": "approved"},
                                                "interference_activity": {"value": 1.0, "status": "approved"}}
    sites = [{"candidate_id": f"site-00{i}", "building_id": f"way/{i}", "x": 10.0 * i, "y": 0.0, "z": 20.0,
              "roof_height_m": 17.0, "height_category": "observed"} for i in (1, 2, 3)]
    manifest = {"run_id": "plan-1", "kind": kind, "sites": sites, "radio_parameters": params,
                "overrides_for_sensitivity": overrides or {}, "scenarios": [{"id": "nr_3500", "label": "5G",
                                                                             "frequency_hz": 3.5e9,
                                                                             "bandwidth_hz": 1e8}],
                "classification": cl.Classification(cl.BASELINE, cl.ESTIMATED, cl.PENDING,
                                                    placement=cl.AUTOMATIC_PLACEMENT).as_dict()}
    if kind == "site_plan":
        result = {"selected": ["site-003", "site-001"], "coverage_after": [0.6, 0.9], "target": 0.95,
                  "target_reached": False, "stopped_because": "no candidate raises coverage", "final": {}}
    else:
        result = {"network": {}, "greedy_sinr": {"selected_sites": [1], "coverage_after": [0.97], "target": 0.95,
                                                 "target_reached": True, "stopped_because": "target reached"}}
    return results.Run(folder, manifest, {"results": {"nr_3500": result}})


def test_the_uncovered_map_is_outdoor_cells_that_are_not_covered():
    covered = np.array([[True, False], [False, True]])
    outdoor = np.array([[True, True], [False, True]])
    np.testing.assert_array_equal(planning.uncovered(covered, outdoor), [[False, True], [False, False]])


def test_a_plans_uncovered_layer_is_the_recorded_one_or_derived_from_covered(tmp_path):
    run = plan_run(tmp_path)
    np.testing.assert_array_equal(planning.final_layer(run, "nr_3500", "uncovered"),
                                  run.layer("nr_3500", "uncovered"))
    (tmp_path / "b").mkdir()
    other = plan_run(tmp_path / "b", recorded_uncovered=False)
    expected = other.outdoor & ~other.layer("nr_3500", "covered").astype(bool)
    np.testing.assert_array_equal(planning.final_layer(other, "nr_3500", "uncovered"), expected)
    # the legacy page inverted the recorded uncovered mask and showed covered cells again (a display defect)
    assert not np.array_equal(planning.final_layer(run, "nr_3500", "uncovered"),
                              (~run.layer("nr_3500", "uncovered").astype(bool)) & run.outdoor)
    assert planning.final_layer(run, "nr_3500", "rate_bps") is None


def test_reevaluation_starts_from_the_recorded_selection_target_load_and_threshold(tmp_path):
    d = planning.defaults(plan_run(tmp_path), "nr_3500")
    assert d.selected == [2, 0] and d.selected_ids == ["site-003", "site-001"]
    assert (d.target, d.interference_activity, d.coverage_threshold) == (0.95, 1.0, -10.0)
    assert d.coverage_after == [0.6, 0.9] and d.stopped_because == "no candidate raises coverage"


def test_recorded_sensitivity_overrides_win_over_the_recorded_radio_values(tmp_path):
    d = planning.defaults(plan_run(tmp_path, overrides={"coverage_threshold": 3.0, "interference_activity": 0.5}),
                          "nr_3500")
    assert (d.coverage_threshold, d.interference_activity) == (3.0, 0.5)


def test_a_multi_site_run_starts_with_every_site_and_its_recorded_greedy(tmp_path):
    d = planning.defaults(plan_run(tmp_path, kind="multi_site"), "nr_3500")
    assert d.selected == [0, 1, 2] and d.target == 0.95 and d.coverage_after == [0.97]


def test_a_value_the_run_did_not_record_is_refused_never_assumed(tmp_path):
    run = plan_run(tmp_path, params={"coverage_threshold": {"value": -10.0}})
    with pytest.raises(planning.PlanningError, match="interference_activity"):
        planning.defaults(run, "nr_3500")


def test_changed_threshold_load_or_target_make_a_labelled_sensitivity_case(tmp_path):
    run = plan_run(tmp_path)
    d = planning.defaults(run, "nr_3500")
    same = planning.overrides_of(d, interference_activity=1.0, coverage_threshold=-10.0, target=0.95)
    assert same == {}
    assert planning.reevaluation_classification(run, d, same, d.selected) == run.classification
    changed = planning.overrides_of(d, interference_activity=0.5, coverage_threshold=-10.0, target=0.9)
    assert changed == {"interference_activity": 0.5, "coverage_target": 0.9}
    c = planning.reevaluation_classification(run, d, changed, d.selected)
    assert c.configuration == cl.SENSITIVITY and c.result == cl.SENSITIVITY
    assert "interference_activity = 0.5" in c.deviations and c.dataset == run.classification.dataset
    assert c.validation == run.classification.validation


def test_a_hand_picked_selection_is_manual_placement_and_never_improves_a_custom_run(tmp_path):
    run = plan_run(tmp_path)
    d = planning.defaults(run, "nr_3500")
    assert planning.reevaluation_classification(run, d, {}, [0]).placement == cl.MANUAL_PLACEMENT
    custom = replace(run, manifest={**run.manifest, "classification": cl.Classification(
        cl.CUSTOM, cl.ESTIMATED, cl.PENDING, ("x",)).as_dict()})
    assert planning.reevaluation_classification(custom, d, {"coverage_target": 0.9}, d.selected).configuration \
        == cl.CUSTOM


def test_parameter_changes_since_the_run_separate_values_from_approval_states():
    recorded = {"tx_power_dbm": {"value": 46.0, "status": "candidate"}, "noise_figure_db": {"value": 7.0},
                "coverage_target": {"value": 0.95, "status": "approved"}}
    now = {"tx_power_dbm": {"value": 46.0, "status": "approved"}, "noise_figure_db": {"value": 9.0},
           "coverage_target": {"value": 0.95, "status": "approved"}}
    assert planning.parameter_changes(recorded, now) == {"values": ["noise_figure_db"], "states": ["tx_power_dbm"]}
    assert planning.parameter_changes(recorded, {}) == {"values": sorted(recorded), "states": []}


def test_a_reproduction_is_exact_only_when_every_recorded_number_is_identical():
    recorded = {"coverage_fraction": 0.9, "sinr_db_median": 12.5, "rate_note": "text", "sites": 2}
    same = planning.compare_summaries(recorded, {**recorded, "extra": 1.0})
    assert same["exact"] and set(same["compared"]) == {"coverage_fraction", "sinr_db_median", "sites"}
    off = planning.compare_summaries(recorded, {**recorded, "sinr_db_median": 12.500000001})
    assert not off["exact"] and off["differing"] == ["sinr_db_median"]
    assert not planning.compare_summaries(recorded, {"coverage_fraction": 0.9})["exact"]      # a value missing


# ---------------------------------------------------------------- automatic planning of a design (cache only)
def building(bid, polygon, height):
    return Building(bid, polygon, {}, HeightRecord(height, "observed", "manual:test", "measured", bid))


@pytest.fixture
def ctx(tmp_path):
    scene = tmp_path / "scene"
    (scene / "meshes").mkdir(parents=True)
    (scene / "scene.xml").write_text("<scene version='2.1.0'/>", encoding="utf-8")
    area = StudyArea("toy", "development fixture", False, 33.34, 44.42, (200.0, 200.0), 50.0)
    system = RadioSystem.load(ROOT / "configs" / "radio_system.yaml")
    config = SimulationConfig.load(ROOT / "configs" / "simulation.yaml")
    profile = config.profile("standard")
    grid = area.receiver_grid(profile.cell_size_m, system.require("rx_height_m", mode="development"))
    buildings = [building("way/1", box(-60, -60, -20, -20), 30.0), building("way/2", box(20, 20, 50, 50), 24.0)]
    site_rule = yaml.safe_load((ROOT / "configs" / "site_rule.yaml").read_text(encoding="utf-8"))
    baseline, _ = atm.load_conditions(ROOT / "configs" / "atmosphere.yaml")
    e = ex.Experiment(ROOT, area, "osm", "development", profile, system, config, ex.load_scenarios(ROOT), baseline,
                      "test", scene, {}, buildings, grid, outdoor_mask(grid, [b.polygon for b in buildings]),
                      sector_antennas(system, mode="development", polarization=config.polarization),
                      system.require("antenna_height_above_roof_m", mode="development"), site_rule=site_rule,
                      classification=cl.Classification(cl.BASELINE, cl.INCOMPLETE, cl.PENDING))
    return ws.Context.from_experiment(e)


class Cache(dict):
    def has(self, key):
        return key in self


def stations_and_cache(ctx, seed=3):
    t = ws.StationTemplate.baseline(ctx)
    a = ws.place(ctx, -40, -40, t, [])
    b = ws.place(ctx, 0, 60, replace(t, hypothetical_height_m=25.0), [a])
    c = ws.place(ctx, 35, 35, t, [a, b])
    rng = np.random.default_rng(seed)
    cache = Cache({sj.job.key(): (rng.uniform(1e-13, 1e-8, ctx.exp.grid.shape), {"seconds": 2.0})
                   for js in ws.jobs(ctx, [a, b, c]).values() for sj in js})
    return [a, b, c], cache


def test_automatic_planning_is_the_workspace_greedy_over_every_station_of_the_design(ctx):
    stations, cache = stations_and_cache(ctx)
    stations = [replace(stations[0], enabled=False), *stations[1:]]          # switched off: still a candidate
    carrier = ws.preset_carriers(ctx)[1]
    radio = ws.RadioSettings.baseline(ctx)
    plan = planning.plan_design(ctx, stations, carrier, radio, cache, target=0.9)
    g = ws.greedy(ctx, stations, carrier, radio, cache.get, target=0.9)
    assert plan.selected == [stations[i].station_id for i in g.selected]
    assert plan.coverage_after == g.coverage_after and plan.stopped_because == g.stopped_because
    assert plan.candidates == ["S1", "S2", "S3"] and plan.target == 0.9
    assert [s["step"] for s in plan.steps] == list(range(1, len(g.evaluations) + 1))
    assert set(plan.steps[0]["coverage_with"]) == {"S1", "S2", "S3"}

    def coverage(selection):
        shown = [replace(s, enabled=i in selection) for i, s in enumerate(stations)]
        return ws.evaluate(ctx, shown, carrier, radio, cache.get).summary["coverage_fraction"]

    assert greedy_sinr_site_selection(coverage, 3, 0.9).selected == g.selected


def test_step_tables_name_stations_when_some_stations_do_not_transmit_on_the_carrier(ctx):
    stations, cache = stations_and_cache(ctx)
    carrier = ws.preset_carriers(ctx)[1]
    other = ws.preset_carriers(ctx)[0]
    stations = [ws.with_carriers(stations[0], [other["id"]]), *stations[1:]]     # S1 not on this carrier
    plan = planning.plan_design(ctx, stations, carrier, ws.RadioSettings.baseline(ctx), cache, target=0.9)
    assert plan.candidates == ["S2", "S3"]
    assert set(plan.steps[0]["coverage_with"]) == {"S2", "S3"} and set(plan.selected) <= {"S2", "S3"}


def test_automatic_planning_refuses_missing_traces_with_the_count_and_never_traces(ctx):
    stations, cache = stations_and_cache(ctx)
    carrier = ws.preset_carriers(ctx)[1]
    gone = [sj.job.key() for sj in ws.jobs(ctx, stations, [carrier])[carrier["id"]]][:2]
    for k in gone:
        del cache[k]
    status = planning.design_trace_status(ctx, stations, carrier, None, cache)
    assert status.missing == 2 and not status.complete
    with pytest.raises(planning.TracesMissing) as err:
        planning.plan_design(ctx, stations, carrier, ws.RadioSettings.baseline(ctx), cache, target=0.9)
    assert err.value.missing == 2 and err.value.jobs == status.jobs


def test_automatic_planning_needs_more_than_one_transmitter(ctx):
    stations, cache = stations_and_cache(ctx)
    carrier = ws.preset_carriers(ctx)[1]
    assert planning.plan_available(stations, carrier["id"])
    assert not planning.plan_available(stations[:1], carrier["id"])
    with pytest.raises(planning.PlanningError, match="more than one"):
        planning.plan_design(ctx, stations[:1], carrier, ws.RadioSettings.baseline(ctx), cache, target=0.9)


def test_keeping_a_plan_switches_on_exactly_its_stations_and_marks_them_planned(ctx):
    stations, _ = stations_and_cache(ctx)
    stations = [stations[0], replace(stations[1], origin=ws.SITE_RULE), stations[2]]
    kept = planning.keep_plan(stations, ["S2", "S3"])
    assert [s.enabled for s in kept] == [False, True, True]
    assert [s.origin for s in kept] == [ws.MANUAL, ws.PLAN, ws.MANUAL]      # a hand-placed station stays manual
    with pytest.raises(planning.PlanningError):
        planning.keep_plan(stations, ["S9"])
