"""Opening a saved run as an experiment (moved out of app/views/workspace.py: the run -> experiment profile mapping,
the carrier-list merge for reopening, the first-run choice; the run's request as scripts/run_workspace.py builds it).

The rule: a reopened configuration must reproduce the run's recorded propagation job keys exactly, or the run is
refused with the reason. Never approximated. Old manifests are read as recorded: sector yaws of runs before
2026-11-27 are converted to compass bearings, never reinterpreted; a recorded "omitted" gas treatment stays recorded.

Analytical cases on the toy scene; recorded cases on the repository's runs (skipped where absent): the demonstration
run and one run of each manifest generation, each reopened, saved through bns.app.experiments and read back.
"""

from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest
from test_design_actions import LOW, MONUMENT, TALL, TALL2, _experiment, config

from bns.app import carriers as ca
from bns.app import experiments as xp
from bns.app import reopen as ro
from bns.app import results
from bns.app import workspace as ws
from bns.propagation.engine_settings import before_diffracted_ray_correction
from bns.simulation import experiment as ex

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "outputs" / "runs"
DEMO_RUN = ("multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-"
            "20261127T162816Z")
# one recorded run of each manifest generation (bns_studio.migration.discover.generation)
BY_GENERATION = {
    "workspace-mixed": "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-4sites-ws-"
                       "20261127T205522Z",
    "workspace": "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-2sites-ws-"
                 "20261127T150920Z",
    "classified": "multi_site-tahrir_bab_al_sharqi_v2-osm-preview-1sites-20261126T235144Z",
    "pre-classification": "multi_site-tahrir_bab_al_sharqi_v2-osm-preview-1sites-20261126T113843Z",
}


@pytest.fixture
def exp(tmp_path):
    return _experiment(tmp_path, [TALL, TALL2, LOW, MONUMENT])


@pytest.fixture
def ctx(exp):
    return ws.Context.from_experiment(exp)


def keys_of(ctx, stations, carriers):
    return [sj.job.key() for js in ws.jobs(ctx, stations, carriers).values() for sj in js]


def script_manifest(exp, building_ids, antennas=None, **extra):
    """A multi-site manifest as scripts/run_multi_site.py records it (sites, sector antennas, jobs)."""
    placed = ex.place_sites(exp, building_ids)
    antennas = antennas or exp.antennas
    from bns.simulation.setup import site_jobs
    jobs = []
    for sc in exp.scenarios:
        for site in placed:
            positions = ex.sector_positions(exp, site) if antennas is exp.antennas else None
            if positions is None:
                js = site_jobs(exp.scene_dir, sc["frequency_hz"], (site.x, site.y, site.z), antennas, exp.grid,
                               exp.config, exp.profile.rays_per_site)
            else:
                js = [j for _, j in ex.jobs_for(exp, [site])[sc["id"]]]
            jobs += [{"scenario": sc["id"], "site": site.candidate_id, "key": j.key()} for j in js]
    manifest = {"run_id": "multi_site-toy", "kind": "multi_site", "created_utc": "2026-11-26T10:00:00+00:00",
                "area": {"name": "toy", "variant": "osm"}, "profile": {"name": "standard"},
                "backend": {"name": "cpu"}, "overrides": {}, "sites": [s.__dict__ for s in placed],
                "sectors_per_site": [a.__dict__ for a in antennas],
                "radio_parameters": exp.system.status_report(["tx_power_dbm"]),
                "scenarios": [{"id": sc["id"], "label": sc["label"], "frequency_hz": sc["frequency_hz"],
                               "bandwidth_hz": sc["bandwidth_hz"], "status": sc.get("status", "")}
                              for sc in exp.scenarios], "jobs": jobs}
    if antennas is exp.antennas:
        manifest["sector_positions_m"] = {s.candidate_id: ex.sector_positions(exp, s) for s in placed}
    manifest.update(extra)
    return manifest


def run_of(manifest, summary=None, path="toy-run"):
    return results.Run(Path(path), manifest, summary or {})


# ---------------------------------------------------------------- the run -> experiment mapping
def test_the_profile_of_a_run_maps_to_the_experiments_profile():
    base = ex.baseline_values(ROOT, "preview")
    plain = ro.run_profile(ROOT, {"area": {"name": "a", "variant": "v"}, "profile": {"name": "preview"},
                                  "backend": {"name": "gpu"}, "overrides": {"rx_height_m": 3.0}})
    assert plain == {"area": "a", "variant": "v", "profile": "preview", "backend": "gpu",
                     "cell_size_m": base["cell_size_m"], "rays_per_site": base["rays_per_site"], "rx_height_m": 3.0}
    custom = ro.run_profile(ROOT, {"area": {"name": "a"}, "profile": {"name": "standard-custom"},
                                   "overrides": {"cell_size_m": 4.0}})
    std = ex.baseline_values(ROOT, "standard")
    assert custom == {"area": "a", "variant": "osm", "profile": "custom", "backend": "cpu", "cell_size_m": 4.0,
                      "rays_per_site": std["rays_per_site"], "rx_height_m": std["rx_height_m"]}


