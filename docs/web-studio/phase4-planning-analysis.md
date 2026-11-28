# Local Web Studio — Phase 4: Network Planning and Analysis (Comparison, Scientific Validation)

Branch `feature/local-web-studio`, 2026-11-28. Functional and scientific parity of the legacy **Site planning**,
**Comparison** and **Validation** pages (`legacy-parity.md`), plus the Studio's automatic planning from the cache as a
reusable component. Nothing scientific is computed in the backend or the browser: every number is recorded by a run
or comes from a `bns` function. Nothing is traced. The visual design is the Phase 1 prototype's
(`deferred-ui-redesign.md` §4).

**Record.** The evidence numbers below come from `docs/web-studio/phase4-planning-check.json`, written by
`uv run python backend/tools/phase4_planning_check.py`. The tool is read-only: it reads `outputs/runs`, the path-gain
cache and `configs`, and runs a temporary server database. It was recorded on commit `861c6d4` with the uncommitted
Phase 4 working tree.

## 1. Logic moved into `bns` (test-first)

| Legacy place (`legacy-parity.md`) | Now in the core | Tests |
|---|---|---|
| Comparison SINR floor and log filter (`comparison.py:57-60`) | `bns.app.results.comparison_cdf`, `SINR_CDF_FLOOR_DB = -40`, `RATE_METRICS` | `tests/unit/test_comparison_evidence.py` |
| Site-position equality (`comparison.py:127-130`) | `results.site_positions`, `results.same_sites` (0.1 m) | same |
| Grid comparability (`comparison.py:144`) | `results.grids_comparable` | same |
| Difference-map range (`workspace.py:1128-1134`) | `results.difference_map` (B − A on outdoor cells with a value in both; limit = max(p99 of \|B − A\|, 0.1), 1.0 when empty), `DIFFERENCE_LAYERS` (dB layers only) | same |
| Hard-coded −10 dB line (`comparison.py:252`) | `bns.app.evidence.sensitivity_curves`: the reference thresholds are the record's `sourced.threshold` | same |
| Planning uncovered mask and defaults (`planning.py:56-107`) | `bns.app.planning.uncovered`, `final_layer`, `defaults` (the recorded selection, target, load and threshold; a value the run did not record is refused, never replaced by 1.0 or −10), `overrides_of`, `reevaluation_classification` | `tests/unit/test_planning_reevaluation.py` |
| Planning visibility and "keep plan" (`workspace.py:1329, 1350-1351`) | `planning.plan_available`, `design_trace_status`, `plan_design`, `TracesMissing`, `keep_plan` | same |
| Sites needed vs frequency (`comparison.py:182-209`) | `evidence.sites_vs_frequency` (one series per plan, `GREEDY_NOTE`), `site_plans` rows now carry area and variant | `tests/unit/test_comparison_evidence.py` |
| Validation page records (`validation.py`) | `evidence.engine_experiments`, `recorded_notes`, `tr38901_cells`, `sensitivity_analyses`, `height_sensitivity` | same |
| MATLAB export and comparison (`scripts/export_matlab_case.py`, `compare_matlab.py`) | `bns.validation.matlab_case.export_case`, `read_receivers`, `read_results` (refuses a file that is not the case's), `compare`; the scripts now call them | `tests/unit/test_matlab_compare.py` |
| B1 check, convergence match, run scope | `bns.analysis.readiness.b1_check`, `classification.convergence_matches` (the condition `validation_class` uses, extracted unchanged), `bns.analysis.validation_scope.run_evidence` | same |

Also new: `planning.parameter_changes` (values changed since the run vs approval state only), `compare_summaries`,
`reproduce(root, run, scenario, stacks=None)`.

**Behaviour preserved.** `scripts/export_matlab_case.py` now writes the committed package byte for byte. This holds
for `scene.stl` and `run_case.m`, and for every receiver row and every `case.json` field. Only the label line differs:
it names the run's current classification, never the historical approval label. `compare_matlab.py` writes the
same `comparison.json` and `.md`.

**Legacy difference (checked by the lead).** The legacy page's "uncovered" view inverts the recorded `uncovered`
mask and draws it in the binary covered/not-covered style, whose legend labels both states correctly: it shows the
same map as its "covered" view (redundant, not wrong), so the Streamlit page is left unchanged. The studio's
`final_layer` serves the recorded uncovered mask itself, or `outdoor & ~covered` when a run did not record one.

## 2. Endpoints (`backend/bns_studio/api/analysis.py`, one `router`)

Services: `backend/bns_studio/services/planning.py` and `services/analysis.py`.

| Endpoint | What |
|---|---|
| `GET /planning/plans` | saved plans (valid runs): bands with stop reasons (Arabic by `bns.i18n`), steps, final summary, uncovered cells, rule, objective, overrides, threshold, load, timing, classification |
| `GET /planning/plans/{run}/history`, `…/history.csv` | every evaluated candidate per step; the recorded file as is |
| `GET /planning/sites-vs-frequency` | series per plan; `method` = "greedy, not a minimum" |
| `GET /planning/plans/{run}/final/{carrier}/{layer}[/meta]` | final maps: covered, uncovered, sinr_db, serving_site (binary float32 grids, the run-grid format) |
| `GET /planning/runs/{run}/reevaluation/{carrier}` | recorded defaults, candidates, the core's ranges, parameter changes, whether the recorded selection reproduces the recorded network exactly; 409 `not_reevaluable` (trace missing, workspace run) |
| `POST /planning/reevaluate` | network of the chosen sites + SINR greedy with these values (cache only); overrides → labelled sensitivity case; 422 `unknown_site`, `no_site`, `value_range` |
| `GET /planning/reevaluations/{id}/grids/{layer}[/meta]` | grids of a re-evaluation (in-memory LRU) |
| `POST /planning/auto/status` | design + carrier: transmitters, traces needed and cached, the research-baseline target |
| `POST /planning/auto` | `plan_design` over the design's stations; 409 `traces_missing` (with counts), `plan_unavailable`; `kept_stations` = `keep_plan` |
| `GET /analysis/runs/{run}/bands`, `…/cdf/{carrier}/{metric}`, `…/network` | band table; comparison CDF (≤ 512 points); network vs each site alone, lowered additions, growth |
| `GET /analysis/compare?runs=a,b,…` | `differences` over `COMPARABLE`, same sites, same grid, band tables; 422 `need_two` |
| `GET /analysis/difference[/meta]?a&b&carrier_a&carrier_b&layer` | B − A grid and its limit; 409 `grids_differ`, 422 `layer_not_comparable` |
| `GET /analysis/sensitivity`, `/analysis/height-sensitivity`, `/analysis/limitations` | recorded sweeps with their reference threshold; height-model comparisons (path-loss criterion named); `limitations.general.*` in both languages |
| `GET /validation` (unchanged), `/validation/engine`, `/validation/records`, `/validation/tr38901/{folder}/cells`, `/validation/scopes[/{run}]` | categories, E1–E5, recorded notes as blocks (old labels replaced), path loss vs distance data, scope and evidence of every run |
| `POST /validation/matlab/export` | the case package as a ZIP, built in a temporary folder |
| `POST /validation/matlab/{case}/compare` (multipart `file`, `record`) | comparison + B1 + source scope + statement; `record=true` writes `matlab_results.csv`, `comparison.json` and `.md` into the case folder atomically, 409 `comparison_exists`; 422 `results_invalid` |

## 3. Interface

- **Network Planning.**
  - The left panel gains the candidate rule (heights, spacing, categories, mast, antenna position, objective,
    overrides, timing).
  - The map layers are covered, uncovered (with its own legend), SINR and serving site, all from the final-grid
    endpoint. A re-evaluation can be shown on the map instead, labelled "not a saved run".
  - The drawer tabs are: greedy curve and steps; selection history (with download); sites vs frequency; and
    re-evaluation from the cache (`ReevaluatePanel.vue`).
- **`features/planning/AutoPlan.vue`.**
  - Props: `config` (the design), `carrier` and `disabled`. Event: `keep(plan: KeptPlan)` with `{carrier,
    selected, target, coverage, targetReached, stations}`.
  - `stations` is the design's station list with exactly the plan switched on, as the core sets it.
  - The lead mounts it in the Studio. It refuses with the missing count and never traces.
- **Analysis › Comparison.** Four modes:
  - *One run*: band table, CDFs from the core, coverage, received-power and SINR bars, and network vs each site
    alone (`RunNetworkSection.vue`).
  - *Runs*: `?runs=id1,id2` from the Projects screen; the core's comparability check; metric vs frequency
    (`ComparisonRuns.vue`).
  - *A/B*: side-by-side maps on one scale; the difference layer comes from the core and is refused with the core's
    reason.
  - *Recorded*: TR 38.901 RMSE, sensitivity, height sensitivity and limitations (`RecordedAnalyses.vue`).
- **Analysis › Scientific validation.**
  - The four categories, kept apart.
  - TR 38.901 RMSE and path loss vs distance (`ValidationPathLoss.vue`).
  - Engine experiments E1–E5 and the recorded notes (`ValidationRecords.vue`, `RecordedDoc.vue`).
  - MATLAB export and import (`MatlabCases.vue`).
  - The scope of every run (`ValidationScopes.vue`).
- Browser-side difference code (`differenceGrid`, `symmetricLimit`, `diffStats`) is removed: the core computes it.

## 4. Scientific evidence (`phase4-planning-check.json`, 19 s)

| Check | Result |
|---|---|
| (a) Re-evaluation from the cache with the recorded values, every saved plan (7, of which 4 invalidated) and band | **35/35 bands exact**: coverage and median SINR identical, and every recorded number of the final network identical (17 per band); the greedy rerun gives the recorded selection and curve in 35/35; 0 refused |
| (b) Automatic planning (`POST /planning/auto`) of a design made of a plan's candidates vs the recorded `selection_history.csv` and summary | **15/15** bands of the 3 valid plans: same selection, same coverage after each addition (exact), same stop reason. The 20 bands of the invalidated plans are refused by the API (`station_on_monument`: the defect that invalidated them) |
| (b2) The same core function (`bns.app.planning.plan_design`) on the invalidated plans' stations | **20/20** same selection and curve as recorded, 8 with 2–3 steps (greedy equivalence only, never a result) |
| (b3) Target 1.0 on the valid plans: `/planning/auto` vs `/planning/reevaluate` (plan_sites.py's evaluation over the cached stacks) | **15/15** identical, 8 multi-step |
| (c) Band table of every valid saved run vs its `summary.json` | **39/39 runs**, 816 values, 0 mismatches |

`scripts/plan_sites.py` was not run: it always creates `outputs/runs/<mode>/<run id>` (lines 184-185). The recorded
plans are its output.

## 5. Tests run

| Suite | Result |
|---|---|
| `tests/unit/test_planning_reevaluation.py`, `test_comparison_evidence.py`, `test_matlab_compare.py` (new) | 15 + 11 + 11 passed |
| `backend/tests/test_phase4_planning_api.py` (evidence a, b in the suite), `test_phase4_analysis_api.py` (evidence c), `test_analysis.py` (kept) | 15 + 14 + 2 passed |
| `frontend/tests/unit/planning-reevaluate.spec.ts` (7), `planning-autoplan.spec.ts` (4, AutoPlan mounted; Vuetify's two controls replaced by plain elements), `analysis-recorded.spec.ts` (2), `analysis-compare.spec.ts` (updated) | passed; whole suite 25 files, 143 tests |
| Playwright `phase4-planning-plans`, `phase4-planning-autoplan`, `phase4-analysis-comparison`, `phase4-analysis-validation` | 9 passed, own server on port 8653 with temporary `BNS_STUDIO_DATA`, `BNS_EXPERIMENTS_DIR`, `BNS_STUDIO_AUTO_IMPORT=0`, its own build (`BNS_STUDIO_STATIC`) |

The complete-suite results (pytest, perf, ruff, typecheck, lint, vitest, build) are in the final report of this
phase.

## 6. Limits

- The valid site plans all reach the 95 % target with one site, so the multi-step evidence comes from (b2) and (b3).
  Neither is a recorded plan_sites.py output: (b2) uses invalidated plans, and (b3) uses a sensitivity target
  against plan_sites.py's evaluation path.
- No sensitivity sweep (`sensitivity.json`) exists on this computer: the screen states "none recorded". The curves
  are tested on fixtures.
- The height-sensitivity record (development fixture, unapproved models) uses a path-loss criterion. It is shown
  with that criterion named, never as SINR coverage.
- The MATLAB case's source is a TR 38.901 comparison, whose manifest has no complete propagation scope
  (`validation_scope.from_manifest` → none). A comparison of it can therefore never mark a run validated; the screen
  says so.
- Re-evaluation of workspace runs is refused by the core (`load_stacks`): open them in the Studio.
- The re-evaluation endpoints also accept script multi-site runs, as the legacy page did. The Network Planning
  screen offers re-evaluation for the site plan it shows; picking a multi-site run there is not offered yet.
- Re-evaluation grids live in an in-memory LRU (24) and are evaluated again after a restart.
- PNG figures of the TR 38.901 folders are not shown, because they carry historical labels. The path-loss figure is
  drawn from `cells.csv` instead.

## 7. Updates for other documents (not edited here)

- `traceability.md`: P4, P9, P10, P12, P18, C7, A10 → done (P4). The evidence is this document and
  `phase4-planning-check.json`. P8 CDFs are now from `comparison_cdf`. A14: SVG/PNG export of every new chart through
  `Chart`.
- `legacy-parity.md`: the Comparison, Site planning and Validation lines are covered. The "Logic in UI" items listed
  in §1 are moved.
