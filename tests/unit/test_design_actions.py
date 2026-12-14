"""The workspace's design actions moved out of the legacy page (docs/web-studio/legacy-parity.md, "Logic in UI to move
into bns"): new-station template and "apply to all", rule-roof placement, a dataset change, the resets, "duplicate as
candidate 6G", one station's per-carrier edits and the traced k/n of every station.

Each case is analytical on the toy scene of test_workspace (two roofs and a monument): the expected stations are written
out from the definitions, never taken from the function under test.
"""

from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest
import yaml
from shapely.geometry import box

from bns.analysis import classification as cl
from bns.analysis.radio_system import RadioSystem
from bns.app import carriers as ca
from bns.app import design_actions as da
from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.geospatial.grid import outdoor_mask
from bns.geospatial.heights import Building, HeightRecord
from bns.geospatial.study_area import StudyArea
from bns.propagation import atmosphere as atm
from bns.simulation import experiment as ex
from bns.simulation.cache import PathGainCache
from bns.simulation.setup import SimulationConfig, sector_antennas

ROOT = Path(__file__).resolve().parents[2]


def building(bid, polygon, height, category="observed", tags=None):
    return Building(bid, polygon, dict(tags or {}), HeightRecord(height, category, "manual:test", "measured", bid))


TALL = building("way/1", box(-60, -60, -20, -20), 30.0)                       # meets the site rule
TALL2 = building("way/4", box(40, 30, 80, 70), 28.0)                         # meets it, 110 m away
LOW = building("way/2", box(20, 20, 30, 30), 6.0)                             # too low, too small
MONUMENT = building("way/3", box(40, -60, 60, -40), 25.0, tags={"historic": "monument"})


def _experiment(tmp_path, buildings, profile="standard", quality=None):
    scene = tmp_path / "scene"
    (scene / "meshes").mkdir(parents=True, exist_ok=True)
    (scene / "scene.xml").write_text('<scene version="2.1.0"><bsdf type="itu-radio-material" id="m">'
                                     '<string name="type" value="concrete"/></bsdf></scene>', encoding="utf-8")
    area = StudyArea("toy", "development fixture", False, 33.34, 44.42, (200.0, 200.0), 50.0)
    system = RadioSystem.load(ROOT / "configs" / "radio_system.yaml")
    config = SimulationConfig.load(ROOT / "configs" / "simulation.yaml")
    prof = config.profile(profile)
    grid = area.receiver_grid(prof.cell_size_m, system.require("rx_height_m", mode="development"))
    site_rule = yaml.safe_load((ROOT / "configs" / "site_rule.yaml").read_text(encoding="utf-8"))
    baseline, _ = atm.load_conditions(ROOT / "configs" / "atmosphere.yaml")
    return ex.Experiment(ROOT, area, "osm", "development", prof, system, config, ex.load_scenarios(ROOT), baseline,
                         "test", scene, quality or {}, buildings, grid,
                         outdoor_mask(grid, [b.polygon for b in buildings]),
                         sector_antennas(system, mode="development", polarization=config.polarization),
                         system.require("antenna_height_above_roof_m", mode="development"), site_rule=site_rule,
                         classification=cl.Classification(cl.BASELINE, cl.INCOMPLETE, cl.PENDING))


@pytest.fixture
def exp(tmp_path):
    return _experiment(tmp_path, [TALL, TALL2, LOW, MONUMENT])


@pytest.fixture
def ctx(exp):
    return ws.Context.from_experiment(exp)


def base_template(ctx, **changes):
    return replace(ws.StationTemplate.baseline(ctx), **changes)


def config(ctx, stations=(), carriers=None, **changes) -> xp.Experiment:
    """A stored configuration on the toy scene (what the Studio saves)."""
    values = dict(area="toy", variant="osm", profile="standard", cell_size_m=float(ctx.exp.profile.cell_size_m),
                  rays_per_site=int(ctx.exp.profile.rays_per_site), backend="cpu", rx_height_m=1.5,
                  radio=asdict(ws.RadioSettings.baseline(ctx)),
                  carriers=carriers if carriers is not None else [{**c, "selected": True} for c in ca.presets(ROOT)],
                  stations=[asdict(s) for s in stations], template=asdict(ws.StationTemplate.baseline(ctx)))
    values.update(changes)
    return xp.Experiment.new("toy", **values)


