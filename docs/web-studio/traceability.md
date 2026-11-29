# Local Web Studio — requirements traceability

Requirement IDs: P = project description PDF, U = the user's direct requirements, C = capabilities carried
over from the current application (all three mandatory), A = adopted additions; IDs and wording from the Local
Web Specification v2.1 §1 and §7 (V2.2 not available, `phase0-baseline.md` §2) and the migration brief §19.

Legacy status: **yes** = implemented and tested in the current code, **partial**, **no**. Studio status is
updated at every phase gate; "planned (Pn)" means not started. Evidence is named, never assumed.

Roadmap revised 2026-11-28: P5 advanced features, P6 optimisation, **P7 UI/UX redesign** (visual approval), P8
release; the Phase 1 visual design is a prototype only (`deferred-ui-redesign.md`).

Last update: Phase 7 functional completion audit, 2026-11-29 (`phase7-functional-completion-audit.md`: 22 findings fixed); end of Phase 6 (gate: `phase6-performance.md`; Phase 5: `phase5-advanced.md`; Phase 4: `phase4-parity.md`; Phase 3: `phase3-studio.md`; Phase 2: `phase2-backend.md`). "Prototype (P1)" in older entries = shown with real data in the Phase 1 prototype, where editing was local and unsaved; editing has been saved through the API since Phase 3. The Phase 7 gate A prototypes (`/prototype/a`, `/prototype/b`) are visual directions, not this status.

## P — project description

