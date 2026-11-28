# Local Web Studio — Phase 0: repository audit and scientific baseline

Date: 2026-11-28 (development PC: Intel64 Family 6 Model 191; NVIDIA RTX 3060 present, not used). Branch
`feature/local-web-studio`. Nothing in `src/bns`, `scripts/`, `configs/` or `app/` was changed in Phase 0.

## 1. Starting point

| Item | Value |
|---|---|
| Base commit | `370af3f` (master, clean working tree) — contains the mixed-generation networks (`aa0cf5e`, `836d031`, `c739be4`) and the user's `.gitignore` change (`/outputs/runs/development`) |
| Recovery checkpoint | tag `checkpoint/pre-local-web-studio` → `370af3f` (local; not pushed) |
| Other branches | `feature/mixed-generation-network`, `feature/simulation-workspace` (local and origin), `origin/final-research-readiness`; none touched |
| Uncommitted user changes | none at the start |
| Delivery fallback | `dist/baghdad-network-simulator-delivery-candidate-349526a.zip` (unchanged) |

## 2. Requirement sources

| Source | Where | Note |
|---|---|---|
| Project description PDF | `C:\Users\dev\Desktop\Project_Description_4G_5G_6G_Baghdad.pdf` (6 pages) | not in the repository (CLAUDE.md names it as the primary requirement) |
| Local Web Specification | `C:\Users\dev\Desktop\Baghdad_Network_Simulator_Local_Web_Specification_v2.1.md` (Revision 2.1, 28 Nov 2026) | **V2.2 was not found** on this PC; v2.1 is used, and the migration brief of 2026-11-28 takes precedence where they differ (§8) |
| Migration brief | the request of 2026-11-28 ("Local Web Studio Migration & Implementation") | approved stack, seven screens, gates |
| Repository | `docs/approval-record.md`, `docs/project-description-corrections.md`, `docs/validation.md`, `docs/research-execution-plan.md`, `configs/research_baseline.yaml` | audited (`audit-research-baseline.md`) |

## 3. Tests (existing suites, unchanged code)

| Suite | Before dependency change | After (FastAPI, SQLAlchemy, Alembic added) |
|---|---|---|
| `uv run pytest` (unit) | 563 passed, 29 s | 574 passed (563 + 11 backend), 37 s |
| `uv run pytest -m app` (every Streamlit page, AppTest) | 66 passed, 62 s | 66 passed, 118 s (machine busy with the engine suite queue) |
| `uv run pytest -m engine` (real Sionna RT, CPU) | 7 passed, 57 s | 7 passed, 51 s |
| `uv run ruff check backend` | — | all checks passed |

Warnings: matplotlib `set_bad` PendingDeprecationWarning (existing); Starlette's TestClient deprecation of
`httpx` (test-only).

## 4. Engine and dependencies

Unchanged: sionna-rt 2.2.0, mitsuba 3.9.1, drjit 1.5.0 (`llvm_ad_mono_polarized`), numpy 2.5.5, shapely 2.2.0,
pyproj 3.8.0, itur 0.4.0, Python 3.13 (venv 3.13.9; system 3.13.14), streamlit 1.67.0, starlette 1.10.0,
uvicorn 0.54.0 (already installed with Streamlit).

Added (`uv add`, lock diff = additions only, no existing version moved): fastapi 0.165.0, pydantic 2.14.4
(+ pydantic-core, annotated-types, annotated-doc, typing-inspection), opentelemetry-api 1.45.2 (a FastAPI
dependency), sqlalchemy 2.1.9, alembic 1.20.1 (+ mako); dev: httpx 0.29.0, ruff 0.17.6. SQLite 3.50.4 in this
Python has R*Tree, JSON1 and WAL.

Frontend toolchain on this PC: Node 22.22.3, pnpm 10.28.0 (build only; the built application needs no Node).

**Dependency risks.** (1) Starlette is shared by FastAPI and Streamlit: a later FastAPI upgrade may need a
Starlette that Streamlit refuses; versions stay pinned in `uv.lock`, and Streamlit is removed only after the
parity gate. (2) The target laptop needs the same lock (`uv sync`); the distribution archive must contain
`frontend/dist` so no Node is needed there. (3) OpenTelemetry is imported by FastAPI only as an API package
(no exporter, no network).

## 5. Legacy data inventory (read-only: `python -m bns_studio.migration.discover`)