# ---------------------------------------------------------------- the new-station template
def test_the_template_is_the_research_baseline_with_the_experiments_own_values(ctx):
    assert da.template(ctx, {}) == ws.StationTemplate.baseline(ctx)
    assert da.template(ctx, None) == ws.StationTemplate.baseline(ctx)
    t = da.template(ctx, {"tx_power_dbm": 40.0, "mast_height_m": 6.0, "unknown_key": 1})
    assert t == replace(ws.StationTemplate.baseline(ctx), tx_power_dbm=40.0, mast_height_m=6.0)


def test_apply_to_all_sets_the_template_values_and_the_mast_on_each_roof(ctx):
    roof = ws.place(ctx, -40, -40, base_template(ctx), [])
    hyp = ws.place(ctx, 0, 60, base_template(ctx, hypothetical_height_m=25.0), [roof])
    own = replace(ws.place(ctx, 60, 50, base_template(ctx), [roof, hyp]),
                  carriers=(ws.StationCarrier("nr_3500", 40.0, "tr38901", 3, 10.0, 6.0, True),
                            ws.StationCarrier("lte_1800", 41.0, "tr38901", 3, 0.0, 6.0, False)))
    tp = base_template(ctx, tx_power_dbm=44.0, sectors=2, azimuth_deg=30.0, downtilt_deg=8.0, mast_height_m=5.0)
    a, b, c = da.apply_template([roof, hyp, own], tp)
    assert a.antenna_height_m == pytest.approx(TALL.height.height_m + 5.0)          # roof + mast
    assert (a.tx_power_dbm, a.sectors, a.azimuth_deg, a.downtilt_deg) == (44.0, 2, 30.0, 8.0)
    assert a.carriers is None and a.pattern == roof.pattern                         # the pattern is not part of it
    assert b.antenna_height_m == 25.0 and b.mount == ws.HYPOTHETICAL                # height above ground kept
    assert c.antenna_height_m == pytest.approx(TALL2.height.height_m + 5.0)
    assert [(e.carrier_id, e.tx_power_dbm, e.sectors, e.azimuth_deg, e.downtilt_deg, e.enabled) for e in c.carriers] \
        == [("nr_3500", 44.0, 2, 30.0, 8.0, True), ("lte_1800", 44.0, 2, 30.0, 8.0, False)]   # explicit stays explicit


def test_the_antenna_of_a_rooftop_station_stands_on_its_mast(ctx):
    s = ws.place(ctx, -40, -40, base_template(ctx), [])
    assert da.on_mast(s, 7.5).antenna_height_m == pytest.approx(30.0 + 7.5)
    h = ws.place(ctx, 0, 60, base_template(ctx, hypothetical_height_m=12.0), [s])
    assert da.on_mast(h, 7.5) == h


# ---------------------------------------------------------------- rule roofs
def test_rule_roofs_are_the_first_candidates_of_the_site_rule_as_s1_to_sn(ctx):
    candidates = ws.rule_candidates(ctx)
    assert [c.building_id for c in candidates] == ["way/1", "way/4"]                # tallest first, monument excluded
    tp = base_template(ctx, tx_power_dbm=42.0)
    one = da.rule_stations(ctx, tp, 1)
    assert one == [ws.from_candidate(ctx, candidates[0], tp, "S1")]
    every = da.rule_stations(ctx, tp, 10)                                           # no more than the rule gives
    assert [(s.station_id, s.building_id, s.origin, s.tx_power_dbm) for s in every] == \
        [("S1", "way/1", ws.SITE_RULE, 42.0), ("S2", "way/4", ws.SITE_RULE, 42.0)]
    with pytest.raises(ValueError):
        da.rule_stations(ctx, tp, 0)


