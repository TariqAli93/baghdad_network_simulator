# Phase 5 — Data management

Record of the data-management part of Phase 5 (Engineer 2), 2026-11-29, branch `feature/local-web-studio`,
uncommitted work on HEAD `fd88bce`. Requirements: `.bnsproj` project import/export; CSV, GeoJSON and KML station
import; building observation records and photographs; the storage panel and safe cache cleanup; artifact integrity
checks; backup and recovery; import/export security validation; provenance, immutable inputs, manifests and
checksums preserved; referenced artifacts never deleted and historical data never overwritten. A2 (the offline
basemap of a new area) is included. Revised after the independent Phase 5 review (2026-11-29): the import is
checked whole before anything is written and rolled back on failure, scene builds are never changed in place, runs
and experiments must be the archive's own, forged cache entries and photographs are refused, metadata stripping keeps
only what a decoder needs, GBA-derived experiments stay out, the cleanup references every manifest and journals
first, restore refuses any other user of the database and journals first; the claims below are the corrected ones.

## Files

| Layer | Files |
|---|---|
| Core | `src/bns/app/station_import.py` (new); `tests/unit/test_station_import.py` |
| Backend | `api/data.py` (routes; the background artifact check after start-up; the basemap lock), `services/archive.py`, `services/storage.py` (new); `artifacts.py` (verify, retire, restore; reconcile reads sizes, hashes on request); `backup.py` (studio backup, list, verify, guarded and journaled restore, CLI); `api/areas.py` + `services/areas.py` (photographs, the `method` column); `services/dataset_builds.py` (scheduled jobs); `tiles/prepare.py` (never replaces) |
| Tests | `backend/tests/test_phase5_archive.py`, `test_phase5_storage.py`, `test_phase5_backup.py`, `test_phase5_photos.py`, `test_phase5_integrity.py`, `test_phase5_data_api.py`, `test_phase5_basemap.py`, `test_phase5_build_schedule.py`; helpers `archive_tree.py`, `export_tree.py` (extended) |
| Tools | `backend/tools/serve_phase5_root.py` (a studio on a temporary root for the e2e tests); `backend/tools/phase5_data_check.py` → `docs/web-studio/phase5-data-check.json` (export, start-up and restore-scan figures) |
| Frontend | `features/data/` (`DataDialog`, `StoragePanel`, `ArchivePanel`, `BackupsPanel`, `BasemapPanel`, `StationImportPanel`, `schemas.ts` (Zod), `api.ts`, locales); `app/SettingsDialog.vue` (the storage entry opens the data dialog); `features/study-area/ObservationEditor.vue`, `api.ts` (method and photograph), locales; unit `tests/unit/data-schemas.spec.ts`; e2e `phase5-data-storage`, `phase5-data-archive`, `phase5-data-photo` |
| Docs | this record; `docs/assumptions.md` §13 (the observation method row) |

## Endpoints (`/api/v1/data`, plus two in `/study-areas`)

`GET storage`, `GET|POST cleanup/{work_folders|exports|pathgain_unreferenced}`, `GET recycle`,
`POST recycle/{batch}/restore`, `POST recycle/{batch}/empty`, `POST integrity`, `GET|POST backups`,
`POST backups/{name}/verify`, `POST archives/export`, `POST archives/inspect`, `POST archives/import`,
`POST station-import/preview`, `GET|POST basemap`; `POST|DELETE study-areas/{area}/observations/{id}/photo`.
Every write needs the session token; ids (batches, backups, areas) are matched against patterns or listings, never
joined into paths. Uploads are limited by the server's request limit (200 MB, `settings.max_upload_bytes`).

## The `.bnsproj` archive

A ZIP, format `bns-project-archive`, schema version 1:

