"""Task 03: migrating a legacy installation into a workspace folder (bns_studio.migration.workspace).

Every test works on a temporary legacy installation built from copies of representative files (one scene,
run folders, a validation folder, the committed demonstration experiment, path-gain cache entries, OSM
snapshots), with its database made by the real legacy import, plus a study area created in the studio with its
own snapshot and an observation file. The owner's installation is never touched.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import migration_tree as mt
import pinned
import pytest
import yaml

from bns import storage
from bns.runtime import PROJECT_ROOT
from bns_studio.database import Database, upgrade
from bns_studio.migration import workspace as wm
from bns_studio.migration.importer import run_import

USER_AREA = "karrada_user"


REAL = PROJECT_ROOT


def _copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.png", "*.csv", "figures", "report-*.html"))
    else:
        shutil.copy2(src, dst)


def build_installation(base: Path) -> Path:
    """Copies of representative legacy files (independent of which experiments the owner keeps): the committed
    research configuration and snapshot, one scene, two run folders with manifests, one validation folder,
    the committed demonstration experiment and three path-gain cache entries."""
    scene = REAL / "data" / "scenes" / "tahrir_bab_al_sharqi_v2" / "osm"
    runs = sorted(p for p in (REAL / "outputs" / "runs" / "development").glob("multi_site-*")
                  if (p / "manifest.json").is_file())[:2]
    validation = sorted(p for p in (REAL / "outputs" / "validation").glob("*") if (p / "manifest.json").is_file())[:1]
    cache = [m for m in sorted((REAL / "data" / "cache" / "pathgain").glob("*/*.json"))
             if m.with_suffix(".npz").is_file()][:3]
    if not scene.is_dir() or len(runs) < 2 or not validation or len(cache) < 3:
        pytest.skip("representative legacy data (scene, runs, validation, cache) not on this computer")
    root = base / "installation"
    for path in (REAL / "configs").glob("*.yaml"):
        _copy(path, root / "configs" / path.name)
    for name in ("tahrir_bab_al_sharqi_v2.json", "tahrir_bab_al_sharqi_v2.meta.json"):
        _copy(REAL / "data" / "raw" / "osm" / name, root / "data" / "raw" / "osm" / name)
    _copy(scene, root / "data" / "scenes" / "tahrir_bab_al_sharqi_v2" / "osm")
    for run in runs:
        _copy(run, root / "outputs" / "runs" / "development" / run.name)
    _copy(validation[0], root / "outputs" / "validation" / validation[0].name)
    _copy(pinned.demo_file(), root / "outputs" / "experiments" / pinned.demo_file().name)
    for meta in cache:
        for f in (meta, meta.with_suffix(".npz")):
            _copy(f, root / f.relative_to(REAL))
    return root


@pytest.fixture(scope="module")
def legacy(tmp_path_factory) -> Path:
    """A legacy installation with a database (built once; tests copy it)."""
    root = build_installation(tmp_path_factory.mktemp("legacy"))
    cfg = root / "configs" / "study_area.yaml"
    entries = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    entries["areas"][USER_AREA] = {"role": "provisional study area", "approved": False, "origin": "studio",
                                   "center": {"lat": 33.31, "lon": 44.42}, "receiver_area_m": [400, 400],
                                   "margin_m": 100, "description": "Created in the studio on 2026-11-29",
                                   "snapshot": USER_AREA}
    cfg.write_text(yaml.safe_dump(entries, allow_unicode=True, sort_keys=False), encoding="utf-8")
    osm = root / "data" / "raw" / "osm"
    (osm / f"{USER_AREA}.json").write_text('{"elements": []}', encoding="utf-8")
    (osm / f"{USER_AREA}.meta.json").write_text('{"source": {"kind": "file"}}', encoding="utf-8")
    obs = root / "data" / "raw" / "heights" / USER_AREA
    obs.mkdir(parents=True)
    (obs / "studio-20261129T000000Z.csv").write_text("building_id,height_m\nway/1,12\n", encoding="utf-8")
    (root / "outputs" / "studio" / "areas").mkdir(parents=True)
    (root / "outputs" / "studio" / "areas" / f"{USER_AREA}.json").write_text("{}", encoding="utf-8")
    (root / "outputs" / "runs" / "development" / "incomplete-run").mkdir(parents=True)
    (root / "outputs" / "runs" / "development" / "incomplete-run" / "log.txt").write_text("x", encoding="utf-8")
    (root / "outputs" / "roadmap").mkdir(parents=True)
    (root / "outputs" / "roadmap" / "student_recommendations.json").write_text("{}", encoding="utf-8")
    db = Database(root / "outputs" / "studio" / "bns.sqlite")
    upgrade(db)
    report = run_import(root, db, root / "outputs" / "studio" / "migrations")
    assert report.state == "completed", report.errors
    db.dispose()
    return root


@pytest.fixture
def source(legacy, tmp_path) -> Path:
    root = tmp_path / "installation"
    shutil.copytree(legacy, root)
    return root


@pytest.fixture
def target(tmp_path) -> Path:
    return tmp_path / "مساحة العمل" / "BNS workspace"           # Arabic and spaces


def studio_areas(root: Path) -> list[str]:
    """The study areas created in the studio in an installation's configuration (the copied configuration may hold
    more than the fixture's own: whatever the owner created in the studio)."""
    from bns.geospatial.study_area import created_in_studio

    areas = yaml.safe_load((root / "configs" / "study_area.yaml").read_text(encoding="utf-8"))["areas"]
    return sorted(n for n, e in areas.items() if created_in_studio(e, n, root))


