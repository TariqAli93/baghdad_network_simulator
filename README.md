# Baghdad Network Simulator

Research tool for the graduation project *Coverage and Data Rate of 4G, 5G and Candidate 6G
in Baghdad — ray-tracing study and 6G roadmap for Iraq*. Ray-traced (Sionna RT) coverage,
SINR and Shannon rate of five scenarios (1.8, 3.5, 28 GHz and candidate 6G at 8 and 15 GHz),
multi-site networks, site planning, validation against 3GPP TR 38.901, and a roadmap
workspace, in the local Atlas Web Studio (Vue / FastAPI).

> **Status.** Software: delivery candidate after release candidate **v1.0.0-rc.1** (feature
> freeze). Methodology: the research baseline is approved by the supervisor
> (`docs/approval-record.md`). Every result carries its scientific classification (Simulation
> Results, Custom Experiment, Sensitivity Analysis, Preliminary Simulation, Research Baseline ·
> Validation Pending, Validated Research Results); until the field observations, the final-scene
> convergence and the MATLAB comparison exist, no result is a validated finding, and none is a
> measurement.
>
> **Students:** read `START-HERE.txt`, then `docs/user-guide.md` (Arabic: `docs/user-guide.ar.md`)
> and `docs/research-guide.md` (Arabic: `docs/research-guide.ar.md`).

## Requirements