```
EXPORT.json                         every file (path, bytes, SHA-256, kind); commit; engine versions (Python, studio,
                                    sionna-rt, mitsuba, drjit, numpy, pyproj, shapely); the area's definition
                                    (configs/study_area.yaml entry and its hash); each run's classification, label,
                                    engine versions and invalid reason; experiments; snapshots (SHA-256); scene builds
                                    (fingerprint, quality-report and buildings SHA-256); cache counts; what was left out
database.json                       project, study area, snapshots, scene builds, experiments, runs, observations
experiments/<id>.json               the experiment files
runs/<mode>/<run id>/<file>         whole run folders: arrays (.npz), manifest, summary, tables, figures
raw/osm/<snapshot>.json|.meta.json|.source.osm, raw/heights/3d_globfp/<snapshot>.*, raw/heights/<area>/*.csv
scenes/<area>/<variant>/...         scene builds of the runs and experiments (optional)
cache/pathgain/<kk>/<key>.json|.npz the path-gain cache entries the runs recorded (optional)
photos/<sha256>-<name>              observation photographs
```

It is written in the artifact store's staging folder, unpacked and checked exactly as an import would check it
(`staged_archive`, in a staging tree that is removed) and published atomically (kind `project`). GlobalBuildingAtlas
per-building values never enter: runs (`bns.reporting.report.gba_derived`), **experiments** (the same test on their
area and variant, and `scene_has_gba` of their scene) and scene variants whose height provenance names GBA,
`data/raw/heights/gba` and the evaluation tables are left out and named in `EXPORT.json` (`excluded`, `gba`); an
import refuses any GBA path, run, experiment or scene. Only path-gain entries an import accepts are exported (the
others are named in `excluded`).
Measured on this PC by `backend/tools/phase5_data_check.py` (`docs/web-studio/phase5-data-check.json`, 2026-11-29):
the study district exports to 46.6 MB (3,629 files: 35 runs, 6 experiments, 1,611 cache entries, the snapshot, the
3D-GloBFP extract, four scene builds) in 5.96 s including its import check; the import check alone takes 2.85 s.

### Import rules

Nothing is written into the project tree or the database before everything is valid:

1. **The ZIP** (`validate_archive`): archive size (4 GiB), entry count (20,000), total uncompressed size (8 GiB),
   per-entry size (2 GiB), compression ratio 200:1 per entry above 1 MiB **and for the whole archive** (many small
   entries), bytes actually decompressed against the declared size, encryption and compression methods (stored and
   deflated only); entry names: no absolute path, drive letter, UNC path, colon, `..`, `.`, empty component,
   backslash, control character, **trailing dot or space, Windows device name** (`con.json`, `nul`, `COM1.json`, …);
   **no two names that differ only in case**; no symbolic links, no duplicates, every name inside the folder
   whitelist and the archive's own area; the `EXPORT.json` and `database.json` schemas (records, lists of records,
   photo records); every file listed and every listed file present; every SHA-256. Every entry is **streamed** into
   a staging tree under `<data>/archives/s/<id>/` (outside the project tree) while it is hashed; the free disk space
   is checked first. A malformed ZIP or record (overlapped entries, a lying CRC or size, `project` as a list,
   `database.json` as a list, observations that are not records) is a 422, never a 500.
2. **The contents, read through the core** (`check_contents`): the study area configured here with the same
   definition (centre, receiver area, margin, snapshot); every run folder parses through `results.load_run`, is
   complete (its arrays), names its own folder, mode and **the archive's study area**, is not GBA-derived and is
   listed in `EXPORT.json`; every experiment parses through `Experiment.from_dict`, has an experiment's fields,
   **`experiment_id` equals its file name**, names the archive's area and is listed; snapshot files are the area's
   snapshot; every scene variant has its `scene.xml`, the fingerprint `EXPORT.json` records and no GBA provenance;
   every **path-gain entry** is named by a run of the archive, lies in its key's folder (`kk == key[:2]`), is
   complete, records its own key and the SHA-256 of its array, and its job record recomputes the key
   (`PropagationJob.from_dict(job).key()`; every one of the 2,170 entries on this PC does); every **photograph**
   passes the studio's own checks (`photo_type`, `strip_metadata`, `_check_image`) and is stored stripped; no
   photograph is unreferenced; every **observation** passes the API's model (`ObservationValues`, strict) and the
   service's checks (`_clean_fields`, `_validate`: printable text, lengths, date, height and storeys), names a valid
   building once, with a known status.
