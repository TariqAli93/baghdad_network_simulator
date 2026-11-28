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
  invalid and linked to a project or experiment; since revision 0005 every recorded column is protected and runs
  and results are never deleted), the event stream append-only and the change journal append-only except `synced_at`.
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

## Offline tiles and artifacts

### Files

| Part | Files |
|---|---|
| PMTiles v3 format (header, directories, Hilbert tile ids, clustered writer; pure Python) | `backend/bns_studio/tiles/archive.py` |
| Basemap extraction tool | `backend/bns_studio/tiles/prepare.py` |
| HTTP byte serving (shared) | `backend/bns_studio/ranges.py` |
| Tiles API | `backend/bns_studio/api/tiles.py` |
| Artifact store and API | `backend/bns_studio/artifacts.py`, `backend/bns_studio/api/artifacts.py` |
| Basemap in the map | `frontend/src/features/map/basemap.ts`, `frontend/src/features/map/StudioMap.vue` |
| Prepared archive (git-ignored) and its record (committed) | `data/tiles/baghdad.pmtiles`, `data/tiles/baghdad.pmtiles.json` |

Dependencies: `pmtiles` 3.8.1 (Python, development group: the reference implementation the tests compare against;
the server and the tool do not import it), `@protomaps/basemaps` 5.7.2 (pinned; the style for tile schema v4).

### Endpoints

- `GET|HEAD /tiles/{name}.pmtiles` (outside `/api/v1`, not in the OpenAPI document): the archive by exact name.
  `name` must match `[A-Za-z0-9][A-Za-z0-9_-]{0,63}` and is looked up in a listing of `settings.tiles_dir`
  (regular files only, no links followed); nothing from the request path reaches the filesystem.
- `GET /api/v1/tiles`: every archive with size, modification time, SHA-256 (computed once per size and
  modification time), the v3 header (tile type and compression, zoom range, bounds, centre, tile counts), the
  basemap schema and version, the preparation record and whether its checksum matches, and the attribution as
  plain text (never the archive's HTML). OSM-derived archives always carry "© OpenStreetMap contributors (ODbL)".
- `GET /api/v1/artifacts`: the published artifacts (`available` = file present with its recorded size) and the
  start-up check of this server process.
- `GET|HEAD /api/v1/artifacts/{artifact_id}`: download by id (`<kind>-<sha256>`), `Content-Disposition:
  attachment` with an ASCII fallback and an RFC 5987 UTF-8 name, the recorded MIME type, ranges; 404 for an
  unknown or malformed id (checked before the index is read), 410 when the file is missing.

Byte serving (`ranges.py`, both routes): `bytes=a-b`, `bytes=a-`, `bytes=-n` give 206 with `Content-Range`,
`Content-Length`, `Accept-Ranges: bytes`; an end past the file is clamped; no satisfiable range gives 416 with
`Content-Range: bytes */size`. **Several ranges in one request are answered 200 with the whole file** (RFC 9110
lets a server ignore Range; no client of the studio sends multi-range requests). Invalid syntax or another unit is
ignored (200). Strong `ETag` = size and modification time; `If-Range` keeps the range only for the current ETag
(or the exact Last-Modified date), otherwise 200; `If-None-Match` gives 304; HEAD sends the headers only. The body
is read in 256 KiB chunks from an open file (a 1 MB range of a 50 MB file reads exactly 1 MB). Partial responses
are never gzip-encoded by the application's middleware (Starlette skips 206).

### Basemap preparation

```
uv run python -m bns_studio.tiles.prepare [--bbox W,S,E,N] [--maxzoom 15] [--source URL] [--out FILE] [--replace]
```

Default box: `tahrir_bab_al_sharqi_study` clip box (1000 m receivers + 150 m margin, `configs/study_area.yaml`)
widened by 3 km on every side through the area's transverse Mercator. Default source: the newest build listed in
`https://build-metadata.protomaps.dev/builds.json` (`https://build.protomaps.com/<YYYYMMDD>.pmtiles`). The tool
reads the source header and root directory (first 16 KiB), the leaf directories covering the wanted tile ids, then
the tiles (neighbouring contents less than 64 KiB apart in one request, at most 4 MiB, 4 requests in parallel);
every answer must be a 206 of exactly the asked bytes with an unchanged ETag (a server ignoring Range is refused
before its body is read). It writes a clustered archive (identical contents stored once, runs merged) to a
temporary file and renames it, then writes the record. It refuses to overwrite without `--replace`.

Run of 2026-11-28 (record in `data/tiles/baghdad.pmtiles.json`):

| | |
|---|---|
| Source | `https://build.protomaps.com/20261127.pmtiles` (build 2026-11-27, basemap schema 4.15.2, OSM replication 2026-11-27T04:00Z, 139,845,132,696 bytes, index b3sum `a925846f…bb2c4`) |
| Box (W, S, E, N) | 44.369312, 33.295084, 44.447717, 33.360903 (about 7.3 km × 7.3 km) |
| Zoom | 0–15 (16 was asked; the source stops at 15 and MapLibre over-zooms) |
| Tiles | 109 (z12: 4, z13: 9, z14: 20, z15: 64, one each below), MVT, gzip, no leaf directories needed |
| Archive | 3,166,964 bytes, SHA-256 `727db5973af93d1075a87968ccf15c1749d88fa0988133dca3410e78629b34ca` |
| Extraction | 11.1 s (10.7 s on the first run), 32 range requests, 4,512,647 bytes downloaded (mostly leaf directories) |

Measured on the studio server (loopback, port 8611, 300 tile-sized ranges, median 20.7 KiB): range latency median
2.15 ms, p95 3.80 ms, max 8.4 ms; `GET /api/v1/tiles` 11.5 ms the first time (SHA-256 of 3.2 MB), 3.4 ms cached.

### The basemap in the map

`StudioMap.vue` registers the `pmtiles` protocol once, asks `GET /api/v1/tiles` and draws an archive only when it
is valid, MVT, `protomaps-basemap` schema 4, and its URL is a same-origin `/tiles/…` path; otherwise the map is as
before. Source URL `pmtiles://<origin>/tiles/baghdad.pmtiles`: every request goes to the studio's own origin
(checked in the browser: the tiles listing and 206 range requests only; the CSP `connect-src 'self' blob:` is
unchanged). Layers come from `@protomaps/basemaps` without labels (no symbol layers, so no glyphs or sprites),
without the basemap's background and **without its buildings** (the study area's footprints are the map's
buildings); every colour is derived from the theme tokens (ground = `map-background`, lighter muted roads, tinted
water and parks) and re-derived when the theme changes. They sit below every studio layer (inserted before
`area-fill`; result rasters and buildings stay on top). The attribution control shows the data attribution and the
basemap's, without repeated parts and HTML-escaped, e.g. "© OpenStreetMap contributors (ODbL) · 3D-GloBFP (CC BY
4.0) · Basemap: Protomaps". Screenshots: `outputs/studio/shots/agentT-*.png` (light and dark).