| ID | Requirement | Legacy implementation | Legacy | Studio: where, phase | Studio status |
|---|---|---|---|---|---|
| P1 | 3D model of a ~1 km² Baghdad district from OSM | `scripts/build_dataset.py`, `bns.geospatial.pipeline`/`osm_scene`; areas defined in `configs/study_area.yaml` | yes (CLI) | Study Area: draw area, fetch/import OSM, build scene (P3) | done (P3): draw (polygon, rectangle, circle) or numeric entry → the core's rectangle, OSM file import or confirmed fetch, scene build = CLI build byte for byte |
| P2 | Check building data, complete missing `height`/`building:levels` (JOSM step) | `bns.geospatial.heights` provenance; `import_height_dataset.py`, `fieldwork_package.py`, observation worklist; no in-app editor | partial | Study Area: height editor with provenance, `.osm` import (P3, A12) | done (P3): building observations with provenance and the worklist, applied as a new observations file and variant; photos open (P5) |
| P3 | Five scenarios 1.8/20, 3.5/100, 28/400, 8/400, 15/400 GHz/MHz | `configs/scenarios.yaml`; custom carriers `bns.app.carriers` | yes | locked preset technologies + custom carriers (P3) | done (P3): preset carriers locked, custom carriers through the core's refusals |
| P4 | Fair comparison: only band, bandwidth and site count change | `results.differences`/`COMPARABLE`; workspace "grids not comparable" | yes | Analysis comparability check; run-level input fingerprints (P2, P4) | done (P4): comparability check (`results.grids_comparable`, `differences`), refused or stated when mixed |
| P5 | SBR ray tracing: LOS, ≤2 reflections, diffraction; concrete; rain and gas losses | Sionna RT 2.2.0 (`bns.propagation.sionna_engine`, max_depth 2, first-order diffraction), `bns.propagation.atmosphere` (P.676 via ITU-Rpy, rain sensitivity) | yes | unchanged engine behind the job manager | Phase 0: real trace through the API |
| P6 | Single-site coverage: received-power maps per scenario, same site and power | `scripts/run_single_site.py`; workspace with one station | yes | Simulation Studio, single-site run (P3) | done (P3): one-station experiments simulated from the Studio (Vue run = CLI run bit for bit) |
| P7 | Multi-site; receiver grid at 1.5 m; Rx power, SINR, rate per point | `scripts/run_multi_site.py`, `bns.simulation.network`, workspace runs | yes | Simulation Studio, result layers (P3) | done (P3): multi-station designs, evaluation from the cache and runs; Rx power, SINR, rate, serving station, interference layers |
| P8 | Shannon rate, table export, CDF, 5th-percentile user rate | `bns.analysis.link_budget`, `cells_*.csv`, comparison CDFs | yes | backend metrics + ECharts CDF + CSV export (P3, P4) | done (P3–P4): Shannon and mapped rates, CDFs of runs and evaluations (`comparison_cdf`), CSV/JSON statistics export |
| P9 | TR 38.901 UMa/UMi at the same distances, RMSE in dB, comparison with published studies | `scripts/validate_tr38901.py`, `bns.validation.tr38901`; done on the provisional v2 dataset at preview (`docs/validation.md` §§132-177); published studies in `docs/related-studies.md` | partial | Analysis › Scientific Validation (P4) | done (P4): recorded TR 38.901 RMSE and path loss from `cells.csv` in Analysis › Validation; published studies in the registry |
| P10 | Site count and positions per scenario; rooftop candidates; greedy to the coverage target; sites/km² | `scripts/plan_sites.py`, `bns.optimization.greedy`, workspace greedy | yes | Network Planning (P4) | done (P4): saved site plans, re-evaluation from the cache (35/35 bands exact), automatic planning (= recorded greedy); greedy, never a minimum; Planning › Run planning and Approximate placement open the Studio's automatic planning and distribution (P7 F5, F6) |
| P11 | Extensions: genetic algorithm; 8×8 array with beam steering | — | no (optional in the PDF) | Network Planning options, separately classified (P5) | GA done (P5: seeded with the greedy, heuristic, never worse than the greedy in 28 cases); 8x8 beam steering: proposal awaiting the owner's approval (docs/proposals), nothing implemented |
| P12 | Side-by-side generations: coverage, SINR, p5 rate, sites; plots coverage vs sites, CDF of SINR and rate, path loss vs distance | comparison page (bands, runs, sites, model tabs); path loss vs distance in the TR 38.901 figures | yes | Analysis › Comparison (P4) | done (P4): per-run band table, CDFs, network vs each site alone, metric vs frequency, side-by-side maps, sites vs frequency |
| P13 | 6G roadmap for Iraq in four stages, checked against results, with 5G site reuse for the upper mid-band | `configs/roadmap.yaml`, roadmap page (stages, sourced items, result blocks); **no 5G-site-reuse indicator** | partial | 6G Roadmap screen; reuse indicator computed in `bns` from recorded runs (P4) | done (P4): four stages with sourced items and results, student notes, 5G site-reuse indicator (assumptions §14, provisional) |
| P14 | Metrics: dBm, dB, % of points, Mbit/s at p5, sites/km², RMSE dB | run summaries (`summary.json`), reports | yes | `result_metrics` with units, same everywhere (P2) | done (P4): recorded metrics with units in reports and statistics exports (2,518 report numbers = summaries) |
| P15 | Outputs: documented 3D model + scripts, maps for five scenarios, estimated site count, roadmap | run folders, figures, printable HTML report, ZIP of a run | partial (no GeoTIFF, no combined package) | Reports & Export (P4, A5) | done (P4): report, ZIP without arrays, GeoTIFF, GeoJSON, CSV/JSON, figures; GBA-derived files never exported |
| P16 | Limitations shown: simulation not measurement, candidate 6G, building accuracy, 3.5 GHz assumed | classification banner, limitations lists, reports | yes | classification badge on every result, fixed report section (P3, P4) | done (P4): classification on every result; fixed limitations in reports (simulation not measurement, candidate 6G, heights, 3.5 GHz assumed) and in Research status |
| P17 | Every parameter and assumption from a published source | `docs/references.md` registry, sources in `radio_system.yaml`; unit test for scenario citations | yes | `references`/`parameter_sources` tables, source panel from any parameter (P2, P4) | done (P4): source panel for every radio parameter (Reports › Parameters, Studio settings), registry endpoints |
| P18 | Cross-check with MATLAB (or Sionna RT as the alternative) | Sionna is the engine; `export_matlab_case.py`, `compare_matlab.py`; package prepared, **not executed** | partial | Analysis › Validation: export and result import (P4) | done (P4): MATLAB package export (identical to the committed package but the label) and result import; never validates outside its scope |

