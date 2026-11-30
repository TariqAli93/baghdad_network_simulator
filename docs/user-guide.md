# Atlas Web Studio — User guide

Read `START-HERE.txt` first. Arabic: [دليل الاستخدام](user-guide.ar.md).
The [research guide](research-guide.md) covers the methodology; the [historical Streamlit guide](user-guide.legacy.md)
is retained only for parity review. All results are simulations, not measurements. Shannon rates are theoretical
upper bounds; candidate 6G bands are research assumptions.

## Installation and startup
On Windows double-click `1 - Install.cmd` once. It prepares the locked Python and Vue environment and the
included datasets. Follow the prompts for missing tools (uv, LLVM, Node.js and pnpm). Internet is needed
initially. Then use `2 - Start Baghdad Network Simulator.cmd` every time, or `.\run.ps1` in PowerShell.
The application opens at http://127.0.0.1:8600. Keep the server window open; Ctrl+C stops it. Closing the browser
does not stop simulations. The application is local-only. Re-run setup when dependencies or frontend assets
change; ordinary startup does not rebuild or install anything.

## Workflow
1. **Projects:** create or open a project and experiment. Use the legacy import panel for previous runs; inspect the
   import report, and do not assume missing artifacts were recovered.
2. **Study Area:** select or draw the study area, acquire/import footprints, inspect provenance and edit heights,
   build the scene. Prepare a basemap with the explicit online action if tiles are missing.
3. **Simulation Studio:** select the experiment, add stations, configure carriers and antennas, save edits,
   select the simulation profile and run. Use the inspector, results drawer, legends and job status.
   Check which run and configuration the results describe. Preview and synthetic data are not validated research.
4. **Network Planning:** choose the target and eligible sites, distribute or optimize stations and inspect the
   coverage history. A greedy solution is not proof of minimum site count.
5. **Analysis:** compare compatible runs and frequencies, inspect CDFs and model validation. MATLAB and field
   evidence are separate from analytical verification; do not claim validation beyond its recorded scope.
6. **6G Roadmap:** review the stages, linked evidence and student recommendations.
7. **Reports:** select runs and sections, inspect the printable report and use the available export actions.
   Preserve scientific provenance and limitations.

Use the language and theme controls for Arabic/English and light/dark. Maintain backups of the database and
local files. Project archives currently require the study area to be configured on the receiving computer;
see [Gate B limitations](web-studio/phase7-gateb.md).

## Troubleshooting
Run `Diagnose problems.cmd`. A missing first-start database is a warning; schema upgrades are handled by
the application with backups. Missing basemap archives require an explicit online preparation, but existing
scene geometry can still be inspected. If port 8600 is held by another application, stop that application or
use `.\run.ps1 -Port 8610`. If the frontend is missing, run setup or `.\build-web.ps1`.
Use the supported backup/import workflows; never delete outputs or raw data to solve a launch issue.