Licence: the Protomaps basemap is an ODbL Produced Work of OpenStreetMap data (plus Natural Earth, public domain);
OpenStreetMap attribution is required wherever the map is shown or exported. The archive stays out of git
(`/data/tiles/*.pmtiles`); the record is kept (`!/data/tiles/*.json`).

### Artifacts

`ArtifactStore(settings.data_dir)`: `stage(kind, filename)` returns `artifacts/.staging/<token>-<kind>-<safe
name>`; `publish(staged, expected_sha256=None)` fsyncs, hashes, refuses a mismatch (the staged file stays),
`os.replace`s it into `artifacts/<kind>/<sha[:2]>/<sha>-<name>` and records it. Identical content under one kind is
one artifact (the second staged copy is removed, the first name kept). File names keep letters and digits of any
script plus `._-`, lose path parts, leading dots and Windows device names, and stay under 120 characters. The
records live in `artifacts/index.json` (rewritten atomically under a lock) behind `JsonIndex.record / lookup /
all`; the database's `artifacts` table replaces it by passing another index object. `reconcile()` runs in the
artifacts router's lifespan at start-up: staged files older than an hour move to `artifacts/.orphaned/` (never
deleted; a second leftover of the same name gets a suffix), records whose file is missing or has another size are
reported and kept, published files whose record was lost are re-recorded after their checksum is verified, other
files are reported and left alone. Nothing is deleted. No endpoint accepts a path or an upload.

### Tests

`backend/tests/test_tile_archive.py` (8: tile ids and directories against the reference implementation, archives
written here read by the reference reader, forced leaf directories, reference archives read here, refusals, tile
ranges), `test_tiles.py` (13: 206 exact bytes and headers, open-ended, suffix and clamped ranges, 416, multi-range
and invalid headers, HEAD, If-Range/If-None-Match, a reference PMTiles reader over HTTP, listing, checksum cached,
unsafe names, the filesystem spy for UNC and traversal paths, a 1 MB range of a 50 MB file reads 1 MB),
`test_tile_prepare.py` (5: extraction through a mock range server with leaf directories, a server ignoring Range,
a changing source, the default box, overwrite refusal), `test_artifacts.py` (14: names, staging, publish,
checksum refusal, only staged files, atomic move, lost record re-indexed, deduplication, reconcile, id validation,
start-up reconcile and listing, range download, no write endpoints); `frontend/tests/unit/map-basemap.spec.ts` (6).

### Limits

- One basemap of the study region; outside its box only the map background shows, and labels wait for Phase 7.
- A full (non-range) GET of an archive is gzip-encoded by the application's GZip middleware when the client
  accepts it (no client of the studio does this; MapLibre always asks for ranges).
- On Windows a server reading the archive at that moment can make `--replace` fail; stop the studio or prepare to
  another name.
- `If-Range` dates compare to the second; the artifact index is safe within one server process (the studio runs
  one), and the start-up check compares sizes, not checksums, of recorded files.

## Jobs and events

`backend/bns_studio/jobs/` (states, requests, runlog, manager, supervisor), `api/jobs.py`, `api/events.py`,
frontend `src/api/events.ts`, `src/app/JobStatus.vue`, `src/app/StatusBar.vue`, the Studio's run-log tab and Simulate
flow. The run control is the existing one, reused unchanged: `bns.app.workspace_runs.start / state / cancel /
active / history` and `bns.app.control._alive` (pid plus process start time, so a reused pid is never taken for the
run). Nothing in the scientific core changed.

### Job table and states