def _rows(db: Path, sql: str) -> list:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


# ------------------------------------------------------------------ dry run
def test_the_plan_reads_only_and_lists_what_would_be_copied(source, target):
    before = mt.hashes(source)
    plan, src, tgt = wm.discover(source, target)
    assert mt.hashes(source) == before and not target.exists()           # read-only on both sides
    kinds = plan.summary()
    for kind in ("scenes", "runs", "experiments", "validation", "cache", "raw", "study_areas"):
        assert kinds[kind]["copy"] > 0, kind
    assert not plan.conflicts
    raw = sorted(i.source for i in plan.items if i.kind == "raw")
    assert raw == [f"data/raw/heights/{USER_AREA}/studio-20261129T000000Z.csv", f"data/raw/osm/{USER_AREA}.json",
                   f"data/raw/osm/{USER_AREA}.meta.json"]                # research snapshots stay in place
    assert not any(i.source.startswith("outputs/studio/bns.sqlite") for i in plan.items)
    assert plan.user_areas["names"] == studio_areas(source) and USER_AREA in plan.user_areas["names"]
    assert plan.database["integrity"] == "ok" and "verbatim" in plan.database["recorded_paths"]
    assert any("incomplete-run" in w for w in plan.warnings)
    assert {"item": "outputs/roadmap", "reason": plan.left_in_place[-1]["reason"]} in plan.left_in_place
    text = wm.markdown(plan)
    assert "Rollback" in text and "| scenes |" in text


def test_the_plan_command_line_writes_only_the_requested_report(source, target, tmp_path, capsys):
    report = tmp_path / "plan.json"
    assert wm.main(["plan", "--source", str(source), "--target", str(target), "--report", str(report)]) == 0
    assert json.loads(report.read_text(encoding="utf-8"))["summary"]["runs"]["copy"] > 0
    assert report.with_suffix(".md").is_file() and not target.exists()
    assert "Workspace migration plan" in capsys.readouterr().out


def test_migrate_needs_explicit_confirmation(source, target):
    with pytest.raises(wm.MigrationError, match="--confirm"):
        wm.migrate(source, target, confirm=False)
    assert not target.exists()
    assert wm.main(["migrate", "--source", str(source), "--target", str(target)]) == 2