## U — the user's requirements

| ID | Requirement | Legacy | Studio: where, phase | Studio status |
|---|---|---|---|---|
| U1 | Live interface reacting to every action and data change | partial (Streamlit reruns; run state polled every 1.5 s) | optimistic edits + SSE events + REST reconciliation (P2, P3) | done (P2-P3; P7 audit): instant edits with undo/redo; server changes pushed over SSE; drafts autosaved, and deleted when every edit is undone (P7 F22) |
| U2 | Local browser, no packaging; Windows first | yes (Streamlit) | FastAPI on `127.0.0.1:8600`, one process, serves the built Vue app | Phase 0: server, health, guard, jobs |
| U3 | Local SQLite, no database server; optional future sync | no (JSON files) | SQLite + Alembic, change journal (P2, A18) | done (P2): SQLite database, migrations 0001–0003, change journal |
| U4 | Study area on a live map: polygon, rectangle, circle with radius | no (areas from `configs/study_area.yaml`) | Study Area, Terra Draw (P3) | done (P3): Terra Draw polygon, rectangle, circle; enclosing rectangle shown before saving |
| U5 | Faster station placement | partial ("place on N rule roofs", greedy from the cache) | approximate placement and labelled quick preview (P3, P5) | done (P3-P5): approximate preview while dragging, rule roofs, automatic planning, hexagonal distribution with roof snapping; also reached from the Planning toolbar (P7 F5, F6) |
| U6 | Only pages with a function | — | exactly seven screens; settings as a dialog | done functionally (P1-P6; P7 audit): exactly seven screens, settings as a dialog; phase-gated controls removed and disabled controls explain their prerequisite (P7 F1-F6, F17); visual design: Phase 7 gate B |
| U7 | Suggest useful additions | — | A1–A18 below | listed |

## C — carried over from the current application

| ID | Capability | Legacy | Studio: where, phase | Studio status |
|---|---|---|---|---|
| C1 | Arabic (RTL, default) and English | yes (`bns.i18n`, AppTest per language) | vue-i18n for interface text; recorded and scientific texts translated by `bns.i18n` on the server (P1) | done (P1-P7): Arabic RTL default and English, same keys enforced by tests (0 missing keys in the P7 audit); the RTL visual review is part of Phase 7 |
| C2 | Background runs with cancel and resume; completed traces never lost | yes (process per run, cancel file, cache commit per clean worker; "resume" = re-run, cached traces skipped) | job manager over `workspace_runs` (P2) | done (P4): run again with its coverage target, cancel and log tail of background processes in Projects |
| C3 | Content-keyed path-gain cache | yes (`PropagationJob.key()`, `data/cache/pathgain`) | reused as is; `pathgain_cache` table indexes it, never a second key (P2) | done (P2): 2,140 entries indexed by the core's key |
| C4 | Provenance manifest per run (inputs, data fingerprint, engine version) | yes (four manifest generations) | immutable run records + original manifest and SHA-256 (P2) | done (P4): all four manifest generations reopen with their job keys or are refused with the reason (38/48 exact, 10 refused) |
| C5 | Scientific classification of every result | yes (`bns.analysis.classification`, `from_manifest`) | computed by `bns` only, shown per run (P3) | done (P3): classification of runs and of the design being edited, from `bns` only |
| C6 | CPU engine, GPU when NVIDIA is present, preview/standard profiles | yes | settings dialog and run options (P3) | done (P3): profiles, custom cell size and rays (core validation), CPU/GPU backend in the Studio settings |
| C7 | Sensitivity of results to building heights | yes (`run_height_sensitivity.py`, synthetic low/baseline/high) | Analysis and Study Area (P4) | done (P4): height-sensitivity results in Analysis; provenance statistics in the Study Area |