- States `queued → running → completed | failed | cancelled | interrupted`, `running → cancelling → cancelled |
  completed | failed | interrupted`, `queued → cancelled` (`jobs/states.py`; the database's check constraint lists
  the same seven). Every transition is one short transaction: the job row is updated under its optimistic revision
  (`version_id_col`; a concurrent writer gets `StaleDataError` and retries on the new revision), a `job_events`
  row and an `events` row (topic `job`) are appended in the same transaction, so the stream only describes
  committed changes.
- `submit(request, idempotency_key)`: the request is validated as before (saved experiment id, or an inline
  configuration that names only an existing area, built dataset, profile and backend; carriers must be in the
  experiment) and stored with the resolved configuration, so a resumed job runs exactly the same input.
  `input_hash` = SHA-256 of the key-sorted compact JSON of `{kind, experiment, carriers, coverage_target}` (the
  source of the configuration is not hashed). The same Idempotency-Key returns its job; the same key with a
  different body is refused (409 `idempotency_conflict`); a queued or running job with the same input hash is
  returned instead of a duplicate. A job that is already `cancelling` is not a duplicate target (a new submission
  queues behind it and reuses its committed traces).
- **One heavy job at a time**: a single supervisor thread (started by `api/jobs.install` on application start,
  stopped on stop) starts the oldest queued job only when no job of the table is running/cancelling and
  `workspace_runs.active()` finds no live workspace run of this computer (a Streamlit-started run counts). It claims
  the job (`queued → running`, committed first), then calls `workspace_runs.start` (a detached process in its own
  process group) and records `legacy_folder`, `pid`, `process_started_utc`, `owner`, `started_at`.
- **Supervision** (1 s): `workspace_runs.state(folder)` gives done/total, committed traces (attempts with exit code
  0), retries, current band/station/sector and evaluating. Every new complete log line becomes one `job_events` row
  numbered by its line (`log`, `progress`, `attempt` with exit code, `error`), so nothing is recorded twice, also
  after a restart (the cursor is recovered from the highest recorded line number; a last line without its newline
  waits). A `job_checkpoints` row is written when the WORKLOAD line appears (`cached`, `to_trace`) and whenever the
  committed-trace count changes. `heartbeat_at` is refreshed without changing the revision (a heartbeat is not a
  change of the job). Stream events: `job.attempt` and `job.checkpoint` at once, `job.progress` at most every
  0.5 s.
- **Terminal states**: DONE + OUTPUT → `completed` with `output_run_key`; DONE without OUTPUT, ERROR, Traceback, or a
  process that ended without a final line → `failed` with the recorded error (the whole log stays in the job
  events); CANCELLED → `cancelled`. After `completed` the supervisor calls
  `bns_studio.migration.importer.import_run(db, root, run_folder)` and links `run_id` (the evidence runs below
  predate it and recorded only `output_run_key`; the integration was verified afterwards, see the gate section).