def test_the_reopened_carrier_list_has_one_row_per_preset_then_the_added_carriers():
    presets = ca.presets(ROOT)
    edited = {**presets[1], "id": "nr_3500.f3550b100", "frequency_hz": 3.55e9, "custom": True, "selected": True}
    added = {**presets[2], "id": "c6g_8000.f8400b200", "added": True, "custom": True, "selected": False}
    rows = ro.merged_carriers([added, edited, {**presets[0], "selected": True}], presets)
    assert [r["id"] for r in rows] == ["lte_1800", "nr_3500.f3550b100", "c6g_8000", "c6g_15000", "nr_28000",
                                       "c6g_8000.f8400b200"]
    assert [r["selected"] for r in rows] == [True, True, False, False, False, False]   # missing presets: off
    assert [r["selected"] for r in ro.merged_carriers([], presets)] == [True] * 5       # none stored: all on
    assert ro.merged_carriers([{**presets[0]}], presets)[0]["selected"] is True         # absent flag means on


def test_the_runs_request_is_the_selected_network_and_what_overlaps_the_simulated_carriers(ctx):
    presets = ca.presets(ROOT)
    near = {**ca.customize(presets[1], frequency_hz=3.55e9, bandwidth_hz=100e6, scene_dir=ctx.exp.scene_dir),
            "added": True, "selected": True}
    carriers = [{**presets[0], "selected": True}, {**presets[1], "selected": True}, near,
                {**presets[4], "selected": False}]
    s = ws.place(ctx, -40, -40, replace(ws.StationTemplate.baseline(ctx)), [])
    r = ro.run_request(carriers, [s], ["nr_3500", "nr_28000"])
    assert [c["id"] for c in r.network] == ["lte_1800", "nr_3500", near["id"], "nr_28000"]
    assert [c["id"] for c in r.simulated] == ["nr_3500", "nr_28000"]
    assert [c["id"] for c in r.traced] == ["nr_3500", near["id"], "nr_28000"]          # 3.5 and 3.55 GHz overlap
    silent = replace(s, carriers=(ws.StationCarrier("lte_1800", 46.0, "tr38901", 3, 0.0, 6.0),))
    assert [c["id"] for c in ro.run_request(carriers, [silent], ["nr_3500", "lte_1800"]).simulated] == ["lte_1800"]


# ---------------------------------------------------------------- reopening: analytical cases
def test_a_script_run_reopens_with_its_sites_carriers_and_exact_job_keys(ctx, exp):
    m = script_manifest(exp, ["way/1", "way/4"])
    e, check = ro.from_run(ROOT, run_of(m), "Opened", context=lambda root, x: ctx)
    assert {k: v for k, v in check.items() if k != "radio"} == {
        "recorded": 30, "reproduced": 30, "identical": 30, "exact": True,
        "requested": [sc["id"] for sc in exp.scenarios], "rule": "selected carriers, every station"}
    assert check["radio"]["from_today"] == ["coverage_threshold", "interference_activity", "noise_figure_db",
                                            "rain_rate_mm_h"]                 # this manifest records the power only
    assert e.origin == {"opened_from_run": "multi_site-toy"} and e.name == "Opened"
    assert (e.area, e.variant, e.profile, e.backend) == ("toy", "osm", "standard", "cpu")
    assert [c["id"] for c in e.carriers] == [c["id"] for c in ca.presets(ROOT)] and \
        all(c["selected"] for c in e.carriers)
    stations = xp.stations(e)
    assert [(s.station_id, s.building_id, s.origin, s.source_run) for s in stations] == \
        [("S1", "way/1", ws.SITE_RULE, "multi_site-toy"), ("S2", "way/4", ws.SITE_RULE, "multi_site-toy")]
    assert sorted(keys_of(ctx, stations, e.carriers)) == sorted(j["key"] for j in m["jobs"])
    assert e.radio == asdict(ws.RadioSettings.baseline(ctx)) and \
        e.template == asdict(ws.StationTemplate.baseline(ctx))


