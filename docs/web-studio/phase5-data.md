# Phase 5 — Data management

Record of the data-management part of Phase 5 (Engineer 2), 2026-11-29, branch `feature/local-web-studio`,
uncommitted work on HEAD `fd88bce`. Requirements: `.bnsproj` project import/export; CSV, GeoJSON and KML station
import; building observation records and photographs; the storage panel and safe cache cleanup; artifact integrity
checks; backup and recovery; import/export security validation; provenance, immutable inputs, manifests and
checksums preserved; referenced artifacts never deleted and historical data never overwritten. A2 (the offline
basemap of a new area) is included.

## Files

| Layer | Files |
|---|---|
| Core | `src/bns/app/station_import.py` (new); `tests/unit/test_station_import.py` |
| Backend | `api/data.py` (routes), `services/archive.py`, `services/storage.py` (new); `artifacts.py` (verify, retire, restore; reconcile hashes every file); `backup.py` (studio backup, list, verify, restore, CLI); `api/areas.py` + `services/areas.py` (photographs, the `method` column) |
| Tests | `backend/tests/test_phase5_archive.py`, `test_phase5_storage.py`, `test_phase5_backup.py`, `test_phase5_photos.py`, `test_phase5_integrity.py`, `test_phase5_data_api.py`; helpers `archive_tree.py`, `export_tree.py` (extended) |
| Tools | `backend/tools/serve_phase5_root.py` (a studio on a temporary root for the e2e tests) |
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

It is written in the artifact store's staging folder, validated by the same `validate_archive` an import uses, and
published atomically (kind `project`). GlobalBuildingAtlas per-building values never enter: runs and scene variants
whose height provenance names GBA (`bns.reporting.report.gba_derived`), `data/raw/heights/gba` and the evaluation
tables are left out and named in `EXPORT.json` (`excluded`, `gba`); an import refuses any GBA path.
Measured on this PC: the study district exports to 44.6 MB (3,595 files: 34 runs, 6 experiments, 1,599 cache
entries, the snapshot, the 3D-GloBFP extract, the scene builds) in 2.6 s.

### Import rules

Validation before anything is written: archive size (4 GiB), entry count (20,000), total uncompressed size (8 GiB),
per-entry size (2 GiB) and compression ratio (200:1 above 1 MiB), bytes actually decompressed against the declared
size; entry names (no absolute path, drive letter, UNC path, `..`, `.`, empty component, backslash, control
character), no symbolic links, no duplicates, every name inside the folder whitelist and the archive's own area;
`EXPORT.json` format and schema version; every file listed and every listed file present; every SHA-256; the
study area configured here with the same definition (centre, receiver area, margin, snapshot).
Plan: each target absent → written; present with the same content → skipped; present with another content → a
conflict. **Any conflict refuses the whole import**, nothing written (chosen over "a new id": runs, snapshots, scenes
and cache entries are immutable records whose id is their identity, and a re-identified experiment would leave its
runs pointing at the local one; the user duplicates or renames here first). Files are written beside their target
and hard-linked into place (`os.link` never replaces); run folders are assembled in a hidden folder and renamed into
place. The legacy importer then mirrors everything into the database (`run_import`, under the cross-process
`migration.lock`); observations and photographs are added; every imported run, experiment and observation gets an
audit row `{archive, archive_sha256, export_created_utc, source_commit, imported}` and a report is written to
`<data>/archives/imports/`. Re-importing the same archive writes nothing.

### Security tests (`test_phase5_archive.py`, each answer before anything is written)

| Attack | Answer |
|---|---|
| `../evil.txt`, `experiments/../../x.json`, `..\evil.txt` (read as `/` by zipfile on Windows) | `unsafe_name` |
| `/etc/passwd`, `C:/Windows/win.ini`, `//server/share/x.json` | `unsafe_name` |
| `runs/development/r/./manifest.json`, a control character in a name | `unsafe_name` |
| `outputs/runs/...`, `configs/study_area.yaml`, a run sub-folder, another area's scene | `not_allowed` |
| `raw/heights/gba/...`, `.../gba_buildings.csv` | `gba_content` |
| a symbolic-link entry | `symlink` |
| 50 MiB of zeros (ratio > 200:1); total over the limit; too many entries; archive over the size limit | `zip_bomb`, `too_many_entries`, `too_large` |
| a wrong SHA-256; a file not listed; a listed file missing; schema 99; a duplicate entry; not a ZIP; no EXPORT.json | `checksum`, `unlisted`, `missing_file`, `schema`, `duplicate`, `not_zip`, `missing_export` |
| an experiment changed here; the area defined differently | `conflicts` (409, nothing written, the tree unchanged), `area_differs` |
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
`out_of_range`, `not_a_point`, `bad_height`, `duplicate`: the same roof, or an open-ground point within 0.5 m, as
another station). A KML altitude or GeoJSON z is never used as an antenna height. `POST /data/station-import/preview`
answers the placed stations (nothing saved); the frontend validates the answer with Zod (`stationImportSchema`:
counts, placed-or-refused, unique station ids) before showing or applying it.

**Integration (Studio engineer):** mount `features/data/StationImportPanel.vue` with `experiment-id` and, for an
unsaved design, `config` (the configuration object); it emits `apply(stations)`, the accepted stations in file order
as `bns.app.workspace.Station` dictionaries — apply them as one undoable edit. Station ids follow `ws.next_id` after
the stations the preview saw; if the design changed meanwhile, preview again.