- Windows 10/11 (developed on Windows 11), 16 GB RAM, about 3 GB free disk.
- Python 3.13 and [uv](https://docs.astral.sh/uv/) 0.9 or newer.
- **LLVM 18.1.8** (the CPU ray-tracing backend needs `LLVM-C.dll`):
  `winget install --id LLVM.LLVM -e --version 18.1.8`
- Optional: an NVIDIA GPU with a current driver for the GPU backend. Nothing extra is
  installed for it; without a GPU everything runs on the CPU.
- Node.js 22.12+ and pnpm 10.x are required to build the interface, not for normal startup.
- Internet is needed for first installation and explicitly requested map/data downloads; the prepared application works offline.

## Install (Windows PowerShell)

Unpack the delivery archive into a path without Arabic letters and double-click
**`1 - Install.cmd`** (or, in PowerShell: `powershell -ExecutionPolicy Bypass -File .\setup.ps1`).

`setup.ps1` checks for uv and LLVM (if one is missing and winget exists it asks whether to install
it, otherwise it prints the command), creates the environment exactly from `uv.lock`
(`uv sync --frozen`), builds the datasets from the committed OpenStreetMap snapshot and
3D-GloBFP extract (development area; study district with footprints and the Synthetic Urban
Model baseline, low and high), builds the locked production frontend and runs the diagnostics. The server creates or safely upgrades its database on first startup. If offline basemap tiles are missing, prepare them in the Studio while online. **Internet** is needed the first time
(Python 3.13 and about 1 GB of packages); afterwards everything runs offline. **Administrator
approval** may be needed only for installing LLVM through winget.

| Double-click | Script | What it does |
|---|---|---|
| `1 - Install.cmd` | `setup.ps1` | first-time installation (safe to repeat) |
| `2 - Start Baghdad Network Simulator.cmd` | `run.ps1` | start the application and open the browser |
| `Diagnose problems.cmd` | `doctor.ps1 -Save` | diagnostics (PASS / WARN / FAIL), package checksums |
| `Laptop benchmark.cmd` | `benchmark.ps1` | target-laptop acceptance measurements (`docs/laptop-acceptance.md`) |
| `Research console.cmd` | — | a PowerShell window with the project's Python, for the research commands |

Tests: `uv run pytest`, `uv run pytest -m engine`, and in `frontend/`, `pnpm typecheck`, `pnpm lint`, `pnpm test`, `pnpm e2e`. Legacy parity tests (`uv run pytest -m app`) remain available until retirement is approved.

(`git` must not convert line endings in `data/raw/`; `.gitattributes` takes care of it.
If a snapshot reports a SHA-256 mismatch, check out `data/raw` again.)

## Run the application

Double-click **2 - Start Baghdad Network Simulator.cmd**, or use PowerShell:

```powershell
.\run.ps1
.\run.ps1 -Port 8610 -NoBrowser
```

Open http://127.0.0.1:8600. A single local FastAPI server serves the production Vue build.
Keep the server window open; refreshing or closing the browser does not stop a running simulation.
Use Ctrl+C in the server window for graceful shutdown. No Node process, package installation or
frontend rebuild is needed for ordinary startup.

| Screen | Purpose |
|---|---|
| Projects | Manage projects, experiments, data import/export and saved runs |
| Study Area | Draw an area, inspect building data, edit heights and build scenes |
| Simulation Studio | Edit stations and carriers, run simulations, view result maps and metrics |
| Network Planning | Automatic placement and site planning |
| Analysis | Run comparison, CDFs and scientific validation |
| 6G Roadmap | Research evidence, stages and recommendations |
| Reports | Printable reports and scientific exports |

Developers: run `.\build-web.ps1` after frontend source changes; `.\run-web.ps1` is only a
compatibility alias to the canonical launcher. The old Streamlit UI is retained solely for parity
review via `.\scripts\run-legacy.ps1`; do not use it as the regular application.
Legacy data import remains available through Projects or `.\migrate-web.ps1`.
See [cleanup review](docs/web-studio/final-cleanup.md) for open release gates.

## Command line

```
uv run python scripts/run_multi_site.py --area tahrir_bab_al_sharqi_v2 --mode development --profile preview --sites 4 [--backend cpu|gpu|auto]
uv run python scripts/plan_sites.py --area tahrir_bab_al_sharqi_v2 --mode development --profile preview [--backend gpu] [--threshold 0 --load 0.5]
uv run python scripts/run_sensitivity.py outputs/runs/development/<multi-site run>
uv run python scripts/validate_tr38901.py --area tahrir_bab_al_sharqi_v2 --profile standard
uv run python scripts/export_matlab_case.py outputs/validation/<tr38901 run>
uv run python scripts/compare_backends.py <cpu run> <gpu run>
```

Every script prints `--help`. Results go to `outputs/runs/<mode>/<run id>/` with a
`manifest.json` that records every input, approval state, dataset hash, engine version and
backend. Path-gain maps are cached in `data/cache/pathgain/` by a key of everything that
changes them, so repeated or extended runs only trace what is new.

## Profiles and run time

| Profile | Cells | Rays per sector | Status | One trace, development PC (CPU / GPU) |
|---|---|---|---|---|
| preview | 25 m | 1e8 | validated for development | about 8 s / 0.5 s |
| standard | 10 m | 1e9 | borderline convergence | about 60 s / 5 s |
| research | 5 m | — | not determined (disabled) | — |

A site has three sectors and each band is traced separately: one site in five bands is 15
traces. Times on the target laptop are not yet measured (Phase 0 laptop gate).

## MATLAB cross-check

`validation/matlab/<case>/` holds a self-contained case (scene as STL, coordinates,
`run_case.m`). Run it in MATLAB on the laptop, copy `matlab_results.csv` back and run
`scripts/compare_matlab.py`. MATLAB is not an application dependency.

## Where to read more

For operating the tool: `docs/user-guide.md` / `docs/user-guide.ar.md`. For the research steps:
`docs/research-guide.md` / `docs/research-guide.ar.md`. For the supervisor: `docs/supervisor-checklist.md`.
For the final study: `docs/research-execution-plan.md`. For the laptop: `docs/laptop-acceptance.md`.
Release notes and known issues: `docs/release-notes.md`. Data licences: `docs/licensing.md`.

`docs/implementation-plan.md` (status per phase), `docs/architecture.md`,
`docs/validation.md`, `docs/supervisor-decisions.md`, `docs/assumptions.md`,
`docs/references.md` (every source, with how it was checked).

## Distribution

Distribute the clean archive, not the git repository: `uv run python scripts/make_distribution.py`
writes `dist/baghdad-network-simulator-<version>.zip` from the current commit only (no history),
without the restricted and development-only paths listed in `configs/distribution.yaml`
(`docs/licensing.md`), with `SHA256SUMS.txt` inside (checked by the diagnostics) and a `.sha256`
file beside it. The build fails if a file the student needs (`required` in that file) is missing.

## Data licences

OpenStreetMap data © OpenStreetMap contributors, ODbL. External height datasets are kept
out of the repository (`data/cache/`, git-ignored); the small extracts in `data/raw/heights/`
carry their licence in their manifest. GlobalBuildingAtlas is CC BY-NC 4.0 (non-commercial):
its extract must not be redistributed with the project unless that licence is confirmed to
permit the intended use.