| Item | Count |
|---|---|
| Saved experiments (`outputs/experiments/*.json`) | 5 (`demo-research-baseline-network`, two of the user's, the two mixed-network acceptance experiments) |
| Runs with a manifest (`outputs/runs/*/*/manifest.json`) | 30 (multi_site 21, site_plan 7, single_site 1, antenna_placement 1), including the 2 Phase 0 check runs |
| Manifest generations (no schema field exists) | pre-classification 13, classified 9, workspace 5, workspace-mixed 3 |
| Validation folders | 1 (`outputs/validation/tr38901-…`) |
| Other result folders | 8 (convergence, height sensitivity, Phase 0 E1–E5 and benchmark) |
| **Run folders without a manifest** | **7** (only the git-ignored `cells_*.csv` remain; see below) |
| Legacy run-control folders (`outputs/app_runs`) | 16 workspace, 10 script |
| Path-gain cache | 2,110 entries, 25.4 MB; no orphan metadata; 1 work folder of an interrupted run (`data/cache/work/run-29840-181595b5`) |
| Built scenes | 13 (3 areas) |

**Missing run files — investigated, nothing restored.** The Windows Recycle Bin holds 63 items from this project
(listed read-only through the Shell namespace): the 4 experiments found on 2026-11-27 (deleted 18:48) and 59 files
from `outputs/runs/development` — `manifest.json`, `summary.json`, `network.npz`, figures and `summary.md` of
7 run folders. 58 of them were deleted on 2026-11-27 at 23:47 local time, the files of
`multi_site-…-osm+fp_3d_globfp-standard-1sites-20261127T005005Z` at 03:57–03:59 the same day. What survived in
each folder is exactly the files git ignored at the time (`cells_*.csv`), which is what a "discard untracked
changes" in a git client does when it moves files to the Recycle Bin. The affected runs include the mixed-network
acceptance runs `…-4sites-ws-20261127T201025Z` and `…T202922Z` cited in `docs/simulation-workspace.md` §11.1, and
`…-standard-3sites-ws-20261127T193108Z`, `…-standard-1sites-ws-20261127T160224Z`, `…T201600Z`, `…T202256Z`.
Nothing was restored or moved: restoring is the user's decision (Explorer → Recycle Bin → Restore puts each file
back into its folder). The migration reports these folders as incomplete and imports nothing from them.

## 6. Phase 0 gate: a real simulation through the API (`backend/tools/phase0_api_check.py`)

One station of the demonstration experiment (research-baseline radio values), preview profile, 1.8 GHz, sector-1
bearing 7° (not yet in the cache, so 3 traces were missing). `POST /api/v1/jobs` (HTTP 202) →
`bns.app.workspace_runs.start` → `scripts/run_workspace.py` in its own process group → isolated Sionna RT workers.

| | API run | CLI run (same request, `scripts/run_workspace.py`) |
|---|---|---|
| Run | `…-preview-1sites-ws-20261127T230616Z` | `…-preview-1sites-ws-20261127T230617Z` |
| Work | 3 traces; 5 worker attempts: exit codes 0xC0000409, 0xC0000409, 0xC0000005, 0xC0000374 (Windows first-compile crashes, retried by `run_isolated`), then 0 | 3 jobs, 3 cached, 0 traced |
| Wall time | 60.6 s | 1.5 s |
| Result | coverage 100 %, median SINR 19.28 dB, 5th-percentile Shannon rate 34.17 Mbit/s | identical: 20 of 20 arrays bit-identical, network summary identical |

Scope of the comparison: the CLI run used the traces the API run had committed to the path-gain cache (`to_trace` 0), so it shows that the API path traces through the isolated workers and that everything after tracing (evaluation, run record) is identical between the API and the command line. Trace reproducibility itself is covered by the engine tests and `docs/convergence.md`, not by this check.

Record: `docs/web-studio/phase0-api-check.json`. Both are ordinary immutable run folders (Custom Experiment,
preview); no experiment file was written.

## 7. Performance baseline (existing code paths; `docs/web-studio/phase0-perf.json`)

Median of 5 (warm file cache): `results.list_runs` over 29 runs 19.5 ms; load a run and one layer 0.9 ms;
experiment context (scene, grid, buildings) 307 ms cold; trace status of 3 jobs 2.3 ms; re-evaluation of the
demonstration's 1.8 GHz network from the cache 49 ms; full inventory with checksums 400 ms; API `/health` 3.9 ms
and `/jobs` 13.9 ms (in-process client). Trace times: the 3 preview traces above took 26.9 s in the committing
worker (including kernel compilation); standard-profile figures are in `docs/benchmarks.md`. The Streamlit pages
render in about 1 s each under AppTest (66 pages in 62 s). These are measurements, not targets.

## 8. Contradictions and decisions (not silently resolved)