3. **The plan**: each item — a file, a whole run folder, **a whole scene variant folder** (absent, or identical, or a
   conflict: a scene build is never changed in place), a cache entry (both files) — absent → written; identical →
   skipped; anything else → a conflict. **Any conflict refuses the whole import** (chosen over "a new id": runs,
   snapshots, scenes and cache entries are immutable records whose id is their identity, and a re-identified
   experiment would leave its runs pointing at the local one; the user duplicates or renames here first).
4. **Under the cross-process import lock** (busy → refused, nothing written): files are hard-linked into place
   (`os.link` never replaces), folders renamed into place whole; the legacy importer mirrors them into the database
   (`run_import`); each placed run and experiment must have its row. Any failure in this step **rolls back** every
   placed file and folder, the folders made for them, the rows the importer made from them (experiments, scene
   builds, snapshots, cache index, their import records) and the photographs published — except a run the importer
   already recorded: runs are never deleted (migration 0005), so it stays with its folder, the error names it, and
   importing the archive again completes the import. Then observations, photographs and provenance are written in
   **one transaction**; if that fails, none of them is recorded and importing the archive again records them
   (provenance once per record and archive: `<data>/archives/pending/<sha>.json` remembers what an unfinished
   attempt placed). Every imported run, experiment and observation gets an audit row `{archive, archive_sha256,
   export_created_utc, source_commit, imported}`; a report is written to `<data>/archives/imports/`. Re-importing a
   completed archive writes nothing (no file, no row, no event).

### Security tests (`test_phase5_archive.py`; each refusal leaves the tree, every database table and the store unchanged)

| Attack | Answer |
|---|---|
| `../evil.txt`, `experiments/../../x.json`, `..\evil.txt` (read as `/` by zipfile on Windows) | `unsafe_name` |
| `/etc/passwd`, `C:/Windows/win.ini`, `//server/share/x.json` | `unsafe_name` |
| `runs/development/r/./manifest.json`, a control character in a name | `unsafe_name` |
| `extra.ply.`, `extra.ply ` (trailing dot or space), `con.json`, `aux.json`, `COM1.json`, `lpt9.json`, `nul`, `prn.ply` | `unsafe_name` |
| `experiments/Zz-case.json` + `zz-case.json`; `meshes/Extra.ply` + `extra.PLY` | `duplicate` |
| `outputs/runs/...`, `configs/study_area.yaml`, a run sub-folder, another area's scene | `not_allowed` |
| `raw/heights/gba/...`, `.../gba_buildings.csv` | `gba_content` |
| a symbolic-link entry | `symlink` |
| 50 MiB of zeros; 64 entries of 1 MiB of zeros (each exempt, the whole archive not); total over the limit; too many entries; archive over the size limit | `zip_bomb`, `too_many_entries`, `too_large` |
| a wrong SHA-256; a file not listed; a listed file missing; schema 99; a duplicate entry; not a ZIP; no EXPORT.json | `checksum`, `unlisted`, `missing_file`, `schema`, `duplicate`, `not_zip`, `missing_export` |
| overlapped entries, a lying CRC, a lying size; `project` as a list; files that are not records; `database.json` as a list; observations, `study_area` or a photo that are not records | `damaged` / `not_zip` / `schema` (422; also through the API) |
| a photo record whose file is not in the ZIP; a photo that is not an image (a JPEG signature with junk, SVG); an unreferenced photo | `missing_file`, `invalid_photo` |
| `height_m: "tall"`, a negative height, an unknown method class, `observed_at: "yesterday"`, a 3,000-character note, `levels: "seven"`, status `deleted`, building `../../etc`, a control character | `invalid_observation` |
| a run whose manifest names `tahrir_bab_al_sharqi_v2` in a study-district archive; an experiment of another area | `other_area` |
| a run without its arrays, a manifest that is a list, a manifest naming another run id | `invalid_run` |
| an experiment whose `experiment_id` differs from its file name; `[1, 2]`; `{"experiment_id": ...}` only; not JSON | `invalid_experiment` |
| a cache entry no run names, outside its key's folder, recording another key, with another array, whose job record gives another key, half an entry | `invalid_cache` |
| an extra mesh in an existing scene variant (fingerprint recorded) / not recorded | `conflicts` (the scene untouched) / `invalid_scene` |
| an experiment changed here; the area defined differently; the import lock held elsewhere | `conflicts` (409), `area_differs`, `busy` |
| the database import fails after the files were placed | everything rolled back (tested) |
| the importer recorded the run, then the import fails | rolled back except the run and its folder; importing again completes it (tested) |
| the last step fails | nothing of it recorded; importing again records it once (tested) |
| a tampered archive through the browser (e2e) | refused at inspection |


