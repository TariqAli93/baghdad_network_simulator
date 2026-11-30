# AGENTS.md — Baghdad Network Simulator

Repository-specific instructions for coding agents. `CLAUDE.md` is the full rule book (science, data,
engine, conventions); this file is the short version plus the rules of the current implementation
programme. When the two disagree, `CLAUDE.md` wins for scientific rules.

## Current programme

- Branch `feature/project-driven-simulator` (from master `9cff611`). Never merge into master; never push
  or force-push without the owner's explicit authorization.
- Roadmap: `docs/implementation/PROJECT_DRIVEN_PLAN.md`. Status, commits, blockers and test results:
  `docs/implementation/PROGRESS.md`. Read both before starting a task.
- Execute only the task that was explicitly requested, then update PROGRESS.md, commit and stop.
- If interrupted: resume from `git status` and PROGRESS.md; keep unfinished changes, never discard them.
- A task is "Done" only when it is complete and its tests were run and passed. Otherwise it is
  "In progress" or "Blocked", with the reason.

## Never

- Delete or overwrite datasets, experiments, runs, databases, backups, `data/raw/**` or `outputs/**`
  (move aside instead). Never `git clean`, `git reset --hard`, `git checkout -- .` or force push.
- Touch unrelated local modifications (the owner works in the live studio: `configs/study_area.yaml`,
  `outputs/`, the demo experiment may be modified and stay uncommitted).
- Change a scientific calculation, classification, provenance record or cache key silently. Assumptions go
  to `docs/assumptions.md`; numbers come only from executed runs.
- Add default powers, gains, noise figures, thresholds or targets in code; add a gain on top of an EIRP.
- Mock or fabricate data, results, references or demo content shown as real.
- Write a destructive database migration. Migrations are additive and reversible (Alembic,
  `backend/migrations/versions/`; check autogenerate output: it tries to drop `buildings_rtree*`).

## Architecture in one screen

```
frontend/ (Vue 3 Atlas UI) ──/api/v1──► backend/bns_studio (FastAPI, SQLite outputs/studio/bns.sqlite)
                                                │ services, jobs, migration (legacy import)
                                                ▼
                       src/bns (scientific core) ──► scripts/run_workspace.py ──► isolated Sionna RT workers
```

- Scientific logic lives in `src/bns` only; the backend computes nothing scientific. Shared app logic:
  `src/bns/app`. Propagation (`bns.simulation.propagation`, cached by job key) and radio
  (`bns.simulation.radio`) stay separate.
- **Storage paths come only from `bns.storage`** (`for_root(root).scenes`, `.runs`, `.pathgain_cache`, ...; study
  areas through `bns.geospatial.study_area.load_area_configs` / `area_entries`). Default = the repository's legacy
  layout (unchanged paths); `BNS_WORKSPACE=<absolute folder>` = a workspace outside the repository. Never build
  `root / "data" / ...` or `root / "outputs" / ...` by hand in new code.
- Studio data dir: `outputs/studio/` (override `BNS_STUDIO_DATA`); static build `frontend/dist`
  (`BNS_STUDIO_STATIC`); tiles `data/tiles` (`BNS_STUDIO_TILES`); port 8600 (`BNS_STUDIO_PORT`), loopback only.
- Scenes: `data/scenes/<area>/<variant>/scene.xml` (built by `scripts/build_dataset.py`, git-ignored).
- Launchers: `Baghdad Network Simulator.bat` → `scripts/launcher.py` (stdlib only, never imports the engine);
  GUI `scripts/launcher_gui.py` (CustomTkinter) reuses `launcher.py`; server child `scripts/launcher_server.py`.
- Database models `backend/bns_studio/database/models.py`; API routers `backend/bns_studio/api/`; OpenAPI
  contract `frontend/openapi.json` (regenerate the client with `pnpm gen:api`).

## Tests (run the focused ones for every change)

```
uv run pytest                      # unit + backend (excludes engine and perf markers)
uv run pytest tests/unit/test_smart_launcher.py backend/tests/test_launcher.py
uv run pytest -m engine            # real ray tracing (slow)
uv run ruff check backend          # clean; scripts/ and src/ have older findings
cd frontend && pnpm test && pnpm typecheck && pnpm lint      # vitest, vue-tsc, eslint
```

Tests use their own `BNS_STUDIO_DATA` temp folder and port; never the real database on 8600.
Shell: use `uv run python` (bare `python3` hangs in Git Bash).

## Commits

One commit per completed and tested task (or coherent part), message `type(scope): summary`, ending with the
attribution line required by the session. Stage files by name; never `git add -A` over unrelated changes.
