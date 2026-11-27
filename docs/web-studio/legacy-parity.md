# Legacy Streamlit application — parity checklist

Read-only review pass of `app/` (2026-11-28, Phase 0). Every line is a capability the studio must offer
before Streamlit can be removed (Phase 4 gate), or a reason it is dropped. "Logic in UI" lists computations
that live in `app/` today: the studio must take them from `bns` (moved there test-first), never re-implement
them in Vue.

## Navigation (app/main.py)

Top navigation: Workspace (landing), Scenario comparison, Site planning, History, Reports; hidden Run viewer
(from History); group Research: Research status, Study area, Radio, Validation, Roadmap. Studio mapping:
Workspace → Simulation Studio; Comparison + Validation → Analysis; Site planning → Network Planning; History
→ Projects; Reports → Reports & Export; Study area + Research status → Study Area; Radio → radio profile panel
and source register (P17); Roadmap → 6G Roadmap; Run viewer → Simulation Studio opened on a run.

## Simulation Workspace (app/views/workspace.py)

- Experiment bar: name, saved/unsaved (signature of the configuration), Save; menu New, Open, Save as, Rename,
  Duplicate, Duplicate as candidate 6G, Delete (to `.deleted/`); export the newest run's HTML report.
- Dataset: area, variant (re-binds stations to roofs); synthetic-height share note.
- Carriers: on/off, frequency, bandwidth, state (preset / custom with P.676 value / "omitted" in old runs);
  equal bandwidth; add a carrier (preset + frequency + bandwidth), remove an added carrier; reset carriers.
- New-station template: mast height, sectors, bearing, downtilt, power, allow hypothetical; apply to all.
- Receivers: Rx height. Radio (instant): load, coverage threshold, noise figure. Advanced: rain rate; read-only
  mechanisms and site rule. Resolution: preview / standard / custom (cell, rays) with time-per-trace facts;
  backend CPU/GPU (with fallback to CPU). Reset to research baseline.
- Stations: place on N rule roofs; open a saved run (rebuilds its design); clear.
- Map: carrier selector; layers rx_power, sinr, covered, rate, rate_3gpp, serving_station, interference,
  path_gain; building fill plain/height/category; candidate roofs; tools Select, Place, Move, Measure, Fit;
  stale results hatched; legend with clamping; status bar (x/y, value, hover).
- Compare: all bands of one layer on one scale with a per-carrier table; pin a reference and show the
  difference map (refused when grids differ).
- Results: states empty / running / no_transmitter / current (from run) / stale / not_simulated; classification
  with placement and details (deviations, limitations); metrics (coverage, Rx and SINR median/p5, Shannon and
  mapped 3GPP rates, interference-limited share, stations, sectors, trace time); other-carrier note; by
  generation table.
- Run control: simulate all / shown band, time estimate with retry allowance, progress (current band, station,
  sector, bearing; cached/new/committed/left; elapsed, remaining, retries), Cancel, completion messages.
- Automatic planning (more than one transmitter): target, greedy from the cache, keep plan.
- Inspector: station (roof, building, height category, site rule, origin, x/y and lat/lon, nearest station,
  move by coordinates, mast or hypothetical height, one set of values or per-carrier values, enabled, remove,
  traced k/n); building (height and provenance, place station here); cell (all layer values).

## Other pages

- **Comparison**: per run: band table, bar charts, CDF of SINR and rate per carrier, network vs each site alone,
  additions that lowered coverage, coverage growth; across runs: differences warning, metric vs frequency,
  side-by-side maps on a shared scale; sites needed vs frequency per (threshold, load); TR 38.901 RMSE; height
  sensitivity (load, coverage vs threshold); limitations.
- **Site planning**: rule summary, per-band greedy results with stop reasons, `selection_history.csv`, final
  maps; re-evaluation of a plan with chosen sites, activity, threshold and target; greedy curve and steps.
- **History**: experiments (state, runs, open, run again, rename, duplicate, delete); completed runs (view, open
  in workspace, report, compare ≥2); background processes with live state, cancel and log tail.
- **Reports**: language, printable HTML, configuration, provenance, radio parameters with sources, statistics,
  site plans, validation summary, recorded notes, figures, CSV/JSON downloads, ZIP of a run (no npz),
  limitations; GlobalBuildingAtlas licence warning.
- **Run viewer**: one run's layers, metrics, CDF, sites.
- **Research status**: dataset/configuration/validation state, readiness indicators, limitations.
- **Study area**: building counts by provenance, footprint map by provenance or height, observation progress,
  methodology, site rule and candidate gate, tallest buildings, external dataset evaluations.
- **Radio**: scenarios with noise power and peak EIRP, parameters and rate mappings with sources.
- **Validation**: categories, TR 38.901 figures, engine experiments E1–E5, near-site diagnosis, antenna
  placement, backend agreement, MATLAB cases, convergence.
- **Roadmap**: four stages from `configs/roadmap.yaml` with sourced items, result blocks, per-stage student notes
  (written to `outputs/roadmap/student_recommendations.json`).

## Logic in UI to move into `bns` before the studio uses it

Workspace: experiment signature and dirty state (`workspace.py:215-221`); carrier list merge for reopening
(249-270); run → experiment profile mapping (283-298); first run choice (316-327); per-station carrier
materialisation (422-444); antenna height = roof + mast (484-488, 887-896); carrier rename following (492-509);
"candidate 6G" = preset prefix `c6g` (643); run folder lookup (722-725); evaluation choice cache vs saved run
(728-757); raster encoding, rate scaling, shared range p99 (974-1006); difference map range (1128-1134); result
state machine (1144-1162); serving share per station (1224-1225); run-time estimate (duplicates
`RunState.remaining_seconds`, 1246-1254); planning visibility and "keep plan" (1329, 1350-1351). Elsewhere:
comparison SINR floor and log filter (`comparison.py:57-60`), site-position equality (127-130), hard-coded −10 dB
line (252); planning uncovered mask and defaults (`planning.py:56-107`); study-area category arithmetic
(`study_area.py:38-64`); `ui.error_box` message matching, `ui.height_display_category`, the LAYERS units/ranges
table (`ui.py:26-35`); map: 65° beamwidth constant duplicated in JS (`network_map.js:8`).

## Known legacy defects to keep in mind (not fixed in Phase 0)

The dashboard's running check ignores workspace runs (`dashboard.py:37-42`, the dashboard page no longer
exists); `control.RunState.limitations` reads only the last 40 log lines; History's "Run again" omits the
coverage target the workspace passes.
