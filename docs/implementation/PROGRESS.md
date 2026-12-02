# Project-driven simulator — progress

Branch `feature/project-driven-simulator` (from master `9cff611`). Roadmap: `PROJECT_DRIVEN_PLAN.md`.
Statuses: Not started · In progress · Blocked · Done (complete **and** tested). Resume from `git status` and this
file after an interruption.

| # | Task | Status | Depends on | Commit |
|---|---|---|---|---|
| 00 | Implementation baseline | Done | — | `88a7ae1` |
| 01 | Startup without existing research data | Done | 00 | `4ab6881` |
| 02 | Separate application code from workspace storage | Done | 01 | `e7547c6` (+ record keys in Task 03) |
| 03 | Safe legacy workspace migration | Done | 02 | `7b7e2fa` |
| 04 | Project-first creation and editing | Done | 03 | `e3f23fe` |
| 05 | Safe project lifecycle (archive, restore, duplicate, delete) | Done | 04 | see git log (`feat(projects): safe lifecycle …`) |
| 06 | Project-scoped map-based study area creation | In progress (tests blocked) | 04 | see git log |
| 07 | Acquire and manage building data for selected study area | In progress (tests blocked) | 06 | see git log |
| 08 | Build and manage versioned 3D simulation scenes | In progress (tests blocked) | 07 | see git log |
| 09 | Complete study area lifecycle management | In progress (tests blocked) | 08 | see git log |
| 10 | Improve manual network planning | In progress (tests blocked) | 09 | see git log |
| 11 | Implement objective-driven automatic network planning | In progress (tests blocked) | 10 | see git log |
| 12 | Hybrid station placement and network plan comparison | In progress (tests blocked) | 11 | see git log |
| 13 | Integrate project-driven simulation execution and results | In progress (tests blocked) | 12 | see git log |
| 14 | Complete portable project import and export | In progress (tests blocked) | 13 | see git log |
| 15 | Final regression and acceptance | In progress (audit complete; release blocked) | all | — |

## Open blockers and known issues

- **Pre-existing test failure (not caused by this branch):**
  `backend/tests/test_installation.py::test_single_supported_launcher_and_removed_legacy_ui` fails on this
  computer because the untracked folders `app/__pycache__/` and `tests/app/__pycache__/` (bytecode left by the
  retired Streamlit UI) still exist; the test asserts `app` and `tests/app` are gone. Nothing tracked is involved.
  Fix by the owner: delete those two `__pycache__` folders (not done here: no deletions without the owner).
- **Pre-existing i18n test failures** (`tests/unit/test_i18n.py`, two tests): see Task 00 baseline. Owner
  decision needed: remove or translate the four test areas in `configs/study_area.yaml`; update the `t()` scan.
- `ruff check scripts` reports pre-existing findings in `scripts/launcher*.py` (import order, line length); the
  files are left as they were apart from the Task 01 change. The latest `uv run ruff check backend --statistics`
  reports 56 findings (28 E501, 13 F811, 10 I001, 4 F401, 1 W293). The changed
  `backend/bns_studio/services/areas.py` is clean; `backend/tests/test_areas_data.py` has two findings (I001, F401).
- **The owner moved 12 experiments to `outputs/experiments/.deleted/` on 2026-11-30 at 23:37–23:38** (the audit
  log names actor `local`, via the live studio on 8600; recoverable, nothing destroyed). The current checkout has
  no `outputs/experiments/demo-research-baseline-network.json` and Git does not track that path. Tests built on
  `backend/tests/migration_tree.py` skip on this computer when historical experiment fixtures are absent. The
  workspace migration tests use their own fixture and run. No owner data was restored or changed here.
- `GET /api/v1/runs` lists the run folders under the project's `outputs/runs` (file discovery, read-only). On a
  computer that already holds research runs they remain listed on an otherwise empty workspace; scoping runs to
  projects is Task 07/08 work.

---

## Task 00 — Establish the implementation baseline (Done, 2026-11-30)

- Branch `feature/project-driven-simulator` created from master `9cff611`.
- Integration check: master contains PR #2 `chore/retire-legacy-streamlit` (`463d680`, the legacy Streamlit
  retirement) and PR #1 `chore/final-cleanup-unified-launcher`. Every local and remote branch
  (`feature/local-web-studio`, `feature/mixed-generation-network`, `feature/simulation-workspace`,
  `origin/final-research-readiness`, both chore branches) is 0 commits ahead of master: **no pending integration**.
  Nothing was merged.
- Inspected: `CLAUDE.md`, launcher (`Baghdad Network Simulator.bat`, `scripts/launcher.py`, `launcher_gui.py`,
  `launcher_tasks.py`, `launcher_server.py`, `doctor.py`), studio start-up (`backend/bns_studio/main.py`,
  `__main__.py`, `settings.py`, start hooks), database models and Alembic revisions 0001–0006, API routers,
  storage paths, test configuration. Findings: `PROJECT_DRIVEN_PLAN.md` § Baseline facts.
- Created `AGENTS.md`, `docs/implementation/PROJECT_DRIVEN_PLAN.md`, this file.
- Baseline tests (run on the branch at `9cff611` + docs only, 2026-11-30):
  - `pnpm test` (frontend vitest): **46 files, 313 tests passed**.
  - `uv run pytest` (unit + backend, engine/perf excluded, 16 min 28 s): **1557 passed, 3 failed, 10 deselected**.
    All three failures are pre-existing on this computer, independent of the branch:
    `test_installation.py::test_single_supported_launcher_and_removed_legacy_ui` (stale `__pycache__`, above);
    `tests/unit/test_i18n.py::test_every_literal_key_used_by_the_app_exists` (the scan of `src/bns` and
    `backend/bns_studio` finds no `t()` call since the Streamlit UI was retired: the test needs updating);
    `tests/unit/test_i18n.py::test_every_scenario_area_and_roadmap_item_has_a_translation` (study areas
    `ertretre`, `zxczxczx`, `zxczxczxc`, `hdhdhdhd`, created in the studio, are in the committed
    `configs/study_area.yaml` without a `study_area.names.*` translation).
    Note: Task 01 edits began while this run was in progress (test modules had been collected first); the three
    failures involve no file Task 01 changes.
- Limitations: Tasks 02–15 are an outline inferred from the issued briefs; each is replaced by the owner's brief.

## Task 01 — Allow startup without existing research data (Done, 2026-11-30)

Changes:
- `scripts/launcher.py`: readiness checks software only (Windows, uv, locked Python runtime, LLVM, frontend
  build, Node/pnpm only when a build is needed). Removed the five required Baghdad scenes (`DATASETS`,
  `missing_datasets`) and the repair step that ran `scripts/build_dataset.py`. Basemap and GPU are `INFO` lines,
  never requirements. The BAT file was unchanged (it only bootstraps Python and calls `launcher.py`).
