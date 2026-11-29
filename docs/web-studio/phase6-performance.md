# Local Web Studio — Phase 6: performance and technical optimisation (2026-11-29)

Gate (roadmap revised 2026-11-28; brief §18): "Performance improvements must be evidence-driven": measure, optimise
only measured bottlenecks, record before/after, never report an estimate as a measurement; remove dead code and
unused dependencies; resolve duplicated application logic; no regression. Part records: `phase6-backend.md` with
`phase6-backend-perf.json` (tool `backend/tools/phase6_backend_perf.py`) and `phase6-frontend.md` with
`phase6-frontend-perf.json` (suite `frontend/tests/perf/`, `playwright.perf.config.ts`).

All measurements were taken on the development PC (Intel, 16 logical CPUs, RTX 3060 12 GB) while the user's own studio
was live on 127.0.0.1:8600 (never contacted). Each timing series records the CPU load at its start; the two engineers
serialised measurements and heavy runs through a shared lock.

## The fourteen measurements of §18

| §18 item | Measured (medians unless stated) | Changed? |
|---|---|---|
| Backend startup | start to the first `/health` 200: 7.10–7.21 s → 2.62 s (2.56 s again); imports 1.6 s | yes (C1 launcher, C2 power throttling; review fix M1 +0.2 s) |
| Frontend startup | Studio cold FCP 236 → 196 ms, input-ready 230 → 187 ms; eager JS+CSS 578 → 370 kB gzip | yes (vendor chunks by package) |
| API latency | storage 695 → 143 ms, incomplete runs 312 → 8 ms, experiments 91–96 → 10 ms, evaluate repeat 118 → 40 ms, validate 76 → 38 ms, preview first 372 → 244 ms; runs list 33 ms, grids 2.4 ms left | yes (C3–C6) |
| Map interaction responsiveness | pan/zoom frames 6.1 ms, no long tasks (2D and 3D) | no (fast) |
| Station dragging latency | ≈ 113 ms last move → preview on the map, ≈ 92 ms of it the specified 80 ms pause | no |
| Initial result rendering | first grid layer of a saved run ≈ 49 ms | no |
| Large-grid rendering | 100 × 100 (the largest on this PC) 45–49 ms; typed arrays end to end to the colouring worker | no |
| Database query latency | 109 distinct statements, heaviest 1.0 ms, the 15 heaviest on an index | no |
| Ray-tracing duration | CPU preview trace 7.7–8.8 s, standard 78–84 s (417 s for a 3-trace job); GPU preview 0.67–1.30 s | no (engine out of scope) |
| Cache hit/miss behaviour | `PathGainCache.has` 0.8 ms per entry, 0.07 ms behind the existing `TraceCache`; trace status first call 0.44 s (expected-time scan of 2,170 metadata files, kept 60 s) | no |
| Job cancellation latency | queued 12–13 ms; while tracing 0.19 s to cancelled with the process tree gone; during evaluation it completes (2.2–2.3 s, documented as not interruptible) | no |
| Peak RAM | server ≈ 290 MiB RSS; run process tree 430 MiB; worker 0.32–0.35 GB; Studio JS heap 22.5 → 20.2 MB, no leak over 10 screen rounds | no |
| GPU memory | GPU preview trace: peak 2,436 MiB (+278 MiB over 2,158 MiB before the trace) | no (a GPU run is a custom experiment) |
| Frontend bundle size | every chunk raw and gzip, per screen; Projects/Roadmap/Reports 524/511/513 → 321/309/311 kB gzip | yes |

The path-gain cache keys are the core's, unchanged; no competing key was introduced (verified by the review). The
lookups remembered in C5 are keyed by the stamps of the files the core functions read.

## Largest measured cost, left alone: engine workers that crash at exit

On Windows the Sionna RT / Dr.Jit worker processes often end with a crash after their work (CLAUDE.md: results are
accepted only from a clean exit, a failed attempt is retried). In the measured standard job two of three traces were
traced twice (≈ 40 % of the wall time); cold preview jobs had 7–10 failed attempts. Results are unaffected (only clean
exits are accepted), but time is lost. The engine is outside this migration's scope; the owner decides whether to
investigate it.

## Technical cleanup

