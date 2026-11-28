"""The legacy import: round trip of experiments, idempotence, conflicts, immutable runs, reports, untouched files."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
from pathlib import Path

import migration_tree as mt
import numpy as np
import pytest
import yaml
from sqlalchemy import func, select, text

from bns.app import results
from bns.runtime import PROJECT_ROOT
from bns.simulation.cache import scene_fingerprint
from bns_studio.api import runs as runs_api
from bns_studio.database import Database, integrity, upgrade
from bns_studio.database import models as m
from bns_studio.migration.importer import experiment_dict, import_run, metric_unit, parse_registry, run_import
from bns_studio.migration.report import list_reports, read_report


@pytest.fixture
def tree(tmp_path):
    return mt.build(tmp_path)


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "studio" / "bns.sqlite")
    upgrade(d)
    yield d
    d.dispose()


def _import(tree, db, **kw):
    return run_import(tree, db, db.path.parent / "migrations", **kw)


def _experiment_files(tree):
    folder = tree / "outputs" / "experiments"
    return [*folder.glob("*.json"), *(folder / ".deleted").glob("*.json")]


def _counts(db) -> dict[str, int]:
    with db.session() as s:
        return {t: s.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar()
                for t in ("projects", "study_areas", "osm_snapshots", "scene_builds", "buildings", "buildings_rtree",
                          "building_height_history", "technologies", "radio_profiles", "experiments",
                          "experiment_technologies", "stations", "station_carriers", "runs", "result_grids",
                          "result_metrics", "result_distributions", "planning_results", "validation_results",
                          "pathgain_cache", "roadmap_stages", "references", "parameter_sources")}


def test_every_experiment_round_trips_and_a_second_import_changes_nothing(tree, db):
    # an explicit empty carrier list (the station transmits on no carrier) must stay explicit
    src = json.loads((tree / "outputs" / "experiments" / f"{mt.MIXED}.json").read_text(encoding="utf-8"))
    silent = {**src, "experiment_id": "exp-test-explicit-empty", "name": "explicit empty carriers"}
    silent["stations"] = [{**src["stations"][0], "carriers": []}, *src["stations"][1:]]
    (tree / "outputs" / "experiments" / "exp-test-explicit-empty.json").write_text(
        json.dumps(silent, indent=1, ensure_ascii=False), encoding="utf-8")
    before = mt.hashes(tree)

    first = _import(tree, db)
    assert first.state == "completed" and not first.errors, first.errors
    assert first.imported["experiment"] == 5 and first.imported["project"] == 2      # study district, v2 (a run)
    with db.session() as s:
        for path in _experiment_files(tree):
            legacy = json.loads(path.read_text(encoding="utf-8"))
            assert experiment_dict(s, legacy["experiment_id"]) == legacy, path.name
        deleted = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == mt.DELETED))
        assert deleted.deleted and deleted.source_path.endswith(f".deleted/{mt.DELETED_NAME}")
        # the core's carrier semantics: null -> all, a list -> explicit (in order), an empty list -> explicit, none
        modes = {(e.legacy_id, st.station_key): (st.carriers_mode, [c.carrier_key for c in st.carriers])
                 for e in s.scalars(select(m.Experiment)) for st in e.stations}
        for st in src["stations"]:
            assert modes[(mt.MIXED, st["station_id"])] == ("explicit", [c["carrier_id"] for c in st["carriers"]])
        assert modes[("exp-test-explicit-empty", src["stations"][0]["station_id"])] == ("explicit", [])
        assert modes[(mt.DEMO, "S1")] == ("all", [])
        assert "carriers" not in experiment_dict(s, mt.DEMO)["stations"][0]      # the file has no such key
        custom = s.scalar(select(m.ExperimentTechnology).where(
            m.ExperimentTechnology.carrier_key == "nr_3500.f3550b100"))
        assert custom.custom and custom.technology_id == s.scalar(
            select(m.Technology.id).where(m.Technology.key == "nr_3500"))
    counts = _counts(db)

    second = _import(tree, db)
    assert second.state == "completed"
    assert dict(second.imported) == {} and dict(second.updated) == {}          # zero inserts
    for entity in ("project", "study_area", "experiment", "run", "scene_build", "osm_snapshot", "pathgain_cache",
                   "technology", "validation_folder"):
        assert second.skipped[entity] == first.imported[entity], entity
    # only the metadata without its array stays unsupported (reported again: it was never imported)
    orphan = mt.orphan_metadata(tree).relative_to(tree).as_posix()
    assert [u["path"] for u in first.unsupported] == [u["path"] for u in second.unsupported] == [orphan]
    assert not second.conflicts and not second.errors
    assert _counts(db) == counts
    assert mt.hashes(tree) == before                                            # no legacy file was touched
    assert integrity(db)["integrity"] == ["ok"] and integrity(db)["foreign_key_violations"] == []


def test_a_changed_experiment_is_imported_again_unless_the_studio_edited_it(tree, db):
    _import(tree, db)
    path = tree / "outputs" / "experiments" / f"{mt.VARIANT_EXP}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["name"], data["modified_utc"] = "renamed in the legacy application", "2026-11-28T10:00:00+00:00"
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    with db.session() as s:
        rev = s.scalar(select(m.Experiment.revision).where(m.Experiment.legacy_id == mt.VARIANT_EXP))

    again = _import(tree, db)
    assert again.updated["experiment"] == 1 and not again.conflicts
    with db.session() as s:
        assert experiment_dict(s, mt.VARIANT_EXP) == data
        row = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == mt.VARIANT_EXP))
        assert row.revision > rev and row.name == data["name"]
        row.name = "edited in the studio"                                       # a user edit (revision +1)

    data["notes"] = "changed again in the legacy file"
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    third = _import(tree, db)
    assert [c["entity"] for c in third.conflicts] == ["experiment"] and "experiment" not in third.updated
    with db.session() as s:
        assert s.scalar(select(m.Experiment.name).where(m.Experiment.legacy_id == mt.VARIANT_EXP)) == \
            "edited in the studio"
        assert s.scalar(select(m.ImportRecord.status).where(m.ImportRecord.migration_id == third.migration_id,
                                                            m.ImportRecord.path.like(f"%{mt.VARIANT_EXP}.json"))) \
            == "conflict"


def test_an_edit_of_a_station_alone_also_protects_the_database_copy(tree, db):
    _import(tree, db)
    with db.session() as s:
        e = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == mt.MIXED))
        e.stations[0].carriers[0].tx_power_dbm = 40.0                           # the experiment row is unchanged
    path = tree / "outputs" / "experiments" / f"{mt.MIXED}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["notes"] = "changed in the legacy file"
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    report = _import(tree, db)
    assert [c["entity"] for c in report.conflicts] == ["experiment"]
    with db.session() as s:
        e = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == mt.MIXED))
        assert e.stations[0].carriers[0].tx_power_dbm == 40.0 and e.notes != data["notes"]


def test_runs_are_immutable_a_changed_run_file_is_reported_not_merged(tree, db):
    _import(tree, db)
    summary = tree / mt.DEV / mt.MIXED_RUN / "summary.json"
    with db.session() as s:
        row = s.scalar(select(m.Run).where(m.Run.run_key == mt.MIXED_RUN))
        recorded = (row.manifest_sha256, row.summary_sha256, row.arrays_sha256)
        grids = s.scalar(select(func.count()).select_from(m.ResultGrid).where(m.ResultGrid.run_id == row.id))
    summary.write_bytes(summary.read_bytes() + b"\n")
    report = _import(tree, db)
    assert any(c["entity"] == "run" and mt.MIXED_RUN in c["message"] for c in report.conflicts)
    with db.session() as s:
        row = s.scalar(select(m.Run).where(m.Run.run_key == mt.MIXED_RUN))
        assert (row.manifest_sha256, row.summary_sha256, row.arrays_sha256) == recorded
        assert s.scalar(select(func.count()).select_from(m.ResultGrid).where(m.ResultGrid.run_id == row.id)) == grids


def test_runs_keep_their_manifest_classification_and_result_index(tree, db):
    _import(tree, db)
    folder = tree / mt.DEV / mt.MIXED_RUN
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    run = results.Run(folder, manifest, json.loads((folder / "summary.json").read_text(encoding="utf-8")))
    with np.load(io.BytesIO((folder / "network.npz").read_bytes())) as z:
        arrays = {k: z[k] for k in z.files}
    with db.session() as s:
        row = s.scalar(select(m.Run).where(m.Run.run_key == mt.MIXED_RUN))
        assert row.manifest == manifest and row.manifest_generation == "workspace-mixed"
        assert row.classification == run.classification.as_dict()
        assert row.classification_result == run.classification.result
        assert row.manifest_sha256 == hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
        exp = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == mt.VARIANT_EXP))
        assert row.experiment_id == exp.id and row.project_id == exp.project_id
        grids = {(g.carrier_key, g.layer): g
                 for g in s.scalars(select(m.ResultGrid).where(m.ResultGrid.run_id == row.id))}
        assert len(grids) == sum(1 for a in arrays.values() if a.ndim == 2)
        g = grids[("nr_3500.f3550b100", "sinr_db")]                   # a carrier id with a dot: split as the API does
        assert g.array_key == "nr_3500.f3550b100_sinr_db" and ("nr_3500", "f3550b100_sinr_db") not in grids
        assert g.sha256 == hashlib.sha256(np.ascontiguousarray(arrays[g.array_key]).tobytes()).hexdigest()
        assert (g.ny, g.nx, g.unit) == (*arrays[g.array_key].shape, "dB") and ("generation_5g", "sinr_db") in grids
        assert grids[("", "outdoor")].source_dtype == "bool"
        d = s.scalar(select(m.ResultDistribution).where(m.ResultDistribution.run_id == row.id,
                                                        m.ResultDistribution.carrier_key == "lte_1800",
                                                        m.ResultDistribution.metric == "sinr_db"))
        api = runs_api.distribution(mt.MIXED_RUN, "lte_1800", "sinr_db", arrays["outdoor"], arrays["lte_1800_sinr_db"])
        assert d.points["x"] == api.x and d.points["f"] == api.f and d.method == api.method
        net = run.scenario_summary("nr_3500")
        metrics = {r.key: (r.value, r.unit) for r in s.scalars(select(m.ResultMetric).where(
            m.ResultMetric.run_id == row.id, m.ResultMetric.carrier_key == "nr_3500"))}
        assert metrics["sinr_db_p5"] == (net["sinr_db_p5"], "dB") and metrics["rate_p5_bps"][1] == "bit/s"
        assert s.scalar(select(m.ResultMetric.value).where(m.ResultMetric.run_id == row.id,
                                                           m.ResultMetric.carrier_key == "generation_6g",
                                                           m.ResultMetric.key == "coverage_fraction")) == \
            run.summary["generations"]["6g"]["coverage_fraction"]

        plan = s.scalar(select(m.Run).where(m.Run.run_key == mt.PLAN_RUN))
        psum = json.loads((tree / mt.DEV / mt.PLAN_RUN / "summary.json").read_text(encoding="utf-8"))["results"]
        for p in s.scalars(select(m.PlanningResult).where(m.PlanningResult.run_id == plan.id)):
            r = psum[p.carrier_key]
            assert (p.selected, p.curve, p.target, p.stopped_because) == \
                (r["selected"], r["coverage_after"], r["target"], r["stopped_because"])
        bad = s.scalar(select(m.Run).where(m.Run.run_key == mt.INVALID_RUN))
        assert bad.status == "invalid" and "monument" in bad.invalid_reason.lower()
        assert bad.manifest_generation == "pre-classification" and bad.project_id is not None
        placement = s.scalar(select(m.Run).where(m.Run.run_key == mt.PLACEMENT_RUN))
        assert placement.backend == "cpu" and placement.project_id is None and placement.arrays_sha256 is None


def test_incomplete_runs_and_missing_artifacts_are_reported_never_reconstructed(tree, db):
    report = _import(tree, db)
    missing = {a["path"]: a for a in report.missing_artifacts}
    incomplete = (mt.DEV / mt.INCOMPLETE).as_posix()
    assert missing[incomplete]["files_present"] == ["cells_lte_1800.csv"]
    orphan = mt.orphan_metadata(tree)
    assert orphan.with_suffix(".npz").relative_to(tree).as_posix() in missing
    assert any(u["path"] == orphan.relative_to(tree).as_posix() for u in report.unsupported)
    with db.session() as s:
        assert s.scalar(select(m.Run).where(m.Run.run_key == mt.INCOMPLETE)) is None
        assert s.get(m.PathgainCacheEntry, orphan.stem) is None
        assert s.scalar(select(func.count()).select_from(m.PathgainCacheEntry)) == 3


def test_scenes_buildings_and_their_height_records_as_recorded(tree, db):
    _import(tree, db)
    folder = tree / "data" / "scenes" / mt.AREA / mt.VARIANT
    features = json.loads((folder / "buildings.geojson").read_text(encoding="utf-8"))["features"]
    with db.session() as s:
        sb = s.scalar(select(m.SceneBuild).where(m.SceneBuild.variant == mt.VARIANT))
        assert sb.scene_fingerprint == scene_fingerprint(folder) and sb.building_count == len(features)
        assert sb.osm_snapshot_id == s.scalar(select(m.OsmSnapshot.id).where(
            m.OsmSnapshot.name == "tahrir_bab_al_sharqi_v2"))
        assert sb.quality_report is not None
        assert s.scalar(select(func.count()).select_from(m.Building)) == len(features)
        assert s.execute(text("SELECT COUNT(*) FROM buildings_rtree")).scalar() == len(features)
        f = features[0]["properties"]
        b = s.scalar(select(m.Building).where(m.Building.building_key == f["building_id"]))
        assert b.display_category == "synthetic" and b.height_category == "placeholder"       # never an observation
        h = s.scalar(select(m.BuildingHeightHistory).where(m.BuildingHeightHistory.building_id == b.id))
        assert (h.origin, h.height_m, h.category, h.source, h.method, h.reference, h.alternatives, h.warnings) == \
            ("import", f["height_m"], f["height_category"], f["height_source"], f["height_method"],
             f["height_reference"], f["height_alternatives"], f["height_warnings"])
        assert (h.original_height_tag, h.original_levels_tag, h.height_conflict) == \
            (f["original_height_tag"], f["original_levels_tag"], f["height_conflict"])
        assert b.structure_tags == f["structure_tags"] and b.piece == 0
        tagged = [x["properties"] for x in features if x["properties"]["original_height_tag"] is not None]
        if tagged:                                          # the untouched OSM tag, never the derived height
            t = tagged[0]
            row = s.scalar(select(m.BuildingHeightHistory).join(m.Building).where(
                m.Building.building_key == t["building_id"]))
            assert row.original_height_tag == t["original_height_tag"]
        kinds = dict(s.execute(select(m.Building.building_key, m.Building.excluded_kind)
                               .where(m.Building.excluded_kind.is_not(None))).all())
        assert sorted(kinds.values()) == ["artwork", "monument"]
        snap = s.scalar(select(m.OsmSnapshot))
        meta = json.loads((tree / "data/raw/osm/tahrir_bab_al_sharqi_v2.meta.json").read_text(encoding="utf-8"))
        assert snap.sha256 == meta["sha256"] and "ODbL" in snap.license_note and snap.query == meta["query"]


def test_a_run_a_job_wrote_is_imported_once_and_the_full_import_skips_it(tree, db):
    folder = tree / mt.DEV / mt.MIXED_RUN
    assert import_run(db, tree, tree / mt.DEV / mt.INCOMPLETE) is None              # no manifest: nothing
    first = import_run(db, tree, folder)
    assert first and import_run(db, tree, folder) == first                          # twice: one row
    with db.session() as s:
        assert s.scalar(select(func.count()).select_from(m.Run)) == 1
        row = s.get(m.Run, first)
        assert row.project_id is None and row.experiment_id is None                 # nothing to link to yet
        assert s.scalar(select(func.count()).select_from(m.ResultGrid).where(m.ResultGrid.run_id == first)) > 0
        assert s.execute(text("SELECT topic, type, entity_id FROM events")).all() == [("run", "run.imported", first)]
    report = _import(tree, db)
    assert report.skipped["run"] == 1 and report.updated["run_link"] == 2 and not report.conflicts
    with db.session() as s:
        row = s.get(m.Run, first)
        exp = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == mt.VARIANT_EXP))
        assert (row.experiment_id, row.project_id) == (exp.id, exp.project_id)
        assert s.scalar(select(func.count()).select_from(m.Run).where(m.Run.run_key == mt.MIXED_RUN)) == 1
    assert import_run(db, tree, folder) == first


def test_footprints_sharing_a_building_id_are_stored_as_pieces(tree, db):
    """Scenes built before the '#p' suffixes record the two pieces of way/929937600 under one id: both are stored,
    numbered in file order, nothing is left out."""
    rel = Path("data") / "scenes" / "tahrir_bab_al_sharqi_v2" / "osm+3d_globfp"
    if not (PROJECT_ROOT / rel / "scene.xml").exists():
        pytest.skip("the older scene is not on this computer")
    shutil.copytree(PROJECT_ROOT / rel, tree / rel, ignore=shutil.ignore_patterns("*.png"))
    features = json.loads((tree / rel / "buildings.geojson").read_text(encoding="utf-8"))["features"]
    shared = [f["properties"] for f in features if f["properties"]["building_id"] == "way/929937600"]
    if len(shared) < 2:
        pytest.skip("this computer's scene has no shared building id")
    report = _import(tree, db)
    assert not [u for u in report.unsupported if u["entity"] == "building"]
    with db.session() as s:
        sb = s.scalar(select(m.SceneBuild).where(m.SceneBuild.variant == "osm+3d_globfp"))
        assert s.scalar(select(func.count()).select_from(m.Building).where(m.Building.scene_build_id == sb.id)) \
            == sb.building_count == len(features)
        pieces = s.execute(select(m.Building.piece, m.Building.footprint_area_m2).where(
            m.Building.scene_build_id == sb.id, m.Building.building_key == "way/929937600")
            .order_by(m.Building.piece)).all()
        assert [(p, a) for p, a in pieces] == [(i, f["footprint_area_m2"]) for i, f in enumerate(shared)]


def test_roadmap_purpose_and_registry_licences_are_kept(tree, db):
    _import(tree, db)
    roadmap = yaml.safe_load((tree / "configs" / "roadmap.yaml").read_text(encoding="utf-8"))["stages"]
    registry, _ = parse_registry((tree / "docs" / "references.md").read_text(encoding="utf-8"))
    with db.session() as s:
        assert [r.purpose for r in s.scalars(select(m.RoadmapStage).order_by(m.RoadmapStage.ordinal))] == \
            [str(st["purpose"]) for st in roadmap]
        licences = dict(s.execute(select(m.Reference.key, m.Reference.licence)).all())
    assert {r["key"]: r["licence"] for r in registry} == licences
    assert licences["OSM"] == "ODbL 1.0"


def test_reports_record_every_file_with_its_checksum(tree, db):
    report = _import(tree, db)
    folder = db.path.parent / "migrations"
    data = read_report(folder, report.migration_id)
    assert data["state"] == "completed" and (folder / f"{report.migration_id}.md").is_file()
    sums = {c["path"]: c["sha256"] for c in data["checksums"]}
    for rel in (f"outputs/experiments/{mt.MIXED}.json", f"{mt.DEV.as_posix()}/{mt.MIXED_RUN}/network.npz",
                f"data/scenes/{mt.AREA}/{mt.VARIANT}/buildings.geojson", "configs/roadmap.yaml"):
        assert sums[rel] == hashlib.sha256((tree / rel).read_bytes()).hexdigest(), rel
    assert data["rows"]["experiments"] == 4 and data["timings"]["scenes"] >= 0
    later = _import(tree, db)
    assert [r["migration_id"] for r in list_reports(folder)] == [later.migration_id, report.migration_id]
    with db.session() as s:
        events = s.execute(text("SELECT topic, type, entity_id FROM events ORDER BY seq")).all()
    assert events == [("migration", "completed", report.migration_id), ("migration", "completed", later.migration_id)]


def test_a_dry_run_keeps_nothing_but_its_report(tree, tmp_path):
    db = Database(tmp_path / "dry" / "bns.sqlite")
    try:
        report = run_import(tree, db, tmp_path / "dry" / "migrations", dry_run=True)
    finally:
        db.dispose()
    assert report.dry_run and report.state == "completed" and report.imported["experiment"] == 4
    assert not (tmp_path / "dry" / "bns.sqlite").exists()
    assert read_report(tmp_path / "dry" / "migrations", report.migration_id)["dry_run"] is True


def test_the_cache_index_and_the_configuration_mirrors(tree, db):
    _import(tree, db)
    with db.session() as s:
        for e in s.scalars(select(m.PathgainCacheEntry)):
            meta = json.loads((tree / e.path).with_suffix(".json").read_text(encoding="utf-8"))
            assert (e.npz_sha256, e.frequency_hz, e.rays_per_site, e.engine_variant, e.seconds) == \
                (meta["npz_sha256"], meta["job"]["frequency_hz"], meta["job"]["rays_per_site"],
                 meta["job"]["engine"]["variant"], meta["seconds"])
            assert e.scene_fingerprint == meta["job"]["scene_fingerprint"]
        assert [r.stage for r in s.scalars(select(m.RoadmapStage).order_by(m.RoadmapStage.ordinal))] == \
            ["preparation", "spectrum", "trials", "commercial"]
        registry, problems = parse_registry((tree / "docs" / "references.md").read_text(encoding="utf-8"))
        assert not problems and s.scalar(select(func.count()).select_from(m.Reference)) == len(registry)
        assert s.scalar(select(m.Reference.url).where(m.Reference.key == "ITU-M2410")).startswith("https://www.itu.int/")
        assert s.scalar(select(func.count()).select_from(m.ParameterSource).where(
            m.ParameterSource.entity == "radio_system", m.ParameterSource.field == "tx_power_dbm")) == 4
        assert s.scalar(select(func.count()).select_from(m.ValidationResult)) > 0
        uma = s.scalar(select(m.ValidationResult).where(m.ValidationResult.model == "UMa",
                                                        m.ValidationResult.carrier_key == "lte_1800",
                                                        m.ValidationResult.los_state == "LOS"))
        summary = json.loads((tree / "outputs/validation" / mt.VALIDATION / "summary.json").read_text(encoding="utf-8"))
        st = summary["UMa"]["bands"]["lte_1800"]["LOS"]
        assert (uma.rmse_db, uma.mean_error_db, uma.n_points) == (st["rmse_db"], st["mean_db"], st["n"])
        sa = s.scalar(select(m.StudyArea).where(m.StudyArea.name == mt.AREA))
        assert sa.primary_variant == mt.VARIANT and sa.area_m2 == 1e6 and sa.local_crs.startswith("+proj=tmerc")
        ring = sa.geometry_geojson["coordinates"][0]
        assert len(ring) == 65 and ring[0] == ring[-1] and abs(ring[0][0] - 44.4085) < 0.01


def test_metric_units_follow_the_cores_naming():
    assert [metric_unit(k) for k in ("rate_3gpp_p5_bps", "rx_power_dbm_median", "sinr_db_p5", "coverage_fraction",
                                     "interference_over_noise_db_median", "outdoor_cells", "coverage_threshold",
                                     "rate_note")] == ["bit/s", "dBm", "dB", "fraction", "dB", "cells", "dB", ""]


def test_completed_jobs_are_linked_to_their_imported_run(tmp_path):
    """A job that recorded its output run (adopted legacy runs) gets the imported run linked by the full import."""
    from bns_studio.database import Database, upgrade
    from bns_studio.database.models import Job, Run
    from bns_studio.migration.importer import Importer
    from bns_studio.migration.report import Report

    db = Database(tmp_path / "bns.sqlite")
    upgrade(db)
    with db.session() as s:
        s.add(Run(run_key="multi_site-x", kind="multi_site", source="workspace", manifest_generation="workspace",
                  mode_folder="development", path="outputs/runs/development/multi_site-x", manifest={},
                  manifest_sha256="0" * 64))
        s.add(Job(kind="workspace_run", state="completed", request={}, input_hash="h", output_run_key="multi_site-x"))
        s.add(Job(kind="workspace_run", state="completed", request={}, input_hash="h2", output_run_key="gone"))
    imp = Importer.__new__(Importer)
    imp.db, imp.r = db, Report(migration_id="t", root=str(tmp_path), database=str(db.path), dry_run=False)
    imp.job_links()
    with db.session() as s:
        runs = {r.run_key: r.id for r in s.query(Run)}
        linked = {j.output_run_key: j.run_id for j in s.query(Job)}
    assert linked == {"multi_site-x": runs["multi_site-x"], "gone": None}
    from bns_studio.database.models import Event, JobEvent
    with db.session() as s:
        job = s.query(Job).filter(Job.output_run_key == "multi_site-x").one()
        assert job.revision == 2                                  # an ORM change: the revision follows
        events = [(e.topic, e.type, e.entity_id) for e in s.query(Event)]
        assert events == [("job", "job.run_linked", job.id)]       # the jobs list refetches through the stream
        assert [e.type for e in s.query(JobEvent).filter(JobEvent.job_id == job.id)] == ["run_linked"]
    imp.job_links()                                               # idempotent: nothing more to link
    with db.session() as s:
        assert s.query(Event).count() == 1
    db.dispose()


def test_the_experiment_round_trip_compares_types_not_only_values():
    """100 == 100.0 and True == 1 in Python: the import check compares JSON, so a database copy that changed a
    number's type would be refused."""
    from bns_studio.migration.importer import same_json
    assert same_json({"a": 1, "b": [1.5, "x"]}, {"b": [1.5, "x"], "a": 1})
    assert not same_json({"cell_size_m": 25}, {"cell_size_m": 25.0})
    assert not same_json({"enabled": True}, {"enabled": 1})
    assert not same_json({"carriers": None}, {})