- `scripts/launcher_gui.py`: the CustomTkinter launcher shows the same checks (the "Research scenes" row is gone).
- `backend/bns_studio/api/migration.py`: the first legacy import at start-up no longer runs on a fresh workspace;
  only `BNS_STUDIO_AUTO_IMPORT=1` enables it. An import that a stopped server left unfinished is still resumed
  (an existing installation's own import; `BNS_STUDIO_AUTO_IMPORT=0` disables that too). Explicit import stays
  available (Projects screen, `POST /api/v1/migration/import`, launcher `--migrate`).
- `backend/bns_studio/main.py`: the "frontend not built" answer names the current command
  (`"Baghdad Network Simulator.bat" --build`) instead of the retired `build-web.ps1`.
- Frontend empty states (`frontend/src/features/study-area/variants.ts` new): an area's default dataset counts
  only once its scene is built (`variants` = built scenes).
  - Studio: shows "No built scene for this dataset" instead of a blank map; a buildings error is shown as an error;
    the first-run panel no longer spins forever when the area has no built default dataset.
  - Study Area: a missing scene shows the existing "No buildings to show yet" empty state instead of
    "could not be loaded"; zero study areas show "No study area yet" with a button to the creation form; a failed
    area list shows an error with Retry.
  - New i18n keys in English and Arabic: `studio.map.{noScene,noSceneText,failed}`,
    `studyArea.{noAreas,noAreasText,areasError}`.
- `scripts/doctor.py`, `README.md`, `docs/web-studio/final-cleanup.md`: wording follows the new behaviour
  (research datasets optional; import on request).
- Kept: explicit dataset preparation (Study Area › Data & builds jobs, `scripts/build_dataset.py`), every existing
  database, scene, run, experiment and backup (nothing deleted, moved or rewritten), schema unchanged (no migration).
  No demo project, dataset download, scene generation or import happens for a fresh workspace.

Tests (TDD: written first, seen failing, then passing):
- `tests/unit/test_smart_launcher.py` (+5): empty workspace is ready with no `data/`; existing scenes do not change
  readiness and are untouched; the launcher never builds datasets; empty workspace proceeds to start the server;
  the GUI lists only software requirements.
- `backend/tests/test_migration_api.py` (+3): fresh default workspace starts with no import and empty projects;
  an existing workspace keeps its imported projects across a restart; an interrupted import resumes by default.
- `backend/tests/test_empty_workspace.py` (new): configs only (no scenes, outputs or database): health ok;
  projects, experiments, runs, imports, jobs are `[]`; areas list with no built variants; nothing created under `data/`.
- `frontend/tests/unit/study-area-variants.spec.ts` (new, 4 tests).
- Manual: `python -m bns_studio --port 8657` with an empty temporary `BNS_STUDIO_DATA`: health 200, projects `[]`,
  imports `[]` after start-up, experiments `[]`, index 200; server stopped afterwards.

Results:
- Focused: `uv run pytest tests/unit/test_smart_launcher.py backend/tests/test_migration_api.py backend/tests/test_recovery.py backend/tests/test_launcher.py backend/tests/test_empty_workspace.py`: all passed (`test_installation.py`: only the pre-existing `__pycache__` failure); `uv run ruff check backend`: clean.
- Full: `uv run pytest` (7 min 40 s): **1566 passed, 3 failed, 10 deselected**; the 3 failures are the pre-existing ones of the Task 00 baseline (1557 passed + 9 new tests). No new failure.
- Frontend: `pnpm test` **47 files, 317 tests passed** (baseline 46/313 + the new file); `pnpm lint` exit 0; `pnpm typecheck` exit 0.
- Not run: Playwright e2e and a rebuilt `frontend/dist` (the empty states were checked by unit tests and type checks, not in a browser); the CustomTkinter window itself (`customtkinter` is not in the project environment; the GUI reuses `launcher.inspect_environment`, which is tested).

Not done (out of scope, later tasks): project CRUD, scene management, scoping runs and experiments to projects.

## Task 02 — Separate application code from user workspace storage (Done, 2026-11-30)

Design (`src/bns/storage.py`, standard library only, imported by `bns.runtime`, the studio and the scripts: no cycle):
- One resolver: `resolve()` reads `BNS_WORKSPACE`; `for_root(root)` maps the application root to the configured
  workspace and any other tree (tests, archives, `Settings.root` of a temporary root) to that tree's own legacy
  layout. `Workspace` exposes every storage kind: `database`, `studio_dir`, `study_areas`, `raw`, `datasets`,
  `scenes`, `runs`, `cache` (`pathgain_cache`, `kernel_cache`, `work_dir`), `maps`, `exports`, `backups`,
  `experiments`, `app_runs`, `app_state`, `validation`; plus `research_config()`, `area_configs`,
  `user_area_config`, `raw_dirs`, `find_raw()`, `scene_dir()`, `rel()`, `ensure()`, `describe()`.
- **Legacy layout (default, compatibility layer):** the workspace is the repository with exactly the paths used
  before (outputs/studio, data/scenes, outputs/runs, data/cache, data/tiles, ...). Nothing moves; existing
  installations behave as before (the full test suite runs in this layout).
- **Workspace layout (`BNS_WORKSPACE=<absolute folder>`):** `studio/` (database, `backups/`, `artifacts/` =
  exports), `study_areas/`, `raw/`, `datasets/`, `scenes/`, `runs/`, `cache/`, `maps/`, `experiments/`,
  `app_runs/`, `app_state/`, `validation/`. Outside the repository; spaces and Arabic names supported.
- **Invalid paths refused** (`WorkspaceError`, a technical stop): empty is "not configured"; relative paths,
  control/NUL characters, Windows reserved names (CON, NUL, COM1, ...), forbidden characters `<>:"|?*`, names
  ending in a space or dot, an existing file, and the application itself (repository root, `src`, `backend`,
  `frontend`, `scripts`, `configs`, `tests`, `docs`, `validation`, `data/raw`).
- **Immutable research configuration vs user records:** `configs/*.yaml` and the committed `data/raw` are read
  from the application only. In the workspace layout a study area created by a user is written to
  `study_areas/study_area.yaml` in the workspace (same schema, created with the first area); the research file is
  never written. `load_area_configs` / `area_entries` read both (a name in both is refused). In the legacy layout
  user areas are still appended to `configs/study_area.yaml`, as before (unchanged behaviour).
- **SQLite registry and adapters:** the studio database stays the registry of user entities (projects, study
  areas, scenes, experiments, runs, imports); the importer now reads every study-area file of the workspace and the
  raw folders of both the workspace and the research data, and names files with `Workspace.rel` (workspace paths
  are outside the repository). The YAML user-area file is the compatibility adapter for the scientific scripts.
- Raw data: new OSM snapshots, observation CSVs and imported height extracts are written to the workspace's
  `raw/`; reads look in the workspace first, then in the committed research data (`find_raw`); a snapshot name in
  either is never overwritten or shadowed.

Connected components:
- 130 hand-built joins in 55 files (`src/bns`, `backend/bns_studio`, `scripts`) now go through `for_root(...)`:
  scenes, runs, datasets, experiments, app runs/state, validation, path-gain cache, kernel cache (`bns.runtime`),
  work folders, maps, the studio folder. Identity in the legacy layout.
- `Settings`: `data_dir` and `tiles_dir` resolve the workspace when the settings are made (not at import);
  `BNS_STUDIO_DATA`, `BNS_STUDIO_TILES`, `BNS_EXPERIMENTS_DIR` still override.
- Study-area readers (core loaders, `api.common`, `services.areas`, importer, `bns.app.configuration`, 15 scripts)
  use the adapter; the height policy is read from the research configuration only.
- Raw data: `services.areas` (import, fetch, snapshot info, observation files), `services.dataset_builds`,
  `scripts/build_dataset.py`, `scripts/import_height_dataset.py`, importer snapshot discovery.

Not yet connected (legacy paths are still correct; in the workspace layout these read the repository, to be
done in the tasks that touch them): project archive export/import (`services/archive.py` raw and relative paths),
GBA export (`services/exports.py`), a few display labels made with `relative_to(root)` that already fall back to
the file name (`services/analysis.py`, `services/areas._rel`, `api/data.py`, `matlab_case`), dashboard and
readiness (they read only the approved research district, which is research configuration), Phase 0 scripts.
The import record keys of the database are workspace-relative, so a database imported in the legacy layout names
`data/scenes/...` while the workspace layout names `scenes/...`; Task 03 must translate them.

Tests:
- `tests/unit/test_storage_paths.py` (new, 34): legacy paths equal the old hard-coded ones; tree roots keep their
  own layout; application root follows `BNS_WORKSPACE`; workspaces with spaces and Arabic names; research config
  vs user area file; raw lookup order; two workspaces share nothing; every invalid-path class above.
- `backend/tests/test_workspace_storage.py` (new, 8; temporary application root, so the real `configs/` cannot be
  written): studio database and maps in the workspace; a user area is written to the workspace and the research
  configuration is byte-identical; a second area appends; a research name cannot be reused; legacy layout
  unchanged; invalid workspace stops the settings; two isolated workspaces; an imported snapshot lands in the
  workspace's `raw/`.
- Results: `uv run pytest` (6 min 54 s, final state): **1608 passed, 3 failed, 10 deselected**: 1566 before +
  42 new; the 3 failures are the pre-existing ones (Task 00). `uv run ruff check backend`: clean; the changed
  `src`/`scripts` files pass ruff's import, undefined-name and syntax rules.
- Not run: `uv run pytest -m engine` (real ray tracing). The scripts it drives only had their paths routed
  through `for_root`, which returns the identical paths in the legacy layout; no tracing in the workspace layout
  has been exercised yet.

## Task 03 — Safe legacy workspace migration (Done, 2026-11-30)

Verified first: Task 02 done (`e7547c6`, tests recorded above).

Implementation: `backend/bns_studio/migration/workspace.py`, command
`python -m bns_studio.migration.workspace plan|migrate|verify|status --target DIR [--source ROOT]`; user guide with
rollback and recovery: `docs/implementation/workspace-migration.md`.
- Discovery (dry run `plan`, reads only): every file of scenes, runs (incomplete folders flagged), datasets,
  experiments (with `.deleted/`), run-control folders, preferences, validation, maps, study-area records, the
  studio folder (database, its WAL files, locks and import reports excluded), the path-gain cache, and the user's
  raw data (snapshots and height files of studio-created areas, observation CSVs); study areas created in the
  studio; the database (row counts per table, integrity); what stays in place and why (research config and raw
  data, compiled kernels, work folders, `outputs/` folders without a workspace location, e.g. roadmap notes).
  Each file is `copy`, `identical` (already there) or `conflict`. A closed database is opened `immutable=1`, so the
  dry run does not even create SQLite sidecar files.
- `migrate` (needs `--confirm`; refuses while a live studio server or simulation job uses the database, checked
  read-only; holds the import lock of both databases): verified backup (online copy, integrity and per-table counts
  equal; copy of `configs/study_area.yaml`) → files (temporary name, SHA-256 check, rename; never over an existing
  file) → user study areas to `study_areas/study_area.yaml` (read-back check) → database (online copy, unchanged)
  → verification. State after every step in `<target>/studio/migrations/workspace-migration.json`: idempotent (a
  second run changes nothing) and resumable (an interrupted run continues).
- Verification: checksums of every copied file, every source file copied, integrity and foreign-key checks, equal
  row counts, user study areas identical, every recorded path that resolves in the source resolves in the
  workspace (already-missing ones reported as `missing_before`).
- **Change of design during the task:** the first version translated recorded paths in the copied database;
  the database refuses it (`runs are immutable`, trigger of revision 0005), and recorded paths are provenance.
  Instead `bns.storage` gained `Workspace.record_key(path)` / `recorded(key)`: the database keeps layout-independent
  keys in their legacy form (`data/scenes/...`), resolved per layout. The importer (keys, `_experiment_file`),
  `migration.discover`, the job supervisor and manager (run-control folders) now use them, so imports in a
  workspace recognise records made in the legacy layout. Identity in the legacy layout.
- `bns.geospatial.study_area.area_entries`: a name in both the research file and the workspace file is accepted
  when the entries are identical (studio areas the migration copied), refused otherwise.

Tests (`backend/tests/test_workspace_migration.py`, 15; temporary installation built from copies of
representative files: committed configs and snapshot, one scene, two run folders, a validation folder, the
committed demonstration experiment, three path-gain cache entries, plus a studio-created area with its snapshot
and observation file, an incomplete run folder and roadmap notes; database made by the real legacy import; target
path with Arabic and spaces):
- the plan reads only (installation hashes unchanged, target not created) and lists kinds, user raw files, user
  areas, database state, warnings, items left in place; the CLI writes only the requested report;
- migrate needs `--confirm`; a full migration verifies, leaves every installation file byte-identical, copies files
  byte-identical into the workspace layout, keeps research raw data in place, copies the studio areas unchanged,
  keeps every database row of six key tables identical, resolves every recorded path in the workspace, and keeps a
  verified backup;
- the migrated workspace opens in the studio (`BNS_WORKSPACE`): projects, all runs, all experiments, the user area;
- a second migration changes no file (mtimes equal); an interrupted migration (failure at the 7th file) is
  reported incomplete by `verify` and completes on the next run;
- conflicts: a different target file (not overwritten, no database made, plan exit 1), a foreign target database
  (never replaced), a different user area; a running studio blocks; a target inside the installation is refused;
  a recorded path missing before the migration is reported, not failed; an installation without a database.
- `tests/unit/test_storage_paths.py` (+2): record keys equal in both layouts and resolve back; research raw keys
  resolve in the application.
- Results:
  - Focused (`test_workspace_migration`, `test_workspace_storage`, `test_storage_paths`, `test_migration_import`,
    `test_jobs_manager`, `test_recovery`, `test_runs`): 132 passed, 17 skipped (the `migration_tree` tests, see
    blockers). `uv run ruff check backend`: clean.
  - Full `uv run pytest` (6 min 46 s): **1535 passed, 45 failed, 48 skipped, 10 deselected**. Failures: the 3
    pre-existing ones, plus **42 caused by the owner's removal of the tracked demonstration experiment**
    (`outputs/experiments/demo-research-baseline-network.json`, moved to `.deleted/` at 23:37). 39 fail with
    `FileNotFoundError` on that file; the other 3 read it through the API or a copied experiments folder (404 →
    `KeyError: 'stations'`, 404 instead of 422, `FileNotFoundError` in the copy). The same tests passed in the
    Task 02 run that finished before the removal (1608 passed). Count check: 1535 + 45 + 48 = 1628 = 1611 + 17 new.
  - To restore the suite: put the demonstration experiment back (`git restore
    outputs/experiments/demo-research-baseline-network.json`, or move it back from `.deleted/`) and, for the 17
    skips, the other experiments in `.deleted/`. Not done here: it reverses the owner's own action.
- Not done: the owner's own installation was **not** migrated (needs separate explicit approval). Project archives
  (`services/archive.py`) still use repository paths (Task 02 list).

## Task 04 — Project-first creation and editing (Done, 2026-12-01)

Backend (reusing the `projects` table and API; no study area needed: `study_areas.project_id` already allowed a
project without areas):
- Migration `0007_project_state` (additive, reversible): `projects.state` (JSON) and `projects.last_opened_at`.
- `backend/bns_studio/services/projects.py`: create (name 1–200 characters, unique ignoring case, no control
  characters; optional description), edit (optimistic `revision`, 409 `changed_elsewhere`, 409 `name_taken`),
  save state (only `screen`, `area`, `experiment`, `run`, `view`; at most 8 KB) and mark opened, both written
  outside the revision so opening never conflicts with an edit; status (`empty` / `areas` / `scenes` /
  `results`); recent activity (audit log of the project and its areas, experiments and runs); attach a study area
  to a project. Every change is an event and an audit-log entry.
- `api/projects.py`: `POST /projects`, `PATCH /projects/{id}`, `POST /projects/{id}/open`,
  `PUT /projects/{id}/state`, `GET /projects/{id}/activity`; `GET /projects?q=&sort=created|recent|name`; summaries
  and detail carry `status`, `state`, `last_opened_at`.
- `POST /study-areas` takes `project_id`: the new area becomes the project's study-area row (404 checked before
  anything is written). The importer no longer makes a second project for an area attached to a user's project
  (`importer.area_values` extracted for that).

