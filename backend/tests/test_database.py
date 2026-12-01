"""The studio database: schema migration, connection rules, integrity rules, ids."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm.exc import StaleDataError

from bns_studio.database import Database, integrity, upgrade, uuid7
from bns_studio.database import engine as dbe
from bns_studio.database.ids import uuid7_time_ms
from bns_studio.database.models import (
    Building,
    Experiment,
    Project,
    Run,
    SceneBuild,
    Station,
    StationCarrier,
    StudyArea,
)


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "bns.sqlite")
    upgrade(d)
    yield d
    d.dispose()


def _experiment(s, legacy_id="exp-1") -> Experiment:
    p = Project(name="P")
    s.add(p)
    s.flush()
    e = Experiment(legacy_id=legacy_id, project_id=p.id, name="E", area="a", variant="v", profile="preview",
                   cell_size_m=25.0, rays_per_site=100_000_000, backend="cpu", rx_height_m=1.5)
    s.add(e)
    s.flush()
    return e


def test_the_schema_is_created_once_and_sound(db):
    assert dbe.current_revision(db) == dbe.head_revision() == "0009"
    again = upgrade(db)
    assert again["from"] == again["to"] and again["backup"] is None          # idempotent
    report = integrity(db)
    assert report["integrity"] == ["ok"] and report["foreign_key_violations"] == []
    assert report["journal_mode"] == "wal" and report["foreign_keys"] is True
    with db.engine.connect() as c:
        names = {r[0] for r in c.exec_driver_sql("SELECT name FROM sqlite_master WHERE type IN ('table')")}
    for table in ("projects", "study_areas", "osm_snapshots", "buildings", "building_height_history", "buildings_rtree",
                  "scene_builds", "technologies", "radio_profiles", "experiments", "experiment_technologies",
                  "stations", "station_carriers", "runs", "jobs", "job_events", "job_checkpoints", "pathgain_cache",
                  "result_grids", "result_metrics", "result_distributions", "planning_results",
                  "validation_results", "roadmap_stages", "references", "parameter_sources", "reports",
                  "app_settings", "audit_log", "change_journal", "events", "artifacts", "import_records"):
        assert table in names, table


def test_an_existing_database_is_backed_up_before_a_migration(db, tmp_path, monkeypatch):
    with db.session() as s:
        _experiment(s)
    monkeypatch.setattr(dbe, "current_revision", lambda _db: "0000-older")
    monkeypatch.setattr(dbe, "head_revision", lambda: "0000-older-plus-one")
    from alembic import command
    monkeypatch.setattr(command, "upgrade", lambda *a, **k: None)
    report = upgrade(db, tmp_path / "backups")
    assert report["backup"] and (tmp_path / "backups").exists()
    import sqlite3
    with sqlite3.connect(report["backup"]) as c:
        assert c.execute("SELECT COUNT(*) FROM experiments").fetchone()[0] == 1


def test_foreign_keys_are_enforced(db):
    with pytest.raises(IntegrityError), db.session() as s:
        s.add(Station(experiment_id="no-such-experiment", station_key="S1", ordinal=0, x_m=0, y_m=0,
                      antenna_height_m=10, mount="rooftop", tx_power_dbm=46, pattern="tr38901", sectors=3,
                      azimuth_deg=0, downtilt_deg=10))


def test_carriers_mode_keeps_the_cores_distinction(db):
    with db.session() as s:
        e = _experiment(s)
        common = dict(experiment_id=e.id, x_m=0, y_m=0, antenna_height_m=10, mount="rooftop", tx_power_dbm=46,
                      pattern="tr38901", sectors=3, azimuth_deg=0, downtilt_deg=10)
        s.add(Station(station_key="S1", ordinal=0, carriers_mode="all", **common))
        silent = Station(station_key="S2", ordinal=1, carriers_mode="explicit", **common)   # explicit and empty
        own = Station(station_key="S3", ordinal=2, carriers_mode="explicit", **common)
        own.carriers.append(StationCarrier(carrier_key="lte_1800", ordinal=0, tx_power_dbm=40, pattern="tr38901",
                                           sectors=3, azimuth_deg=15, downtilt_deg=4, enabled=True))
        s.add_all([silent, own])
    with db.session() as s:
        rows = {st.station_key: (st.carriers_mode, len(st.carriers)) for st in s.scalars(select(Station))}
    assert rows == {"S1": ("all", 0), "S2": ("explicit", 0), "S3": ("explicit", 1)}
    with pytest.raises(IntegrityError), db.session() as s:
        e = s.scalars(select(Experiment)).one()
        s.add(Station(experiment_id=e.id, station_key="S4", ordinal=3, carriers_mode="some", x_m=0, y_m=0,
                      antenna_height_m=10, mount="rooftop", tx_power_dbm=46, pattern="tr38901", sectors=3,
                      azimuth_deg=0, downtilt_deg=10))


def test_completed_runs_are_immutable(db):
    with db.session() as s:
        s.add(Run(run_key="multi_site-x", kind="multi_site", source="script", manifest_generation="classified",
                  mode_folder="development", path="outputs/runs/development/multi_site-x", manifest={"a": 1},
                  manifest_sha256="0" * 64))
    with pytest.raises((IntegrityError, OperationalError), match="immutable"), db.session() as s:
        s.execute(text("UPDATE runs SET manifest_sha256 = :v"), {"v": "1" * 64})
    with db.session() as s:   # marking a run invalid is allowed (configs/invalidated_runs.yaml)
        s.execute(text("UPDATE runs SET status = 'invalid', invalid_reason = 'x'"))


def test_the_spatial_index_finds_footprints_and_follows_deletions(db):
    with db.session() as s:
        p = Project(name="P")
        s.add(p)
        s.flush()
        a = StudyArea(project_id=p.id, name="a", geometry_geojson={}, local_crs="+proj=tmerc", center_lat=33.3,
                      center_lon=44.4, area_m2=1e6)
        s.add(a)
        s.flush()
        sb = SceneBuild(study_area_id=a.id, variant="osm", scene_path="data/scenes/a/osm")
        s.add(sb)
        s.flush()
        b = Building(scene_build_id=sb.id, building_key="way/1", footprint_geojson={}, height_category="observed",
                     display_category="observed")
        s.add(b)
        s.flush()
        s.execute(text("INSERT INTO buildings_rtree VALUES (:i, 44.40, 44.41, 33.32, 33.33)"), {"i": b.id})
        bid = b.id
    with db.session() as s:
        hit = s.execute(text("SELECT id FROM buildings_rtree WHERE max_lon >= 44.405 AND min_lon <= 44.405 "
                             "AND max_lat >= 33.325 AND min_lat <= 33.325")).scalars().all()
        assert hit == [bid]
        s.delete(s.get(Building, bid))
    with db.session() as s:
        assert s.execute(text("SELECT COUNT(*) FROM buildings_rtree")).scalar() == 0


def test_concurrent_edits_are_detected(db):
    with db.session() as s:
        eid = _experiment(s).id
    s1, s2 = db.factory(), db.factory()
    try:
        a, b = s1.get(Experiment, eid), s2.get(Experiment, eid)
        a.name = "first"
        s1.commit()
        b.name = "second"
        with pytest.raises(StaleDataError):
            s2.commit()
    finally:
        s1.close()
        s2.close()


def test_uuid7_is_time_ordered_and_valid():
    ids = [uuid7() for _ in range(5000)]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    u = uuid.UUID(ids[0])
    assert u.version == 7 and u.variant == uuid.RFC_4122
    assert abs(uuid7_time_ms(ids[-1]) - uuid7_time_ms(ids[0])) < 5000


def test_the_application_migrates_its_database_at_start(client, settings):
    body = client.get("/api/v1/health").json()
    assert body["database"] == {"revision": dbe.head_revision(), "journal_mode": "wal"}
    assert settings.database_path.exists()


def test_events_are_recorded_with_the_change(db):
    from bns_studio.database.events import last_seq, publish, since
    with db.session() as s:
        e = _experiment(s)
        publish(s, "experiment", "updated", e.id, revision=e.revision, payload={"name": "E"}, journal="experiment",
                audit={"name": ["", "E"]}, action="update")
    with db.session() as s:
        assert last_seq(s) == 1 and [x.type for x in since(s, 0)] == ["updated"]
        assert s.execute(text("SELECT COUNT(*) FROM change_journal")).scalar() == 1
        assert s.execute(text("SELECT action FROM audit_log")).scalar() == "update"


def test_revision_0002_keeps_every_row_while_rebuilding_buildings(tmp_path):
    """Upgrade a populated 0001 database: buildings rebuilt (new key with the piece number), history and R*Tree
    rows kept (no cascade), the delete trigger recreated, foreign keys on again afterwards."""
    from alembic import command
    d = Database(tmp_path / "old.sqlite")
    cfg = dbe._alembic_config(f"sqlite:///{d.path.as_posix()}")
    with d.engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0001")
        conn.commit()
        conn.exec_driver_sql("INSERT INTO projects (id, name, description, created_at, updated_at, revision) "
                             "VALUES ('p', 'P', '', 't', 't', 1)")
        conn.exec_driver_sql("INSERT INTO study_areas (id, project_id, name, role, approved, geometry_geojson, "
                             "shape_kind, shape_params, local_crs, center_lat, center_lon, area_m2, margin_m, source, "
                             "created_at, revision) VALUES ('a', 'p', 'a', '', 0, '{}', 'rectangle', '{}', 'x', 0, 0, "
                             "1, 0, 'config', 't', 1)")
        conn.exec_driver_sql("INSERT INTO scene_builds (id, study_area_id, variant, scene_path, building_count, "
                             "created_at) VALUES ('s', 'a', 'osm', 'x', 1, 't')")
        conn.exec_driver_sql("INSERT INTO buildings (id, uuid, scene_build_id, building_key, footprint_geojson, "
                             "height_category, display_category) VALUES (7, 'u', 's', 'way/1', '{}', 'observed', "
                             "'observed')")
        conn.exec_driver_sql("INSERT INTO building_height_history (id, building_id, category, alternatives, warnings, "
                             "origin, note, recorded_at) VALUES ('h', 7, 'observed', '[]', '[]', 'import', '', 't')")
        conn.exec_driver_sql("INSERT INTO buildings_rtree VALUES (7, 44.40, 44.41, 33.32, 33.33)")
        conn.commit()
    report = upgrade(d)
    assert report["from"] == "0001" and report["to"] == dbe.head_revision() and report["backup"]
    with d.engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM building_height_history").scalar() == 1
        assert conn.exec_driver_sql("SELECT piece FROM buildings WHERE id = 7").scalar() == 0
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        # two pieces of one building id are now possible
        conn.exec_driver_sql("INSERT INTO buildings (uuid, scene_build_id, building_key, piece, footprint_geojson, "
                             "height_category, display_category) VALUES ('u2', 's', 'way/1', 1, '{}', 'observed', "
                             "'observed')")
        conn.exec_driver_sql("DELETE FROM buildings WHERE id = 7")
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM buildings_rtree").scalar() == 0   # trigger recreated
        conn.commit()
    assert integrity(d)["foreign_key_violations"] == []
    d.dispose()


def test_the_models_and_the_migrations_describe_the_same_schema(db):
    """No pending difference between models.py and the Alembic revisions (the R*Tree tables are created by SQL)."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from bns_studio.database.models import Base
    with db.engine.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
    diff = [d for d in diff if not (isinstance(d, tuple) and d[0] == "remove_table"
                                    and str(d[1].name).startswith("buildings_rtree"))]
    assert diff == []


