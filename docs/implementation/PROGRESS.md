# Project-driven simulator — progress

Branch `feature/project-driven-simulator` (from master `9cff611`). Roadmap: `PROJECT_DRIVEN_PLAN.md`.
Statuses: Not started · In progress · Blocked · Done (complete **and** tested). Resume from `git status` and this
file after an interruption.

| # | Task | Status | Depends on | Commit |
|---|---|---|---|---|
| 00 | Implementation baseline | Done | — | see git log (`docs(implementation): establish …`) |
| 01 | Startup without existing research data | Not started | 00 | — |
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
