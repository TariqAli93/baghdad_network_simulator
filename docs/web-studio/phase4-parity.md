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
