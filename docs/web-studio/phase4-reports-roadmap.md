# Phase 4 — Reports & Export, 6G Roadmap, parameter sources, Study Area statistics

Record of the reports-and-export part of Phase 4 ("full functional and scientific parity"), 2026-11-28, branch
`feature/local-web-studio` (uncommitted work on HEAD `861c6d4`). Legacy pages covered: Reports, Roadmap, Radio and
the statistics of Study area (`legacy-parity.md`). Traceability rows: P13, P14, P15, P16, P17, A5, A14, C7 (see
"Traceability" below; `traceability.md` itself is updated by the lead).

## What was built

### Core (`src/bns`, test-first in `tests/unit`)

| Module | What | Tests |
|---|---|---|
| `bns.reporting.geotiff` (new) | GeoTIFF writer and reader of one float32 grid in the grid's own local transverse Mercator; no dependency beyond numpy | `test_geotiff.py` (9) |
| `bns.reporting.report` | the report gains: radio parameters with unit and cited registry ids, coverage and rate statistics per carrier (each number carries its recorded value in `data-value`), results by generation, site plans with the recorded stop reason, the cited sources (titles from the registry), the GBA licence notice; the fixed limitations section (P16) now states *simulation not measurement*, building heights and synthetic heights, candidate 6G and *3.5 GHz assumed* (`limitations.general.simulation`, `band_3500`, new in both languages) | `test_report.py` (+3), `test_i18n.py` |
| `bns.reporting.export` | `stations_geojson` (stations / sites / candidates in WGS 84 through the scene's transformer, carriers each one sent, heights emptied on request) and `statistics_rows` (recorded summary values per carrier and generation, never filled in) | `test_export.py` (+3) |
| `bns.reporting.figures` (new) | publication figures (A14): `map-<layer>` and `cdf-<metric>` redrawn with matplotlib and `plotstyle` from the recorded arrays; SVG (text kept as text, byte-identical on repeat) and PNG 150–600 dpi (default 300) | `test_figures.py` (3) |
| `bns.app.evidence.site_reuse` | the 5G-site-reuse indicator (below) | `test_site_reuse.py` (8) |
| `bns.app.sources` (new) | the source registry parsed from `docs/references.md`; every radio parameter, rate mapping and scenario with value, unit, status, research-baseline state and its registry entries; the legacy Radio table (noise power, peak EIRP through `noise_power_dbm` and `RadioSystem.peak_eirp_dbm`) | `test_sources.py` (5) |
| `bns.app.area_statistics` (new) | the legacy Study area arithmetic (documented / synthetic / placeholder), the tallest buildings with provenance, the external evaluations as aggregate values only | `test_area_statistics.py` (5) |
| `bns.app.roadmap_notes` (new) | the student's per-stage notes, written exactly as the legacy page writes `outputs/roadmap/student_recommendations.json` (indent 2, non-ASCII kept), atomically, refusing a save over a newer note and never overwriting an unreadable file | `test_roadmap_notes.py` (3) |

### Backend

`api/exports.py` (prefix `/api/v1/exports`), `services/exports.py`, additions to `api/catalog.py`, `api/areas.py`
(statistics only) and `api/runs.py` (the report names its cited sources; behaviour otherwise unchanged).

| Endpoint | Purpose |
|---|---|
| `GET /exports/runs/{id}` | the run's recorded files (exportable or left out, with the reason), figures, grids |
| `GET /exports/runs/{id}/files/{name}` | a recorded file, unchanged (name matched against the folder listing; 409 `gba_restricted`) |
| `POST /exports/runs/{id}/zip` | the run folder without `.npz` plus `EXPORT.json` (classification, SHA-256 per file, what was left out); entries dated at the run's creation, so the same run gives the same archive |
| `POST /exports/runs/{id}/statistics?format=csv\|json` | recorded summary values per carrier and generation; CSV starts with the classification line |
| `POST /exports/runs/{id}/stations` | GeoJSON (RFC 7946, WGS 84) with the local x/y, the proj string and the classification |
| `POST /exports/runs/{id}/geotiff/{carrier}/{layer}?masked=` | one result grid as GeoTIFF (below) |
| `POST /exports/runs/{id}/figures/{figure}?format=svg\|png&dpi=` | a publication figure |
| `POST /exports/runs/{id}/report?lang=ar\|en` | the printable report as an HTML file (the page `GET /runs/{id}/report` serves) |
| `GET /roadmap` (+`notes_problem`), `PUT /roadmap/notes/{stage}` | the stages and the student's notes; 409 `note_conflict`, 422 for an unreadable notes file, 404 for an unknown stage |
| `GET /roadmap/site-reuse` | the indicator rows, or `available: false` with the reason |
| `GET /parameters`, `GET /parameters/{entity}/{field}` | parameter sources (P17); the second is the link target for the Studio |
| `GET /radio`, `GET /references` | the legacy Radio page (scenarios with noise power and peak EIRP, rate mappings) and the registry |
| `GET /study-areas/{area}/variants/{variant}/statistics` | provenance counts, tallest buildings, observation groups, methodology, site rule, candidate gate, external evaluations |

Every generated file is staged in the artifact store's `.staging`, verified (a ZIP is re-opened and its entry list
compared), checksummed and moved into place with `os.replace` (`bns_studio.artifacts.ArtifactStore.publish`); the
download is `GET /api/v1/artifacts/{id}` (HTTP ranges). Every export carries the run's classification (CSV comment
line, JSON/GeoJSON `label` and `classification`, GeoTIFF `ImageDescription`, ZIP `EXPORT.json`, figure titles,
report banner). Machine-readable exports keep their English field names in both languages.