def test_a_run_from_before_2026_11_27_keeps_its_recorded_yaws(ctx, exp):
    old = [replace(a, orientation_rad=(2 * np.pi * k / 3, a.orientation_rad[1], 0.0))
           for k, a in enumerate(exp.antennas)]
    m = script_manifest(exp, ["way/1"], antennas=old)          # yaw 0/120/240 = compass 90/330/210
    e, check = ro.from_run(ROOT, run_of(m), "Old", context=lambda root, x: ctx)
    [s] = xp.stations(e)
    assert check["exact"] and sorted(s.bearings_deg) == pytest.approx([90.0, 210.0, 330.0])
    assert s.antenna_position == ws.SITE_POINT


def test_a_workspace_run_reopens_as_its_recorded_design_for_the_carriers_it_simulated(ctx):
    presets = ca.presets(ROOT)
    near = {**ca.customize(presets[1], frequency_hz=3.55e9, bandwidth_hz=100e6, scene_dir=ctx.exp.scene_dir),
            "added": True, "selected": True, "gas": ca.OMITTED}          # recorded before 2026-11-27: kept as is
    carriers = [{**p, "selected": True} for p in presets] + [near]
    a = ws.place(ctx, -40, -40, ws.StationTemplate.baseline(ctx), [])
    b = replace(ws.place(ctx, 60, 50, ws.StationTemplate.baseline(ctx), [a]), enabled=False,
                carriers=(ws.StationCarrier("nr_3500", 40.0, "tr38901", 3, 10.0, 6.0),))
    design = config(ctx, [a, b], carriers=carriers, radio={**asdict(ws.RadioSettings.baseline(ctx)),
                                                          "interference_activity": 0.5})
    traced = [carriers[1], near]                                    # requested nr_3500: its own and 3.55 GHz
    jobs = [{"scenario": c["id"], "key": sj.job.key(), "site": "S1"}
            for c in traced for sj in ws.jobs(ctx, [a, b], [c])[c["id"]]]
    m = {"run_id": "multi_site-ws", "kind": "multi_site", "source": "workspace",
         "area": {"name": "toy", "variant": "osm"},
         "profile": {"name": "standard"}, "backend": {"name": "cpu"}, "overrides": {"interference_activity": 0.5},
         "experiment": {"id": design.experiment_id, "name": design.name, "config": design.to_dict()},
         "scenarios": [{"id": "nr_3500", "label": presets[1]["label"], "frequency_hz": 3.5e9, "bandwidth_hz": 100e6}],
         "network_carriers": carriers, "jobs": jobs}
    e, check = ro.from_run(ROOT, run_of(m), "From run", context=lambda root, x: ctx)
    assert check["exact"] and check["requested"] == ["nr_3500"] and check["recorded"] == 6
    assert check["rule"] == "the run's carriers as scripts/run_workspace.py traces them"
    assert [c["id"] for c in e.carriers] == [c["id"] for c in carriers]
    assert e.carriers[-1]["gas"] == ca.OMITTED                       # never recomputed
    s1, s2 = xp.stations(e)
    assert s2.enabled is False and [c.carrier_id for c in s2.carriers] == ["nr_3500"]   # explicit stays explicit
    assert s1.carriers is None and e.radio["interference_activity"] == 0.5


@pytest.mark.parametrize("change, code", [
    ({"kind": "single_site"}, "not_a_network"),
    ({"jobs": []}, "no_jobs"),
    ({"area": None}, "no_area"),
])
def test_runs_that_cannot_be_reopened_are_refused_with_the_reason(ctx, exp, change, code):
    m = {**script_manifest(exp, ["way/1"]), **change}
    with pytest.raises(ro.Refused) as err:
        ro.from_run(ROOT, run_of(m), "x", context=lambda root, x: ctx)
    assert err.value.code == code


def test_a_run_whose_keys_are_not_reproduced_is_refused_never_approximated(ctx, exp):
    m = script_manifest(exp, ["way/1"])
    m["jobs"][0] = {**m["jobs"][0], "key": "0" * 64}
    with pytest.raises(ro.Refused) as err:
        ro.from_run(ROOT, run_of(m), "x", context=lambda root, x: ctx)
    assert err.value.code == "jobs_differ"
    assert err.value.values == {"recorded": 15, "reproduced": 15, "identical": 14}