Frontend:
- `ui.projectId` is the open project; the former `ui.activeProject` (an area name) is now `ui.activeArea`, the area
  chosen inside the open project, and is not carried over from before.
- `features/projects/scope.ts`: `useProjectAreas` / `useProjectExperiments` / `useProjectRuns` filter the existing
  list queries to the open project. They are used by Studio, Study Area, Planning, Analysis (comparison,
  validation), Reports, Roadmap, the data panels and the top bar. Without an open project every list is empty.
- No silent defaults: `defaultArea` returns only the user's choice (no study district / first area); the Studio
  no longer opens the demonstration experiment or another area's experiment; Planning offers only the project's
  other areas.
- Router: Projects is the entry point (`/` → the open project's Studio, else Projects); every other screen without
  an open project redirects to Projects with a notice.
- `features/projects/session.ts`: open/switch/close. Opening restores the saved area only when it still belongs to
  the project. Switching closes the Studio's experiment and asks first when it has unsaved edits. The screen, area
  and experiment are saved to the project (debounced). A project that no longer exists is closed.
- Projects page rebuilt around database projects:
  - the register: search, order, an "Open" tag on the open project; first-launch empty state with New project and
    the explicit legacy import;
  - the page: name, description, Open / Close / Edit, study areas (empty state with "Create a study area"),
    experiments and runs of the project's areas, recent activity, last opened and created times;
  - `ProjectFormDialog` for New / Edit, with the server's refusals shown in the dialog;
  - the studio-wide pages are unchanged.
- Area creation sends `project_id` and refreshes the project.
- Texts: new English and Arabic keys (`projects.search`, `statusLabel`, `areas`, `activity`, `form`, `switch`, ...);
  project names are shown `dir="auto"` (Arabic names read right to left in the register, the title and the top bar).

Tests:
- `backend/tests/test_projects_crud.py` (20):
  - creation: an empty project with only a name; refused names; uniqueness ignoring case; CSRF;
  - editing: rename and describe with the revision; stale revision 409; rename to another project's name 409;
    404s;
  - opening and state: opening and saved state leave the revision unchanged; unknown or long state refused;
  - activity, search, sort, and the recent order;
  - persistence across a restart;
  - areas: an area created in one project appears only there; an unknown project is refused before anything is
    written; a later import keeps the attached area in its project.
- `backend/tests/test_database.py`: head revision 0007.
- `frontend/tests/unit/projects-scope.spec.ts` (new, 6): no scope without a project; scope filters areas,
  experiments, runs; an empty project scopes everything out; no default area; saved state; restore only what
  belongs.
- `projects-migration.spec.ts`, `projects-util.spec.ts`: rows keyed by project id, no default row or area (old
  "study district / first" expectations replaced). `functional-completion.spec.ts`: the test of the removed
  area-as-project "pending rows" dropped with `rowsWithPending`.
- `frontend/tests/e2e/project-first.spec.ts` (new, 5; own server on 8661, temporary `BNS_WORKSPACE`, own build):
  empty workspace opens on Projects with no project chosen and `/studio` redirects; create, edit, activity,
  reload, second project, search, switch back, Study Area empty inside the project; Arabic/English, light/dark.
  **5 passed.** Screenshots checked in Arabic/light and English/dark; the top bar's "no project" text next to an
  open project was fixed after that check.
- Results:
  - `uv run pytest` (7 min 39 s): **1555 passed, 45 failed, 48 skipped**. The failure set is identical to the
    Task 03 run (the 3 pre-existing failures and the 42 caused by the missing demonstration experiment); 1535 + 20
    new. `uv run ruff check backend`: clean.
  - `pnpm test`: **48 files, 322 tests passed**; `vue-tsc -b`: clean; `pnpm lint`: clean.
  - Playwright `project-first.spec.ts`: 5 passed (above).

Owner's data observed during this task (not touched, not staged):
- The live studio on 8600 ran this task's uncommitted code. Its database `outputs/studio/bns.sqlite` is now at
  schema **0007**; the pre-upgrade backup is `outputs/studio/backups/bns-20261130T212950Z.sqlite`. A master build
  (head 0006) cannot open a 0007 database: use the backup or stay on this branch.
- The owner created project `tt1` and study area `karrada` there (21:31–21:36 UTC): `configs/study_area.yaml`
  (appended entry) and `data/raw/osm/karrada.json|.meta.json` are the owner's uncommitted changes.

Not done / limitations:
- Older Playwright specs still seed the former `activeProject` key and assume area-as-project:
  `phase4-projects-history`, `phase4-reports-study-area`, `phase7-functional-completion`,
  `phase7-projects-register` (and the prototype shot scripts). They need updating to open a project; not run here.
- Project archive, restore, duplication and deletion are Task 05.

## Task 05 — Safe project lifecycle management (Done, 2026-12-01)

Rules:
- **Archive** and **trash** are the reversible defaults. Both make the project read-only (open, edit, saved state,
  attaching an area answer 409 `project_archived` / `project_in_trash`) and hide it from the default register;
  nothing is removed. **Restore** returns it to active.
- **Permanent deletion** removes database records only. It needs:
  - the project to be in the trash;
  - its exact name typed as confirmation;
  - no simulation job (queued, running or cancelling) of its experiments and no running dataset build of its areas;
  - no field observation of its areas (they exist only in the database).

  It removes the project row and the rows that cascade from it (study areas, scene builds, building index,
  experiment index). Run records and their results are never deleted: the database's own triggers forbid it, and
  only their project link is cleared. **No file is ever deleted**: scenes, run folders, snapshots, experiment
  files, caches and artifacts stay where they are.
- **Moving to the trash** is refused while a job of the project runs. **Archiving** is allowed then, because it
  removes nothing and the job's run still arrives in the project.
- A **dependency preview** (`GET /projects/{id}/dependencies`) is shown before trash or deletion. It lists:
  - the records removed and the records kept;
  - the files left untouched;
  - the study areas shared with other projects;
  - the blockers.
- **Duplicate** creates a new project, `<name> (copy)` with a unique numbered suffix. It contains:
  - the same description and `duplicated_from`;
  - its own study-area rows that reference the same configured areas, so their snapshots and scenes are shared
    immutable datasets, not copied;
  - an independent copy of each saved experiment: new files and ids, owned by the new project.

  Runs are not copied: the duplicate lists them as **referenced** (a tag per run and a note in the runs section).

Backend:
- Migration `0008_project_lifecycle` (additive, reversible): `projects.archived_at`, `deleted_at`,
  `duplicated_from`.
- `services/projects.py`: `lifecycle`, `require_active`, `active_jobs`, `dependencies`, `archive`, `restore`,
  `trash`, `delete_permanently`, `duplicate`. Every action is an event and an audit-log entry; the permanent deletion
  records what was removed and how many runs were kept.
- API: `GET /{id}/dependencies`; `POST /{id}/archive`, `/restore`, `/trash`, `/duplicate`; `DELETE /{id}` with
  `{confirm}`; `GET /projects?state=active|archived|trash|all`; summaries carry `lifecycle`, `archived_at`,
  `deleted_at`, `duplicated_from`.
- **Experiment ownership (fixes a Task 04 gap):** the experiment mirror found a project only through `legacy_area`,
  so an experiment saved in a user-created project was not mirrored (the file was saved; the database copy was
  missing). `importer.project_for_area` now picks, in this order:
  1. the project that already holds the experiment;
  2. the project named by the client;
  3. the area's imported project;
  4. the oldest project with the area.

  Create and save-as accept `project_id`, and the Studio (new, save as, duplicate, as candidate 6G) and the
  Projects history pass the open project. `GET /experiments` carries each experiment's `project_id`.

Frontend:
- Register: Active / Archive / Trash selector (with empty states). Project page actions: Duplicate, Archive, Move
  to trash. An archived or trashed project shows a read-only callout with Restore, plus Delete permanently from the
  trash.
- `ProjectRemoveDialog`: the dependency preview in plain words, with "records hidden / removed", "records kept"
  and "files kept on disk — removing a project never deletes a file". It lists the blockers, and a permanent
  deletion is enabled only once the exact name is typed.
- Archiving or trashing the open project closes it.
- Experiments are scoped by their database project (`ofProject`; a not-yet-mirrored experiment still by area), so a
  duplicate and its source each list their own experiments.
- New English and Arabic texts (`projects.lifecycle.*`, `projects.runs.referenced*`).

Tests:
- `backend/tests/test_projects_lifecycle.py` (17):
  - archive, restore and trash: archive hides and freezes and restore brings it back; an archived project keeps
    every record; trash is reversible;
  - the preview's counts;
  - permanent deletion: refused outside the trash and on a wrong name; then it removes records only (the run row is
    kept with its link cleared, the experiment and area rows are gone, the audit records it, the config and area
    files are untouched); field observations block it;
  - active jobs: a running simulation blocks trash and deletion but not archiving; a running dataset build of the
    project's area blocks trash, and another project's does not;
  - duplication and isolation: duplication copies configuration and references results (numbered names, the source
    unaffected by edits to the copy, shared areas named, deleting the copy keeps the source's area and run);
    duplicating from the trash is refused; experiment ownership (`project_for_area`); the active, archive and trash
    lists stay separate; unknown project 404s.
- `backend/tests/test_database.py`: head revision 0008.
- `frontend/tests/unit/projects-scope.spec.ts` (+2): a duplicate and its source each keep their own experiments; none
  without a project.
- `frontend/tests/e2e/project-lifecycle.spec.ts` (new, 2; own server on 8662, temporary `BNS_WORKSPACE`, own build):
  archive, then read-only and listed under Archive; restore; duplicate, marked and listed; trash with the preview
  ("never deletes a file"); permanent deletion disabled until the exact name; the lists stay apart; Arabic RTL.
  Run with `project-first.spec.ts`: **7 passed**. A screenshot of the trash dialog in Arabic (dark) was checked.
  An e2e run found the page not refreshing after Archive (the shell's query of the closed project moved off the
  shared cache entry); fixed with an explicit refetch of the page's project.
- Results:
  - `uv run pytest` (9 min 36 s): **1571 passed, 46 failed, 48 skipped** (1555 + 17 new; one previously passing
    test now fails, see below). 45 failures are the known ones of Tasks 03/04 (the same test ids). The 46th,
    `test_phase4_analysis_api.py::test_the_difference_layer_is_the_cores_and_refused_when_the_grids_differ`, reads
    the owner's real `outputs/runs`. During this task the owner made two new runs in the live studio, on a new area
    `vbcbcv`:
    `outputs/runs/development/multi_site-vbcbcv-…-20261130T215929Z` and `…-20261130T221317Z`. The test's pair of
    runs with different grids now spans two areas, and the core refuses that pair as `areas_differ` before
    `grids_differ`. The analysis code and the test are unchanged since Task 04 (`git diff e3f23fe` empty), so this
    is the data, not a regression. The test should choose its pair within one area.
  - `pnpm test`: **48 files, 324 tests passed**; `vue-tsc -b`, `pnpm lint`, `ruff check backend`: clean.
  - Playwright: `project-first` + `project-lifecycle`: 7 passed (above).
- Owner's data observed (not touched, not staged): a further study area `vbcbcv` (`data/raw/osm/vbcbcv.*`,
  `outputs/datasets/vbcbcv/`, two run folders) and `outputs/datasets/karrada/`, besides the Task 04 items.

Not done / limitations:
- "Open run as experiment" (`create-from-run`) does not send the open project yet; in a project that shares its
  areas with another, that experiment goes to the area's imported or oldest project (`project_for_area`).
- A later explicit legacy import may create a project again for the data of a permanently deleted user project's
  area (the importer's existing rule only remembers deleted *imported* projects).



## Task 06 — Project-scoped map-based study area creation (In progress, 2026-12-01)

Owner brief supersedes the previous outline: map selection, adjustment, coordinates, dimensions, area,
margin, validation, workspace persistence, map state and project isolation. No automatic data download/build.

Existing capabilities reused: Terra Draw selection/editing and keyboard drawing, server geometry validation and
local projection, proposed receiver rectangle and margin, workspace user-area config and creation record
(Task 02), explicit project attachment (Task 04), offline PMTiles. No scientific calculations changed.

This commit:
- Keys Study Area map cameras by project, restores local camera and serializes it into the existing project's
  state `view` string (restored on explicit open when no local camera exists). Drafts and undo history reset
  on project switches; stale proposal responses and late creation responses cannot select another project's area.
- Empty numeric draft, rectangle-first drawing shortcut, explicit basemap-unavailable/outside-bounds notice,
  bilingual text clarifying that circle/polygon outlines are display-only, and workspace-save wording.
- Reject archived/trashed projects before writing area files. Existing legacy unscoped API remains compatible.
- Adds backend tests for inactive projects and map rectangle creation without snapshot/build, plus unit tests for
  draft reset and camera key/state round-trip. Existing geometry and storage tests cover invalid outlines,
  bounds, immutable research config and persisted area records.

Verification blocker: GitHub connector can read/write the branch, but the execution container cannot resolve
github.com or registry.npmjs.org; clone and pnpm bootstrap failed. Repository test suites, frontend typecheck,
lint and browser checks were NOT run. This is a coherent partial commit, not a completed or accepted task.
Remaining: run focused backend/frontend and map-drawing browser tests in a real checkout, verify camera restore
on refresh/switch, map errors and boundary adjustment, and resolve any failures. Do not start Task 07.


## Task 07 — Acquire and manage building data (In progress, 2026-12-01)

Owner requested Task 07 on this branch despite Task 06's unresolved verification gate; Task 06 remains In progress.
Existing Study Area Data & builds tab, OSM XML/JSON imports, supplementary footprint extracts, height observations,
and explicit builds are reused. No new navigation or synthetic defaults.

Changes in this coherent partial commit:
- Explicit Overpass download: bytes received and phases (downloading, validating, saving, cancelling); cancellation
  is cooperative at read/checkpoint boundaries, not immediate during blocking network IO. Existing socket timeout,
  overall deadline checkpoints, size cap, invalid/partial-error payload rejection and exclusive immutable writes.
- Offline reuse: compatible downloaded snapshots only, verified SHA-256 and recorded query box covering the
  selected area's box and margin. Imported file target boxes do not prove source coverage. Copy exact bytes into
  a new area snapshot; original metadata, query, timestamps, licence and checksum retained. No source is overwritten.
- Verified snapshot GET includes raw building element counts with valid height tags, estimates from levels, missing
  heights and height-tag warnings, using the existing height policy. Raw counts are not processed scene counts
  or independently measured heights. Existing partial-coverage warnings survive reload.
- Bilingual UI, advanced format/height-model controls, explicit supplementary footprints and manual observations;
  area-keyed acquisition panel prevents carrying source choices into a different area.

Tests added/updated using local fixtures and mocked Overpass responses: offline reuse, immutable source, refusal
of imported coverage claims, raw height counts, cancellation and incomplete/error payload.
Verification blocker: execution container cannot resolve github.com; pnpm is unavailable. No checkout or full
test execution was possible. OpenAPI/client generation, backend tests, frontend typecheck/lint/browser checks
remain pending. Existing generated API client does not yet include the new endpoints (the Study Area uses
its handwritten typed HTTP wrapper). Do not mark Done before verification. Cancellation is not a durable job
across server restarts; manual observations still require a built variant as before.


## Task 08 — Build and manage versioned 3D simulation scenes (In progress, 2026-12-01)

Task 08 requested on the existing branch while Task 06/07 verification remains open. Reuses the real
dataset pipeline, Sionna scene XML/meshes, the height policies and three existing synthetic scenarios;
no change to their numerical assumptions or propagation cache keys.

- Studio requests versioned builds explicitly; legacy API names remain accepted. Versions retain the
  existing descriptive prefix plus a fingerprint/unique suffix. Input identity records geometry,
  verified snapshot + metadata, policy/model configuration, seed, observation content and worklist,
  selected extracts/specifications, builder/geospatial code and dependency versions.
- Builder checks input identity before and after building; stages files outside the discoverable
  area/variant tree, reserves new destinations exclusively and publishes scene.xml last. Previous
  scenes are never overwritten by this builder, including legacy CLI builds. Failed staging and
  reserved paths are retained rather than deleted; a versioned retry receives a new suffix.
- Completed builds are reused only after checking manifest identity, all scene-file hashes, report
  hashes and ray-tracer scene fingerprint. Explicit rebuild gets a new version even with identical
  inputs. Existing run references are not rewritten. Legacy builds without a version manifest are
  not treated as verified hits.
- Build cancellation for a process owned by the live server (terminate, then kill if necessary);
  a fully published verified scene is retained. Restart recovery verifies new manifests.
- Study Area's Scene & Building Data tab exposes height-model labels, optional recorded observations
  and available external height sources, build/rebuild, cancellation, reuse notice, per-project/area
  browser-persisted scene selection, existing 2D/3D map preview and quality-report navigation.
  A preview selection does not mutate existing experiments or runs.
- Tests added for verified reuse, forced rebuild, corrupt outputs, cancellation and retry. Existing
  scene and synthetic-height tests remain applicable.

Limitations: this is a coherent partial commit. Repository checkout/dependency resolution remains unavailable
(github.com and registry.npmjs.org DNS fail; pnpm absent); no full repository tests, generated OpenAPI
client update, frontend typecheck/lint, Sionna or browser checks were executed. No live scenes were built.
The input descriptor and existing raw source records are retained, not a full immutable copy of every
external extract or code dependency; changed inputs are detected at checkpoints, not locked during the
build. Scene selection is local UI state, not a default for future experiments. Cancellation of orphaned
processes and cleanup/recovery of abandoned staging directories remain to be verified/implemented.
Run focused tests and resolve failures before marking Done; do not start Task 09.


## Task 09 — Complete study area lifecycle management (In progress, 2026-12-01)

Owner issued Task 09 while prior verification gates remain open. Added nullable lifecycle and display fields
through migration 0009, project-scoped area lifecycle endpoints, optimistic metadata editing and immutable
scientific keys. Numeric rectangle revision creates a separate area and archives the previous project-local
row; duplicate copies only the original boundary. Neither inherits datasets or scenes. Old config, snapshot,
scene, experiment and run records remain unchanged. UI provides area management, restore, reference preview,
typed deletion confirmation and active selection; archived areas are excluded from ordinary active area lists
while retained for historic run scope. A deleted unused area is a tombstone, not a cascading SQL deletion.
Dependency checks include database references, on-disk manifests and experiments, snapshots, datasets,
observations, active jobs and builds/downloads, shared keys and related areas. Job submission and scene build
guard inactive areas; new revision uses a new key, so a scene of the old key cannot satisfy its new job.
Added fixture tests for revision/reference protection, state validation, restore, cross-project access and
unused-area tombstone deletion.

Limitations / verification: no repository tests or migration execution, generated client regeneration,
frontend typecheck or browser checks performed (same checkout/dependency access blocker). This is a coherent
partial implementation, not acceptance. Geometry revision is numeric only; reuse map-drawing workflow in a
later completion of this task. UI display-name support is in Study Area, not all application selectors.
Deletion intentionally preserves raw config; dependency scan is conservative, not an atomic filesystem/DB
transaction; concurrent CLI activity, legacy incomplete manifests and unscoped APIs require further audit.
New experiment creation/save and all dataset/observation mutation endpoints do not yet enforce lifecycle;
job submission and main scene build do. Direct CLI can still use the archived scientific key deliberately.
Archived shared keys are protected by project ownership for saved jobs; unowned inline jobs are ambiguous.
Verify restart, shared-area behavior, migration downgrade and race handling before Done. Stop at Task 09.


## Task 10 — Improve manual network planning (In progress, 2026-12-01)

Owner requested Task 10 on this branch with the previous verification gates still open. The existing Studio
station list, map add/drag/remove, undo/redo, station and carrier editors, carrier catalog, per-station
explicit carriers, experiment files and DB mirror are reused. No scientific radio defaults changed.

- Placement supports explicit rooftop/open-ground selection and an entered ground antenna height,
  a distinct set of selected experiment carrier IDs for a new station, and duplication at a different
  geographic site using the core's movement and next-ID functions. Duplication/movement preserve
  existing per-carrier settings and enabled state; duplicate at the same snapped site is refused.
  The placement response is checked against the existing technical validation for the affected station.
- Map-added stations default to the shown carrier only (or no carriers if none is shown); coordinate
  placement offers independent carrier selection. Existing saved stations using legacy null carriers
  keep their original semantics. Carrier definitions (frequency/bandwidth/technology) remain shared
  experiment records, station membership and antenna/power settings are independent.
- Placement is scoped to project/area and stale asynchronous responses are rejected. Create, save and
  save-as paths check active project/area membership (legacy unowned areas remain supported). New plans
  use the browser's selected scene version when present; the saved experiment still stores the immutable
  area key and variant. UI avoids automatically selecting a remembered experiment of a different area.
- Station and coordinate panels explain hard technical validation versus research suitability/spacing
  warnings; these warnings stay non-blocking. Added tests for duplicate placement, carrier independence,
  mount rejection, unknown carriers and file/DB persistence using existing scene fixtures.

Verification/limitations: no repository tests, frontend typecheck/lint, generated API client update or
browser checks executed because checkout/dependencies were unavailable in the previous environment.
The new placement fields use the handwritten HTTP wrapper; regenerate OpenAPI before release.
Mount is station-level (shared physical site); frequency and bandwidth are per experiment carrier,
not per-station overrides of the same carrier ID. Existing carrier editor supports separate definitions.
Duplicate is coordinate-based; map-click duplication and universal unsaved-plan switching safeguards
remain to be verified/completed. Existing scientific validations and spacing rules are unchanged.
This is a partial implementation, not accepted; run focused tests and fix failures before Done. Stop at Task 10.


## Task 11 — Objective-driven automatic network planning (In progress, 2026-12-01)

Reviewed existing rooftop generation, Poisson/hex distribution, greedy and genetic algorithms, Sionna trace jobs,
radio and spectral overlap evaluation. Added a project-scoped Studio objective planner with candidate preparation
from the existing eligible roof pool and a bounded deterministic beam/subset search on configured station records.
Supports coverage, worst-carrier outdoor P5 SINR, worst-carrier median Shannon rate, coverage-constrained station
count and weighted balance. Enforces selected count/spacing, optional roof suitability and per-carrier power cap;
preserves mixed carrier membership and recomputes co-channel and overlapping-carrier interference for each subset.
Subsampled cached ray-traced grids provide preliminary scores and full-grid evaluation reranks the shortlist.
Reports excluded candidates, target violations, selected IDs, settings, scene fingerprint and source labels; apply
is an explicit undoable edit of the unchanged working configuration. Process-local cancellation checks between
trials; previous greedy/genetic tools remain available. Assumptions recorded in docs/assumptions.md.

Limitations: this is a coherent partial implementation. No automatic tracing of uncached candidates or higher-ray-
count/profile refinement; users must simulate candidate stations first. Full-grid scores are cache-based at the
existing fidelity, not new independent ray tracing. No joint power/frequency/sector optimization; constraints use
fixed user-configured carrier values. The genetic algorithm is inspected but not integrated into the new constrained
objective search because its current fitness is coverage/count only and unconstrained. Search budget bounds trial
counts, not memory/elapsed time; cancellation is cooperative and not restart-durable. Objective proposal settings
are returned, not persisted as a separate immutable result record. Unit tests added; repository and representative
real simulation tests, OpenAPI regeneration, frontend typecheck/lint and browser checks remain unexecuted due to
previous checkout/dependency blockers. No actual coverage/SINR/rate values produced here. Stop at Task 11.


## Task 12 — Hybrid station placement and network plan comparison (In progress, 2026-12-01)

Extended the Task 11 subset search rather than creating another optimizer: required enabled station IDs are included
in every evaluated subset and conflicting locks/constraints are refused. Locked records are returned unchanged.
Candidate preparation stages results in a separate UI preview; search reads the staged configuration without writing
it. Explicit proposal preview shows retained, added and switched-off stations. Apply is an undoable working-copy
edit; reject/cancel clears previews and stale results. Save alternative reuses exclusive experiment save-as and leaves
the original open; objective settings are retained in the new experiment origin. Candidate copies can be traced separately.
Saved-plan comparison checks project ownership and exact current area/version, scene fingerprint, receiver grid/mask,
profile, engine, radio, carriers and research-config hashes before evaluating full-grid cached metrics. Common constraints
are reported separately; incompatible scope suppresses performance metrics. Recorded simulation results remain in
existing Analysis; cache results are not presented as new ray tracing. Added tests for mandatory selection/spacing,
cancellation and comparison identity. No new radio assumptions or propagation cache keys.

Limitations: full repository tests, API regeneration, frontend typecheck/lint and real simulations not executed;
Git checkout still fails DNS and pnpm is unavailable. No direct automatic trace scheduling; a candidate copy must be
simulated separately if cache misses occur. Lock selection is session-local until applied/saved as proposal metadata;
locks protect automatic selection, not manual edits outside the dialog. Preview list/map overlay is not a full interactive
map inside the dialog. Comparison recomputes current cached metrics, not historical per-plan snapshots; existing actual
run comparison is separate, with no new historical run comparison integration. Comparison endpoint is synchronous and
has no explicit cancel control. Need integration tests for independent persistence, lock records and cancel/apply, and
verify runtime compatibility before Done. Stop at Task 12.


## Task 13 — Project-driven simulation execution and results (In progress, 2026-12-01)

Reused existing durable job manager, supervisor, isolated workers, cache, writer and result/report readers.
Project-owned requests check plan ownership, active project/area, selected scene version, technical design,
requested transmitters, outdoor receiver cells and versioned scene integrity. Queue records target, experiment
digest, area geometry, scene file hashes, dataset manifest hash, research configuration contents/hashes, grid,
profile, engine, mechanisms and seeds. Worker verifies before tracing and before publication; drift refuses the
old request. Legacy request hash unchanged when no snapshot. Manifest contains execution snapshot and is published
last; run folder timestamps include microseconds. Run API maps prefer original recorded geometry; import/list
and project run filters prefer recorded ownership. Existing coverage, power, SINR, Shannon and mapped rate
readers unchanged. Snapshot identity/geometry unit test added.

Limitations: Git DNS failure confirmed in this session; pnpm absent. No full repository, engine, backend or frontend
tests run; OpenAPI/client generation pending. Snapshot captures config and file hashes, not a separate frozen scene
workspace; changed inputs refuse queued/resumed jobs, and external concurrent writes during tracing remain a race.
Legacy unowned requests retain previous behavior. Existing job recovery/cancel reused; cancellation during evaluation
checked before publication. Historical map projection restored in run API, but report/reopen-as-editable paths are
not fully audited. Legacy runs without geometry still use current config. Project list filtering is not universal API
authorization and unowned runs may fall back to area matching. Experiment-level Analysis/Reports filter and end-to-end
acceptance remain pending. No actual simulation results produced. Stop at Task 13.


## Task 14 — Portable project archives (In progress, 2026-12-01)

Extended the existing .bnsproj ZIP and EXPORT.json/database.json format to schema 2; schema 1 remains readable.
Whole-project export combines per-area records and shared payloads (deduplicated) in the same layout. Explicit
project ownership scopes experiments/results; archived area metadata and original project/area IDs are recorded.
Export scope toggles source data, observations, results, scenes and cache; versioned dataset metadata included.
Inspection uses the existing streamed checksum/size/path validators per area and shows area list and engine version
differences. Import accepts missing area definitions, appends only to user-area config using existing lock/backup,
and adds project/area records before the existing mirror. Rechecks conflicts under import lock; existing different
files or ownership refused. Preserves source ids for run provenance, never rewrites manifests. Workspace path resolver
used for raw/scenes/cache/datasets. Added scene XML mesh-reference and entry type restrictions. Existing GBA
exclusion and photo metadata checks retained. Pending marker written before importing configuration/payload.

Verification and limitations: direct Git checkout attempted and DNS failed; pnpm absent. No repository tests run;
new tests cover fresh-area round trip, unsafe mesh reference and schema 1 compatibility but are unexecuted.
Full multi-area round trip, restricted-content audit, compatibility and historical reopening still need real fixtures.
Existing import recovery is compensating, not a single DB/filesystem transaction; newly added definitions and project
rows are retained for retry on failure; crash recovery is not fully atomic. Conflict resolution is identical-reuse or
refusal (no ID rewriting or merge); import into workspace with same area owned by another project is refused.
Dependency completeness (including worklists and alternate footprint extract names), full licence-content verification
and report manifest integrity beyond existing checks remain incomplete. Generated API contract not regenerated.
No user data was exported or imported here. Stop at Task 14.


## Task 15 — Final integration, regression testing, and cleanup (In progress, 2026-12-02)

The final audit did not confirm Tasks 00–14 all complete: Tasks 00–05 are recorded Done, while Tasks 06–14 remain
In progress in this ledger because their required integration evidence is incomplete. Their task commits are present
on `feature/project-driven-simulator` through `0d9281b`; committed code is not by itself evidence that a task passed
its gate. No task status was promoted based on unexecuted tests.

Fixed two integration defects found during the audit:

- Project-owned study areas could not save building observations because the database lookup required the legacy
  project-area link. It now resolves the configured global study-area name; the project-first regression flow passes.
- Area-config responses now handle an optional backup path when a first write has no prior file.
- The project create and removal dialogs now expose their heading as the dialog's accessible name. The browser test
  asserts the create dialog name.
- The clean-distribution manifest no longer requires a local demo experiment that is not shipped in the project-first
  empty-workspace package. The first archive attempt proved that requirement made clean builds fail; no owner file was
  restored.

Validation actually run:

- Full `uv run pytest`, before the final two fixes: **1,591 passed, 49 failed, 47 skipped, 10 deselected** in
  556.48 s. Failures include missing local demo/run fixtures, the known i18n checks and retired-app cache check;
  this was not a clean baseline and the full suite was not rerun after the fixes.
- Focused project/area backend regressions after the observation fix: **56 passed**.
- Database and migration selectors: **39 passed, 19 skipped**. Skips require historical migration fixtures absent
  from this checkout; workspace migration tests ran.
- Focused Windows launcher selectors: **30 passed**.
- Real Sionna RT CPU engine suite: **7 passed**.
- Frontend unit tests: **328 passed**; typecheck passed; lint completed with 0 errors and 6 warnings; production
  build passed.
- Four targeted browser tests passed (project register, project-owned area/build/observation flow, archive export
  and import). The full browser suite has 117 tests; it was stopped after repeated failures in the first 26 and
  has no final aggregate result. Its offline test fails because the empty temporary workspace has no active project,
  so `/studio` correctly remains on the project-selection screen and no map canvas exists. Another browser flow
  attempted to open the absent local `demo-research-baseline-network.json` fixture and logged `FileNotFoundError`.
  Offline map operation is therefore not verified.
- Accessibility checks covered the Projects screen/dialogs: Axe 4.12.1 reported zero WCAG 2.2 A/AA violations.
  Keyboard project creation, Escape focus restoration, Arabic/RTL and English/LTR, and light/dark themes were
  checked there. This is not a full-app accessibility certification.
- One-sample preview traces at 1e8 rays / 25 m cells exited cleanly on CPU and available GPU. CPU: 8.1 s wall,
  117.7 s CPU, 14.6 busy cores, 0.84 GB peak commit. GPU: 1.3 s wall, 1.7 s CPU, 1.3 busy cores, 1.1 GB peak
  commit. These are individual samples, not a performance comparison or a full GPU test suite.
- Distribution: the initial build at `38702df` failed because `outputs/experiments/demo-*.json` is absent and is
  not part of this empty-workspace checkout. After removing that obsolete required pattern, the build at `11af4ad`
  produced a **26.2 MB** archive (1,763 packaged files; 90 excluded). Outer SHA-256:
  `b1cb9926d7085a3de2e22f45c0159f779946e1b05d038740502d47771b76819e`. Verified the sidecar hash, 1,696 internal
  file checksums, delivery entry points, and absence of restricted GBA/demo-experiment paths.

No datasets, run outputs, historical evidence, or unrelated obsolete-code candidates were deleted. No performance
improvement is claimed. A single complete create-to-report user journey, full browser suite, offline map operation,
and full final regression pass remain unverified. Release readiness is **Blocked**; do not label Tasks 06–14 Done or
call this a release candidate until their gates pass. Checkpoint commits `38702df` and `11af4ad` are recorded on the
branch; review PR #4 is open against `master` and remains unmerged.


## Post-audit study area UX — unrestricted selection (2026-12-01)

Owner requested free area sizes, world map and automatic place names. Existing 100–4000 m / 4 km² limits now
warn rather than block creation; geometry validity, projection, request radius/size guards and download limits
remain. Existing solver remains rectangular; large scenes are not validated by this change. Study Area has an
explicit online OpenFreeMap vector basemap toggle (CSP permits only its tile host); offline remains default.
Browser labels use available place points in loaded vector tiles; selected outline's bounding box can suggest an
editable display name, no external reverse-geocoding API. Internal safe key stays separate and can be edited
before creation. Names are persisted in project study-area metadata; no scientific identifiers rewritten.
Tests added/updated for size warnings and name selection. No full tests run here: direct Git DNS failure and
pnpm absent. Live map tile availability, rendering, label accuracy, browser workflow and large-area engine
resource usage remain unverified. Task 15 release gate unchanged; PR not merged.


## Post-audit objective planning — automatic candidate preparation and trace queue (2026-12-02)

Search no longer depends on the operator first staging candidate stations. The planner uses all enabled
network carriers, generates unused suitable rooftop candidates (bounded by existing station count), and
keeps the pool separate from the active plan. Empty roofs or unserved carriers return specific refusals.
On a cache miss the existing search service returns the exact eligible trace configuration; the UI queues
an inline, project-scoped trace-only job through the existing supervisor and isolated ray-tracing workers,
polls progress, then retries the same search. Trace-only jobs retain their cache, logs, immutable input
snapshot, cancellation and recovery; they do not publish a run folder or result. Their hash differs from
a normal simulation. Locked settings and explicit preview/apply remain intact. A restarted browser can
repeat search to reuse cache; the UI orchestration itself is not persisted. Added focused job/hash tests.
Git checkout DNS failure and missing pnpm confirmed in this session; no tests or engine/browser run
executed here. Generated API contract not regenerated; integration and release readiness remain blocked.


## Post-audit planning navigation (2026-12-02)

Removed the objective planner from Stations / Station Sources. A single Studio-wide dialog is mounted
in the main command row and can be opened from the command palette or Network Planning's Automatic
Planning action (including its empty state). Manual station actions and approximate placement remain
in Stations. Existing cached SINR refinement remains available under Results with a distinct bilingual
label; algorithms, job handling, and scientific calculations are unchanged. Added a browser navigation
regression test using the existing demo fixture. Git checkout DNS failed and pnpm is not installed here;
frontend typecheck, lint and browser tests were not run. Release gate unchanged.


## Objective candidate carrier serialization regression (2026-12-02)

Corrected the reported S1 carrier-type validation error: convert the generated dataclass station list to
JSON-compatible values before design validation, including explicit mixed-carrier memberships. Strict
validation is unchanged; no data, radio settings or scientific calculations are altered. Added a
regression test for empty and existing plans with explicit carriers and separated the enabled-carrier
labels in the dialog. Git checkout DNS failure and missing pnpm reconfirmed; repository tests not run.
Release gate unchanged.


## Manual station placement carrier serialization regression (2026-12-02)

The owner reported HTTP 422 from POST /experiments/{id}/placement (same explicit carrier tuple/list
error as candidate generation). Reuse a single station_dicts serializer at the configuration boundary
for placement (add, move, duplicate), rule roofs, template and import responses, carrier edits,
objective candidates, and planning responses. Validation still rejects invalid incoming JSON shapes;
null, empty list, and explicit per-carrier settings retain their distinct meanings. Added isolated
handler regression cases for all three placement modes and all three membership modes. Existing
scene-backed duplicate/persistence tests remain. No scientific changes or data writes. Direct Git DNS
failure reconfirmed; full repository tests cannot run here. Release gate unchanged.


## Simulation dialog — unserved carrier scope (2026-12-02)

Reported 422 on starting a mixed network with five selected carriers and four transmitting carriers.
The dialog now partitions selected carriers using the shared station membership predicate, names
included/excluded carriers, and queues only those with an enabled transmitter. A shown carrier must
be selected and transmitting. No carrier selection or station setting is changed; a run records only
its requested carriers, with the existing interference logic and backend readiness validation intact.
After save, recheck the saved configuration's requested scope before queueing. If no carrier can
transmit, block start with a localized explanation. Added focused frontend scope regression cases.
No engine or repository test suite executed in this environment; release gate unchanged.


## Student-facing Arabic terminology (2026-12-02)

Replaced literal planning/search, genetic algorithm and simulation labels with descriptions of their actual purpose. Objective planner now explains the candidate cap, objective, spacing, fractional coverage target, transmit-power filter, preliminary evaluation cap and reproducible random seed. Advanced settings are grouped separately without changing defaults, request values, or scientific algorithms. Clarified result metrics, balanced weights, and common exclusion reasons in both languages. Scoped review of Studio and Planning translations; no whole-app translation or browser audit. Tests/typecheck not run in this environment. Release gate unchanged.


## Online world-map loading and recovery (2026-12-02)

Reported blank world basemap after switching from local PMTiles. Use OpenFreeMap's documented direct
vector tile templates, beginning with its equivalent backup_planet route (recommended upstream for
blocked /planet paths), then try the standard planet route once after a 12-second initial timeout.
Source maxzoom 14 allows overzoom; use the typed theme Palette. Display loading, alternate-route,
error and retry states; actual loaded tile events mark readiness, not metadata alone. Preserve map
camera, drawing and other local overlays, local archive mode, and the existing narrow CSP. Both routes
use the same provider; this is not a guarantee against outages or network blocking. Added source and
layer unit tests. Actual provider reachability/browser rendering on the owner's PC and repository test
suite not verified here. No changes to scientific inputs or local datasets. Release gate unchanged.


## Reject invalid path-gain cache entries (2026-12-02)

Reported NaN/infinite path gain in automatic planning. Existing cache checks covered file integrity
but not numeric validity, so a checksummed invalid trace could be repeatedly reused. Apply the
radio evaluator's existing finite [0,1] linear-gain requirement when reading, staging and publishing
trace maps. Invalid legacy entries count as missing and are retraced through the current queue;
if replaced, the original files are copied to a sibling pathgain-rejected directory. Refuse a new
invalid worker result with frequency, transmitter coordinates and job key in the error; no clipping,
zero substitution, automatic engine changes or new cache keys. Valid zeros remain legitimate no-path
values. Added regression cases for invalid numbers, retrace preservation and staged batch rejection.
Actual source of nonfinite output on the owner's machine is not established without its worker log.
Full repository and Sionna RT tests not run in this environment; release gate unchanged.


## Objective planning recovery after nonfinite candidate trace (2026-12-02)

Owner reported a fresh worker result with one nonfinite cell at 1.8 GHz, not merely a stale cache.
The objective planner now recognizes the specific failed numeric-validation diagnostic and retries
search with the failed trace key. The backend resolves that key against jobs of the exact candidate
pool and excludes every affected unlocked site whose trace is still missing; unrelated keys are
refused. Preserve original station records, require carrier service and minimum site count, and refuse
if a locked site fails. The UI uses distinct trace-job idempotency keys for bounded rounds, reuses
committed traces, displays exclusions, and records them in proposal provenance. Other job errors remain
fatal. Normal simulations continue to reject invalid maps; no numerical repair or auto engine switch.
Added key-mapping regression test. The worker's underlying numerical failure is not diagnosed without
scene and engine reproduction, and no repository/engine or browser tests were run here. Release gate
unchanged.