### Frontend

- `features/reports`: `ExportPanel.vue` (every export above, recorded files, GBA notice), `ParametersSection.vue`
  (parameters, scenarios with noise power and peak EIRP, rate mappings), `SourcePanel.vue` (one parameter with its
  sources; reusable by the Studio with `entity`/`field`), `SourceList.vue`, `exports.ts`; `ReportsPage.vue` now
  switches its main area between the report preview and the parameters.
- `features/roadmap`: `StudentNotes.vue` (edit, save, conflict), `SiteReuse.vue`, `reuse.ts`; `RoadmapPage.vue`
  uses both (the earlier read-only note and the "not computed" placeholder are gone).
- `features/study-area`: `AreaStatistics.vue` and `statistics.ts`, shown under the quality report in the Data tab
  (`AreaPanel.vue`: two lines). The footprint map by provenance or height already existed (fill toggle).
- Locales: `reports`, `roadmap`, `study-area` (`stats.*`), Arabic and English.

## GeoTIFF (A5)

Writer `bns.reporting.geotiff.write_geotiff`, **no new dependency**: a classic little-endian TIFF with one
uncompressed strip, `SampleFormat` IEEE float, 32 bits. Values are the API grid's float32 bytes (`GET
/runs/{id}/grids/{carrier}/{layer}`, `masked` as requested; recorded float64 arrays are cast exactly as the API casts
them); the rows are reordered north-up as GeoTIFF expects, never resampled. Georeferencing: `RasterPixelIsPoint`,
`ModelPixelScale = (cell, cell, 0)`, one `ModelTiepoint` tying raster point `(0, ny − 1)` (the centre of the
south-west cell) to `(x0, y0)` of the grid meta. Projection: user-defined (`ProjectedCSType` and `Projection` 32767),
`CT_TransverseMercator`, `ProjNatOriginLat/Long` = the area centre, scale 1, false easting and northing 0, metres,
`GeographicType` 4326; the parameters come from the meta's `crs.proj` (`TransverseMercator.from_proj` refuses any
other projection). `GDAL_NODATA` = `nan` for masked grids.

Read-back: Pillow (already installed with matplotlib) reads the pixels and tags independently of the writer;
`bns.reporting.geotiff.read_geotiff` reads them back to rows south-to-north; the decoded GeoKeys are compared with the
grid's PROJ string through `pyproj.CRS.equals`. GDAL/rasterio are not installed and were not added.

## Figures (A14)

Backend, matplotlib with `bns.reporting.plotstyle` (one colour per scenario; a second carrier of the same preset
gets another line style), redrawn from the recorded arrays: `map-sinr_db`, `map-rx_power_dbm`,
`map-interference_dbm`, `map-path_gain_db`, `map-rate_bps` (where recorded) and `cdf-sinr_db`, `cdf-rate_bps`. SVG
keeps fonts as text (`svg.fonttype = none`) and fixed hash salt, no date: identical input gives identical bytes;
PNG 300 dpi by default (150–600). Titles carry the classification label. ECharts SVG export was not used: the
backend figures are the same for the report, the CLI and the studio. The PNGs a run saved at run time (150 dpi)
remain downloadable unchanged.

## GlobalBuildingAtlas (CC BY-NC 4.0)

Where per-building GBA values could leak: a run on a GBA variant records its sites' roof (and antenna = roof + mast)
heights in `manifest.json` (sites, stations, the experiment design), `sites.geojson` / `candidates.geojson` and the
station list of `summary.md`; the report embeds `summary.md`; a GBA variant's `buildings.geojson` holds every GBA
height (never part of a run folder or an export); `outputs/datasets/*/gba_buildings.csv` and `gba_evaluation.*`
(the evaluation's `tower_gba_m` is a single building's value).

Rules (`services/exports.py`, `bns.reporting.report.gba_derived`): a run is GBA-derived when its recorded `area`
mentions GBA. Such a run exports only `cells_*.csv`, `*.png`, `summary.json`, `sensitivity.json`,
`backend_agreement.json` and only when they hold no height field; `manifest.json`, `sites.geojson`,
`candidates.geojson`, `summary.md`, `selection_history.csv` and the notes are listed as left out (409 on download,
`EXPORT.json` names them); its station GeoJSON has every height emptied (`redacted`); its report leaves the recorded
notes out and shows the licence notice. The Study Area's external evaluations show aggregate values only
(`tower_gba_m` and the 3D-GloBFP `tower` record are left out and named). The tallest-buildings table of a GBA variant
is shown in the local studio with the licence note and is never exported. No run on this computer is GBA-derived;
the rules are proven on a fixture (below).

## Evidence: `backend/tools/phase4_export_check.py` → `phase4-export-check.json`

A studio on the real root (read only), a temporary artifact store, no legacy import; 47 runs listed (complete runs
including the invalidated ones). Results of the recorded execution:

| Check | Result |
|---|---|
| (a) GeoTIFF | 13 grids (`sinr_db` of every carrier of the demonstration run and of the mixed-network run, including `nr_3500.f3550b100` and the three generation grids): float32 bits identical through Pillow and through `read_geotiff`; tie point = (0, ny − 1, 0, x0, y0, 0); pixel scale = (cell, cell, 0); decoded projection equal to the meta's `crs.proj` (pyproj) and its origin equal to the area centre |
| (b) ZIP and CSV | 47 runs, 540 ZIP entries: names = exportable files + `EXPORT.json`, every file byte-identical, checksums equal; 137 recorded cell CSVs download unchanged; 1,169 statistics values equal `summary.json`; the CSV's first line is the classification |
| (c) GBA | reference: 1,292 GBA heights of 646 buildings held locally; 670 text files (76 MB with the binaries) of every run's ZIP, station GeoJSON, statistics CSV/JSON, Arabic and English reports and GeoTIFF descriptions scanned, 152 PNGs (text chunks only): **0 leaks**, 0 GBA mentions, 0 GBA-derived runs. Positive control: a temporary copy of a v2 run made into an `osm+gba` run with the tower's GBA height (5.43 m) planted: the scan finds it in `manifest.json`, `sites.geojson` and `summary.md` of the run folder, in none of its exports; `manifest.json` download answers 409 |
| (d) report numbers | 47 reports in Arabic and English, 2,518 number cells: every `data-value` equals the `summary.json` value and its printed text is that value formatted |

Scan method (recorded in the JSON): a leak is a GBA building id paired, in the same JSON record (height fields,
antenna heights excepted) or the same text record (a line, table cell, HTML element text or `; ` part; lengths in
m), with a value equal to one of its GBA heights at the written precision and not equal to that building's height in
the run's own dataset variant. A first version scanned whole text lines and flagged "10 m cells" next to a building
whose GBA height is 9.7 m in one report's station list; records were narrowed to the station entry and a regression
test added (`test_the_scan_pairs_heights_with_their_own_record_only`).

## The 5G-site-reuse indicator (P13; `docs/assumptions.md` §14, provisional)

Definition (`bns.app.evidence.SITE_REUSE_DEFINITION`): for a recorded run (not invalidated) in which exactly the same
stations transmit a 5G mid-band carrier (preset `nr_3500`) and a candidate 6G upper-mid-band carrier (preset
`c6g_8000` or `c6g_15000`): the 6G carrier's recorded coverage fraction and 5th-percentile Shannon rate over the
outdoor cells, beside the 5G carrier's recorded values, the coverage change, the mapped rate (NR-based approximation,
labelled), the thresholds and whether the 6G carrier used other antenna settings. Nothing is recomputed; missing
values stay empty; rows are ordered by scientific class, then newest.

Values on this computer (30 rows from 16 runs; the roadmap shows the evidence run when it qualifies, else the first row):

| Run | Class | Sites | Carrier | 5G coverage / p5 | 6G coverage / p5 |
|---|---|---|---|---|---|
| demonstration network (…-standard-1sites-ws-20261127T162816Z) | Simulation Results | 1 | 8 GHz / 400 MHz | 100.0 % / 134.7 Mbit/s | 98.95 % / 435.6 Mbit/s |
| same | Simulation Results | 1 | 15 GHz / 400 MHz | 100.0 % / 134.7 Mbit/s | 97.75 % / 270.5 Mbit/s |
| acceptance variant BS-02 on 3.55 GHz (…-4sites-ws-20261127T205522Z) | Custom Experiment | 3 (BS-02..04) | 8 GHz / 400 MHz | 99.26 % / 47.3 Mbit/s | 99.51 % / 291.6 Mbit/s; other antenna settings on the 6G carrier |
| verification 5G and candidate 6G (…-2sites-ws-20261127T150723Z) | Custom Experiment | 2 | 8 GHz / 100 MHz (custom) | 100.0 % / 97.6 Mbit/s | 100.0 % / 100.1 Mbit/s |

The mixed-generation acceptance experiment (`exp-20261127T200551-acceptance-mixed-generation-netw-43a0`) has no
complete run (its four run folders hold cell CSVs only), so it gives no row; its variant experiment (BS-02 on 3.55
GHz) qualifies for 3.5 + 8 GHz on BS-02..04. Every row is a simulation on estimated or placeholder heights; none is
validated. With no qualifying run the API answers `available: false`, "no run with both carriers on the same sites".

## Parameter sources (P17)

`GET /parameters` reads the configuration files and the registry through `bns.app.sources` (the files are the
source of truth); it also reports the migrated `references` / `parameter_sources` tables (row counts and whether
their links equal the files' links; null when not imported). The Reports screen shows them in its "Parameters and
sources" view; a row opens `SourcePanel`, which the Studio can open for any parameter
(`/api/v1/parameters/radio_system/<name>`). The legacy Radio page's scenario table (noise power over the bandwidth
with the noise figure, peak EIRP = conducted power + 8 dBi traced pattern peak) and rate mappings are in the same
view.

## Tests and results (recorded 2026-11-28)

- `uv run pytest -q -p no:cacheprovider tests/unit/test_geotiff.py test_site_reuse.py test_sources.py
  test_area_statistics.py test_report.py test_export.py test_figures.py test_roadmap_notes.py test_i18n.py`: pass.
- `backend/tests/test_phase4_exports_api.py` (12) and `test_phase4_reports_api.py` (11): pass.
- Frontend unit: `reports-exports.spec.ts` (4), `roadmap-reuse.spec.ts` (4), `study-area-statistics.spec.ts` (2),
  with `i18n.spec.ts`, `reports-outline.spec.ts`, `roadmap-text.spec.ts`: pass.
- Playwright (Chrome) on a temporary root (`backend/tools/serve_phase4_root.py`, port 8641):
  `phase4-reports-exports.spec.ts` (2) and `phase4-roadmap-notes.spec.ts` (2) pass; `screens.spec.ts` for
  `/reports` and `/roadmap` in both languages pass; `phase4-reports-study-area.spec.ts` (read only) passes on a real-root
  server with a temporary data folder (port 8642).
- Full-suite runs and the other engineers' state: see the final report of this work.

## Dependency decision

None added. TIFF writing and reading are ~200 lines of `struct` and numpy (`bns.reporting.geotiff`); the
independent read-back uses Pillow (HPND licence, already installed as a matplotlib dependency) and pyproj (already a
project dependency). tifffile, GDAL and rasterio are not needed.

## Open issues

- The Study Area's tallest-buildings table of a GBA variant shows GBA heights locally (as the legacy page did); it is
  never exported. A stricter policy (hiding them) is a supervisor decision.
- `bns_studio.migration.importer.parse_registry` and `bns.app.sources.registry` parse the same registry; the importer
  could use the core's parser (not changed here: importer owned elsewhere).
- Recorded deviations of the 2026-11-27 mixed-network run contain a mis-encoded degree sign (`Â°`); the report shows
  the recorded text unchanged.
- `ruff check src` reports long lines that predate this work in `report.py` (the CSS and one line of `build_html`).