## A — adopted additions (brief §19; spec v2.1 §7)

| ID | Addition | Legacy | Studio phase | Studio status |
|---|---|---|---|---|
| A1 | Undo/redo: stations, carriers, area drawing, heights | no | P3 (stations, carriers), P3 (area, heights) | done (P3): stations, carriers, bulk edits, area drawing, observation edits |
| A2 | Offline maps: local PMTiles, offline geographic data | no basemap (canvas map, offline by construction) | P2 (tile serving with Range), P3 | done (P2, P5): Baghdad basemap archive, Range serving, offline e2e; a new area's basemap prepared only on confirmation, never replacing a file |
| A3 | `.bnsproj` project import/export | no | P5 | done (P5): .bnsproj export and import (checksummed EXPORT.json, staging and rollback, ZIP slip / bomb / forgery refused, GBA excluded, idempotent; round trip between two roots identical); reached from Projects › Import / Export (P7 F2, F3); an archive whose study area is not configured on this computer is refused, and the UI says so (P7 F19) |
| A4 | Station import: CSV, GeoJSON, KML | no | P5 | done (P5): CSV, GeoJSON and KML through the core's placement, Zod-checked preview, one undoable edit in the Studio |
| A5 | GeoTIFF grids, GeoJSON stations | partial (`sites.geojson`, `candidates.geojson`, cell CSV with lon/lat) | P4 | done (P4): GeoTIFF in the grid's own transverse Mercator (bit-identical read-back), GeoJSON stations and sites |
| A6 | Live validation (placement, duplicates, unsupported settings, geometry, comparability); warnings vs errors | partial (`PlacementError`: outside, monument, rooftop_only, height_needed; carrier range refusals; comparability warnings) | P3 | done (P3, P5): every live check of the specification, including the WRC-27 band warning for candidate 6G carriers (`carrier_outside_wrc27`, ITU-RES256; a warning, never an error) |
| A7 | Keyboard shortcuts, command palette | partial (map: Delete, Escape) | P1 (prototype), P3 | done (P1, P3; P7 audit F18): A add, V select, G move, M measure, F fit, C candidate roofs, Shift+A, I, Delete, Ctrl+Enter, Ctrl+S, Ctrl+Z/Y, digits 1-5 carriers (by key code, so Arabic layouts too), Ctrl+K palette, Alt+1-7, Shift+? shortcut list |
| A8 | Audit log with structured differences | no | P2 | partial (P3; P7 audit): audit rows with structured differences are stored for every studio write; no endpoint or screen lists them yet (stored, no viewer) |
| A9 | Autosave and recovery | no (explicit Save; runs survive reloads) | P2, P3 | done (P3): autosaved drafts with recovery; runs read saved experiments only |
| A10 | A/B comparison with valid difference layers | partial (pinned reference + difference map; side-by-side heatmaps) | P4 | done (P4): A/B difference layer, refused when grids differ |
| A11 | Elevation and line-of-sight profile | no | P5 | done (P5): station-to-point profile (building crossings, first Fresnel zone, 60 % clearance, own-roof flag; flat ground), from the station inspector |
| A12 | Building observations with photo, note, uncertainty, priority | partial (fieldwork worklist and template, import scripts) | P3, P5 | done (P3, P5): observations with method, uncertainty, source, note, observer, date, priority; photos checked by content and stripped of metadata |
| A13 | Templates: research baseline, sensitivity | partial ("Reset to research baseline", demonstration experiment) | P4 | done (P4, P5): research baseline, rain-rate sensitivity templates from configs/atmosphere.yaml (classified by bns), duplicate as candidate 6G, template editor; height-model variants as a sensitivity case: owner's decision |
| A14 | Publication figures: SVG and high-resolution PNG | partial (PNG at 150 dpi) | P4 | done (P4): SVG and high-resolution PNG figures (matplotlib with plotstyle; ECharts SVG export on screen) |
| A15 | Dark mode | no | P1 | done functionally (P1): light, dark, system; the visual design of both themes is Phase 7 |
| A16 | Storage management, safe cleanup | no | P5 | done (P5): storage by category; cleanup of regenerable data only, to a restorable recycle batch, refused while a run is active; integrity checks; backups and a tested restore |
| A17 | Scheduled local jobs (sleep/shutdown limits stated) | no | P5 | done (P5): a job may be scheduled up to 7 days ahead (jobs.not_before); the Simulate dialog states that the computer must stay awake and the server running; a stopped server starts it when it runs again |
| A18 | Sync extension boundary and change journal (no server) | no | P2 (journal), boundary only | done (P2): append-only change journal, the extension boundary; sync through a server is not built (no server, by the specification) |

