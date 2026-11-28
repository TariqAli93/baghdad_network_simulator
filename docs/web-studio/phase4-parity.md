# Local Web Studio — Phase 4: full functional and scientific parity (2026-11-28)

Gate: **traceability complete, regression and end-to-end suites, history preserved.** Records of the three parts:
`phase4-studio-projects.md` (Projects and Studio parity), `phase4-planning-analysis.md` (Network Planning, Analysis),
`phase4-reports-roadmap.md` (Reports and Export, 6G Roadmap, parameter sources, Study Area statistics). Evidence files
are recorded by read-only tools in `backend/tools/` and kept beside this document.

## Gate evidence

| Gate item | Evidence | Status |
|---|---|---|
| History preserved | `phase4-history-check.json`: all 4,951 files of the verified Phase 2 backup unchanged (0 changed, 0 missing; the 326 new files are the studio gate runs of 2026-11-28, their run-control folders and cache entries, and e2e experiments in `.deleted/`); all 47 runs with a manifest listed by the API, 1,264 served grids bit-identical to the recorded arrays, 1,873 summary values equal; a full import into a temporary database completes (0 conflicts, 0 errors), a second imports nothing | met |
| Scientific regression | `phase4-regression-check.json`: all 26 workspace runs evaluated again today from their recorded configuration and the path-gain cache, exactly as `scripts/run_workspace.py` evaluates, written by `run_record` into a temporary root: 637 arrays bit-identical, 1,665 summary values equal (every run rebuilt its recorded job keys; every trace cached) | met |
| Reopening history | `phase4-reopen-check.json`: of 48 runs with a manifest, 38 open as experiments with their recorded job keys reproduced exactly (1,668 keys), 10 refused with the reason (8 with a site on the Freedom Monument, as invalidated; 2 not networks), none approximated | met |
| Planning parity | `phase4-planning-check.json`: 35 of 35 bands of the 7 saved site plans re-evaluate from the cache to the recorded figures exactly; automatic planning gives the recorded greedy selection (15/15 valid bands; 20/20 invalidated bands through the core; 15/15 multi-step at target 1.0); 816 comparison values equal the summaries | met |
| Export parity | `phase4-export-check.json`: 13 GeoTIFFs read back bit-identical (tie point, scale, projection parameters equal); 540 ZIP entries and 137 cell CSVs byte-identical; 1,169 statistics values and 2,518 report numbers equal the summaries; 0 GlobalBuildingAtlas leaks in 670 exported text files (a planted fixture value found in the run and in no export) | met |
| Engine | `uv run pytest -m engine`: 7 passed (real Sionna RT on the CPU) | met |
| Streamlit preserved | `uv run pytest -m app`: 66 passed (every page, both core fixes included) | met |
| Regression and end-to-end suites | `uv run pytest` 1,196 passed (+3 perf alone), ruff clean; frontend typecheck and lint clean, `pnpm test` 143 passed, `vite build` ok; Playwright (one worker) 50 passed, 6 skipped, plus the skipped temporary-root and multi-station specs run on their own servers: 7 passed. Remaining skips: the opt-in real-run gate (`BNS_E2E_REAL_RUN`) and the jobs list on a database without jobs | met |
| Traceability | `traceability.md` updated (P4, P8–P10, P12–P18, U5, C2, C4, C7, A5, A10, A13, A14); open rows are Phase 5 items (A3, A4, A11, A12 photos, A16, A17, P11) | met |

## Found and fixed during Phase 4

- **Job supervisor after a reboot** (`d692042`): `time.monotonic()` counts from boot, so the 0.0 defaults held the first
  adoption, prune and progress event back for up to an hour after a restart.
- **Legacy page "uncovered" view**: redundant, not wrong (it shows the covered/not-covered map with a correct legend);
  the studio shows the uncovered mask itself. Streamlit unchanged.
- **Retired label** in the MATLAB package: the export now writes today's classification instead of the retired
  development label; scene, receivers and the MATLAB script are otherwise identical to the committed package.
- **Playwright** runs with one worker: the specs share one server and folder; parallel files raced.

## Open points (carried forward)

- Still in the browser, not in `bns`: the experiment signature and dirty state, the bulk editor's value edits; carrier
  rename following lives in the backend service.
- Report sections cannot be chosen individually; MATLAB comparisons recorded as files only (no audit row).
- The Study Area's tallest-buildings table shows GlobalBuildingAtlas heights locally for GBA variants (as the legacy
  page did; never exported): a decision for the project owner.
- `importer.parse_registry` duplicates `bns.app.sources.registry`.
- Re-evaluation grids and evaluations live in server memory (rebuilt on demand after a restart).

## Independent review of Phase 4 (2026-11-29)