# ------------------------------------------------------------------ the migration
def test_a_migration_copies_everything_and_verifies(source, target):
    before = mt.hashes(source)
    report = wm.migrate(source, target, confirm=True)
    assert report["ok"], report["problems"]
    after = mt.hashes(source)
    # the source is only read (the import lock file is the one file the OS lock may create beside the database)
    assert {k: v for k, v in after.items() if not k.endswith(".import-lock")} == \
        {k: v for k, v in before.items() if not k.endswith(".import-lock")}
    ws = storage.Workspace(root=target.resolve(), layout=storage.WORKSPACE, app_root=source.resolve())
    # files: byte-identical, in the workspace layout
    for rel in [p for p in before if p.startswith(("data/scenes/", "outputs/runs/", "outputs/experiments/"))]:
        mapped = rel.replace("data/scenes/", "scenes/", 1).replace("outputs/runs/", "runs/", 1) \
            .replace("outputs/experiments/", "experiments/", 1)
        assert mt.hashes(target).get(mapped) == before[rel], rel
    assert (ws.raw / "osm" / f"{USER_AREA}.json").is_file()
    assert not (ws.raw / "osm" / "tahrir_bab_al_sharqi_v2.json").exists()       # research data stays
    assert (ws.study_areas / f"{USER_AREA}.json").is_file()
    assert (ws.runs / "development" / "incomplete-run" / "log.txt").is_file()    # incomplete, still kept
    # study areas: the user's area in the workspace file, the research areas not duplicated
    user = yaml.safe_load(ws.user_area_config.read_text(encoding="utf-8"))["areas"]
    assert sorted(user) == studio_areas(source) and user[USER_AREA]["origin"] == "studio"
    research = yaml.safe_load((source / "configs" / "study_area.yaml").read_text(encoding="utf-8"))["areas"]
    assert all(user[n] == research[n] for n in user)            # copied unchanged (identical duplicates are one)
    # database: every row, ID, classification and recorded path unchanged; recorded paths resolve in the workspace
    src_db, tgt_db = source / "outputs" / "studio" / "bns.sqlite", ws.database
    assert wm.counts(tgt_db) == wm.counts(src_db)
    for table in ("projects", "study_areas", "experiments", "runs", "scene_builds", "import_records"):
        query = f"SELECT * FROM {table} ORDER BY id"
        assert _rows(tgt_db, query) == _rows(src_db, query), table
    runs = [p for (p,) in _rows(tgt_db, "SELECT path FROM runs")]
    assert runs and all(p.startswith("outputs/runs/") and ws.recorded(p).is_dir() for p in runs)
    scenes = [p for (p,) in _rows(tgt_db, "SELECT scene_path FROM scene_builds")]
    assert scenes and all(ws.recorded(p).is_relative_to(ws.scenes) and ws.recorded(p).is_dir() for p in scenes)
    for (p,) in _rows(tgt_db, "SELECT path FROM osm_snapshots"):
        home = ws.raw if USER_AREA in p else source.resolve() / "data" / "raw"   # research snapshots stay
        assert ws.recorded(p).is_relative_to(home) and ws.recorded(p).is_file(), p
    cached = [p for (p,) in _rows(tgt_db, "SELECT path FROM pathgain_cache")]
    assert cached and all(ws.recorded(p).is_file() for p in cached)
    # backup: verified, with the same rows as the source
    state = wm.read_state(ws)
    assert state["phase"] == "verified" and state["backup"]["verified"]
    backup = target.resolve() / state["backup"]["database"]["file"]
    assert wm.counts(backup) == wm.counts(src_db)
    assert (backup.parent / "study_area.yaml").read_bytes() == (source / "configs" / "study_area.yaml").read_bytes()
    assert report["database"]["references"]["checked"] > 0 and not report["database"]["references"]["broken"]


def test_the_migrated_workspace_opens_in_the_studio(source, target, monkeypatch):
    from fastapi.testclient import TestClient
    from studio_data import TOKEN

    from bns_studio.main import create_app
    from bns_studio.settings import Settings

    assert wm.migrate(source, target, confirm=True)["ok"]
    src_db = Database(source / "outputs" / "studio" / "bns.sqlite")
    monkeypatch.setattr(storage, "APP_ROOT", source.resolve())
    monkeypatch.setenv(storage.ENV, str(target))
    for var in ("BNS_STUDIO_DATA", "BNS_STUDIO_TILES", "BNS_EXPERIMENTS_DIR", "BNS_STUDIO_AUTO_IMPORT"):
        monkeypatch.delenv(var, raising=False)
    settings = Settings.from_env(root=source.resolve(), static_dir=target / "dist", session_token=TOKEN)
    assert settings.database_path == target.resolve() / "studio" / "bns.sqlite"
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        projects = c.get("/api/v1/projects").json()
        runs = {r["run_id"] for r in c.get("/api/v1/runs").json()}
        experiments = {e["experiment_id"] for e in c.get("/api/v1/experiments").json()}
        areas = {a["name"] for a in c.get("/api/v1/study-areas").json()}
    src_db.dispose()
    assert projects and USER_AREA in areas
    assert runs == {p.name for p in (source / "outputs" / "runs").glob("*/*") if (p / "manifest.json").is_file()}
    assert experiments == {p.stem for p in (source / "outputs" / "experiments").glob("*.json")}


def test_a_second_migration_is_a_no_op(source, target):
    assert wm.migrate(source, target, confirm=True)["ok"]
    stamps = {p: p.stat().st_mtime_ns for p in target.rglob("*") if p.is_file() and "migrations" not in p.parts
              and not p.name.endswith(".import-lock")}
    report = wm.migrate(source, target, confirm=True)
    assert report["ok"]
    assert {p: p.stat().st_mtime_ns for p in stamps} == stamps                    # nothing copied or rewritten again
    assert wm.read_state(storage.open_workspace(target))["resumed"] is True