def _at(tmp_path, revision: str, name: str = "old.sqlite") -> Database:
    from alembic import command
    d = Database(tmp_path / name)
    cfg = dbe._alembic_config(f"sqlite:///{d.path.as_posix()}")
    with d.engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, revision)
        conn.commit()
    return d


def _schema(d: Database) -> set[str]:
    with d.engine.connect() as c:
        return {r[0] for r in c.exec_driver_sql("SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


def test_a_failed_upgrade_is_rolled_back_completely_and_can_be_retried(tmp_path, monkeypatch):
    """All revisions of an upgrade run in one transaction (pysqlite would commit before each DDL statement): a
    failure after the DDL leaves the old schema and revision, and a retry in the same second works (new backup)."""
    d = _at(tmp_path, "0002")
    before = _schema(d)

    def fail(conn, old):
        raise RuntimeError("simulated failure after the DDL")
    real = dbe._check_foreign_keys
    monkeypatch.setattr(dbe, "_check_foreign_keys", fail)
    with pytest.raises(RuntimeError, match="simulated"):
        upgrade(d)
    assert dbe.current_revision(d) == "0002"
    assert _schema(d) == before and "ux_jobs_legacy_folder" not in before
    monkeypatch.setattr(dbe, "_check_foreign_keys", real)
    first = upgrade(d)
    assert first["from"] == "0002" and first["to"] == dbe.head_revision()
    assert len(list((tmp_path / "backups").glob("old-*.sqlite"))) == 2      # one per attempt, none overwritten
    with d.engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    d.dispose()


def test_violations_older_than_the_upgrade_do_not_block_it(tmp_path):
    """An orphan row that predates the upgrade is reported, not a reason to refuse every later start."""
    d = _at(tmp_path, "0002")
    with d.engine.connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=OFF")
        c.exec_driver_sql("INSERT INTO building_height_history (id, building_id, category, alternatives, warnings, "
                          "origin, note, recorded_at) VALUES ('h', 999, 'observed', '[]', '[]', 'import', '', 't')")
        c.commit()
    report = upgrade(d)
    assert report["to"] == dbe.head_revision() and report["preexisting_foreign_key_violations"] == 1
    d.dispose()


def test_database_backups_never_overwrite_and_get_unique_names(tmp_path):
    from bns_studio.backup import database_backup
    d = _at(tmp_path, "0004")
    names = {database_backup(d.path, tmp_path / "b").name for _ in range(3)}
    assert len(names) == 3
    d.dispose()


@pytest.mark.parametrize("column, value", [("backend", "'gpu'"), ("scene_fingerprint", "'x'"), ("area", "'b'"),
                                           ("profile", "'standard'"), ("engine_versions", "'{}'")])
def test_recorded_run_values_cannot_change(db, column, value):
    with db.session() as s:
        s.add(Run(run_key="r1", kind="multi_site", source="workspace", manifest_generation="workspace",
                  mode_folder="development", path="outputs/runs/development/r1", manifest={}, manifest_sha256="0"))
    with pytest.raises((IntegrityError, OperationalError)), db.engine.begin() as c:
        c.exec_driver_sql(f"UPDATE runs SET {column} = {value} WHERE run_key = 'r1'")
    with db.engine.begin() as c:                        # the allowed changes: invalidation and links
        c.exec_driver_sql("UPDATE runs SET status = 'invalid', invalid_reason = 'x' WHERE run_key = 'r1'")


def test_runs_and_results_cannot_be_deleted(db):
    with db.session() as s:
        s.add(Run(run_key="r1", kind="multi_site", source="workspace", manifest_generation="workspace",
                  mode_folder="development", path="outputs/runs/development/r1", manifest={}, manifest_sha256="0"))
    with pytest.raises((IntegrityError, OperationalError)), db.engine.begin() as c:
        c.exec_driver_sql("DELETE FROM runs WHERE run_key = 'r1'")
    with db.engine.connect() as c:
        triggers = {r[0] for r in c.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    assert {f"{t}_no_delete" for t in ("runs", "result_grids", "result_metrics", "result_distributions",
                                        "planning_results", "validation_results")} <= triggers