# ---------------------------------------------------------------- dataset change
def test_a_dataset_change_rebinds_stations_and_reports_the_dropped_ones(ctx, tmp_path):
    a = ws.place(ctx, -40, -40, base_template(ctx), [])
    b = ws.place(ctx, 60, 50, base_template(ctx), [a])
    h = ws.place(ctx, 0, 60, base_template(ctx, hypothetical_height_m=20.0), [a, b])
    e = config(ctx, [a, b, h])
    taller = building("way/1", TALL.polygon, 36.0, "placeholder")
    other = ws.Context.from_experiment(
        _experiment(tmp_path / "v2", [taller, LOW, MONUMENT],
                    quality={"height_model": {"synthetic": {"synthetic_percent": 81.5}}}))
    seen = []

    def context(root, experiment):
        seen.append((experiment.area, experiment.variant))
        return other
    out = da.change_dataset(ROOT, e, "toy", "synthetic", context=context)
    assert seen == [("toy", "synthetic")]
    assert out.dropped == ["S2"] and out.cleared == []                              # way/4 is not in the new dataset
    assert out.experiment.variant == "synthetic" and out.experiment.area == "toy"
    s1, hyp = xp.stations(out.experiment)
    assert s1.building_id == "way/1" and s1.antenna_height_m == pytest.approx(36.0 + a.mast_height_m)
    assert s1.height_category == "placeholder" and hyp == h
    assert da.synthetic_percent(other) == 81.5 and da.synthetic_percent(ctx) is None


def test_another_area_takes_no_station_with_it(ctx):
    a = ws.place(ctx, -40, -40, base_template(ctx), [])
    out = da.change_dataset(ROOT, config(ctx, [a]), "elsewhere", "osm", context=lambda root, e: ctx)
    assert out.cleared == ["S1"] and out.dropped == [] and out.experiment.stations == []
    assert out.experiment.area == "elsewhere"


# ---------------------------------------------------------------- resets
def test_reset_carriers_brings_back_the_presets_and_stations_follow(ctx):
    presets = ca.presets(ROOT)
    custom = {**ca.customize(presets[1], frequency_hz=3.55e9, bandwidth_hz=100e6, scene_dir=ctx.exp.scene_dir),
              "selected": False}
    added = {**ca.add([], presets[2], frequency_hz=8.4e9, bandwidth_hz=200e6, scene_dir=ctx.exp.scene_dir)[0],
             "selected": True}
    carriers = [{**presets[0], "selected": True}, custom, *[{**p, "selected": True} for p in presets[2:]], added]
    s = replace(ws.place(ctx, -40, -40, base_template(ctx), []),
                carriers=(ws.StationCarrier(custom["id"], 40.0, "tr38901", 3, 0.0, 6.0),
                          ws.StationCarrier(added["id"], 40.0, "tr38901", 3, 0.0, 6.0)))
    plain = ws.place(ctx, 60, 50, base_template(ctx), [s])
    rows, (t, p) = da.reset_carriers(ROOT, carriers, [s, plain])
    assert [c["id"] for c in rows] == [c["id"] for c in presets]                     # the five presets, in order
    assert [c["selected"] for c in rows] == [True, False, True, True, True]          # each preset keeps its flag
    assert [e.carrier_id for e in t.carriers] == [presets[1]["id"]]                  # renamed back; the added one gone
    assert p.carriers is None