- **Cancel** (idempotent): queued → `cancelled` at once; running → `cancelling` and the run's cancel file is
  written after the commit (the supervisor writes it again if a crash came in between). The worker in progress is
  stopped and its traces are discarded; every trace committed before stays in the path-gain cache. The cancel file
  is honoured only while a worker traces: evaluation is not interruptible, and a job cancelled during evaluation
  completes (recorded as such in the state event's reason).
- **Resume** (`failed`, `cancelled`, `interrupted`): a new queued job with the same stored request,
  `resumed_from` = the old id; the run itself skips cached traces and its first checkpoint reports `cached` and
  `to_trace`.
- **Recovery at start**: running/cancelling jobs whose process is alive are re-attached (`owner` changes, a
  `reattached` event); dead ones are settled from their log (`completed`, `cancelled`, `failed`), or `interrupted`
  ("the run process ended while the server was stopped, without a final log line") and resumable. A job claimed
  but never started (crash between claim and start) becomes `interrupted`.
- **Adoption**: every `outputs/app_runs/workspace/*` folder not in the table becomes a job (state from its log,
  request from its `run.json`, all log lines as job events, one checkpoint), idempotent by `legacy_folder`; a live
  one is supervised from then on and holds the queue. Checked at start and every 30 s.
- **Single supervisor**: a lease row in `app_settings` (`jobs.supervisor`: owner, pid, process start time, beat)
  taken by a compare-and-set UPDATE. A second server process on the same database finds a fresh lease held by a
  live process and stays passive: it serves the API and queues jobs, the lease holder starts them. The studio is
  meant to run as one server (`python -m bns_studio` refuses a second one on the same port); the lease covers a
  second port or a second data path pointing at the same file. A stopped supervisor releases the lease; a crashed
  one's lease is taken over as soon as its process is dead (or after 10 s of no beat).
- **Shutdown**: the thread is stopped and the lease released; the run process continues and is re-attached on the
  next start. `__main__` now passes `timeout_graceful_shutdown=3` to uvicorn: open event streams never end by
  themselves, and without a timeout Ctrl+C would wait for every browser tab to disconnect.
- **Event retention**: the supervisor prunes stream events older than the newest 50,000 (every 10 min); the newest
  row always stays, so sequence numbers are never reused.

### API

| Endpoint | |
|---|---|
| `POST /api/v1/jobs` (202) | body as before; optional `Idempotency-Key` header |
| `GET /api/v1/jobs?limit=&state=` | newest first |
| `GET /api/v1/jobs/{id}` | UUIDv7, or the legacy run id (state folder name) |
| `POST /api/v1/jobs/{id}/cancel` | idempotent |
| `POST /api/v1/jobs/{id}/resume` (202) | failed / cancelled / interrupted |
| `GET /api/v1/jobs/{id}/events?after=&limit=` | the job's record, paged (`next_after`, `has_more`) |
| `GET /api/v1/events` | server-sent events |
| `GET /api/v1/events/since?after=&limit=` | the same as JSON (`reset` when `after` is too old or unknown) |

The job response keeps the earlier fields (`job_id`, `execution` now `Queued … Interrupted`, `experiment {id, name}`,
`carriers`, `done`, `total`, `committed`, `retries`, `evaluating`, `current`, `attempts`, `elapsed_seconds`,
`remaining_seconds`, `output_run`, `error`, `log_tail`) and adds `state`, `input_hash`, `resumed_from`,
`resumed_by`, `resumable`, `run_id`, `legacy_folder`, `pid`, `owner`, `heartbeat_at`, `created_at`, `started_at`,
`finished_at`, `cancel_requested_at`, `revision`, `checkpoints`. The live fields (`current`, `evaluating`,
`remaining_seconds`) are read from the run folder for running jobs only.

**Event stream** (`api/events.py`): `retry: 3000`; `event: hello` with `id:` the start position; replay of every
event with `seq > Last-Event-ID` (header, else `?after=`; without either the stream starts at the newest event);
then new rows, polled from the `events` table every 0.5 s (the database is the source of truth, no in-memory
broker); `id:` = seq, `event:` = topic, `data:` = `{seq, topic, type, entity_id, revision, payload, ts}`;
`event: reset` (with `id:` the newest seq) when the requested id is older than the oldest kept event or larger than
any this database issued; `: heartbeat` after 15 s without output. Starlette's GZipMiddleware excludes
`text/event-stream` (proved through uvicorn with the full middleware stack: no `content-encoding`, frames arrive
while the stream is open, ordinary JSON answers are still compressed), and a client disconnect ends the generator
(the open-stream counter returns to its baseline).

### Frontend

- `src/api/events.ts`: one `EventSource('/api/v1/events')` for the application, started in `App.vue`. State
  `connecting | open | lost`. Each topic invalidates its Vue Query keys (`job` → `['api','v1','jobs']`, plus runs and
  experiments when a job completes or a run is linked; `run` and `migration` → runs, experiments (and projects);
  `experiment` → experiments, projects; `artifact` → artifacts), merged within 200 ms. `reset`, and a reconnection
  after a lost stream, refetch every list. If the browser gives up (an HTTP error), a new stream opens after 5 s with
  `?after=` the last id.
- `JobStatus.vue`: no fast polling (a 10 s poll only while the stream is lost); shows queued, running, cancelling,
  interrupted; Cancel for running/queued jobs and Resume for resumable ones (generated mutations, CSRF through
  `http.ts`).
- `StatusBar.vue`: "Live updates lost" indicator (`events.*` keys, Arabic and English).
- Studio: the run-log tab shows the experiment's newest job from the new API (state, progress, the last checkpoint's
  cached / to trace / committed, worker attempts with exit codes in hexadecimal for Windows NTSTATUS values, the job's
  log events); the Simulate dialog says whether the job started, was queued behind another, or was already queued
  or running; a completed job refreshes the runs through its event.

### Real runs through the API (`backend/tools/phase2_jobs_check.py`, 2026-11-28)

Record: `docs/web-studio/phase2-jobs-check.json` (second run; the first run of the same check, with the same
outcomes, is kept as `outputs/studio/phase2-jobs-check/first-run-phase2-jobs-check.json`). The tool starts its own
studio server (`python -m bns_studio --port 8612`, data folder `outputs/studio/phase2-jobs-check`, so the user's
database is untouched) and follows `/api/v1/events` like a browser (with `Accept-Encoding: gzip`; Last-Event-ID on
reconnection). Configurations: the demonstration experiment, one station, preview profile, research-baseline radio
values, sector-1 bearings 23°, 29°, 31°, 37° (none cached before: 3 missing traces per band, checked first). The
runs are ordinary immutable run folders (Custom Experiment, preview).

