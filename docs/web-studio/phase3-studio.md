# Local Web Studio — Phase 3: Complete Simulation Studio

Branch `feature/local-web-studio`, 2026-11-28. Each section is written by the engineer who built that part and
records what was measured. (A Study Area section may follow.)

## Simulation Studio

### Decisions followed

- **The experiment file stays authoritative** until Streamlit is retired. Every studio write goes through
  `bns.app.experiments` (`save`, `save_as`, `duplicate`, `rename`, `delete` to `.deleted/`), then that one experiment is
  mirrored into the database by `bns_studio.migration.importer.import_experiment` (the import code of `_experiment`:
  same round-trip check of `experiment_dict()`, same conflict rule, idempotent; the study area's project and the preset
  technologies are imported first when the database has none). The mirror runs under the cross-process import lock
  (`migration.lock.import_lock`, 5 s wait); while another process imports, it is deferred (the next import picks the
  changed file up) and reported as `mirror.outcome = "deferred"`. In the mirror's transaction: an `audit_log` row with
  the structured difference (field → [old, new]; stations and carriers by key: added, removed, changed field →
  [old, new], order) and an `experiment.saved` / `experiment.deleted` event (`database/events.py`); a save drops the
  experiment's draft. A failed mirror never undoes the file write: it is reported and the event is still recorded.