def test_reset_to_the_research_baseline(ctx):
    presets = ca.presets(ROOT)
    tp = ws.StationTemplate.baseline(ctx)
    roof = replace(ws.place(ctx, -40, -40, base_template(ctx, mast_height_m=9.0), []), tx_power_dbm=30.0, sectors=2,
                   azimuth_deg=45.0, downtilt_deg=2.0, pattern="iso")
    hyp = ws.place(ctx, 0, 60, base_template(ctx, hypothetical_height_m=20.0), [roof])
    custom = ca.customize(presets[1], frequency_hz=3.55e9, bandwidth_hz=100e6, scene_dir=ctx.exp.scene_dir)
    own = replace(ws.place(ctx, 60, 50, base_template(ctx), [roof, hyp]),
                  carriers=(ws.StationCarrier(custom["id"], 30.0, "iso", 1, 20.0, 1.0, True),
                            ws.StationCarrier("lte_1800", 46.0, "tr38901", 3, 0.0, 6.0, False)))
    e = config(ctx, [roof, hyp, own], carriers=[{**presets[0], "selected": False}, {**custom, "selected": True}],
               profile="custom", cell_size_m=5.0, rays_per_site=10**8, backend="gpu", rx_height_m=3.0,
               radio={"coverage_threshold": 3.0, "interference_activity": 0.2, "noise_figure_db": 9.0,
                      "rain_rate_mm_h": 25.0}, template={"tx_power_dbm": 30.0, "allow_hypothetical": False})
    seen = []

    def context(root, experiment):
        seen.append((experiment.profile, experiment.backend, experiment.cell_size_m, experiment.rays_per_site,
                     experiment.rx_height_m))
        return ctx
    out = da.reset_to_baseline(ROOT, e, context=context)
    base = ex.baseline_values(ROOT, "standard")
    assert seen == [("standard", "cpu", base["cell_size_m"], base["rays_per_site"], base["rx_height_m"])]
    assert (out.profile, out.backend, out.rx_height_m) == ("standard", "cpu", base["rx_height_m"])
    assert out.radio == asdict(ws.RadioSettings.baseline(ctx)) and out.template == asdict(tp)
    assert [(c["id"], c["selected"]) for c in out.carriers] == [(c["id"], True) for c in presets]
    a, b, c = xp.stations(out)
    assert (a.tx_power_dbm, a.sectors, a.azimuth_deg, a.downtilt_deg, a.pattern) == \
        (tp.tx_power_dbm, tp.sectors, 0.0, tp.downtilt_deg, tp.pattern)
    assert a.antenna_height_m == pytest.approx(30.0 + tp.mast_height_m)
    assert b.antenna_height_m == 20.0                                                 # hypothetical: height kept
    # a station with its own carriers keeps its own list (never every selected carrier), with baseline values
    assert [(x.carrier_id, x.enabled) for x in c.carriers] == [("nr_3500", True), ("lte_1800", False)]
    assert {(x.tx_power_dbm, x.pattern, x.sectors, x.azimuth_deg, x.downtilt_deg) for x in c.carriers} == \
        {(tp.tx_power_dbm, tp.pattern, tp.sectors, 0.0, tp.downtilt_deg)}
    assert (out.experiment_id, out.name, out.stations[0]["station_id"]) == (e.experiment_id, e.name, "S1")


# ---------------------------------------------------------------- candidate 6G
def test_candidate_6g_is_the_preset_prefix_c6g():
    presets = ca.presets(ROOT)
    assert [c["id"] for c in presets if da.is_candidate_6g(c)] == ["c6g_8000", "c6g_15000"]
    assert da.is_candidate_6g({"id": "c6g_8000.f8400b200", "preset": "c6g_8000"})
    assert not da.is_candidate_6g({"id": "nr_28000", "preset": "nr_28000"})
    assert all(da.is_candidate_6g(c) == (ws.generation(c) == "6g") for c in presets)


def test_duplicate_as_candidate_6g_keeps_the_stations_on_the_two_candidate_presets(ctx):
    plain = ws.place(ctx, -40, -40, base_template(ctx), [])
    own = replace(ws.place(ctx, 60, 50, base_template(ctx), [plain]),
                  carriers=(ws.StationCarrier("lte_1800", 41.0, "tr38901", 3, 15.0, 4.0, True),))
    e = config(ctx, [plain, own])
    copy = da.as_candidate_6g(ROOT, e, "6G copy")
    assert copy.experiment_id != e.experiment_id and copy.name == "6G copy"
    assert copy.origin == {"duplicated_from": e.experiment_id}
    # the two candidates and the 5G mid-band reference (the site-reuse indicator needs nr_3500 on the same stations)
    assert [(c["id"], c["selected"]) for c in copy.carriers] == \
        [(c["id"], c["id"].startswith("c6g") or c["id"] == "nr_3500") for c in ca.presets(ROOT)]
    p, o = xp.stations(copy)
    assert p.carriers is None                                         # every selected carrier
    assert [(x.carrier_id, x.tx_power_dbm, x.azimuth_deg) for x in o.carriers] == \
        [("nr_3500", 41.0, 15.0), ("c6g_8000", 41.0, 15.0), ("c6g_15000", 41.0, 15.0)]   # explicit stays explicit