| | Job | What was checked | Measured |
|---|---|---|---|
| A | `01a2200b-c1e3-…` | 1.8 GHz to completion; same Idempotency-Key → same job; same key, other body → 409; same input without key → same job | 202/202/202, 409; queued → running 0.37 s; running → completed 58.8 s; attempts 0xC0000374, 0; checkpoints (committed, cached, to trace) (0, 0, 3) → (3, 0, 3); 17 events (created, 2 state, started, 2 checkpoint, 9 progress, 2 attempt); run folder written, 0 traces missing afterwards; `run_id` null (no importer yet) |
| B | `01a2200c-aa89-…` | 1.8 + 3.5 GHz (two workers): cancel once the 1.8 GHz worker committed | cancel ×2: HTTP 200, `cancelling` both times, revision 8 both times (idempotent); cancelling → cancelled 1.48 s; 12 events; cache afterwards: 1.8 GHz 0 missing, 3.5 GHz 3 missing |
| B′ | `01a2200d-3a46-…` | resume of B | 202, `resumed_from` B, same input hash; first checkpoint cached 3 / to trace 3; completed in 31.6 s; 0 traces missing afterwards |
| C | `01a2200d-c182-…` | server process killed at 1/3 traces | run process (pid 20796) alive after the kill; restart 12.1 s; kill → `job.reattached` 15.8 s (3 s pause + start + the stream's 3 s retry); owner changed; completed 31.5 s after re-attachment; 27 log lines recorded, numbered 0–26 without gap or duplicate; 6 attempts (0xC0000409, 0xC0000409, 0xC0000005, 0xC0000409, 0xC0000374, 0) |
| D | `01a2200e-cfb8-…` | server and run process (with its worker) killed at 1/3 | after the restart: `interrupted`, "the run process ended while the server was stopped, without a final log line" |
| D′ | `01a2200f-4183-…` | resume of D | 202; first checkpoint cached 0 / to trace 3 (the killed worker had committed nothing); completed in 90.9 s (3 first-compile retries) |

Event stream over the whole check: 3 connections (start, and one after each restart, resuming with Last-Event-ID
174 and 191), none with `content-encoding`; 99 frames (3 `hello`, 96 `job`), ids strictly increasing, nothing
missed across the restarts. The first run of the check also received one 15 s heartbeat comment.

Two servers on one database (same data folder; `outputs/studio/phase2-jobs-check/two-servers.json`): with a studio
on port 8613 holding the lease, a job posted to a second studio on port 8614 was queued there and started and
supervised by the 8613 server (owner `studio-21160-…`, pid 21160 = the 8613 listener); the configuration was fully
cached (checkpoint cached 3, to trace 0) and completed in 5.3 s.

### Tests

`backend/tests/test_jobs_manager.py` (20) and `test_events_api.py` (10), with a fake run control that writes real
run folders and fakes only process start and liveness: every state with its events and checkpoints, line numbering
without duplicates, queue order and one at a time, waiting for a live run outside the table, idempotency key and
conflict, duplicate input, canonical hash, cancel (queued, running, idempotent, cancel file rewritten after a crash,
cancel during evaluation completes), resume (same request, duplicate resume, cached checkpoint), a process ending
without a final line, recovery after a restart (interrupted, completed, cancelled), re-attachment with a partial
last line, adoption (idempotent, a live adopted run holds the queue), a passive second supervisor and lease
hand-over, events only for committed changes and optimistic conflicts, progress throttling, the REST API (202,
Idempotency-Key, legacy run id, paging, 404/422/403), request validation on the real data; SSE replay from
Last-Event-ID, start without a position, header over query, reset for a pruned or unknown id, live events after the
replay, heartbeat, rolled-back changes never streamed, `/events/since`, JSON still gzipped, and through uvicorn: no
GZip on the stream, frames while open, generator ended on disconnect. `test_system.py` now enters its TestClient
(the job API needs the migrated database, as in production).

Results (2026-11-28): `uv run pytest backend/tests -q -p no:cacheprovider` 187 passed; `uv run ruff check backend`
clean; frontend `pnpm typecheck`, `pnpm lint` clean, `pnpm test` 75 passed (new `tests/unit/api-events.spec.ts`:
topic mapping, merged invalidation, reset and reconnection refetch, reopen with `?after=`); `pnpm exec playwright
test` against a production build (`vite build`, studio on 8613): 22 passed (19 existing, 3 new: the stream is open
without the lost indicator, the indicator when the stream answers 503, the job menu and the run-log tab). The
keyboard test was made deterministic: it pressed Alt+5 while focus could still be in the closing palette's input
(where shortcuts are ignored) and its `getByRole('listbox')` also matched the Network panel's station list; it
now waits for `#palette-list` to close (it failed in 2 of 3 repeats before, passed 6 of 6 after).

### Limitations and open points

- `import_run` now exists (migration section); completed jobs link their imported run.
- Schema 0003 adds the unique index on `jobs.legacy_folder` that was requested (before it, adoption was idempotent
  only because only the lease holder adopts).
- `workspace_runs.start` creates the run folder before the job row records it; a server crash in that window
  (milliseconds) leaves the claimed job `interrupted` and the folder adopted as a separate job — once its
  `request.json` exists. That file is written right after the process starts (core, legacy behaviour): a crash
  between the two leaves a live run that `history()` and `active()` cannot see until it ends, so a second heavy run
  could start beside it. Not changed (core feature freeze; the window is one file write).
- `workspace_runs.active` looks at the 5 newest run folders only (legacy behaviour).
- Evaluation is not interruptible (cancel during evaluation completes the run).
- A hard kill of a run process leaves its worker folder in `data/cache/work` (legacy behaviour, Phase 0 §9).
- The generated `createJob` does not pass headers, so the Studio relies on the duplicate-input rule rather than an
  Idempotency-Key; the Projects page still polls `/api/v1/jobs` every 2–10 s (it could rely on the stream now).
- The supervisor of every test client adopts the computer's real workspace folders into its temporary database
  (read-only; about 0.3 s in the first tick).

## Legacy migration

`backend/bns_studio/migration/importer.py` (import, `experiment_dict`), `migration/report.py` (reports),
`migration/__main__.py` (CLI), `api/migration.py`, `api/projects.py`, launcher `migrate-web.ps1`; frontend
`frontend/src/features/projects/` (project list from the database, legacy-import panel). `api/runs.py` gained
`distribution()` (the CDF of `GET /runs/{id}/distributions/...`, shared with the import). Schema revision `0002`
(database owner) added what the first import could not store: building pieces, structure tags, the untouched OSM
height tags and conflict flag, roadmap purpose, reference licence; the import fills them.

```
uv run python -m bns_studio.migration import [--dry-run] [--db PATH] [--root DIR] [--backup-dir DIR]
.\migrate-web.ps1 [-DryRun] [-Database PATH]     # backs an existing database up first, then imports
```

### What is imported (each file with its relative path and SHA-256 in `import_records`)

| Source | Rows |
|---|---|
| `configs/study_area.yaml` | one project per configured area with data (scene, experiment or run), its study area (WGS84 receiver and clip boxes as `/study-areas` computes them, PROJ string, centre, area, margin, role, approval, snapshot, primary variant, `config_sha256`) |
| `configs/scenarios.yaml` | the five presets (`bns.app.carriers.presets`) as technologies with generation and sources |
| `data/raw/osm/*.json` + `.meta.json` | OSM snapshots (endpoint, query, time, bbox S/W/N/E as recorded, SHA-256 checked against the metadata, ODbL) |
| `data/scenes/<area>/<variant>/` | scene builds (`bns.simulation.cache.scene_fingerprint`, quality report with non-finite numbers as null like `/quality`, the OSM snapshot named by `scene_meta.json`), every footprint (pieces sharing a building id numbered 0, 1, … in file order) with display category (synthetic rule of `api/areas.py`), `structure_tags` as recorded and `excluded_kind` (`bns.geospatial.sites.is_structure_not_building`), one `building_height_history` row each (origin `import`; method, reference, uncertainty, alternatives, warnings, the original OSM height and levels tags and the conflict flag as recorded), `buildings_rtree` bounds |
| `outputs/experiments/*.json`, `.deleted/` | experiments, radio profiles (radio, template, rx height as recorded), carriers (definition verbatim, linked to the preset technology), stations (`carriers_mode` all/explicit, `station_carriers` in order) |
| `outputs/runs/*/*/manifest.json` | runs (manifest verbatim, checksums of manifest/summary/arrays, classification `as_dict()` and result, generation, experiment and project links, `invalid` from `configs/invalidated_runs.yaml`), `result_grids` (every 2-D array; carrier ids with dots split as the API does), `result_metrics` (numeric values of each carrier's and each generation's recorded summary), `result_distributions` (sinr_db, rate_bps), `planning_results` |
| `outputs/validation/tr38901-*/summary.json` | RMSE, mean error, n per model, band and LOS class |
| `data/cache/pathgain/*/*.json` | the cache index as the metadata records it (npz not re-hashed; created = metadata file time) |
| `configs/roadmap.yaml`, `docs/references.md`, `configs/radio_system.yaml` | roadmap stages (with purpose), the registry (as `tests/unit/test_references.py` reads it, with the licence column), parameter and rate-mapping source ids |

`outputs/app_runs` is left to the job manager; result folders that are not runs (convergence, height sensitivity,
Phase 0) are listed in the report's notes.

### Rules as implemented

- **Idempotence**: a file whose path and SHA-256 were imported is skipped; every import records every file it read
  (imported, skipped, conflict, unsupported, error).
- **Experiments**: the import writes an `audit_log` row (action `import`) with the experiment's revision and a hash
  of its rebuilt configuration; a changed file is imported again only if both still match (an edit of a station
  alone is caught by the hash), otherwise it is a conflict and the database copy is kept. Keys a legacy file omits
  (the demonstration's station has no `carriers`) are recorded in that row, so `experiment_dict()` rebuilds the
  file exactly; every import compares the rebuilt dict with the file and refuses the experiment if they differ.
- **Immutable records** (runs, scenes, OSM snapshots, validation, cache entries): a changed file is a conflict, never
  merged. A run's `status`/`invalid_reason` follows `configs/invalidated_runs.yaml` (the trigger allows it).
  Configuration mirrors (technologies, roadmap, registry, parameter sources) follow their files.
- One transaction per entity (a run with its results, a scene with its buildings); report entries are written only
  after the commit. One `migration` event when an import finishes (the stream refreshes projects, experiments, runs).
- `--dry-run` imports into a temporary copy of the database and keeps only the report.
- **One run at a time**: `import_run(db, root, run_folder)` imports one run folder by the same rules (skipped when
  imported, conflict when changed; result index; links) and publishes `run.imported` (topic `run`); it returns the
  run's database id, or None without a manifest. The job supervisor calls it when a job completes. A module lock
  serialises it with the full import (a job finishing during a full import waits for it, at most the import's
  duration). A run recorded before its project or experiment existed gets those links at the next full import.

### API

`POST /api/v1/migration/import` (CSRF; 202 with the id; 409 while one runs; a background thread; an existing
database with imports is backed up first), `GET /api/v1/migration/imports` (newest first, the running one with its
live phase and counts), `GET /api/v1/migration/imports/{id}[?checksums=true]`, `GET /api/v1/projects`,
`GET /api/v1/projects/{id}` (study areas, counts of experiments, runs, scene builds and buildings, last activity =
newest recorded experiment modification or run creation, scene builds, experiments, runs). At server start the
first import starts in the background when the database holds none (on for the studio's own database;
`BNS_STUDIO_AUTO_IMPORT=1/0` forces it). Reports: `<data>/migrations/<id>.json|.md`.

### The real import (2026-11-28, schema 0002, `--db outputs/studio/phase2/migration-check-2.sqlite`, via `migrate-web.ps1`)

Report `outputs/studio/phase2/migrations/01a2201d-dbc6-7672-a3e4-f16682b00142.md`; state completed, **6.4 s**:
discover 0.6 s, scenes 2.2 s (13 fingerprints; 20,784 buildings in 1.8 s), experiments 0.05 s, runs 1.0 s, cache
index 2.5 s. Database 35 MB. (The first import into `migration-check.sqlite`, schema 0001, took 21.0 s while another
engineer's simulations ran; it could not store 10 footprints, see below.)

| Entity | Imported |
|---|---|
| projects / study areas | 3 / 3 |
| technologies | 5 |
| OSM snapshots | 2 |
| scene builds | 13 |
| buildings = every footprint of the 13 scenes (+ height history, R*Tree rows each; 125 with an original OSM height tag) | 20,784 |
| experiments (radio profiles 5, carriers 26, stations 13: 4 all, 9 explicit; station carriers 27) | 5 |
| runs (39 with a manifest: pre-classification 13, classified 9, workspace 5, workspace-mixed 12; 8 invalid) | 39 |
| result grids / metrics / distributions / site-plan rows | 1,324 / 2,359 / 298 / 35 |
| validation folders (results) | 1 (30) |
| path-gain cache entries | 2,140 |
| roadmap stages (with purpose) / registry entries (5 with a licence) / parameter-source links | 4 / 57 / 44 |
| files recorded in `import_records` | 2,334 |

- Conflicts 0, unsupported 0, errors 0. The two pieces of `way/929937600` in five older scene builds
  (`tahrir_bab_al_sharqi/{flat_9m,lognormal_10m,low_rise_2_to_4,mixed_1_to_8}-seed1`,
  `tahrir_bab_al_sharqi_v2/osm+3d_globfp`; built before the `#p` piece suffixes) are stored as pieces 0 and 1.
- Missing artifacts 7: the seven run folders without a manifest (`data-protection.md`); nothing imported from them.
- Warnings 4: work folders of interrupted runs in `data/cache/work`; three quality reports with a bare `Infinity`
  (`height_model.params.area_classes[4][0]`), stored as null.
- **Second import** (2.4 s): every entity skipped, nothing imported or updated, no conflict. `integrity_check` ok, no
  foreign-key violation.
- **Round trip**: `experiment_dict()` equals the JSON of all 5 experiments, including both mixed-generation acceptance
  experiments (explicit station carriers in order; the custom carrier `nr_3500.f3550b100` linked to `nr_3500`).
- **Legacy files untouched**: all 4,951 files of the pre-Phase-2 backup manifest
  (`outputs/studio/backups/legacy-20261128T015451Z.manifest.json`) still have their recorded SHA-256.
- **Licence**: the database holds GlobalBuildingAtlas-derived heights (`osm+gba`, CC BY-NC 4.0). It is git-ignored
  (`outputs/studio`) and must never be included in any export or distribution; a future `.bnsproj` export must
  exclude those values.

### Tests

`backend/tests/test_migration_import.py` (14) and `test_migration_api.py` (3), on a temporary tree of copied real
files (`migration_tree.py`): round trip of every experiment (mixed acceptance, explicit-empty carriers, a station
without the `carriers` key, a deleted experiment), idempotence (second import: no insert or update, row counts
unchanged, every input file's hash unchanged, integrity), re-import of a changed unedited experiment, conflicts after
an edit of the experiment or of one station carrier, a changed run file reported and not merged, the run index
(manifest, classification, grids with checksums, the API's CDF, metrics, site plans, invalid run, text backend),
incomplete runs and an orphan cache metadata file reported, buildings and height records as recorded, monuments,
reports and events, dry run, cache index and configuration mirrors, footprints sharing an id stored as pieces,
the original OSM tags, roadmap purposes and registry licences, `import_run` (twice → one row and one event; a full
import afterwards skips it and adds its project and experiment links); through the API: start, 409 while running,
CSRF, projects list and detail, the first-start import running once. Results: `uv run pytest backend/tests -q -p
no:cacheprovider` 194 passed; `uv run ruff check backend` passed; frontend `pnpm typecheck`, `pnpm lint` passed,
`pnpm test` 75 passed (with `tests/unit/projects-migration.spec.ts`). The Projects screen was checked in Chrome
(English and Arabic, a scratch server and build): database list, report, running state, refresh after the import,
no console error.

### Schema notes

Revision `0002` resolved the gaps the first import found (building pieces, structure tags, original OSM values and
conflict flag, roadmap purpose, reference licence). Still open: keys a legacy experiment omitted are kept in the
import's audit row (a JSON column would make `experiment_dict()` independent of the audit log);
`import_records.status` also takes `conflict` (comment only); a `migrations` table would let the API list imports
without reading report files.

## Phase 2 gate (2026-11-28)

| Gate item | Evidence | Status |
|---|---|---|
| Idempotent migration | real studio database: first import 27,146 entities in 3.6 s (0 conflicts, 0 unsupported, 0 errors; 7 run folders without a manifest reported as missing, 4 warnings); second import through `POST /api/v1/migration/import`: 0 imported, 2,316 files skipped, 0 conflicts (16 completed jobs linked to their runs); all five experiments rebuilt byte-for-byte equal to their JSON | met |
| Database integrity | `PRAGMA integrity_check` ok and `foreign_key_check` empty after import; 20,784 buildings = 20,784 height records = 20,784 R*Tree rows; triggers keep runs and results immutable; models and migrations compared by a drift test | met |
| API contract tests | `test_contract.py`: the committed `frontend/openapi.json` (source of the TypeScript client) equals the backend's document; every operation tagged with a success response | met |
| Job recovery, cancel/resume, crash recovery | four real Sionna runs (Jobs section): complete, cancel during a trace (committed traces kept) and resume (cached traces skipped), server killed during a run (re-attached, completed), server and run killed (interrupted, resumed); job manager tests | met |
| Refresh/reconnect | event stream replay from Last-Event-ID and `reset` (tests); Playwright: reload during and after a run | met |
| Offline tile delivery | `GET /tiles/baghdad.pmtiles` with 206/416/ETag/If-Range (tests; 2.15 ms median range); Playwright offline test: every request outside the studio's origin refused, all seven screens load, basemap read by range requests | met |
| No lost historical data | verified backup of 4,951 legacy files before Phase 2; all 4,951 checksums unchanged after the imports; no legacy file written; the partial development database set aside (below), not deleted | met |
| Integration | real run through the API on the studio database: queued → running → 3 traces (1 worker retry) → completed in 63 s → run imported automatically (`run_id` set) → `run.imported` event | met |

Checks run: `uv run pytest` (unit + backend), `uv run ruff check backend`, `pnpm typecheck`, `pnpm lint`,
`pnpm test` (75), `pnpm exec vite build`, Playwright 23 against the production build. Numbers in
`docs/implementation-plan.md`.

**Found during integration.** The studio's own database had been created during development by an earlier
version of the importer; that import stopped part-way and, since files already recorded are skipped, the later
importer could not complete it (10 footprints of two-piece buildings and the cache index were missing). As the
database held only data derived from the legacy files (no edits), it was copied with the backup API and the
original files moved to `outputs/studio/backups/bns-partial-dev-import-20261128T031412Z/` (nothing deleted), and a
complete import ran on the next start. **Open for Phase 3** (before the database becomes the place where edits
are made): records must carry the importer version so a newer importer completes what an older one recorded,
instead of skipping it.

## Independent review of Phase 2 (2026-11-28)

A separate read-only review (security, integrity, concurrency, recovery, scientific integrity) of
`checkpoint/pre-phase2..1d614fd`. Its verifications (path handling incl. UNC probes, Host/CSRF/Origin, no SQL
injection, download header encoding, Range edge cases, SSE resource use with 200 streams, job state machine,
importer conflict rules, carrier modes, classifications copied, licences) found no defect there. Findings and what
was done (commit `46ae9be` unless noted):

| # | Finding | Severity | Resolution |
|---|---|---|---|
| 1 | A failed upgrade was not rolled back (pysqlite commits before each DDL statement) and blocked every later start; backups in the same second collided | major | every revision in one explicit transaction on its own connection; only violations the upgrade adds refuse it; unique backup names (tests: rollback and same-second retry, older violations) |
| 2 | The command line could migrate and import under a running server; two processes could import at once | major | OS import lock per database (released when a process dies); the CLI refuses a database a live server uses (exit 2); a server refuses to migrate under another live server |
| 3 | A killed import left a partial database with no trace, and the start-up import never ran again | major | a `running` report is on disk before the import starts; at start, reports left running are marked interrupted and the import continues |
| 4 | A completed job whose import was lost was never imported | major | sweep at start and after each adoption (once per job and process); real database: 17 of 23 completed jobs linked, the 6 others are the runs whose manifests were deleted on 2026-11-27 (`data-protection.md`) — correctly left unlinked |
| 5 | Runs mutable beyond invalidation; results deletable | minor | revision 0005 |
| 6 | Range / Last-Event-ID with > 4,300 digits gave 500 | minor | at most 18 ASCII digits, otherwise ignored |
| 7 | A run that never stops after a cancel held the queue forever | minor | terminated after 600 s (only the recorded process and its workers), cancelled with the reason |
| 8 | Crash window in `workspace_runs.start` | minor | documented above (core, not changed) |
| 9 | The lease could expire during a tick that waited for an import | minor | runs are imported on a linker thread |
| 10 | `job_links` changes jobs without an event | minor | linked through the ORM (revision + 1) with a job event and a `job.run_linked` stream event (Phase 3 follow-up) |
| 11 | Absolute paths in the migration API | minor | shown relative to the project root |
| 12 | The experiment round-trip compares values, not types | minor | compared as canonical JSON (100 ≠ 100.0, True ≠ 1); a full import of the real tree passes (9 experiments, 0 conflicts or errors) |
| 13 | Seven tabs exhaust the browser's six connections per origin | minor | a tab hidden for 60 s closes its stream (`paused`) and reopens from the last id when shown |
| 14 | A restored database is not detected on reconnection | minor | `hello`/`reset` carry the server instance id (a restore needs a stopped server); the client refetches every query when it changes |

Real database after the fixes: schema 0005 (backup `bns-20261128T034830Z.sqlite`), integrity ok, no foreign-key
violations. Tests: backend 214 passed (the two contract tests then failed only on Phase 3 endpoints still being
written, not yet in the generated client).