### Round-trip evidence

`test_round_trip_into_a_fresh_root_keeps_every_checksum_and_the_same_rows`: the demonstration project (run with
arrays, experiment, snapshot, 3D-GloBFP extract, scene, its path-gain entries, an observation with a photograph) is
imported into a temporary root A, exported, and imported into a fresh root B. Every file under `outputs/runs`,
`outputs/experiments`, `data/raw`, `data/scenes`, `data/cache` has the same SHA-256 in A and B; the database rows by
natural key are equal (runs: kind, class, manifest/summary/arrays SHA-256, status, experiment, scene fingerprint;
experiments; snapshots; scene builds; cache index; observations with the photograph's SHA-256); provenance audit rows
exist for the run, the experiment and the observation; a second import writes nothing and the rows stay equal.

## Station import

`bns.app.station_import`: `read_points` (CSV with `lon,lat` or `x,y` and optional `name`, `height_m`; GeoJSON points;
KML placemarks; 2 MiB, 500 rows; KML refused when it declares a document type or entities, before parsing — the
Phase 3 expat approach) and `place_points`, which places every point through `ws.place` after the existing stations
and the rows before it, so roofs, monuments and open ground follow the core. Refused rows carry the core's codes
(`outside`, `monument`, `rooftop_only`, `height_needed`) or the reader's (`missing_coordinates`, `not_a_number`,
`out_of_range`, `not_a_point`, `bad_properties` (GeoJSON properties that are not an object, such as `[1]`: a reason on
its row, never a server error), `bad_height`, `duplicate`: the same roof, or an open-ground point within 0.5 m, as
another station). A KML altitude or GeoJSON z is never used as an antenna height. `POST /data/station-import/preview`
answers the placed stations (nothing saved); the frontend validates the answer with Zod (`stationImportSchema`:
counts, placed-or-refused, unique station ids) before showing or applying it.

**Integration (Studio engineer):** mount `features/data/StationImportPanel.vue` with `experiment-id` and, for an
unsaved design, `config` (the configuration object); it emits `apply(stations)`, the accepted stations in file order
as `bns.app.workspace.Station` dictionaries — apply them as one undoable edit. Station ids follow `ws.next_id` after
the stations the preview saw; if the design changed meanwhile, preview again.

## Observation photographs and the method column (A12, schema 0006)

A JPEG or PNG recognised by its bytes (never the name or declared type), at most 15 MiB, decodable by Pillow within
60 megapixels (a decompression-bomb guard). **Metadata is stripped losslessly by keeping only what a decoder needs**
(`services/areas.py`, revised after the Phase 5 review, which found GPS data surviving after the first scan):

- JPEG: the primary image only, parsed segment by segment from SOI to its EOI — the frame (SOF0–15), the tables
  (DHT, DQT, DAC, DRI, DNL, DHP, EXP) and every scan with its entropy-coded data (RSTn included). Every APPn segment
  (APP0 JFIF/JFXX thumbnails, APP1 Exif with GPS and XMP, APP2 ICC/MPF, APP13 IPTC, APP14 Adobe, …), comments and
  JPGn extensions are dropped **wherever they appear** (also between and after scans), and **everything after the
  primary image's EOI** (an MPO second frame with its own Exif, appended HTML or scripts) is dropped. The ICC profile
  goes with APP2 (colour management only).
