# Project-driven simulator — implementation roadmap

Goal: turn the Atlas studio from an application that assumes the prepared Baghdad research data
(`tahrir_bab_al_sharqi*` scenes, imported legacy records) into one driven by user projects: it starts on an
empty workspace, and the user creates projects, prepares their areas and scenes, configures experiments and
runs them, through the existing scientific core.

Branch `feature/project-driven-simulator`, from master `9cff611` (2026-11-30). Status per task:
`PROGRESS.md`. Repository rules: `AGENTS.md`, `CLAUDE.md`.

## Principles

1. **Reuse before building.** The core (`src/bns`), the shared app logic (`src/bns/app`), the studio services
   (`backend/bns_studio/services`), the job system and the legacy importer already do most of the work; tasks
   wire them to projects rather than re-implement them.
2. **Science unchanged.** Calculations, cache keys, classifications (configuration / dataset / validation) and
   height provenance are preserved. Existing runs stay readable exactly as recorded.
3. **No data loss.** Existing installations, the real database, datasets, runs and backups keep working;
   migrations are additive and reversible.
4. **Empty is a valid state.** Every screen shows an honest empty state; nothing is invented to fill it.
5. **One task at a time,** each ending with focused tests, a PROGRESS.md update and its own commit.

## Tasks

Tasks 00–05 are defined by the owner's briefs. The titles of Tasks 06–15 are the working outline
inferred from those briefs (project CRUD and project study areas, outlined first as 02–03, now wait for a later brief) (Task 01 defers "project CRUD" and "scene management"); each is replaced by the
owner's brief when it is issued, and PROGRESS.md records the brief actually executed.

| # | Task | Depends on | Brief |
|---|---|---|---|
| 00 | Establish the implementation baseline (branch, AGENTS.md, plan, progress) | — | issued |
| 01 | Allow startup without existing research data (launcher checks software only; empty workspace starts; honest empty states; no automatic import, download, scene build or demo) | 00 | issued |
| 02 | Separate application code from user workspace storage (one workspace path resolver, `bns.storage`; research configuration vs user records; compatibility with the repository layout) | 01 | issued |
| 03 | Safe legacy workspace migration (dry run, backup, copy-then-switch, verification, idempotent, resumable, rollback) | 02 | issued |
| 04 | Project-first creation and editing (create an empty project, edit, open/switch, saved state, status and activity, search; every screen scoped to the open project) | 03 | issued |
| 05 | Safe project lifecycle: archive, restore, duplicate configuration, delete with dependency preview, active-job protection | 04 | issued |
| 06 | Project-scoped map-based study area creation (draw, preview, validate, save in workspace; no automatic data preparation) | 04 | issued |
| 07 | Acquire and manage building data for the selected study area | 06 | issued |
| 08 | Build and manage versioned 3D simulation scenes | 07 | issued |
| 09 | Complete study area lifecycle management | 08 | issued |
| 10 | Improve manual network planning | 09 | issued |
| 11 | Implement objective-driven automatic network planning | 10 | issued |
| 12 | Hybrid station placement and network plan comparison | 11 | issued |
| 13 | Integrate project-driven simulation execution and results | 12 | issued |
| 14 | Complete portable project import and export | 13 | issued |
| 15 | Final integration audit, regression results, blockers and release readiness on the branch | all | issued |

## Baseline facts (Task 00 inspection, 2026-11-30)

- Master `9cff611` contains the merged legacy Streamlit retirement (PR #2, `463d680`) and the unified
  launcher (PR #1). No local or remote branch is ahead of master: there is no pending integration.
- Launcher (`scripts/launcher.py`): checks Windows, uv, Python/locked runtime, LLVM, frontend build, Node/pnpm
  when a build is needed, **five required Baghdad scenes (`DATASETS`)**, basemap (warning), GPU (info). A
  missing scene is `MISSING`, so the launcher refuses to start until `scripts/build_dataset.py` has built all
  five (repair step). The GUI (`scripts/launcher_gui.py`) shows the same checks. Task 01 removes this.
- Studio start (`backend/bns_studio/main.py`): schema upgrade with backup, then start hooks: job supervisor,
  dataset-build reconciliation, artifact verification, and the **first legacy import**
  (`api/migration.py: first_import`), which runs automatically on the default data folder when no import has
  been made. Task 01 makes it explicit-only for a fresh workspace.
- Database: SQLite via SQLAlchemy + Alembic (`backend/migrations/versions/0001…0006`); `projects` and
  `study_areas` tables exist (filled today by the legacy import).
- Storage: `outputs/studio/` (database, backups, job state), `outputs/experiments/`, `outputs/runs/`,
  `outputs/app_runs/`, `data/scenes/`, `data/cache/pathgain/`, `data/tiles/`.
- Tests: `uv run pytest` (testpaths `tests`, `backend/tests`; engine and perf markers excluded by default);
  frontend `pnpm test` (vitest), `pnpm typecheck`, `pnpm lint`, `pnpm e2e` (Playwright).

## Task 15 brief

Audit completion and commit evidence for Tasks 00–14; verify the project-first user journey through data acquisition,
scene build, planning, simulation, analysis, reports and archive export/import. Run applicable backend/database,
frontend, browser, scientific/engine, launcher/offline, distribution and resource checks. Review Arabic/English,
RTL/LTR, accessibility and light/dark behavior. Remove only implementation-owned code or configuration proven
obsolete, preserving historical records, research data and reproducibility. Record only executed test outcomes,
limitations, measurements and release readiness in `PROGRESS.md`; never claim an unexecuted check passed. Create a
checkpoint commit and review-ready pull request against `master`; do not merge.
