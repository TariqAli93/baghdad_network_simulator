# Local Web Studio — Phase 4: Simulation Studio and Projects parity

Branch `feature/local-web-studio`, 2026-11-28, based on `861c6d4`. Record of the Studio and Projects engineer (the
Planning & Analysis and Reports & Roadmap engineers keep their own records). Targets: `legacy-parity.md` (Simulation
Workspace, History, Research status) and its binding section "Logic in UI to move into `bns`".

## Decisions followed

- **Logic moves into `bns` first, test-first.** Everything the legacy page computed for these features is now a core
  function with analytical or recorded tests; the backend calls it, the browser calls the backend. Nothing scientific
  is computed in the backend or the browser.
- **Open a saved run as an experiment: exact or refused.** The rebuilt configuration must reproduce the run's recorded
  propagation job keys exactly, verified on the configuration as it is stored and read back (JSON) in the context it
  loads itself; otherwise the run is refused with a code and the reason (the legacy page loaded a partial design with a
  warning; the Studio never approximates). Manifests are read as recorded: sector yaws are converted to bearings, never
  reinterpreted (runs before 2026-11-27 with yaw 0/120/240 reopen with bearings 90/330/210 and their antennas at the
  site point); a recorded `omitted` gas treatment is kept (the validation reports it as `carrier_gas_differs`).
- **Which jobs are compared.** A workspace run: the jobs a run of the carriers it simulated traces
  (`bns.app.reopen.run_request`, the same rule as `scripts/run_workspace.py`: network = selected + requested, traced =
  simulated + overlapping), with the stations as configured. A script multi-site run: every selected carrier, every
  station. A site plan: every candidate (the plan traced all of them; those not selected for its first carrier are
  switched off in the experiment, as on the legacy page).
- **Mixed networks.** Every new action keeps a station with its own carriers explicit (all / explicit / explicit-empty);
  none gives it every selected carrier.
- **No default invented.** The coverage target a run records is the research baseline's
  (`configs/radio_system.yaml` through `ex.baseline_values`); Simulate and Run again pass it (the legacy History's Run
  again omitted it; the legacy page also fell back to an invented 0.95). When the backend gives none, the job carries none.
- **No real simulation in tests.** Run control is tested with the job API's answers mocked in the browser and with
  backend refusal paths; runs land in the repository's `outputs/runs`, so none was started.

## Core functions (new; `src/bns/app/`)

| Module | Function | Moved from (`app/views/…`) |
|---|---|---|
| `reopen` | `run_profile` (run → experiment profile mapping), `merged_carriers` (carrier merge for reopening), `run_request` (network / simulated / traced carriers of a run), `reproduced_jobs`, `from_run` (+ `Refused`: `not_a_network`, `no_area`, `dataset_unavailable`, `sectors_unsupported`, `building_missing`, `monument`, `no_jobs`, `jobs_differ`), `first_run` | `workspace.py` 283–298, 249–270, 316–327; `scripts/run_workspace.py` (rule only, the script is unchanged) |
| `design_actions` | `template`, `on_mast` (antenna = roof + mast), `apply_template` ("apply to all"), `rule_stations` ("place on N rule roofs"), `change_dataset` + `synthetic_percent`, `reset_carriers`, `reset_to_baseline`, `is_candidate_6g` + `as_candidate_6g`, `listed_carriers`, `own_carriers`, `edit_station_carrier` (per-station carrier materialisation), `one_set`, `traced_per_station` (traced k/n), `coverage_target` | `workspace.py` 422–444 (materialisation), 451–466 (dataset), 475–489 (baseline reset), 554–563 (carrier reset), 643 (candidate 6G), 887–896 (apply to all), 937–946 (rule roofs), 1380–1383 (mast), 1420–1427 (one set), 1464–1469 (traced k/n), 1260 (target) |
| `research_status` | `status` (dataset, configuration and validation state, indicators, limitations) | `research_status.py` |