A read-only review (`861c6d4..586c755`; parity item by item against `legacy-parity.md`, scientific integrity,
GlobalBuildingAtlas, security, data integrity, the evidence tools) found 1 critical, 6 major and 15 minor findings.
Parity: 87 items, 59 provided, 23 different, 5 missing (all 5 since provided). Verified correct: the GeoTIFF
georeferencing (decoded independently), GBA exports, the security of every new route, the refactors, the yaw
conversion, the site-reuse indicator, "open as experiment" never overwriting, A17 persistence and double-start
protection. Resolutions:

| Finding | Severity | Resolution |
|---|---|---|
| A MATLAB results file of NAN/inf passed B1 | critical | finite numbers only (empty or nan = not reached), B1 fails without reached cells or with a non-finite median, no default tolerance (`83bfc9b`) |
| Partial, duplicated or foreign MATLAB results recorded | major | exactly one row per receiver and frequency; package checksum written by `run_case.m` and verified; strict JSON (`83bfc9b`) |
| Recording overwrote `matlab_results.csv`; shared `.part` file | major | 409 when any file exists; exclusive creation under thread and OS locks outside `validation/matlab` (`83bfc9b`) |
| "Keep plan" switched off stations of other generations; restored an old snapshot | major | the core's patch changes only the planned carrier, applied to the design as it is now (`83bfc9b`, `e2475d8`) |
| SINR CDFs dropped unreached cells (two different CDFs of one run) | major | one rule everywhere (`comparison_cdf`, floor −40 dB), counts and share stated (`e2475d8`, `1ebeed8`) |
| Scientific information missing from the Studio | major | Rx p5, noise, unreached share, sectors, trace time, per-station serving share, other-carrier note, all deviations, limitations (`e2475d8`) |
| A17 duplicate detection ignored the schedule | major | same schedule = same job, otherwise 409 `duplicate_scheduled` (`892ac05`) |
| GBA per-building values newly committed | minor, treated as major | removed from repository files; allowlisted aggregates; provenance-based `gba_derived`; result figures only for GBA runs (`1ebeed8`) |
| Evidence tools partly compared code with itself | minor | every tool reads `summary.json` itself; the regression check no longer skips keys (`d15e7a9`, `83bfc9b`, `1ebeed8`) |
| Artifact store keyed on content only | minor | a record per content, name and metadata (`48d60db`) |
| Other minors (figure colours, note token, paths, late answers, exclusive ids, difference map across areas, B1 tolerance, today's values labelled, browser logic, parity gaps) | minor | fixed (`83bfc9b`, `1ebeed8`, `e2475d8`); deferred: side-by-side band maps, a pinned reference, the LOS-probability figure, the per-station serving share of a saved run's generations |

**Not changed, for the project owner:** `docs/building-height-data.md` (commit `e0d8a8e`, an earlier evaluation)
quotes two per-building GBA heights; whether to replace them is the owner's decision.

## Closure (acceptance conditions of 2026-11-29)

- **Refused reopenings** (`phase4-refusal-check.json`): all 10 refusals are runs the legacy workspace did not offer
  either: 8 invalidated with a site on a monument (the legacy core rebuilds their job keys; the page filters invalid
  runs), 1 single-site run the legacy core cannot read, 1 antenna-placement run without a summary. No regression.
- **Cached re-evaluation vs ray-tracing reproducibility.** `phase4-regression-check.json` re-evaluates STORED path
  gain (26 runs, 637 arrays bit-identical, 0 value mismatches over 1,665 values; 20 fields only recorded by newer
  code in 5 runs before `836d031`). `phase4-retrace-check.json` traces 3 recorded jobs AGAIN with the real engine:
  not bit-identical (two re-traces also differ from each other); per sector median |diff| ≤ 0.016 dB, p95 ≤ 0.62 dB,
  p99 ≤ 1.9 dB, ≤ 3.2 % of cells beyond 1 dB; on the run's results coverage identical, median SINR 26.512 vs
  26.522 dB. The cause (the random diffraction part, parallel accumulation) is not verified. The validation records
  keep the two kinds of evidence apart.
- **Registry parsers**: kept separate (the importer records the registry as it is; the core answers what an id
  cites); differences pinned by `test_registry_parsers.py`; both give the same ids and URLs on the real registry.
- **Concurrency**: `test_concurrency.py` (a real server, requests released together) and
  `concurrency-multitab.spec.ts` (two tabs on one experiment): one save wins and the other gets 409 and the conflict
  dialog; identical simulations make one job; one study area of a name; every artifact recorded. Playwright runs
  its files one after another only because the files share one server; concurrency is tested explicitly here.
- **Scheduled jobs (A17)**: persistence across a restart, a late start after downtime, one start with two servers,
  cancellation, time zones (+03:00, Z, −05:00), impossible times (422) — `test_jobs_manager.py`.

Checks after all fixes (2026-11-29): `uv run pytest` 1,299 passed (+3 perf, engine 7, Streamlit 66); ruff clean;
frontend typecheck and lint clean, `pnpm test` 147, `vite build` ok; Playwright 55 passed, 6 skipped (opt-in
real-run gate; temporary-root and job-list specs, run on their own servers), no server error.