def test_a_candidate_6g_copy_gives_a_site_reuse_row_and_its_5g_band_does_not_overlap(ctx):
    from bns.app import evidence
    from bns.simulation.network import spectral_overlap

    copy = da.as_candidate_6g(ROOT, config(ctx, [ws.place(ctx, -40, -40, base_template(ctx), [])]), "6G copy")
    chosen = [c for c in copy.carriers if c["selected"]]
    assert any(c["id"] in evidence.MID_BAND_5G for c in chosen)
    assert any(c["id"] in evidence.UPPER_MID_6G for c in chosen)
    five = next(c for c in chosen if c["id"] == "nr_3500")
    for six in (c for c in chosen if da.is_candidate_6g(c)):            # 6G results unchanged by the 5G carrier
        assert spectral_overlap(six["frequency_hz"], six["bandwidth_hz"], five["frequency_hz"],
                                five["bandwidth_hz"]) == 0.0


# ---------------------------------------------------------------- one station's carriers
def test_editing_one_carrier_of_a_station_makes_its_carriers_its_own_as_shown(ctx):
    s = ws.place(ctx, -40, -40, base_template(ctx), [])
    listed, selected = ["lte_1800", "nr_3500", "nr_28000"], ["lte_1800", "nr_3500"]
    out = da.edit_station_carrier(s, listed, selected, "nr_3500", "tx_power_dbm", 40.0)
    assert [(e.carrier_id, e.enabled, e.tx_power_dbm) for e in out.carriers] == \
        [("lte_1800", True, s.tx_power_dbm), ("nr_3500", True, 40.0), ("nr_28000", False, s.tx_power_dbm)]
    out = da.edit_station_carrier(out, listed, selected, "nr_28000", "enabled", True)
    assert [e.enabled for e in out.carriers] == [True, True, True]
    out = da.edit_station_carrier(out, listed, selected, "lte_1800", "azimuth_deg", -30.0)
    assert out.carriers[0].azimuth_deg == 330.0                                     # a compass bearing
    out = da.edit_station_carrier(out, listed, selected, "nr_3500", "pattern", "iso")
    assert (out.carriers[1].pattern, out.carriers[1].sectors) == ("iso", 1)         # one isotropic antenna
    # a carrier of its own list missing so far is added switched off, then edited
    own = da.edit_station_carrier(out, listed + ["c6g_8000"], selected, "c6g_8000", "downtilt_deg", 2.0)
    assert (own.carriers[-1].carrier_id, own.carriers[-1].enabled, own.carriers[-1].downtilt_deg) == \
        ("c6g_8000", False, 2.0)
    with pytest.raises(ValueError):
        da.edit_station_carrier(s, listed, selected, "nr_3500", "x", 1.0)
    with pytest.raises(ValueError):
        da.edit_station_carrier(s, listed, selected, "c6g_15000", "enabled", True)  # not shown for this station


def test_the_inspector_lists_the_selected_carriers_then_the_stations_own(ctx):
    presets = ca.presets(ROOT)
    carriers = [{**presets[0], "selected": True}, {**presets[1], "selected": False}, {**presets[2]}]
    s = ws.place(ctx, -40, -40, base_template(ctx), [])
    assert da.listed_carriers(s, carriers) == (["lte_1800", "c6g_8000"], ["lte_1800", "c6g_8000"])
    own = replace(s, carriers=(ws.StationCarrier("nr_3500", 40.0, "tr38901", 3, 0.0, 6.0),
                               ws.StationCarrier("lte_1800", 40.0, "tr38901", 3, 0.0, 6.0)))
    assert da.listed_carriers(own, carriers) == (["lte_1800", "c6g_8000", "nr_3500"], ["lte_1800", "c6g_8000"])


