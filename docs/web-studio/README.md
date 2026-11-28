# Local Web Studio

The successor of the Streamlit application: a Vue 3 interface served by a FastAPI backend on
`http://127.0.0.1:8600`, in front of the unchanged scientific core (`src/bns`). Branch
`feature/local-web-studio`; Streamlit (`app/`, port 8501) stays the delivered application until the parity gate
(Phase 4) and the final UI acceptance (Phase 7) are passed. Roadmap: `docs/implementation-plan.md`
(revised 2026-11-28: functional phases 2–6, redesign 7, release 8).

```
Browser (Vue 3, Vuetify + Tailwind, MapLibre)  ──REST /api/v1, binary grids (SSE: phase 2)──►  FastAPI (backend/bns_studio)
                                                                                        │  services, jobs (SQLite: phase 2)
                                                                                        ▼
                                                     src/bns (scientific core)  ──►  scripts/run_workspace.py
                                                                                        isolated Sionna RT workers
```

| Document | Content |
|---|---|
| `phase0-baseline.md` | starting commit, tests, dependencies, data inventory, the API-to-worker check, performance, contradictions and decisions, risks |
| `traceability.md` | P1–P18, U1–U7, C1–C7, A1–A18 and the brief's engineering requirements: legacy status and studio phase |
| `legacy-parity.md` | every capability of the Streamlit pages, and the logic that must move into `bns` first |
| `design-system.md` | tokens, Vuetify + Tailwind integration, layout, RTL, data display |
| `phase1-prototype.md` | the Phase 1 prototype, its review and open items |
| `deferred-ui-redesign.md` | Phase 7 redesign requirements (the Phase 1 visual design is not the production direction) |
| `data-protection.md` | recovery points, the legacy backup, missing historical files, migration rules |
| `phase2-backend.md` | database, jobs, events, migration, tiles (Phase 2 record) |
| `phase3-studio.md` | the complete Simulation Studio: experiment writes through the core, live validation, trace status, evaluation from the cache, the Vue-vs-CLI gate (Phase 3 record) |
| `phase0-api-check.json`, `phase0-perf.json` | measured records of Phase 0 |

## Rules the studio keeps

- The backend computes nothing scientific: every value comes from a `bns` function or from a run's recorded
  artifacts. The browser never touches SQLite or the files.
- Simulations run as `scripts/run_workspace.py` processes (`bns.app.workspace_runs`), one at a time, through the
  isolated workers; results are accepted only from clean worker exits. Closing the browser or restarting the
  server does not stop a run.
- The server binds to loopback only; state-changing requests need the session token (`X-CSRF-Token`), a same
  origin and no cross-site fetch; no CORS; only `frontend/dist` is served as static content.

## Commands

```
uv run python -m bns_studio [--port 8600] [--no-browser]   # the studio server (opens the browser)
uv run pytest backend/tests                                 # backend tests (also part of `uv run pytest`)
uv run ruff check backend
uv run python -m bns_studio.migration.discover --out FILE   # read-only inventory of the legacy data
uv run python backend/tools/phase0_api_check.py             # a real trace through the API vs the CLI
```