- **Optimistic concurrency**: a write names the version it was based on, `base_modified_utc` (required, 428 without)
  and `base_sha256` of the file (the core's modification time has a one-second resolution). A file changed since
  answers **409 `experiment_conflict`** with the current configuration and the difference of the proposed one against
  it; nothing is written. Studio writes are serialised in the server process (one lock).
- **Results** come from (a) a saved run's recorded arrays, (b) `bns.app.workspace.evaluate` with cached path gain only
  (network = the selected carriers and the requested one, exactly as `scripts/run_workspace.py`), labelled
  "evaluated from the cache (not a saved run)", or a saved run of exactly this design (`ws.evaluation_from_run`, as the
  legacy workspace), or (c) nothing: 409 `traces_missing` with counts. The browser computes no metric.

### Backend (`backend/bns_studio/services/{design,experiments}.py`, `api/experiments.py`)

| Endpoint | |
|---|---|
| `POST /api/v1/experiments` (201) | new from the research baseline (`StationTemplate.baseline`, `RadioSettings.baseline`, the five presets, the area's primary variant, preview profile), or `duplicate_of` |
| `PUT /api/v1/experiments/{id}` | full configuration + `base_modified_utc` (+ `base_sha256`); 409 conflict; 422 `invalid_configuration` with the core's codes |
| `POST …/{id}/save-as` (201), `POST …/{id}/rename`, `DELETE …/{id}` | `xp.save_as` / `xp.rename` (version-checked) / `xp.delete` (optional version check) |
| `PUT/GET/DELETE …/{id}/draft` | unsaved edits in `drafts` with the version they started from; GET answers `null` when there is none |
| `POST …/validate` | errors (unknown area/variant/profile/backend, values outside `bns.simulation.experiment.OVERRIDES` ranges, duplicate ids, unknown station carriers, carriers `bns.app.carriers` refuses or derives differently, stations outside the scene, on a missing building or a monument) and warnings (outside the receiver area, hypothetical, off the candidate rule (`meets_rule`), below the rule's roof height, spacing (`nearest_station_m`), no transmitter on a selected carrier, a recorded gas treatment that differs from today's rules); the classification (`ws.classify`) with its deviations; per station lon/lat, `on_carrier` values, nearest station; the profiles' cell size and rays |
| `POST …/trace-status` | per selected carrier `ws.jobs` + `ws.evaluation_jobs` → jobs, cached, missing; unique totals; `workspace_runs.expected_trace_seconds`, `batch_size`, retry rate and the run's own estimate at its start (`RunState.remaining_seconds`) |
| `POST …/evaluate` | one carrier (+ `ws.by_generation` over the selected carriers with results); 409 `traces_missing` / `no_transmitter` |
| `GET …/evaluations/{id}/grids/{layer}` (+ `/meta`) | the run grid format exactly (`api/runs.encode_grid`, shared with run grids; `run_id = "evaluation:<id>"`); in-memory LRU (48) keyed by the SHA-256 of the inputs; 404 `evaluation_expired` |
| `POST …/carriers` | the workspace's carrier actions by `bns.app.carriers`: customize, equal bandwidth, add, remove, reset; stations follow renamed/removed carriers |
| `POST …/{id}/placement` | now accepts the working `config` (its template and stations) |

The path-gain cache is read through a memory of valid entries keyed by the files' size and modification time
(`PathGainCache.get` re-hashes only changed entries); `expected_trace_seconds` (a scan of ~2,100 metadata files) is
kept 60 s. Measured on the real data: validation 0.28 s cold (experiment context load), 0.05 s warm; trace status
0.28 s cold, 0.03–0.04 s warm; evaluation of all five carriers with generations 0.21–0.31 s (standard and preview
grids). Numbers from a browser (`1800000000` for `1800000000.0`) are compared as numbers (job keys were already safe:
`PropagationJob.key_fields` casts).

### Frontend (`frontend/src/features/studio/`)

`store.ts` (the working copy is the stored configuration; dirty = the workspace's signature; undo/redo of whole
configurations; multi-selection: click, Ctrl/Cmd toggle, Shift range; older files' stations without `carriers` read as
null), `design.ts` (debounced validate → trace status → evaluate; superseded answers dropped; result state in the legacy
order: empty, no carrier, invalid, running, no transmitter, current, stale, not simulated), `lifecycle.ts` (save with
409 handling, save as, rename, duplicate, delete, draft autosave after 1.5 s and recovery), `data.ts` (a version saved
elsewhere replaces an unedited copy and is flagged over an edited one; the open experiment is remembered per tab),
components `ExperimentBar`, `NameDialog`, `ConflictDialog` + `DiffList`, `CarriersPanel`, `SettingsPanel` (radio values
instant; resolution, backend and receiver height need tracing), `NetworkPanel` (station list with multi-selection; add
a station at coordinates, the keyboard alternative to clicking), `StationEditor`, `BulkEditor` (power, sectors,
bearing, downtilt, on/off, per-carrier on/off; one undo step each), `IssueList`, `ResultState`, `SimulateDialog`
(saves first; shows traces to compute and the estimate), `ResultsDrawer` (this design or a saved run).
`StudioMap.vue`: Shift/Ctrl-click emits an additive selection; several stations can be highlighted. Texts in Arabic
and English (`locales/{ar,en}.json`).

### The scientific check (required test)

`backend/tests/test_studio_evaluation.py::test_the_evaluation_from_the_cache_equals_the_saved_run_bit_for_bit`: the
demonstration experiment (`demo-research-baseline-network`, standard profile, 15 cached traces) against its run
`multi_site-…-standard-1sites-ws-20261127T162816Z` (same configuration): for all five carriers, `sinr_db`,
`rx_power_dbm` and `rate_bps` of the evaluation grid are **bit-identical** to the run's recorded arrays after the
float32 cast (15 grids; grid SHA-256 and corners equal to the run grid endpoint's), and every recorded summary value
is equal. (The float64 arrays of `ws.evaluate` were also identical to the npz in the exploratory check.)

### Gate evidence: a run started from the Vue interface against the CLI

`frontend/tests/e2e/studio-gate.spec.ts` (Playwright, studio on port 8631 with its own data folder,
`BNS_STUDIO_AUTO_IMPORT=0`, a temporary experiments folder): New experiment → station at the demonstration roof's
coordinates (placed by the core: `way/919688856`, antenna 58 m) → sector-1 bearing with no cached preview trace →
only 1.8 GHz selected → state "Not simulated: 3 traces missing" → Simulate (saved first; dialog "3 traces to
compute") → state Running → completion event → the interface shows the new run, then the design as current
(evaluated from the cache). `backend/tools/phase3_gate_compare.py` then ran the job's stored request
(`outputs/app_runs/workspace/<id>/run.json`) with `scripts/run_workspace.py --request` and compared the run folders.
Records: `outputs/studio/phase3-gate/` (`first-compare.json`, `compare.json`, `vue-run.json`, `vue-run.png`,
`cli-log.txt`).

| | Vue run 1 | Vue run 2 |
|---|---|---|
| Job | `01a2209d-4bbc-72e4-9688-f04b07de0fd5` | `01a220aa-7b82-71cd-b10c-1f88a1aca7ee` |
| Bearing | 0° | 35° |
| queued → running | 0.34 s | 0.31 s |
| Checkpoints (cached, to trace) → committed | (0, 3) → 3 | (0, 3) → 3 |
| Worker attempts | 1: exit 0, 27.7 s | 2: 0xC0000374 (39.3 s), exit 0 (27.8 s) |
| Job elapsed / run shown in the interface after Start | 32.1 s / 33.0 s | 70.1 s / 71.6 s |
| Vue run | `…-preview-1sites-ws-20261128T052539Z` | `…-20261128T054042Z` |
| CLI run (workload 3 jobs, 3 cached, 0 to trace) | `…-20261128T052610Z`, 2.2 s | `…-20261128T054056Z`, 1.5 s |
| network.npz arrays bit-identical | **20 of 20** | **20 of 20** |
| summary, job keys, classification | identical | identical |

The 20 arrays: `x`, `y`, `outdoor`, the ten `lte_1800_*` layers (with `alone0_sinr_db`, `rate_3gpp_bps`) and the seven
`generation_4g_*` layers. The gate test ran six times during the session (bearings 0–35°); all six jobs completed,
three of them after a first-compile worker crash retried by the run control.

### Tests

- Backend: `test_studio_experiments.py` (15: baseline creation and mirror with audit row and event, save through the
  core with `experiment_dict()` = file, explicit and explicit-empty station carriers, 409 with the current
  configuration and difference (another writer through the core; a same-second change caught by the checksum; 428
  without a base), 422 with the core's codes, save as / rename / duplicate / delete to `.deleted/` with the row marked
  deleted, CSRF, drafts, hard errors, warnings and the classification preview, mixed-generation stations, browser
  numbers, the acceptance experiments validate, carrier edits and refusals) and `test_studio_evaluation.py` (5: trace
  status against `ws.trace_status` for three experiments, the bit-exact check, grid format and index labels, radio-only
  re-evaluation without tracing, 409 with counts).
- Frontend unit: `tests/unit/studio-store.spec.ts` (14: signature and dirty state, absent vs null carriers, undo/redo
  and revert, edits during a save, selection modes and bulk edit, `on_carrier`/`new_carrier` semantics, detail
  handling, draft recovery, difference counts, result state order, issue texts).
- E2E: `studio-lifecycle.spec.ts` (3: create → place on a roof → save → reload → instant evaluation after a load change
  without a job → concurrent change → 409 dialog → keep mine → delete to `.deleted/`; draft recovery and reload
  theirs; validation blocks Save, a refused 500 GHz carrier is explained) and `studio-gate.spec.ts` (1). Every
  experiment created is deleted through the API.

### Limits and open points

- Not in this phase (legacy parity items outside the brief): dataset/variant change with rebinding, rule-roof
  placement, opening a saved run as an experiment, the new-station template editor, reset to the research baseline,
  the comparison and difference maps, automatic planning, report export from the Studio, traced k/n per station.
- CDFs exist for saved runs only (an evaluation has no distribution endpoint yet).
- The Studio's carrier list keeps its order; renaming follows the workspace (`rename_carrier`). A moved station keeps
  its own carriers: the core's `move` dropped them (so a mixed-network station fell back to every selected carrier,
  also on the legacy page); fixed in the core (`549b610`, `docs/implementation-plan.md`).
- Evaluations live in one server process's memory (LRU of 48); a restarted server re-evaluates on demand.
- Schema: no change needed. Keys a legacy file omitted are still kept only in the import audit row (Phase 2 note).

## Study Area

(Reconstructed by the lead from the Study Area engineer's report and `phase3-area-check.json`: both engineers
created this file in parallel and the second write replaced the first.)

### Decisions as implemented (provisional ones in `docs/assumptions.md` section 13)

- **The core's area is a rectangle.** A drawn polygon, rectangle or circle becomes its enclosing local rectangle,
  centred on itself in its own transverse Mercator frame (`bns.geospatial.area_outline`; a circle of radius r gives
  2r × 2r); the outline is kept for display only (`outputs/studio/areas/<name>.json`) and never masks results.
  Numeric entry of centre and size is the keyboard alternative to drawing.
- **Limits:** refused below 100 m or above 4,000 m a side or above 4 km²; warnings below 0.25 km², above 1 km² (the
  benchmarks and the convergence were measured on 1 km²), overlap with an existing area, an outline covering less
  than half its rectangle, a margin below 150 m.
- **Configuration:** a new area is appended as text to `configs/study_area.yaml` (role `provisional study area`, not
  approved) after a backup into `outputs/studio/backups/`; it must read back with every earlier entry unchanged,
  otherwise the backup is restored and the API answers 500. Existing entries are never edited from the studio.
- **OSM data:** a local file (Overpass JSON, or `.osm` XML through `bns.geospatial.osm_xml`) stored as a new snapshot
  with its SHA-256 (`osm_source.store_snapshot`, never overwriting), or an explicit Overpass download that needs a
  confirmation (`confirm: true`); tests never use the network.
- **Builds:** the unchanged `scripts/build_dataset.py` as a subprocess, one at a time, refused (409) while a workspace
  run or a queued/running job exists or when the variant exists; afterwards `run_import` under the import lock
  (`ImportBusy` recorded on the build as `busy`). Events on the `dataset` topic.
- **Observations (A12):** one per building per area in `building_observations`, never changing the scene; "apply"
  writes a new `data/raw/heights/<area>/studio-<UTC>.csv` in the format `build_dataset.py --observations` reads
  (`heights.write_observations_csv`) and builds a new variant with the base variant's height model, seed and
  datasets; identical observations give an identical file, so applying twice is refused.

### Endpoints (`/api/v1/study-areas`)

`POST /proposal` (writes nothing), `POST ""` (create), `GET /builds`, `GET /builds/{id}`, `GET /{area}/snapshot`,
`POST /{area}/snapshots` (upload), `POST /{area}/snapshots/fetch`, `GET /{area}/build-options`, `POST /{area}/builds`,
`GET|POST /{area}/observations`, `PUT|DELETE /{area}/observations/{id}` (optimistic revision), `GET /{area}/worklist`,
`POST /{area}/observations/apply`.

### Build equivalence (gate evidence; `phase3-area-check.json`, asserted by `test_areas_equivalence.py`)

On a temporary copy of the configuration, `build_dataset.py` and the `tahrir_bab_al_sharqi_v2` snapshot, the snapshot
was uploaded through the API as the new area `studio_v2_copy` (same centre, 1,000 × 1,000 m, margin 150 m) and
built by the studio (5.1 s); the CLI built the original area (5.7 s).

| | Studio | CLI |
|---|---|---|
| snapshot SHA-256 | `85268384…01897312` | same |
| scene fingerprint | `7f025e01…0cc0b01810` | same |
| `scene.xml`, `meshes/buildings.ply`, `meshes/ground.ply`, `footprints.json`, `buildings.geojson` | byte-identical | |
| buildings (ids, heights, categories, sources) | 1,194 | 1,194, equal |
| `quality_report.*`, `scene_meta.json`, dataset manifest | differ only by the area name (and the manifest's time and the quality report checksum that follows the name) | |

The repository's existing v2 scene (built 2026-11-27) has the same fingerprint and buildings; its quality report has
one more not-fit reason, written by older code.

### Tests

Core (test-first): `test_area_outline.py` (23), `test_osm_files.py` (17), `test_observation_export.py` (11).
Backend: `test_areas_create.py`, `test_areas_data.py`, `test_areas_equivalence.py`. E2E: `study-area-validation.spec.ts`
(English and Arabic right to left) and the write flow on a temporary-root server (`backend/tools/serve_temp_root.py`):
create → import → build → observation → undo/redo → apply → new variant.

### Open points

- A free-text `method` column on `building_observations` (the exported method is empty today).
- Photos: no upload path into the artifact store yet; `photo_artifact_id` stays empty.
- A `dataset_build` job kind would give builds the job menu, cancel and recovery; the job manager does not refuse a
  simulation while a build runs (only the reverse is enforced).

## Approximate placement preview

`docs/web-studio/phase3-preview.md` (model, latency, comparison with ray-traced runs) and `docs/assumptions.md`
section 12. In the Studio: a toolbar toggle; the preview follows a dragged marker, has its own badge ("not
ray-traced") and legend, and never reaches the inspector, results, metrics or comparisons
(`studio-preview.spec.ts`).

## Test runs left in the repository's outputs

Runs always write to the repository's `outputs/runs` (the data folder only moves the database). The gate runs of
this phase made eight run folders on 2026-11-28 between 05:25 and 05:41 UTC (`…-preview-1sites-ws-20261128T0525…`
to `…T054056Z`): Vue-started gate runs and their CLI comparisons, one 1.8 GHz station each. They are test runs, not
research, and are kept (nothing is deleted); the experiments the e2e tests created were deleted through the API into
`outputs/experiments/.deleted/`. The gate spec is now opt-in (`BNS_E2E_REAL_RUN=1`). The Phase 2 integration run
`…-20261128T031824Z` ("Phase 2 gate check") is evidence of Phase 2.

## Phase 3 gate (2026-11-28)

| Gate item | Evidence | Status |
|---|---|---|
| Real runs from the interface | Playwright clicks Simulate on a new experiment needing 3 preview traces; job followed through the event stream to completion and its run shown (32.1 s and 70.1 s, one with a retried worker crash) | met |
| Same results as the CLI | the same request through `scripts/run_workspace.py --request`, which reused the Vue run's three traces from the path-gain cache (0 to trace, by design: same job keys), so the comparison covers the evaluation and the run record, the traces themselves being the same files: network.npz 20 of 20 arrays bit-identical, summary, job keys and classification identical (two runs); evaluation from the cache bit-identical to the saved demonstration run for 5 carriers; studio scene build byte-identical to the CLI build | met |
| Offline | `offline.spec.ts`: every request outside the studio's origin refused, all seven screens load, basemap by range requests (in the 29-test run) | met |
| Scientific integrity | every number from `bns` (evaluation, validation, classification, placement, preview through the core's link budget); the preview labelled approximate and never a result; two core defects found and fixed test-first (`move` dropped a station's carriers; shadowing count missed lines dipping below a roof) | met |

Checks run (development PC, 2026-11-28): `uv run pytest` 920 passed (the three wall-clock budget tests run alone:
`uv run pytest -m perf`, 3 passed), `uv run ruff check backend` clean; frontend `pnpm typecheck` and `pnpm lint`
clean, `pnpm test` 106 passed (108 after the event-stream follow-up `a7c6b2a`), `vite build` ok, Playwright 29 passed, 2 skipped (the opt-in real-run gate and the
temporary-root write flow, both run separately as recorded above).

## Independent review of Phase 3 (2026-11-28)

A separate read-only review (security, scientific integrity, data integrity, concurrency, frontend, docs) of
`43844dc..7dce3f6` found nothing critical. It verified that the evaluation from the cache follows the run's code path
(same carriers, `ws.evaluate`, job keys), that the preview is labelled and kept out of every result, that the
mixed-generation semantics survive save, move and carrier edits, that both core fixes are correct, the write guard,
upload handling, argv-only builds and the confirmed Overpass fetch, and both languages' keys. Findings and
resolutions:

| Finding | Severity | Resolution |
|---|---|---|
| Absolute and UNC paths from request bodies reached the filesystem (area, variant, opened_from_run) | major | checked against patterns and the configured areas before any path is built; exact run-key lookup; tests assert no filesystem call (`ed8719a`, `2483108`) |
| Restoring an outdated draft bypassed the 409 | major | the draft saves against its own base: 409 with the difference |
| A result labelled current for a design it does not belong to | major | evaluations carry their design signature; stale at an edit or a failed check |
| `configs/study_area.yaml` written before it was parsed | major | parsed and verified in memory first; atomic replace only if unchanged; cross-process lock; control characters refused |
| Optional checksum and check-before-validate; 500s on wrong types; absolute paths in answers; per-tab drafts; deletion elsewhere; stale generation figures; evaluation classified with another carrier set | minor | fixed (`2483108`) |
| Enclosing rectangle from vertices only; Windows device names; in-process config lock; build recovery; duplicate observation files; `.osm` check bypassed by UTF-16 | minor | fixed (`ed8719a`) |
| Preview docs stale, tables without a recorded script, wording of the comparison rule; gate wording on reused traces | minor | `745e92b`, `95a12cb` |

After the fixes (2026-11-28): `uv run pytest` 998 passed (+3 perf), ruff clean, frontend typecheck and lint clean,
`pnpm test` 115 passed, `vite build` ok, Playwright 31 passed, 2 skipped (the opt-in real-run gate and the
temporary-root write flow) with no server error; the study-area write flow on its temporary-root server 3 passed.
No new run folder, configuration or raw-data change in the repository.