def test_own_carriers_and_one_set_again(ctx):
    s = ws.place(ctx, -40, -40, base_template(ctx), [])
    own = da.own_carriers(s, ["lte_1800", "nr_3500"], ["nr_3500"])
    assert [(e.carrier_id, e.enabled) for e in own.carriers] == [("lte_1800", False), ("nr_3500", True)]
    assert da.own_carriers(own, ["x"], ["x"]) == own                                # already its own
    edited = replace(own, carriers=(replace(own.carriers[0], tx_power_dbm=30.0),
                                    replace(own.carriers[1], tx_power_dbm=40.0, azimuth_deg=20.0)))
    one = da.one_set(edited)
    assert one.carriers is None and (one.tx_power_dbm, one.azimuth_deg) == (40.0, 20.0)   # its first carrier that is on
    off = replace(own, carriers=tuple(replace(e, enabled=False) for e in own.carriers))
    assert da.one_set(off) == replace(off, carriers=None)
    assert da.one_set(s) == s


# ---------------------------------------------------------------- traced k/n
def test_traced_k_of_n_counts_the_cached_sector_jobs_of_each_station(ctx, tmp_path):
    a = ws.place(ctx, -40, -40, base_template(ctx), [])
    b = replace(ws.place(ctx, 60, 50, base_template(ctx), [a]), enabled=False)       # off: still its own k/n
    c = replace(ws.place(ctx, 0, 60, base_template(ctx, hypothetical_height_m=20.0), [a, b]),
                carriers=(ws.StationCarrier("lte_1800", 46.0, "tr38901", 3, 0.0, 6.0, False),))
    carriers = [{**p, "selected": True} for p in ca.presets(ROOT)[:2]]
    cache = PathGainCache(tmp_path / "cache")
    [first] = [sj for sj in ws.jobs(ctx, [a], carriers[:1])["lte_1800"] if sj.sector == 0]
    staging = tmp_path / "staging"
    staging.mkdir()
    PathGainCache.write_entry(staging, first.job.key(), np.zeros(ctx.exp.grid.shape), {"seconds": 1.0})
    cache.publish(staging, [first.job.key()])
    out = da.traced_per_station(ctx, [a, b, c], carriers, cache)
    assert out == {"lte_1800": {"S1": (1, 3), "S2": (0, 3), "S3": (0, 0)},
                   "nr_3500": {"S1": (0, 3), "S2": (0, 3), "S3": (0, 0)}}


# ---------------------------------------------------------------- texts and figures the Studio shows (Phase 4 review)
def test_limitation_texts_are_the_experiments_items_in_both_languages_without_the_deviations(exp):
    from bns import i18n

    out = da.limitation_texts(exp)
    items = [(k, v) for k, v in ex.limitation_items(exp) if k != "limitations.deviations"]
    assert [x["key"] for x in out] == [k for k, _ in items]
    for x, (key, values) in zip(out, items, strict=True):
        for lang in ("ar", "en"):
            v = dict(values)
            if "role" in v:                                 # the area's role in the reader's language
                v["role"] = i18n.translate(lang, f"common.area_role.{v['role']}")
            assert x[lang] == i18n.translate(lang, key, **v)
    assert any(x["key"] == "limitations.not_study_district" for x in out)     # the toy area is not the district


def test_recorded_deviations_are_worded_in_both_languages_and_kept_whole():
    from bns import i18n

    devs = ["S1 tx_power_dbm = 40", "S2 hypothetical location (not a rooftop site)", "something new"]
    out = da.deviation_texts(devs)
    assert [x["text"] for x in out] == devs
    for x in out:
        assert x["ar"] == i18n.deviation_text(i18n.translator("ar"), x["text"])
        assert x["en"] == i18n.deviation_text(i18n.translator("en"), x["text"])


def test_the_serving_share_is_per_station_over_outdoor_cells():
    serving = np.array([[0, 0, 1], [1, -1, 2]])
    outdoor = np.array([[True, True, True], [True, True, False]])
    # 5 outdoor cells: S1 two, S2 two, none one; S3 serves only an indoor cell
    assert da.serving_share_per_station(serving, outdoor, ["S1", "S2", "S3"]) == {"S1": 0.4, "S2": 0.4}
    assert da.serving_share_per_station(serving, np.zeros_like(outdoor), ["S1"]) == {}


def test_a_placeholder_height_from_a_height_model_is_shown_as_synthetic():
    syn = Building("way/9", box(0, 0, 10, 10), {}, HeightRecord(18.0, "placeholder", "model:synthetic_urban:mid",
                                                                "model", "way/9"))
    plain = Building("way/8", box(0, 0, 10, 10), {}, HeightRecord(9.0, "placeholder", "placeholder", "rule", "way/8"))
    assert da.height_display(syn) == "synthetic"
    assert da.height_display(plain) == "placeholder" and da.height_display(TALL) == "observed"