| # | Contradiction | Decision |
|---|---|---|
| D1 | PDF §6: coverage = "share of street points above the received-power threshold"; approved baseline (`approval-record.md`, `radio_system.yaml:144`): SINR ≥ −10 dB in 95 % of outdoor cells | The baseline stays SINR. The studio names the active criterion on every result. The core has no received-power coverage criterion and no approved received-power threshold; adding one is a scientific change (test-first in `bns.analysis`, a user-entered threshold, classified Custom/Sensitivity, never a default value). Scheduled for Phase 4 |
| D2 | Spec v2.1: production URL `127.0.0.1:8501`; brief: `127.0.0.1:8600`, 8501 reserved for Streamlit | 8600 (configurable; 8501 refused while Streamlit exists) |
| D3 | Spec v2.1 §4.1 table `station_technologies`; brief §13: no `station_technologies`, use `station_carriers` with `carriers_mode` all/explicit | `station_carriers` only. `carriers_mode = all` ⇔ `Station.carriers is None`; `explicit` ⇔ a tuple (empty tuple = transmits nothing: `workspace.on_carrier` returns None for every carrier) |
| D4 | Brief §14 "95 % of eligible outdoor cells"; configs: "share of outdoor cells" | the configs' definition; the word "eligible" is not used |
| D5 | Candidate spacing: `configs/site_rule.yaml:35` 125 m (refined 2026-11-27, recorded in `research_baseline.yaml`); `approvals.yaml:49`, `approval-record.md:25`, `supervisor-decisions.md:9` still say 50 m | the configuration (125 m) is what runs use; the documentation discrepancy is reported, not edited in Phase 0 |
| D6 | CLAUDE.md: feature freeze since v1.0.0-rc.1 | this migration is the user's explicit request of 2026-11-28; the Streamlit application stays frozen (defect fixes only) and new code lives in `backend/` and `frontend/` |
| D7 | PDF method: MATLAB ray tracing; project: Sionna RT 2.2.0 | documented correction (`project-description-corrections.md:36-44`); MATLAB remains an external cross-check |
| D8 | `research-execution-plan.md` is dated 2026-11-26: "CPU unless C6 approves the GPU" (C6 settled: CPU), "330 worklist buildings" (81 after reduction, `study_area.yaml:78-82`) | reported; the studio reads configs, not that plan |
| D9 | Spec v2.1 §5.1 suggests "hexagonal layout from a UMi/UMa link budget" for instant placement | allowed only as a labelled approximation (`bns.validation.tr38901` path loss, existing code); never shown as ray-traced, never stored as a result |
| D10 | Brief §6 suggests the package `backend/app/` | named `backend/bns_studio/`: a second top-level package called `app` would collide with the legacy Streamlit `app/` directory on `sys.path` and in pytest |

## 9. Migration risks

1. Manifests have no schema version; four generations must be read as recorded (yaw convention before
   2026-11-27, `sectors_per_site` describing only the first station in workspace runs, no `network_carriers` in
   early workspace runs). The import keeps each manifest byte-for-byte and its SHA-256.
2. `Station.from_dict` rejects unknown keys: manifest `stations[]` entries carry extra fields; the import reads
   `experiment.config.stations` for workspace runs.
3. Scene coordinates: manifests do not record the WGS84 centre; it comes from `configs/study_area.yaml` (local
   transverse Mercator, `StudyArea.transformer()`). A changed centre in the config would move old runs on the map;
   the import records the centre used.
4. `PathGainCache.has()` re-hashes each npz (2–3 ms per entry): the API caches trace status per request.
5. Legacy run control: "one run at a time" was enforced only by the UI, `request.json` is written after the
   process starts, cancel is not honoured during evaluation, a hard kill reads as "Failed" and leaves a work
   folder. The studio's start is serialised by a lock (done); the job table (Phase 2) records interruption.
6. `results.Run.arrays` keeps npz files open (Windows file locks on delete/rename).
7. Incomplete run folders (§5) must stay visible as incomplete, never reconstructed.

## 10. Gate status

| Gate item | Status |
|---|---|
| Verified starting commit | done (`370af3f`, tag `checkpoint/pre-local-web-studio`) |
| Existing tests documented | done (§3) |
| Real scientific execution through a minimal API path | done (§6) |
| No changed scientific behaviour | done: no change in `src/bns`, `scripts`, `configs`, `app`; all suites pass after the dependency change; API and CLI results bit-identical |
| Migration and dependency-risk reports | done (§4, §9) |
| Requirements traceability matrix | done (`traceability.md`) |
| Scientific regression fixtures | the Phase 0 check pair (API vs CLI) and the existing engine/unit suites; Phase 3 adds fixtures from the research-baseline demonstration run |