def test_a_run_traced_before_the_diffracted_ray_correction_reopens_and_no_other_engine_does(ctx, exp, monkeypatch):
    from bns.propagation.engine_settings import engine_fingerprint
    from bns.simulation import setup

    monkeypatch.setattr(setup, "engine_fingerprint", lambda b: before_diffracted_ray_correction(engine_fingerprint(b)))
    m = script_manifest(exp, ["way/1"])                                    # keys of the engine before the correction
    monkeypatch.setattr(setup, "engine_fingerprint", lambda b: {**engine_fingerprint(b), "wedge_table_slots": 1})
    other = script_manifest(exp, ["way/1"])
    monkeypatch.undo()
    e, check = ro.from_run(ROOT, run_of(m), "x", context=lambda root, x: ctx)
    assert check["exact"] and check["identical"] == 15
    assert not set(ro.reproduced_jobs(ctx, e, m)) & {j["key"] for j in m["jobs"]}    # its maps are never reused
    with pytest.raises(ro.Refused) as err:
        ro.from_run(ROOT, run_of(other), "x", context=lambda root, x: ctx)
    assert err.value.code == "jobs_differ"


def test_a_station_on_a_monument_or_a_missing_building_is_refused(ctx, exp, tmp_path):
    m = script_manifest(exp, ["way/1"])
    m["sites"][0] = {**m["sites"][0], "building_id": "way/3"}           # the monument of the toy scene
    with pytest.raises(ro.Refused) as err:
        ro.from_run(ROOT, run_of(m), "x", context=lambda root, x: ctx)
    assert err.value.code == "monument" and err.value.values["building"] == "way/3"
    other = ws.Context.from_experiment(_experiment(tmp_path / "other", [LOW]))
    with pytest.raises(ro.Refused) as err:
        ro.from_run(ROOT, run_of(script_manifest(exp, ["way/1"])), "x", context=lambda root, x: other)
    assert err.value.code == "building_missing"


def test_a_dataset_that_cannot_be_loaded_is_refused(exp):
    def context(root, e):
        raise ex.ExperimentError("no scene for toy/osm")
    with pytest.raises(ro.Refused) as err:
        ro.from_run(ROOT, run_of(script_manifest(exp, ["way/1"])), "x", context=context)
    assert err.value.code == "dataset_unavailable" and "no scene" in str(err.value)


def test_unevenly_spaced_sectors_are_refused(ctx, exp):
    uneven = [replace(a, orientation_rad=(r, a.orientation_rad[1], 0.0))
              for a, r in zip(exp.antennas, (0.0, 1.0, 2.5), strict=False)]
    with pytest.raises(ro.Refused) as err:
        ro.from_run(ROOT, run_of(script_manifest(exp, ["way/1"], antennas=uneven)), "x", context=lambda root, x: ctx)
    assert err.value.code == "sectors_unsupported"


def test_a_site_plan_reopens_with_every_candidate_and_only_its_selection_on(ctx, exp):
    m = {**script_manifest(exp, ["way/1", "way/4"]), "kind": "site_plan"}
    first = m["scenarios"][0]["id"]
    summary = {"results": {first: {"selected": [m["sites"][1]["candidate_id"]]}}}
    e, check = ro.from_run(ROOT, run_of(m, summary), "Plan", context=lambda root, x: ctx)
    assert [s["enabled"] for s in e.stations] == [False, True]
    assert check["exact"] and check["rule"] == "selected carriers, every candidate of the plan"


# ---------------------------------------------------------------- the first run
def _run(name, area="a", variant="v", kind="multi_site", configuration="Research Baseline", backend="cpu",
         created="2026-11-27T10:00:00", invalid=None):
    m = {"run_id": name, "kind": kind, "area": {"name": area, "variant": variant}, "backend": {"name": backend},
         "created_utc": created, "classification": {"configuration": configuration, "dataset": "x", "validation": "y"}}
    return results.Run(Path(name), m, {}, invalid)


def test_the_first_run_prefers_the_research_baseline_on_the_cpu_then_the_newest():
    runs = [_run("new-custom", configuration="Custom Experiment", created="2026-11-28"),
            _run("gpu", backend="gpu", created="2026-11-27T12"), _run("old"), _run("newer", created="2026-11-27T11"),
            _run("plan", kind="site_plan", created="2026-11-29"), _run("other", variant="w", created="2026-11-29"),
            _run("bad", created="2026-11-30", invalid="monument")]
    assert ro.first_run(runs, "a", "v").run_id == "newer"
    assert ro.first_run(runs[:1], "a", "v").run_id == "new-custom"
    assert ro.first_run(runs, "a", "none") is None


# ---------------------------------------------------------------- recorded runs of the repository
def _recorded(name):
    found = [p for p in RUNS.glob(f"*/{name}") if (p / "manifest.json").is_file()]
    if not found:
        pytest.skip(f"run {name} is not on this computer")
    return results.load_run(found[0])