# ---------------------------------------------------------------- Phase 5: WRC-27 band check (A6), templates (A13)
def test_only_candidate_6g_carriers_outside_the_wrc27_bands_are_warned(ctx):
    from bns.app import spectrum

    presets = {c["id"]: {**c, "selected": True} for c in ca.presets(ROOT)}
    moved = {**ca.customize(presets["c6g_8000"], frequency_hz=8.45e9, bandwidth_hz=200e6, scene_dir=ctx.exp.scene_dir),
             "selected": True}                                        # 8.35-8.55 GHz: beyond 7.75-8.4 GHz
    far_5g = {**ca.customize(presets["nr_28000"], frequency_hz=26e9, bandwidth_hz=400e6, scene_dir=ctx.exp.scene_dir),
              "selected": True}                                       # not a candidate 6G carrier: never checked
    out = da.spectrum_warnings(ROOT, [*presets.values(), moved, far_5g])
    assert [w["carrier"] for w in out] == [moved["id"]]               # both candidate presets lie inside their bands
    w = out[0]
    ref = spectrum.wrc27_check(ROOT, moved["frequency_hz"], moved["bandwidth_hz"])
    assert w["code"] == "carrier_outside_wrc27" and w["severity"] == "warning"
    assert w["values"]["channel_hz"] == ref["channel_hz"] == [8.35e9, 8.55e9]
    assert (w["values"]["nearest"]["low_hz"], w["values"]["nearest"]["high_hz"]) == (7.75e9, 8.4e9)
    assert w["values"]["source"] == "ITU-RES256" and w["values"]["region"] == 1


def test_the_sensitivity_templates_are_the_recorded_rain_cases():
    from bns.propagation import atmosphere as atm

    _, cases = atm.load_conditions(ROOT / "configs" / "atmosphere.yaml")
    out = da.sensitivity_templates(ROOT)
    assert [(t["parameter"], t["value"], t["approved"], t["label"], t["source"]) for t in out] == \
        [("rain_rate_mm_h", c["conditions"].rain_rate_mm_h, c["approved"], c["label"], c["source"]) for c in cases]
    assert len({t["id"] for t in out}) == len(out)
    assert all(t["dimension"] == "rain" and t["recorded_in"] == "configs/atmosphere.yaml" for t in out)


def test_a_sensitivity_experiment_varies_exactly_one_value_and_is_a_sensitivity_analysis(ctx):
    base = config(ctx, [])
    template = next(t for t in da.sensitivity_templates(ROOT) if t["approved"])
    e = da.sensitivity_experiment(base, template)
    changed = {k for k in e.radio if e.radio[k] != base.radio[k]}
    assert changed == {template["parameter"]} and e.radio[template["parameter"]] == template["value"]
    assert (e.stations, e.carriers, e.profile, e.template) == \
        (base.stations, base.carriers, base.profile, base.template)
    assert e.origin == {"template": template["id"]}
    c = ws.classify(ctx, [], ws.RadioSettings(**e.radio), [c for c in e.carriers if c["selected"]])
    assert c.configuration == cl.SENSITIVITY
    assert [d for d in c.deviations if not d.startswith("profile")] == \
        [f"{template['parameter']} = {template['value']}"]
    with pytest.raises(ValueError):
        da.sensitivity_experiment(base, {**template, "parameter": "tx_power_dbm"})   # not a sensitivity dimension


# ---------------------------------------------------------------- Phase 5 review: the open-ground antenna height
def test_the_highest_open_ground_antenna_is_the_scenes_vertical_extent(ctx, tmp_path):
    # the radio system defines no range for an antenna above open ground (only the mast above a roof): the bound is the
    # scene's vertical extent, its tallest building (the toy scene: way/1, 30 m)
    assert da.hypothetical_height_limit(ctx) == 30.0
    empty = ws.Context.from_experiment(_experiment(tmp_path / "empty", []))
    assert da.hypothetical_height_limit(empty) is None                    # no building: no extent to bound by