## Engineering requirements of the brief (§§4–20)

| Brief § | Requirement | Phase | Status |
|---|---|---|---|
| 4 | Browser → Vue → REST/SSE → FastAPI → `bns`; one origin; loopback; no Node at run time | P0–P2 | Phase 0: FastAPI app, SPA serving from `frontend/dist`, loopback only |
| 7 | Pinia (client state), Vue Query (server state), Orval from OpenAPI, Zod | P1–P2 | Pinia, Vue Query and the Orval client in use (P1); Zod for imports (P5) |
| 8 | Vuetify + Tailwind v4 (no Preflight), one token system, Lucide, local assets | P1 | done in the Phase 1 design system (`design-system.md`); Phase 7 replaces it (two directions at gate A, `phase7-prototypes.md`) |
| 10 | Exactly seven screens | P1 | done functionally (seven screens, P1-P6); their redesign is Phase 7 |
| 11 | MapLibre + Terra Draw, PMTiles over HTTP Range (206, Content-Range) | P1–P3 | done (P1-P3): MapLibre 2D/3D and Terra Draw in the Studio and Study Area; PMTiles served with HTTP Range (P2); the cartographic style is Phase 7 |
| 12 | SQLite (WAL, FK, busy timeout), Alembic, UUIDv7, R*Tree, immutable runs | P2 | done (P2) |
| 13 | Mixed-generation semantics (`carriers_mode` all/explicit) | P2–P3 | done (P2–P3): all/explicit/explicit-empty kept in the database, the Studio and the core (`move` defect fixed) |
| 15 | Durable jobs: queued … interrupted, heartbeats, recovery, no concurrent heavy traces | P2 | done (P2) |
| 16 | `/api/v1`, SSE `/api/v1/events` with Last-Event-ID, binary grids with metadata | P2 | done (P2); contract test against the generated client |
| 18 | Evidence-driven performance | all | done (P6): all fourteen §18 measurements recorded on this PC (`phase6-performance.md`, `phase6-backend-perf.json`, `phase6-frontend-perf.json`); measured bottlenecks optimised with before/after (start-up 7.1 → 2.6 s, storage 695 → 143 ms, eager JS 578 → 370 kB gzip, Studio blocking 147 → 75 ms); Phase 0 baseline `phase0-perf.json` |
| 20 | Host/Origin validation, CSRF, no CORS, path traversal, ZIP slip, atomic publication, backups | P0, P2 | Host, Origin, Sec-Fetch-Site, CSRF, headers, exact-name static serving (no request path reaches the filesystem), body limit, atomic artifact publication, SQLite backup API (P0–P2); ZIP slip with imports (P5) |
| 21 | Non-destructive, idempotent legacy migration with a report | P2 | done (P2); importer versioning open for P3 |
