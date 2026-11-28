# Local Web Studio — Phase 1: interactive prototype and design system

Status: **awaiting visual approval** (mandatory gate; no full production UI work before it). Date 2026-11-28.

## How to open it

```
uv sync                      # backend dependencies (FastAPI, SQLAlchemy, Alembic)
.\build-web.ps1              # builds frontend/dist (Node 22 + pnpm 10, build time only)
.\run-web.ps1                # http://127.0.0.1:8600 (opens the browser)
```

The Streamlit application is unchanged and still starts with `run.ps1` on port 8501.

## What is real and what is not

| Real (from the repository's data and the scientific core) | Prototype only (labelled in the interface) |
|---|---|
| Study areas, receiver and clip boxes (WGS84 from the local transverse Mercator) | Station edits (move, add, remove, values, carriers): kept in the browser with undo/redo, never saved, never simulated; results stay those of the saved experiment and are marked so |
| 2,521 building footprints of the study district with their height records and full provenance (2D and 3D extrusion); 2,507 of the heights are Synthetic Urban Model estimates, never measurements | Drawn study-area shapes: validated by the backend (UTM area, validity) but not saved; OSM fetch and scene building arrive in Phase 3 |
| Experiments, their stations (with `carriers_mode` all/explicit and per-carrier values), carriers, scientific classification computed by `bns` | Projects: a project is a study area until the project table exists (Phase 2) |
| Runs of every manifest generation; result grids (Float32, recorded values) drawn on the map; metrics, CDFs, generation tables, cell values; incomplete run folders listed as such | Buttons for later phases are visible but disabled with the phase that brings them |
| Jobs: the global job status and run log read the real run-control state; **Simulate** starts a real run of the saved experiment through `POST /api/v1/jobs` | No basemap tiles yet (PMTiles in Phase 2); the map shows the real footprints, boxes and results |
| Site plans, TR 38.901 validation, MATLAB case status, roadmap, the printable report (as produced by `bns.reporting.report`) | |

Nothing in the browser computes a scientific quantity: grids are coloured, never recomputed; display-only
operations (cell lookup under the cursor, a difference of two compatible recorded grids in Analysis, wedge
geometry of sector bearings) are labelled as such in the code.

## Screens

The seven screens of the specification, in workflow order on the navigation rail (Alt+1–7): Projects, Study
Area, Simulation Studio, Network Planning, Analysis (Comparison, Scientific Validation), 6G Roadmap, Reports &
Export. Settings is a dialog (language, theme, engine versions, storage use). Command palette: Ctrl+K;
shortcuts: `?`.

Simulation Studio (built first, the reference for the others): experiment selector, undo/redo, tools (select V,
add station A, move G, measure M), carriers 1–5 coloured by scenario, result layer, 2D/3D (P), Simulate
(Ctrl+Enter); network panel (stations with their carriers, carriers with status and the candidate-6G and
3.5 GHz-assumed notes, display options); map (footprints, receiver and clip boxes, recorded result grid with a
legend that states unit, range, no-path and indoor cells, stations with sector bearings, measure); inspector
(station with all/explicit carriers and per-carrier values, building provenance, all layer values of a grid
cell); results drawer (metrics per carrier with the coverage criterion, CDFs of SINR and rate, by generation,
run log).

## Design system

`docs/web-studio/design-system.md`: tokens, the Vuetify + Tailwind integration (prefixed utilities, no
Preflight, one cascade-layer order, Sass settings), RTL rules, layout, data display, accessibility.

## Defects found and fixed while building the prototype

| Defect | Cause | Fix |
|---|---|---|
| Map collapsed to 0 px | MapLibre's unlayered CSS (`position: relative`) beat the layered Tailwind utility | third-party CSS in a `vendor` layer; map container wrapped |
| Vuetify buttons and tabs unstyled in the production build only | the build loads Vuetify's CSS chunk first, so Vuetify created its layers before the studio's order statement | the layer order is declared inline in `index.html` before any stylesheet |
| MapLibre worker refused in production | `.mjs` served as `text/plain` (no MIME type in the Windows registry) | the backend registers `text/javascript` for `.mjs` (test added) |
| Result image blocked in production | MapLibre fetches `blob:` URLs; the CSP allowed only `'self'` in `connect-src` | `connect-src 'self' blob:` |
| Worker messages failed (`DataCloneError`) | Vue reactive arrays cannot be cloned | raw copies are posted |
| MapLibre worker not found in development | MapLibre names its worker through a variable Vite cannot follow | the worker is imported as an asset URL and set with `setWorkerUrl` |

## Tests

`pnpm typecheck` (vue-tsc, strict), `pnpm test` (Vitest: grid colouring, language catalogues: same keys,
placeholders, no empty Arabic text), `pnpm lint`, Playwright smoke tests against the built studio
(`tests/e2e/screens.spec.ts`: every screen in both languages without console errors, the studio shows a run's
results, keyboard, CSRF refusal). Backend: `uv run pytest backend/tests`, `uv run ruff check backend`.
Results are recorded in `docs/implementation-plan.md` at the end of the phase.