def test_an_interrupted_migration_resumes(source, target, monkeypatch):
    real, calls = wm._copy_file, {"n": 0}

    def flaky(src, dst, expected):
        calls["n"] += 1
        if calls["n"] == 7:
            raise OSError("disk unplugged")
        real(src, dst, expected)

    monkeypatch.setattr(wm, "_copy_file", flaky)
    with pytest.raises(OSError):
        wm.migrate(source, target, confirm=True)
    ws = storage.open_workspace(target)
    assert wm.read_state(ws)["phase"] == "files" and not ws.database.exists()
    assert not wm.verify(source, target)["ok"]                                    # incomplete is reported
    monkeypatch.setattr(wm, "_copy_file", real)
    report = wm.migrate(source, target, confirm=True)
    assert report["ok"], report["problems"]


# ------------------------------------------------------------------ conflicts and refusals
def test_a_different_target_file_is_a_conflict_and_nothing_is_overwritten(source, target):
    ws = storage.open_workspace(target)
    experiment = next((source / "outputs" / "experiments").glob("*.json"))
    clash = ws.experiments / experiment.name
    clash.parent.mkdir(parents=True)
    clash.write_text('{"mine": true}', encoding="utf-8")
    plan, _, _ = wm.discover(source, target)
    assert [i.target for i in plan.conflicts] == [f"experiments/{experiment.name}"]
    with pytest.raises(wm.MigrationError, match="conflict"):
        wm.migrate(source, target, confirm=True)
    assert clash.read_text(encoding="utf-8") == '{"mine": true}'
    assert not ws.database.exists()
    assert wm.main(["plan", "--source", str(source), "--target", str(target)]) == 1


def test_an_unrelated_database_in_the_target_is_never_replaced(source, target):
    ws = storage.open_workspace(target)
    ws.database.parent.mkdir(parents=True)
    ws.database.write_bytes(b"not mine to replace")
    with pytest.raises(wm.MigrationError, match="not made by this migration"):
        wm.migrate(source, target, confirm=True)
    assert ws.database.read_bytes() == b"not mine to replace"


def test_a_conflicting_user_area_is_refused(source, target):
    ws = storage.open_workspace(target)
    ws.user_area_config.parent.mkdir(parents=True)
    ws.user_area_config.write_text(yaml.safe_dump({"areas": {USER_AREA: {"role": "other"}}}), encoding="utf-8")
    plan, _, _ = wm.discover(source, target)
    assert plan.user_areas["conflicts"] == [USER_AREA]
    with pytest.raises(wm.MigrationError, match="conflict"):
        wm.migrate(source, target, confirm=True)


def test_a_running_studio_blocks_the_migration(source, target, monkeypatch):
    monkeypatch.setattr(wm, "_server_holding", lambda path: {"pid": 4242})
    with pytest.raises(wm.MigrationError, match="stop it first"):
        wm.migrate(source, target, confirm=True)
    assert not (storage.open_workspace(target).database).exists()


@pytest.mark.parametrize("inside", ["outputs/new_workspace", "."])
def test_the_target_must_be_outside_the_installation(source, inside):
    with pytest.raises((wm.MigrationError, storage.WorkspaceError)):
        wm.discover(source, source / inside)


def test_a_missing_referenced_file_is_reported_not_failed(source, target):
    run = next(p for p in (source / "outputs" / "runs").glob("*/*") if (p / "manifest.json").is_file())
    con = sqlite3.connect(source / "outputs" / "studio" / "bns.sqlite")
    con.execute("UPDATE pathgain_cache SET path = ? WHERE rowid = (SELECT MIN(rowid) FROM pathgain_cache)",
                (f"data/cache/pathgain/00/{run.name}-gone.npz",))      # runs are immutable (trigger)
    con.commit()
    con.close()
    report = wm.migrate(source, target, confirm=True)
    assert report["ok"], report["problems"]
    assert any("-gone" in m for m in report["database"]["references"]["missing_before"])


def test_a_source_without_a_database_migrates_its_files(source, target):
    for p in (source / "outputs" / "studio").glob("bns.sqlite*"):
        p.rename(p.with_name("moved-aside-" + p.name))
    report = wm.migrate(source, target, confirm=True)
    assert report["ok"], report["problems"]
    assert not storage.open_workspace(target).database.exists()