@pytest.mark.parametrize("name", [DEMO_RUN, *BY_GENERATION.values()], ids=["demo", *BY_GENERATION])
def test_a_recorded_run_reopened_and_saved_reproduces_its_job_keys(name, tmp_path, monkeypatch):
    run = _recorded(name)
    e, check = ro.from_run(ROOT, run, "Reopened")
    monkeypatch.setenv(xp.ENV, str(tmp_path / "experiments"))
    saved = xp.save(ROOT, e)
    back = xp.load(ROOT, saved.experiment_id)                     # what the Studio opens afterwards
    ctx = xp.context(ROOT, back)
    recorded = [j["key"] for j in run.manifest["jobs"]]
    # these runs were traced before the diffracted-ray correction: their keys are the old engine's (bns.app.reopen)
    old = replace(ctx, engine=before_diffracted_ray_correction(ctx.engine))
    reproduced = [sorted(ro.reproduced_jobs(c, back, run.manifest)) for c in (ctx, old)]
    assert check["exact"] and sorted(recorded) in reproduced
    assert back.origin == {"opened_from_run": run.run_id}


# ---------------------------------------------------------------- radio values of a reopened run (Phase 4 review, m11)
def test_a_script_run_reopens_with_the_radio_values_it_recorded_and_says_where_each_came_from(ctx, exp):
    from bns.analysis import classification as cl

    m = script_manifest(exp, ["way/1"])
    report = exp.system.status_report(["noise_figure_db", "coverage_threshold", "interference_activity"])
    report["noise_figure_db"] = {**report["noise_figure_db"], "value": 7.0}       # the run used another value
    m["radio_parameters"] = {**m["radio_parameters"], **report}
    m["atmosphere"] = {"baseline": {"include_gas": True, "rain_rate_mm_h": 0.0}}
    e, check = ro.from_run(ROOT, run_of(m), "x", context=lambda root, x: ctx)
    base = ws.RadioSettings.baseline(ctx)
    assert e.radio == {**asdict(base), "noise_figure_db": 7.0}
    assert check["radio"]["sources"] == {"coverage_threshold": "recorded", "interference_activity": "recorded",
                                         "noise_figure_db": "recorded", "rain_rate_mm_h": "recorded"}
    assert check["radio"]["differs_from_baseline"] == ["noise_figure_db"] and check["radio"]["from_today"] == []
    # classified by bns: the reopened design departs from today's research baseline (the run keeps its own label)
    c = ws.classify(ctx, xp.stations(e), ws.RadioSettings(**e.radio), [c for c in e.carriers if c["selected"]])
    assert c.configuration == cl.CUSTOM


def test_values_a_run_did_not_record_are_todays_baseline_and_listed_as_such(ctx, exp):
    m = script_manifest(exp, ["way/1"])
    m["radio_parameters"] = exp.system.status_report(["tx_power_dbm"])                # power only
    m["overrides"] = {"coverage_threshold": -5.0}
    e, check = ro.from_run(ROOT, run_of(m), "x", context=lambda root, x: ctx)
    assert e.radio["coverage_threshold"] == -5.0
    assert check["radio"]["sources"]["coverage_threshold"] == "override"
    assert check["radio"]["from_today"] == ["interference_activity", "noise_figure_db", "rain_rate_mm_h"]
    assert check["radio"]["differs_from_baseline"] == ["coverage_threshold"]


def test_a_workspace_run_reopens_with_its_designs_radio_values(ctx):
    a = ws.place(ctx, -40, -40, ws.StationTemplate.baseline(ctx), [])
    radio = {**asdict(ws.RadioSettings.baseline(ctx)), "interference_activity": 0.5}
    design = config(ctx, [a], radio=radio)
    carriers = [c for c in design.carriers if c["selected"]]
    m = {"run_id": "multi_site-ws", "kind": "multi_site", "source": "workspace",
         "area": {"name": "toy", "variant": "osm"},
         "profile": {"name": "standard"}, "backend": {"name": "cpu"}, "overrides": {},          # nothing recorded there
         "experiment": {"id": design.experiment_id, "config": design.to_dict()},
         "scenarios": [{"id": c["id"], "label": c["label"], "frequency_hz": c["frequency_hz"],
                        "bandwidth_hz": c["bandwidth_hz"]} for c in carriers],
         "jobs": [{"scenario": c["id"], "key": sj.job.key()}
                  for c in carriers for sj in ws.jobs(ctx, [a], [c])[c["id"]]]}
    e, check = ro.from_run(ROOT, run_of(m), "x", context=lambda root, x: ctx)
    assert e.radio == radio and set(check["radio"]["sources"].values()) == {"experiment"}
    assert check["radio"]["differs_from_baseline"] == ["interference_activity"]