## Observation photographs and the method column (A12, schema 0006)

A JPEG or PNG recognised by its bytes (never the name or declared type), at most 15 MiB, decodable by Pillow within
60 megapixels (a decompression-bomb guard). **Metadata is stripped** losslessly: JPEG APP1 (Exif with GPS, device,
serial numbers; XMP), APP3–APP13, APP15 and comments; PNG `eXIf`, `tEXt`, `zTXt`, `iTXt`, `tIME`. Chosen because
the GPS position of a photograph is where the observer stood (personal data), while the building's position is its
footprint; who, when and how are recorded in the observation. Pixels are unchanged (tested). The image is an
artifact (kind `photo`, a row in the `artifacts` table) linked by `building_observations.photo_artifact_id`
(optimistic revision); unlinking keeps the file (photographs are never deleted or offered by a cleanup). The
observation's free-text `method` (since revision 0006) is recorded, shown in the editor and written to the exported
observations file; the empty-method workaround is gone (`docs/assumptions.md` §13 updated).

## Storage and safe cleanup (A16)

Categories (measured on this PC, read-only, 2026-11-29): path-gain cache used by recorded runs 20.3 MB (2,019
entries); **unused by any recorded run 10.4 MB (139 entries, offered)**; trace work folders **3 abandoned, 28.9 kB
(offered)**; export artifacts 0 (offered when present); photographs 0; database 51.3 MB; backups 339.2 MB; scenes
30.2 MB; compiled kernels 25.8 MB; downloaded height datasets 583.7 MB; run folders 74.4 MB; experiments 10 files;
raw data 2.4 MB; offline basemaps 3.2 MB; recycle 0.

Offered: work folders of traces whose process is gone and that were idle 10 minutes; export artifacts no database
row references; path-gain entries no recorded run names (an experiment shown without a run may use them and would
need tracing again — stated in the panel). Never: runs, experiments and `.deleted/`, raw data, backups, scenes, the
database, photographs, referenced artifacts (`guard()` refuses any path outside the three cleanable roots).
**Chosen behaviour:** a cleanup moves to a recycle batch (`<data>/recycle/<UTC>-<category>-<id>/RECYCLE.json` with
every file's size and SHA-256 and its original place), restorable; space is freed only when the user empties a batch.
The final gain is the same and a mistake in between costs nothing. Each move and emptying needs the count and size
the user confirmed (409 when they changed) and is written to the audit log; restoring is refused when an original
place is taken.

## Integrity, backup and recovery

`ArtifactStore.verify` hashes every artifact against its record on demand (`POST /data/integrity`); the start-up
`reconcile` now also hashes every file (`verified`, `checksum_failed`). Damaged and missing files are reported,
never deleted, moved or re-recorded.

A studio backup (`POST /data/backups`, or `python -m bns_studio.backup studio`) is a folder
`backups/backup-<UTC>/` with `bns.sqlite` (SQLite online backup, `integrity_check`), `experiments.zip` (every
experiment file, `.deleted/` included) and `BACKUP.json` (sizes, SHA-256, every experiment file's SHA-256, the schema
revision); it is verified when written and on demand. **Restore** is a command with the studio stopped:
`uv run python -m bns_studio.backup restore backup-<UTC>`. It refuses while a server process holds the database
(`jobs.supervisor.server_holding`), verifies the backup, moves the current database (and its WAL files) and every
experiment file that differs from the backup into `backups/pre-restore-<UTC>/` (with `RESTORE.json`), then puts the
backed-up files in place. Test (`test_phase5_backup.py`): back up, edit an experiment, add one, rename a database
row, restore: the experiment tree and the rows equal the backed-up state, and the edited and added files and the
replaced database are in `pre-restore-…`; a damaged copy fails verification; a running server refuses the restore.

## Offline basemap (A2)

`POST /data/basemap {area, confirm: true}` prepares `data/tiles/<area>.pmtiles` from the area's clip box plus
3 km with `bns_studio.tiles.prepare` (the newest public Protomaps build, range requests), in a background thread,
one at a time; an existing archive is never replaced; without `confirm` it is refused. The Basemap tab asks for the
confirmation and states that it goes online. Tests replace the network function (`storage.fetch_basemap`); no test
calls the network.

## Tests and results (2026-11-29)

- Core: `test_station_import.py` 15 passed.
- Backend Phase 5: `test_phase5_archive.py` 23, `test_phase5_storage.py` 4, `test_phase5_backup.py` 3,
  `test_phase5_photos.py` 3, `test_phase5_integrity.py` 3, `test_phase5_data_api.py` 4 — all passed.
- Frontend unit: `data-schemas.spec.ts` 4 passed; typecheck, lint clean.
- Playwright (Chrome) on a temporary root (`serve_phase5_root.py`, port 8651): `phase5-data-storage` (2),
  `phase5-data-archive` (1), `phase5-data-photo` (1) passed.
- Full suites: see the final report of this work.

## Open issues

- Uploads through the browser are limited to 200 MB (`settings.max_upload_bytes`); a larger archive (many runs with
  their cache) needs a command-line import (not written yet).
- The import needs the area configured here with the same definition; moving a project to a computer without the
  area means creating the area first (its snapshot name must match).
- Recycling path-gain entries leaves their rows in the `pathgain_cache` index (an index of files; the next import
  reports the missing files); restoring a batch brings the files back.
- The station-import panel is mounted by the Studio engineer (not covered by an e2e test here; the API is).