- PNG: only the chunks of `PNG_KEEP` — IHDR (first), PLTE, IDAT, IEND, tRNS, gAMA, cHRM, sRGB, iCCP, sBIT, pHYs; text
  (`tEXt`, `zTXt`, `iTXt`), `eXIf`, `tIME`, private chunks (`zxIf`, …), C2PA (`caBX`) and anything after IEND are
  dropped.

Tests (`test_phase5_photos.py`): an MPO-style second frame with a GPS IFD, HTML after EOI, APP1 Exif with GPS and a
comment inserted between and after the scans of a progressive JPEG, PNG `zxIf`/`caBX`/text chunks and trailing bytes:
no Exif, GPS IFD or fixture string remains, Pillow sees no Exif, the pixels are unchanged, only whitelisted segments
and chunks are left; truncated or reordered structures are refused. Chosen because the GPS position of a photograph
is where the observer stood (personal data), while the building's position is its footprint; who, when and how are
recorded in the observation. The image is an artifact (kind `photo`, a row in the `artifacts` table) linked by
`building_observations.photo_artifact_id` (optimistic revision); unlinking keeps the file (photographs are never
deleted or offered by a cleanup). An archive's photographs go through the same checks and are stored stripped. The
observation's free-text `method` (since revision 0006) is recorded, shown in the editor and written to the exported
observations file (`docs/assumptions.md` §13).

## Storage and safe cleanup (A16)

Categories (measured on this PC, read-only, 2026-11-29, before the review's reference fix): path-gain cache
referenced by run manifests 20.3 MB (2,019 entries); 10.4 MB (139 entries) named by no run manifest — **18 of them
are named by `outputs/validation/*/manifest.json` (jobs as a dict) or by the antenna-placement `edge_jobs`**, which
the first version missed: with the fix, **121 entries (10.1 MB) of 2,170 are unreferenced** (re-measured read-only
on 2026-11-29); trace work folders 3 abandoned, 28.9 kB; export artifacts 0; photographs 0; database
51.3 MB; backups 339.2 MB; scenes 30.2 MB; compiled kernels 25.8 MB; downloaded height datasets 583.7 MB; run
folders 74.4 MB; raw data 2.4 MB; offline basemaps 3.2 MB.

Offered: work folders of traces whose process is gone and that were idle 10 minutes; export artifacts no database
row references; path-gain entries **no manifest names: every `manifest.json` under `outputs/runs` and
`outputs/validation`, at any depth, every 64-hex value in it at any depth** (run `jobs[].key`, validation jobs as a
dict of bands, antenna-placement `edge_jobs`; a hash that is not a key only keeps nothing extra). An experiment shown
without a run may use an unreferenced entry and would need tracing again (stated in the panel). **A path-gain cleanup
is refused (409 `busy`) while a workspace run is active (`bns.app.workspace_runs.active`) or a job is queued
(scheduled ones included), running or cancelling.** Never offered: runs, experiments and `.deleted/`, raw data,
backups, scenes, the database, photographs, referenced artifacts (`guard()` refuses any path outside the three
cleanable roots).

**Chosen behaviour:** a cleanup moves to a recycle batch (`<data>/recycle/<UTC>-<category>-<id>/`), restorable;
space is freed only when the user empties a batch. **The journal `RECYCLE.json` is written before the first move
(state `moving`, every planned item) and after every item (the files it moved)**. A move that fails — a file held
open (WinError 32) — moves everything back and removes the batch (409 `in_use`, naming the file: nothing moved);
if moving back fails too, the batch stays listed as `incomplete` with the files it holds, and restore puts them back
(an interrupted `moving` batch likewise). Each move and emptying needs the count and size the user confirmed (409
when they changed) and is audited; restoring is refused when an original place is taken; only a complete
(`recycled`) batch can be emptied. Tests (`test_phase5_storage.py`): validation and edge-job references, `busy` for
each job state and an active workspace run, a really held-open file rolled back, a failing move-back left restorable.

## Integrity, backup and recovery

`ArtifactStore.verify` hashes every artifact against its record on demand (`POST /data/integrity`). **The start-up
`reconcile` reads sizes only** (no file is hashed before the server serves); every SHA-256 is then verified **in a
background thread after start-up** (`api/data.py`, `app.state.artifacts_verify`): damaged files are named in a
warning (`checksum_failed`) and in `POST /data/integrity` (`background`). Damaged and missing files are reported,
never deleted, moved or re-recorded. Measured (`phase5-data-check.json`, 200 synthetic artifacts, 419 MB): the
start-up reconcile 0.021 s (hashing every file: 0.405 s), the server starts in 0.12 s, the background check
completes in 0.41 s; on this PC's SSD with the files in the OS cache the difference is small, and it grows with the
store and a cold disk.

A studio backup (`POST /data/backups`, or `python -m bns_studio.backup studio`) is a folder
`backups/backup-<UTC>/` with `bns.sqlite` (SQLite online backup, `integrity_check`), `experiments.zip` (every
experiment file, `.deleted/` included) and `BACKUP.json` (sizes, SHA-256, every experiment file's SHA-256, the schema
revision); it is verified when written and on demand. **Restore** is a command with the studio stopped:
`uv run python -m bns_studio.backup restore backup-<UTC>`. It refuses, nothing moved, while a server holds the
database's lease (`jobs.supervisor.server_holding`), **another process holds the import lock** (`migration.lock`,
then held by the restore itself), **a job's process is alive** (running or cancelling rows with a live pid), or
**any other Python process has the database or its WAL files open** (psutil, 0.33 s on this PC). It verifies the
backup and **writes the journal `RESTORE.json` first** (state `started`), then moves the current database (and its
WAL files) and every experiment file that differs from the backup into `backups/pre-restore-<UTC>/`, updating the
journal after every step, puts the backed-up files in place and ends with state `completed`; a failure is recorded
(state `failed`, the error, what was moved aside). Tests (`test_phase5_backup.py`): back up, change, restore: the
experiment tree and the rows equal the backed-up state and everything replaced is kept; a damaged copy fails
verification; a server lease, an import lock held by another process, another process with the database open and a
live job process each refuse; a copy failing half-way leaves the journal `failed` and the old database kept.

