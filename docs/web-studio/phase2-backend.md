# Local Web Studio — Phase 2: backend, database, jobs, events, migration, offline tiles

Branch `feature/local-web-studio`; started 2026-11-28 after the data protection of `data-protection.md`
(tag `checkpoint/pre-phase2`). Each section is written by the engineer who built that part and records what was
measured.

## Database

`backend/bns_studio/database/` (SQLAlchemy 2, SQLite), migrations in `backend/migrations/` (Alembic, revision
`0001`). The file is `outputs/studio/bns.sqlite` (git-ignored; `BNS_STUDIO_DATA` moves it).

- **Connection rules** (every connection): `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=10000`,
  `synchronous=NORMAL`; one short transaction per unit of work (`Database.session()`).
- **Schema** derived from the core's records (`models.py`): projects, study_areas, osm_snapshots, scene_builds,
  buildings (integer id for the R*Tree), building_height_history, buildings_rtree (virtual table, WGS84 bounds),
  technologies, radio_profiles, experiments, experiment_technologies (an experiment's carriers, definition kept
  verbatim), stations, station_carriers, runs, result_grids, result_metrics, result_distributions,
  planning_results, validation_results, jobs, job_events, job_checkpoints, events (the server-sent event stream),
  pathgain_cache (the core's content key), artifacts, import_records, roadmap_stages, references,
  parameter_sources, reports, app_settings, audit_log, change_journal.
- **Mixed-generation semantics**: `stations.carriers_mode` is `all` (the core's `Station.carriers is None`) or
  `explicit` (a tuple of `StationCarrier` rows in `station_carriers`); an explicit station without rows transmits
  on no carrier. No `station_technologies` table (it would contradict `station_carriers`).
- **Integrity**: foreign keys with explicit `ON DELETE`; check constraints (profile, backend, job state,
  carriers_mode, mount, shape kind); optimistic revisions (`version_id_col`) on projects, study areas,
  experiments, stations and jobs; triggers make runs and their results immutable (a run may only be marked
  invalid), the event stream append-only and the change journal append-only except `synced_at`.
- **Identifiers**: UUIDv7 (RFC 9562, time-ordered; `ids.py`, Python 3.13 has no `uuid.uuid7`).
- **Migrations**: the application migrates at start-up; an existing database that is behind is first copied with
  SQLite's online backup API into `<data>/backups/` and the copy passes `PRAGMA integrity_check`
  (`bns_studio.backup.database_backup`). A re-run on a current database does nothing.
- **Events**: `database/events.py` records an event, a change-journal row and (for user changes) an audit row in
  the same transaction as the change, so the stream only describes committed changes.
- **Health**: `GET /api/v1/health` reports the schema revision and the journal mode.

Tests (`backend/tests/test_database.py`): schema creation and idempotent re-run, `integrity_check` and
`foreign_key_check`, WAL and foreign keys on, backup before a migration of an existing database, foreign keys
enforced, the all/explicit/explicit-empty carrier modes, immutable runs (marking invalid still allowed), R*Tree
query and deletion, detection of concurrent edits, UUIDv7 order and version, migration at application start,
events recorded with the change.
