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
- Node.js 22.12+ and pnpm 10.x are required for development mode and frontend builds;
  production startup with a ready build does not need them.
- Internet is needed for first installation and explicitly requested map/data downloads; the prepared application works offline.

## Graphical Windows launcher (review candidate)

The small CustomTkinter launcher manages installation, revalidation and local server startup.
It is not a desktop rewrite of the simulator. The browser still serves the existing Atlas interface.
The EXE bundle is not checked into Git; build it on Windows as described in
[Native launcher build and acceptance](docs/web-studio/native-launcher.md).
Until the bundle passes Windows acceptance, the BAT entry point remains the supported fallback.

## Installation and startup (Windows)

Extract the delivery archive to a short local path, then double-click **Baghdad Network Simulator.bat**.
The same file is used on the first and every subsequent launch.

1. Inspect the software only: Windows/Python environment, locked dependencies, LLVM and
   the frontend requirements for the selected mode.
2. Show missing or stale requirements and ask permission to install or repair them.
3. Recheck the environment; refuse startup if anything mandatory is still missing.
4. Start or reuse the backend with the built frontend or Vite HMR, then open the browser
   after readiness.

Normal startup is offline and never installs or rebuilds a ready environment. The first launcher-managed
build may be requested once to record its source fingerprint. Node.js/pnpm are only required for builds and
development mode. Missing optional offline basemaps are reported; prepare them explicitly from the Studio while
online. Study areas, scenes and datasets are not startup requirements: the studio starts on an empty workspace,
and they are prepared explicitly in the application (Study Area › Data & builds) or with
`scripts/build_dataset.py`. Legacy research records are
imported only on request (Projects, or `--migrate`; `BNS_STUDIO_AUTO_IMPORT=1` restores the import at first start).
Database upgrades remain guarded by the server. The Windows Package Manager may prompt for administrator approval;
if it is absent, install the named tools manually and reopen the BAT file.

From Command Prompt (or prefix with `&` in PowerShell):

```bat
"Baghdad Network Simulator.bat"
"Baghdad Network Simulator.bat" --port 8600
"Baghdad Network Simulator.bat" --check
"Baghdad Network Simulator.bat" --setup
"Baghdad Network Simulator.bat" --build
"Baghdad Network Simulator.bat" --dev
"Baghdad Network Simulator.bat" --doctor --quick
"Baghdad Network Simulator.bat" --migrate --dry-run
"Baghdad Network Simulator.bat" --benchmark
"Baghdad Network Simulator.bat" --research
"Baghdad Network Simulator.bat" --menu
"Baghdad Network Simulator.bat" --port 8610 --no-browser
```

`--check` does not install or start; `--setup` and `--build` ask for approval and do not start.
With no arguments, the BAT starts development mode. `--dev` explicitly selects it; the API uses the selected
backend port and Vite with HMR uses http://127.0.0.1:5173. The production frontend build is skipped, and the
development URL opens after both servers are ready. Pass explicit launcher arguments without `--dev` to retain
their existing behavior; for example, `--port 8600` starts the production server. Ctrl+C stops both dev servers.
`--doctor` checks the installed environment, including database integrity and scientific runtime;
`--benchmark` creates research benchmark outputs only after confirmation. Stop the server and active
simulation workers before maintenance or dependency repairs.

The default dev launch opens http://127.0.0.1:5173; production mode serves the built application on
http://127.0.0.1:8600. Keep the server console open and use Ctrl+C for graceful shutdown.
Closing the browser does not stop simulations.

Tests: `uv run pytest`, `uv run pytest -m engine`, and in `frontend/`, `pnpm typecheck`, `pnpm lint`,
`pnpm test`, `pnpm e2e`. `pnpm e2e` needs `pnpm build` first; it starts its own studio servers on isolated
workspaces under the temporary folder (one seeded from the committed research data) and never touches your
projects, database or experiments (`frontend/playwright.config.ts`).

Git must not convert line endings in `data/raw/`; `.gitattributes` takes care of it.

| Screen | Purpose |
|---|---|
| Projects | Manage projects, experiments, data import/export and saved runs |
| Study Area | Draw an area, inspect building data, edit heights and build scenes |
| Simulation Studio | Edit stations and carriers, run simulations, view result maps and metrics |
| Network Planning | Automatic placement and site planning |
| Analysis | Run comparison, CDFs and scientific validation |
| 6G Roadmap | Research evidence, stages and recommendations |
| Reports | Printable reports and scientific exports |

Use `--build` after frontend changes. Atlas is the sole application; the previous Streamlit UI and PowerShell/CMD launchers are retired. Historical source remains available in Git. See [retirement review](docs/web-studio/legacy-retirement.md).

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