No existing core function was changed. Two semantic differences from the legacy page, both corrections on the new
functions: `reset_to_baseline` renames a station's own carriers back to their presets and removes added ones (the
legacy reset left them pointing at carriers it had just removed) and gives them the baseline values; the template it
writes is `StationTemplate.baseline` (the Studio's new-experiment template), not the legacy page's widget values.

## Endpoints

| Endpoint | |
|---|---|
| `POST /api/v1/experiments/from-run/check` | whether a run opens as an experiment (nothing written): the check (recorded / reproduced / identical keys, the carriers, the rule) or the refusal code, reason and values; the invalidation reason |
| `POST /api/v1/experiments/from-run` (201) | the new experiment (saved through `bns.app.experiments`, mirrored, origin `opened_from_run`); 422 `reopen_refused` with the core's code |
| `GET /api/v1/experiments/first-run?area&variant` | the core's first-run choice and whether it reopens |
| `POST /api/v1/experiments/dataset` | another variant/area: stations re-bound (`ws.rebind`), `dropped`, `cleared`, the new dataset's synthetic share and rule roofs |
| `POST /api/v1/experiments/rule-stations` | "place on N rule roofs" (count 0: only how many) |
| `POST /api/v1/experiments/template` | "apply to all" |
| `POST /api/v1/experiments/reset` | the research baseline, and `configuration_files` (state against `configs/research_baseline.yaml`, `bns.analysis.research_baseline.modified`) |
| `POST /api/v1/experiments/station-carriers` | `set` one value of one carrier, `own`, `one_set`, `mast`; `station_ids` for the bulk editor (one answer) |
| `GET /api/v1/experiments/evaluations/{id}/distributions/{metric}` | CDF of an evaluation by `api/runs.distribution` (imported, not edited; `bns.app.results.cdf`) |
| `POST /api/v1/experiments` | `as_candidate_6g` with `duplicate_of`: "duplicate as candidate 6G" |
| `POST /api/v1/experiments/carriers` `op=reset` | now `design_actions.reset_carriers` |
| `GET /api/v1/projects/research-status?lang` | the research status with the legacy wording from `bns.i18n` |
| `GET /api/v1/projects/script-runs`, `POST …/script-runs/{id}/cancel` | background runs of the former Run Simulation page (`bns.app.control`), state and log tail; 409 `not_running` |

Additions to existing answers: validation `dataset` (synthetic share, rule roofs, site rule) and `template` (the
effective new-station template), carriers `candidate_6g`; trace status `per_station` (traced k/n per carrier),
`coverage_target`, `max_retry_rate`; experiment list `coverage_target`. Schema: no change needed.

## Frontend

Studio: `DesignSection` (dataset variant with the synthetic-share note and the dropped stations; new-station template
editor: mast, sectors, bearing, downtilt, power, allow hypothetical and its height; apply to all; reset to the research
baseline), `StationSources` (rule roofs with the rule's spacing; open a saved run of the area, checked first; clear),
`StationEditor` (traced k/n; per-carrier values, own carriers, one set and the mast through the core, queued so each
keystroke is applied in order), `BulkEditor` (carrier on/off through the core, one request), `ExperimentBar`
(duplicate as candidate 6G), `ResultsDrawer` (CDFs of the design's current evaluations; candidate flag from the
backend), `SimulateDialog` (coverage target, retry allowance, commit note), `RunProgress` (band, station, sector,
bearing; cached / new / committed / left; elapsed, remaining, retries; Cancel through the job API), `FirstRunOffer`
(no experiment in the project: open the core's first run, or start from the baseline), `/studio?run=<id>` (a run from
Projects, also one of no open experiment, drawn with its own recorded stations and bearings). Every action is one
undoable edit. Projects: experiment state, Run again (job API with the target, then the Studio), rename, duplicate,
delete to `.deleted/` (with the version read first); runs: select, compare (`/analysis?runs=a,b`), report link, view in
the Studio, open as an experiment; `ProcessList` (jobs with cancel and log tail; script runs); `ResearchStatus`.

Defect found and fixed (Phase 3, `StudioPage.vue`): the "saved run" banner was the `v-else` of the preview badge and
showed in design view; it now shows only in run view.

## Evidence: every run opened as an experiment (`docs/web-studio/phase4-reopen-check.json`)

`uv run python backend/tools/phase4_reopen_check.py` (read-only; 11 s): **48 runs with a manifest, 38 reopened with
their job keys reproduced exactly, 10 refused with the reason, 0 approximated**; 1,668 recorded job keys compared, all
38 configurations valid in the Studio's validation, and for all 26 workspace runs `ws.evaluation_from_run` accepts the
reopened design for every carrier it simulated (the run's arrays are shown as the design's current result).

| Generation | Runs | Reopened exactly | Refused |
|---|---|---|---|
| workspace-mixed | 21 | 21 | 0 |
| workspace | 5 | 5 | 0 |
| classified | 9 (6 multi-site, 3 site plans) | 9 | 0 |
| pre-classification | 13 | 3 | 10: `monument` 8 (exactly the 8 runs of `configs/invalidated_runs.yaml`: a site on the Freedom Monument), `not_a_network` 2 (one single-site run, one antenna-placement experiment) |

## Tests and results (2026-11-28)

- Core (test-first): `tests/unit/test_design_actions.py` (14), `test_reopen.py` (20: analytical cases on the toy scene,
  including the pre-2026-11-27 yaw case, `omitted` gas, every refusal, site plans; and the demonstration run plus one run
  of each manifest generation reopened, saved through `bns.app.experiments`, read back: job keys equal),
  `test_research_status.py` (8).
- Backend: `test_phase4_studio_actions.py` (13), `test_phase4_studio_reopen.py` (9: the demonstration run and one run
  per generation through `POST /from-run`, then a Studio save (PUT) and a re-read reproduce the job keys; refusals 422;
  run ids checked before any path; CSRF), `test_phase4_projects_status.py` (5).
- Frontend unit: `studio-actions.spec.ts` (4), `projects-history.spec.ts` (5).
- Playwright on an own server (port 8647, temporary `BNS_STUDIO_DATA` and `BNS_EXPERIMENTS_DIR` with a copy of the
  demonstration experiment, `BNS_STUDIO_AUTO_IMPORT=0`, the build in a scratch folder): `phase4-studio-parity.spec.ts`
  (4) and `phase4-projects-history.spec.ts` (4) passed; the Phase 3 specs `studio-lifecycle`, `studio-preview`,
  `screens`, `offline`, `study-area-validation` passed against it (39 passed, the opt-in gate skipped). No real
  simulation, no write to the repository's experiments or runs.
- Whole suites on the shared working tree (other engineers' Phase 4 work in progress included): `uv run pytest` 1,194
  passed, 1 failed (`test_jobs_manager.py::test_jobs_progress_events_are_throttled`, also failing alone; `jobs/` is not
  touched by this work); `ruff check backend` clean; `pnpm lint` clean; `pnpm test` 139 passed, one Planning spec file
  not loading; `pnpm typecheck` clean except that Planning spec; `vite build` ok.

## Limits and open points

- Still in the browser from Phase 3 (not in this brief's list): the experiment signature/dirty state, the bulk editor's
  value edits (`setStationValue`), carrier rename following (backend, not core).
- The legacy page opened the first run automatically on first start; the Studio offers it (every experiment is saved).
- A site plan opens with its first carrier's selection switched on (as on the legacy page).
- Research status covers the study district (as the legacy page).

## Traceability rows to update (the lead edits `traceability.md`)

U5 (rule roofs in the Studio), P8 (CDFs of evaluations), P16 (limitations in Projects › Research status), C2 (Run
again with the target; cancel from Projects), C4 (all four manifest generations reopen or are refused with the reason),
A13 (reset to the research baseline, duplicate as candidate 6G), and `legacy-parity.md` Workspace items (dataset,
template, rule roofs, open run, resets, traced k/n, run control), History and Research status.