- Dead code removed: backend constants (`RECORD_SUFFIX`, `STATION_FIELDS`, `STATION_OPS`, `REEVALUATION_LAYERS`),
  frontend exports (`registerIcons`, `LANGS`, `ImportRow`, `setStationCarrier`) and 50 unused interface texts in both
  languages (literal and dynamic keys checked). Nothing removed is used by the Streamlit app, the scripts, the tools
  or a dynamic import (verified by the review).
- Duplicated logic resolved: `display_category`, `folder_size` and `_carriers` now call the `bns` functions; the
  frontend's formatters and error text live in `src/lib/format.ts`, the category and role labels in
  `projects/util.ts`.
- Dependencies: none unused (Python and npm); `uv.lock` and `package.json` unchanged.
- Kept on purpose: four endpoints without a frontend caller but with tests; the separate reference-registry parsers
  (Phase 4); the Streamlit application (removed only with the owner's explicit approval).
- Defect found while measuring: `/studio?run=<id>` in a fresh tab showed the design instead of the run (fixed).

## Independent review (2026-11-29)

A read-only review of `8d256ce..0c0c1a1` found no critical finding, one major and eight minor ones. Resolutions
(`5a9a376`, `d979b0b`):

| Finding | Severity | Resolution |
|---|---|---|
| M1: the launcher started beside a program listening on 0.0.0.0 or a dual-stack [::] (Windows binds 127.0.0.1 beside it) | major | free = binds and accepts no connection within 0.25 s; tests with both holders; start-up re-measured (2.62 s) |
| m8: the experiment detail's classification key lacked the MATLAB evidence (Validated / Pending) and part of the scene | minor | `dz.validation_signature`, `dz.scene_signature` in both keys (< 1 ms each), tested |
| m5: a run link waited forever when the experiment list failed | minor | shown at once when what it waits for failed, tested |
| m1, m3: a map-idle gain the series notes exclude; first-request numbers from one round only | minor | corrected in the part records; no gain claimed for either |
| m2: profile readings without raw data in the record | minor | stated as readings of the `.cpuprofile` files |
| m4: `toRaw` is shallow (Study Area, Planning keep proxied coordinates) | minor | stated; not a measured bottleneck there |
| m6: file-stamp keys can miss a same-tick same-size rewrite | minor | stated (manifests are written once; same approach as the existing caches) |
| m7: "CSS byte-identical" | minor | corrected: unchanged in effect (scoped ids only) |

Found while integrating: my own new key test was flaky for the m6 reason (two same-size writes within one tick; the
test now sets its own times, 15 of 15 passes), and a Projects e2e wait failed in strict mode because both of its
signs now appear at once (`.first()`, 3 of 3 passes).

## Checks (2026-11-29, final tree `d979b0b`)

- `uv run pytest`: 1,528 passed, 1 skipped (a first run had 1 failure: the flaky key test above, fixed); `-m app`
  66 passed; `-m perf` 3 and `-m engine` 7 passed (backend engineer and reviewer, after the Phase 6 changes; the
  review fixes touch only cache keys and the launcher); `ruff check backend` clean.
- Frontend: typecheck and lint clean; `pnpm test` 193 passed; `pnpm build` ok.
- Playwright on a temporary server: 64 passed, 10 skipped (the temporary-root specs and the opt-in real-run gate),
  no 500 (one asyncio connection-reset notice of Windows in the log); the temporary-root specs on their own servers at
  `d979b0b`: Phase 5 data 4, Phase 4 reports and roadmap 4, study-area write 1, all passed.
- Scientific regression (`phase4_regression_check.py`, after the Phase 6 changes, by the backend engineer and again
  by the reviewer): 27 runs, 660 arrays, 0 differing; 1,757 summary values, 0 mismatches.

## Not measured, or moved to Phase 8 (stated)

- Not measured: a cold start after a reboot; a standard-profile GPU trace; many simultaneous event streams; the
  user's own database (tables that grow with use are smaller in the measured copy).
- From the original brief's Phase 6 list, the release-related items are Phase 8 under the revised roadmap: Windows
  installation and startup scripts, offline operation end to end, import/export on a clean machine, accessibility,
  security, scientific and UI quality reviews.

**Gate: met.** Every §18 item measured; the measured bottlenecks optimised with before/after records; dead code,
dependencies and duplication handled; review findings resolved; no scientific regression. Next: Phase 7, the complete
UI/UX redesign, which needs the Phase 1.1 brief text and the owner's explicit visual approval.
