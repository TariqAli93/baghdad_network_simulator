# Project-driven simulator — progress

Branch `feature/project-driven-simulator` (from master `9cff611`). Roadmap: `PROJECT_DRIVEN_PLAN.md`.
Statuses: Not started · In progress · Blocked · Done (complete **and** tested). Resume from `git status` and this
file after an interruption.

| # | Task | Status | Depends on | Commit |
|---|---|---|---|---|
| 00 | Implementation baseline | Done | — | `88a7ae1` |
| 01 | Startup without existing research data | Done | 00 | `4ab6881` |
| 02 | Separate application code from workspace storage | Done | 01 | `e7547c6` (+ record keys in Task 03) |
| 03 | Safe legacy workspace migration | Done | 02 | see git log (`feat(migration): …`) |
| 04 | Scene management | Not started (brief pending) | 03 | — |
| 05 | Building heights per project | Not started (brief pending) | 04 | — |
| 06 | Project experiments | Not started (brief pending) | 04 | — |
| 07 | Project runs | Not started (brief pending) | 06 | — |
| 08 | Results and analysis per project | Not started (brief pending) | 07 | — |
| 09 | Site planning per project | Not started (brief pending) | 08 | — |
| 10 | Validation evidence per project | Not started (brief pending) | 08 | — |
| 11 | Reports and exports per project | Not started (brief pending) | 08 | — |
| 12 | Project archive | Not started (brief pending) | 07 | — |
| 13 | Explicit legacy import into projects | Not started (brief pending) | 02 | — |
| 14 | Launcher, distribution, documentation | Not started (brief pending) | 01–13 | — |
| 15 | Final regression and acceptance | Not started (brief pending) | all | — |

## Open blockers and known issues

- **Pre-existing test failure (not caused by this branch):**
  `backend/tests/test_installation.py::test_single_supported_launcher_and_removed_legacy_ui` fails on this
  computer because the untracked folders `app/__pycache__/` and `tests/app/__pycache__/` (bytecode left by the
  retired Streamlit UI) still exist; the test asserts `app` and `tests/app` are gone. Nothing tracked is involved.
  Fix by the owner: delete those two `__pycache__` folders (not done here: no deletions without the owner).
- **Pre-existing i18n test failures** (`tests/unit/test_i18n.py`, two tests): see Task 00 baseline. Owner
  decision needed: remove or translate the four test areas in `configs/study_area.yaml`; update the `t()` scan.
- `ruff check scripts` reports pre-existing findings in `scripts/launcher*.py` (import order, line length); the
  files are left as they were apart from the Task 01 change. `backend/` is ruff-clean.
- **The owner moved 12 experiments to `outputs/experiments/.deleted/` on 2026-11-30 at 23:37–23:38** (the audit
  log names actor `local`, via the live studio on 8600; recoverable, nothing destroyed; the tracked
  `outputs/experiments/demo-research-baseline-network.json` therefore shows as deleted in `git status` and is
  left uncommitted). Since then the tests built on `backend/tests/migration_tree.py` skip on this computer
  (17 in the importer, migration API, recovery modules: they need those experiment files). The workspace migration
  tests use their own fixture and run.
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
