# Project-driven simulator — progress

Branch `feature/project-driven-simulator` (from master `9cff611`). Roadmap: `PROJECT_DRIVEN_PLAN.md`.
Statuses: Not started · In progress · Blocked · Done (complete **and** tested). Resume from `git status` and this
file after an interruption.

| # | Task | Status | Depends on | Commit |
|---|---|---|---|---|
| 00 | Implementation baseline | Done | — | `88a7ae1` |
| 01 | Startup without existing research data | Done | 00 | see git log (`feat(launcher): start without …`) |
| 02 | Project CRUD | Not started (brief pending) | 01 | — |
| 03 | Project study areas | Not started (brief pending) | 02 | — |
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