## Offline basemap (A2)

`POST /data/basemap {area, confirm: true}` prepares `data/tiles/<area>.pmtiles` from the area's clip box plus
3 km with `bns_studio.tiles.prepare` (the newest public Protomaps build, range requests), in a background thread,
**one at a time (the check and the start are one locked step)**; without `confirm` it is refused. **An existing
archive is never replaced**: `prepare` refuses an existing archive or record, writes both next to their targets and
hard-links them into place, so a file that appears meanwhile is kept and the preparation fails (only the command
line's explicit `--replace` replaces). The Basemap tab asks for the confirmation and states that it goes online.
Tests (`test_phase5_basemap.py`) use a mock range server or replace the network function (`storage.fetch_basemap`):
an existing archive kept, an archive appearing meanwhile kept with nothing left behind, eight simultaneous requests
start one preparation (202) and refuse seven (409). No test calls the network.

## Scene builds and scheduled jobs (review item in `services/dataset_builds.py`)

A scene build is refused while a simulation competes for the CPU: a job running or cancelling, or queued and due
(`not_before` empty or past — the supervisor's own rule). A job scheduled for later (A17) no longer blocks every
build (`test_phase5_build_schedule.py`: queued without a schedule, due, three days ahead, running, cancelling,
completed, failed).

## Tests and results

See the final report of this work (the counts change with every review round; the commands are in `CLAUDE.md` and
the Phase 5 brief).

## Open issues

- Uploads through the browser are limited to 200 MB (`settings.max_upload_bytes`); a larger archive (many runs with
  their cache) needs a command-line import (not written yet).
- The import needs the area configured here with the same definition; moving a project to a computer without the
  area means creating the area first (its snapshot name must match).
- A run the importer recorded cannot be rolled back (runs are never deleted, migration 0005): a failure after that
  point keeps the run and its folder and is completed by importing the archive again.
- Recycling path-gain entries leaves their rows in the `pathgain_cache` index (an index of files; the next import
  reports the missing files); restoring a batch brings the files back.
- The station-import panel is mounted by the Studio engineer (not covered by an e2e test here; the API is).
