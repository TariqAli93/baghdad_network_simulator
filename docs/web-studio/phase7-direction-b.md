# Phase 7 gate A — Direction B "Atlas"

Contract: `phase7-prototypes.md`. Requirements: `deferred-ui-redesign.md` §0, §2, §3. Status: prototype for visual
approval; nothing here is production code yet.

- Studio: `/prototype/b` (address options for links and the review screenshots: `?experiment=<id>`, `?run=<id>`,
  `?stage=area|stations|carriers|simulate|results`, `?select=<station,…>`).
- Design-system overview: `/prototype/b/system`.
- Code: `frontend/src/prototypes/b/**`. Shots: `frontend/tests/prototype/direction-b.shots.ts` →
  `docs/web-studio/phase7/b/` (29 images).
- Data: the studio's own API on a temporary database (the real runs imported read-only), the experiments of
  `outputs/experiments/` copied to a scratch folder. Nothing in the screenshots is mocked, edited or invented; nothing
  was saved or simulated (one shot edits a working copy, then undoes it and deletes its autosaved draft).

## 1. Audit of the current Studio (what Atlas started from)

| Current Studio (Phases 3–6) | Kept in Atlas | Changed, and why |
|---|---|---|
| `WorkspaceLayout`: network panel, map, inspector, results drawer docked with splitters; shell top bar and status bar | the map as the largest area; resizable, collapsible panels with persisted sizes; keyboard resize | the map runs edge to edge and every panel is a floating sheet on it (§2.1); the shell's status bar and screen title are gone from the Studio, so nothing is said twice (issue 11) |
| one toolbar row teleported into the top bar: experiment, tools, carriers 1–5, layer, preview, fit, candidates, 2D/3D, Simulate | every action and its shortcut | split into a command sheet with two rows: experiment + stage rail + job status, then **only the current stage's actions** (issue 3) |
| network panel tabs Network / Carriers / Settings / Display | every function of the tabs (except those listed in §7) | the tabs became the workflow stages Area → Stations → Carriers → Simulate → Results, each with its own sheet |
| inspector panel (end side): station editor with Vuetify outlined fields, bulk editor, building, grid cell, design checks | the store's undoable edits, `actions.stationCarrier`, placement through the core, bulk rules, cell values | a **contextual card beside the selected station**, the few values that matter first, "More" for the full set in compact fields (issue 4); it pins to the edge as a full-height sheet |
| results drawer: a wide metrics table, tabs CDF / generations / auto-plan / profile / log | all computations (copied from `ResultsDrawer.vue`), CDF from the API, classification, deviations, limitations, the stale rule | **key figures first** (coverage with its criterion, SINR p5 / median, Shannon rate p5 / median, 3GPP-mapped p5 with its caveat), then one detail view at a time |
| `MapLegend` at the bottom start, always open | its semantics: layer, unit, range, no-path colour, transparent indoor, clamped, run range | the legend **is** the view control (layer and carrier are chosen on it); it folds to a pill; placed at the free map's corner, above the results sheet, never over a sheet (issue 6) |
| station markers: triangles with monospace labels, wedges above the result at 24 % | wedges from the core's bearings; hypothetical / off states | dots with a halo, labels placed by a collision pass, wedges faint on a result with ink outlines, selection in ink (issue 5) |
| IBM Plex Sans / Arabic, 13 px body, Plex Mono for quantities | tabular figures, LTR runs for quantities | Segoe UI Variable / Segoe UI (Arabic), 14 px body, large tabular key figures, no monospace (issue 14) |
| borders as depth, 4/6 px radii, indigo accent | — | two soft elevation levels, 8–12 px radii, ink as the only interface "colour" (§2.4) |

## 2. Design decisions

The person: a student engineer (and the supervisor reviewing) working through a radio-planning study for hours, in
Arabic, on a 1366–1920 px laptop screen. The task: place stations on a real city, choose carriers, simulate, read
scientific results honestly. The feel: an annotated city **atlas** — a printed map in limestone and ink, the
thematic layers carry the colour, the margins carry the notes.

### 2.1 Composition — canvas

- The map fills the window. Sheets float 12 px off its edges: the command sheet (top), the stage sheet (start edge),
  the results sheet (bottom, between the stage sheet and the end edge), the legend (bottom start corner of the free
  map), the map controls (end edge), the station card (beside the station, or pinned to the end edge).
- Every sheet folds into a pill on the map that names what it holds: "Stations · 4 of 4 on", "Results · Coverage
  100.0 % · SINR p5 −1.7 dB", "SINR dB ▬ 1.8 GHz". The collapsed layout (`ar-light-collapsed.png`) gives the map the
  whole window.
- Sheets resize along one edge (pointer or arrow keys, Shift for larger steps, Enter folds); sizes and states persist
  in this browser (`bns-proto-b.layout.v1`, guarded). The legend and a 232 px results sheet are the defaults below
  1500 × 860.
- The map knows the sheets: fitting the area uses the free part of the map, the scale bar moves above the results
  sheet and past a pinned card, the contextual card never covers the status row.

### 2.2 Workspace — workflow-centric

- Stage rail Area → Stations → Carriers → Simulate → Results in the command sheet. Each step shows its state, derived
  from the studio's own state (`studio/layout.ts`, `stageStates`, pure):
  - Area done: an experiment with a checked dataset and no area errors.
  - Stations done: at least one station on air, no station errors.
  - Carriers done: a selected carrier on which a station transmits, no carrier errors.
  - Simulate: running while a job runs; done when every trace of the design is cached; **stale exactly when
    `design.kind()` says stale** (the production freshness rule: input fingerprints); else not started.
  - Results: done for a current result or a saved run shown; stale with the same rule; else not started.
  - The stage being worked on is the current one (ink pill, `aria-current="step"`); errors show as a count.
- Row 2 of the command sheet holds only the current stage's actions (map tools; building styling and 2D/3D; carrier
  reset; profile, backend, trace count and Simulate; result source, run, colour range). It holds at 1366 × 768
  (`ar-light-1366-overview.png`).
- One status row at the top of the free map says what the map shows (current / stale / not simulated / running /
  saved run, or the approximate preview with "not ray-traced"); the job status lives once, in the command sheet.

### 2.3 Hierarchy — progressive disclosure

- Station card: site (building, roof height, height class), antenna height (with the mast), power (one set or per
  carrier), the carriers it transmits on (scenario colours; struck through when not on), its state and traced k/n.
  "More" opens position, mast, carriers mode (every selected carrier / own carriers; values per carrier with their
  own switches), power, sectors, sector-1 bearing, downtilt, pattern, bearings, origin; the card docks to the edge
  while "More" is open, and floats again on "Fewer".
- Results sheet: the shown carrier's key figures, then one of: every carrier (one table style), CDF, by generation,
  notes (details, other-carrier interference, classification with its recorded label and scope, deviations,
  limitations), run log.
- Lists group what differs: stations by state (on air / switched off), each row with its carriers, power, own-carrier
  tag, hypothetical tag and issue mark; a filter; checkbox, Ctrl and Shift multi-selection in the order shown
  (issue 8).

### 2.4 Typography and colour

- Fonts: `'Segoe UI Variable Text', 'Segoe UI Variable', 'Segoe UI', Tahoma, system-ui, sans-serif`; the Display cut
  for figures and the station title. Segoe UI Variable has no Arabic glyphs, so Arabic falls back glyph by glyph to
  Segoe UI's Arabic (same family design). No font package is added. **On other systems** the stack ends in
  `system-ui`: San Francisco with Geeza Pro on macOS, the desktop sans with Noto (Naskh/Sans) Arabic on Linux; the
  layout does not depend on the metrics of a particular font.
- Scale (px, ≈ 1.2): caption 12, label 13/500, body 14, title 16/600, heading 20/600, figure 22 and 30/600, all
  figures `tabular-nums`; Arabic never tracked, line height 1.5–1.6 (`atlas.css`). The root is 16 px while the
  direction is open, so Tailwind's spacing lands on the 4 px grid.
- Mixed runs (issue 14): every quantity is its own left-to-right run (`<bdi dir="ltr">`, or U+2066…U+2069 inside a
  plain-text pill); the type specimen on the system page shows an Arabic sentence with two isolated quantities.
- Colour: ink on limestone. The interface uses no hue of its own for actions or selection — primary, focus and
  selection are the ink (near-black in light, near-white in dark) — so the scenario colours and the blue result ramp
  are the only strong colour on screen. Semantic colours: success, warning/stale (amber: "not current"), error, info
  (running). Classification has its own five tokens (§4.1).
- No gradients except the legend's ramp, no glass, no blur, no decoration.

### 2.5 Surfaces

Two elevation levels with soft layered shadows: level 1 for sheets on the map, level 2 for what floats above a sheet
or at a selection (station card, menus, dialogs, popovers). Radii: controls 8, cards 10, sheets 12, pills 999. Dark is
a deep-slate variant: the same structure, a lighter level-2 surface and a 1 px light ring instead of a visible
shadow.

### 2.6 Interaction — direct manipulation

- Bearing handle: the selected station's sector-1 bearing is a knob on the map past its wedge; dragging shows the
  live angle and a guide line, release writes `azimuth_deg` to the working copy (one undoable edit; a station with
  its own carriers: the shown carrier's value through `actions.stationCarrier`); the core then gives the wedges. It is
  a `role="slider"`: arrow keys turn it by 1°, Shift by 15°.
- Station drag: "Drag on the map" (or the Move tool) makes the stations draggable; the drop goes through the core's
  placement (roof snapping or refusal), as in production; the approximate preview follows the drag when it is on.
- Contextual card beside the selection, pinnable to the edge; context menu on the map (add, inspect, measure, copy
  coordinates); segmented controls (Windows-like) and 40 × 20 toggles; every map action has a keyboard path
  (coordinates entry, Shift+A, I, the production shortcuts, Alt+1–5 for the stages).

## 3. The sixteen mandatory issues

| # | Issue | In Atlas |
|---|---|---|
| 1 | Result ramp vanishes on light, merges on dark | Ramp unchanged (backend). Around it: the **result plate** — while a result is shown, buildings take a mid tone apart from both ramp ends (light `#aaa59a`, OKLCH L 0.72, between the ramp's 0.905 and 0.338; dark: `#1f252e` with a light 0.61 outline that separates the navy end), and the world outside the receiver box is veiled (light: 14 % ink → L 0.84; dark: 38 % black) so "no path" cells (L 0.93) never pass for plain ground. Measured case for a ramp change in §4.4. |
| 2 | No basemap | The offline PMTiles basemap (Phase 2) drawn from Atlas's palette: limestone ground, white roads, muted water and green. **Street labels are not designed**: they need a local glyph set (§7). |
| 3 | Toolbar density at 1366 × 768 | Two-row command sheet; row 2 holds only the current stage's actions; verified at 1366 × 768. |
| 4 | Heavy outlined fields | `EngField`: label above, value and unit in one LTR run, 34 px, inline validation (local "not a number", backend ranges under the field), disabled with its reason, "different values" for multi-selection. |
| 5 | Markers covered by wedges; many stations | Dots above every wedge with a halo; labels by a collision pass (east, west, north, south, or hidden; the selection always labelled); off = hollow, hypothetical = dashed, selected = ink ring and ink label; wedges faint with ink outlines on a result. Tested with 4–5 stations; the pass is O(n²) per frame (fine for tens of stations; hundreds need a grid index, §7). |
| 6 | Legend covers results | The legend sits at the free map's corner above the results sheet, never over a sheet; folds to a pill (default below 1500 × 860); it is the layer and carrier control. |
| 7 | Different table / tab / section styles | One table style (`.b-table`), one segmented control for every switch of views or values, one section style (`.b-sec`), one state block. Applies to the Studio only (the other screens are gate B). |
| 8 | Sparse network lists, no grouping / filter / multi-select | Grouped by state, filter, checkbox + Ctrl + Shift (range in shown order), selection count and clear, bulk card. |
| 9 | Report preview uses legacy styling | **Out of the Studio's scope** (Reports screen, gate B). The Studio only links the newest run's printable report. |
| 10 | ECharts defaults | `AtlasChart`: axes, grid, tooltip, legend, crosshair, text in the UI font from the tokens; F axis at the plot's edge; series colours stay the backend's. |
| 11 | Status bar and top bar repeat | One place each: experiment and job status in the command sheet; what the map shows in the status row; run, classification and source in the results sheet header; coordinates as a readout at the map. |
| 12 | Study-area drawing needs a pointer | **Out of the Studio's scope** (Study Area screen). In the Studio every pointer action has a keyboard or numeric path (station by coordinates, position fields, bearing handle by keys, I / Shift+A at the map centre). |
| 13 | Classification badges matched from text | `ClassBadge` maps the **exact** result codes of `bns.analysis.classification` (`Validated Research Results`, `Research Baseline · Validation Pending`, `Sensitivity Analysis`, `Custom Experiment`, `Simulation Results`, `Preliminary Simulation`; anything else shown as recorded), each with its own token and glyph, text-on-tint ≥ 5.28:1 in both themes. |
| 14 | Arabic typography | Segoe UI Arabic at 14 px, no tracking, 1.5–1.6 line height, isolated quantities everywhere Atlas renders them; production strings that embed quantities in Arabic sentences are re-rendered with isolates (gas loss, CDF notes, run times). Remaining: backend texts with identifiers (§6). |
| 15 | Plain, inconsistent empty / loading / error states | `StateBlock` (loading, empty, error, stale, blocked) says what is missing and the next step (`ar-light-empty.png`: no station → "Add station"). |
| 16 | Holistic colour review | New palettes for both themes; every text token on every surface measured (§4.1), non-text pairs ≥ 3:1, badge tints measured. |

## 4. Tokens (`frontend/src/prototypes/b/tokens.ts`)

Every production colour name (`Palette`) plus Atlas's own: `map-building-plate`, `map-building-plate-line`,
`map-halo`, `selected-bg`, `field-border`. Ratios: WCAG 2, computed from the token values (the system page shows the
same table, computed in the browser).

### 4.1 Text contrast

Light:

| text token | value | surface | surface-bright | surface-variant | surface-sunken | selected-bg | map-background |
|---|---|---:|---:|---:|---:|---:|---:|
| ink | `#1a1e23` | 16.75 | 16.75 | 15.36 | 14.69 | 14.02 | 13.31 |
| ink-2 | `#4a515b` | 8.02 | 8.02 | 7.35 | 7.03 | 6.71 | 6.37 |
| ink-3 | `#5f6670` | 5.80 | 5.80 | 5.32 | 5.09 | 4.86 | 4.61 |
| success | `#1b6a42` | 6.59 | 6.59 | 6.04 | 5.78 | 5.52 | 5.24 |
| warning / stale | `#875200` | 6.49 | 6.49 | 5.95 | 5.69 | 5.43 | 5.16 |
| error | `#b3302c` | 6.22 | 6.22 | 5.71 | 5.45 | 5.21 | 4.94 |
| info | `#275e9c` | 6.63 | 6.63 | 6.08 | 5.81 | 5.55 | 5.27 |
| class-preliminary | `#5c636d` | 6.07 | 6.07 | 5.57 | 5.32 | 5.08 | 4.82 |
| class-custom | `#6a42b6` | 6.85 | 6.85 | 6.28 | 6.00 | 5.73 | 5.44 |
| class-sensitivity | `#9a3466` | 6.87 | 6.87 | 6.30 | 6.02 | 5.75 | 5.46 |
| class-baseline | `#0b6a70` | 6.34 | 6.34 | 5.82 | 5.56 | 5.31 | 5.04 |
| class-validated | `#1b6a42` | 6.59 | 6.59 | 6.04 | 5.78 | 5.52 | 5.24 |

Dark:

| text token | value | surface | surface-bright | surface-variant | surface-sunken | selected-bg | map-background |
|---|---|---:|---:|---:|---:|---:|---:|
| ink | `#e6e9ee` | 14.36 | 13.16 | 13.47 | 15.18 | 11.55 | 15.18 |
| ink-2 | `#adb5c0` | 8.44 | 7.74 | 7.92 | 8.92 | 6.79 | 8.92 |
| ink-3 | `#8e97a3` | 5.91 | 5.42 | 5.55 | 6.25 | 4.76 | 6.25 |
| success | `#5cc08d` | 7.81 | 7.15 | 7.32 | 8.25 | 6.28 | 8.25 |
| warning / stale | `#dfa448` | 7.94 | 7.27 | 7.45 | 8.39 | 6.39 | 8.39 |
| error | `#ef7a72` | 6.41 | 5.87 | 6.01 | 6.77 | 5.15 | 6.77 |
| info | `#7db0ef` | 7.76 | 7.11 | 7.28 | 8.20 | 6.24 | 8.20 |
| class-preliminary | `#a0a8b3` | 7.28 | 6.67 | 6.83 | 7.69 | 5.85 | 7.69 |
| class-custom | `#b597f4` | 7.24 | 6.63 | 6.79 | 7.65 | 5.82 | 7.65 |
| class-sensitivity | `#ee8dbb` | 7.63 | 6.99 | 7.15 | 8.06 | 6.13 | 8.06 |
| class-baseline | `#58c3cb` | 8.39 | 7.69 | 7.87 | 8.87 | 6.75 | 8.87 |
| class-validated | `#5cc08d` | 7.81 | 7.15 | 7.32 | 8.25 | 6.28 | 8.25 |

Lowest text pair: ink-3 on map-background (light) 4.61. Rendered pairs with tints (badge text on its 10 % tint over the
sheet): light 5.28–5.90, dark 6.17–7.00. Button text: on-primary / primary 16.75 (light), 15.06 (dark). Issue count:
surface on error 6.22 / 6.41.

### 4.2 Non-text (3:1)

| pair | light | dark |
|---|---:|---:|
| field-border / surface-sunken (input boundary) | 3.29 | 3.53 |
| field-border / surface | 3.75 | 3.34 |
| focus ring / surface | 16.75 | 14.36 |
| ink / map-halo (station label) | 16.75 | 15.06 |

### 4.3 Type, space, radius, elevation

`atlasType`, `atlasSpace` (4, 8, 12, 16, 20, 24, 32), `atlasRadius` (control 8, card 10, sheet 12, chip 999),
`atlasElevation` (two levels per theme), `atlasSheets` (gap 12, command 52 + 44, stage 320–520, results 200–620,
card 340). The CSS side is `atlas.css` (classes `b-btn`, `b-icon`, `b-tool`, `b-select`, `b-search`, `b-pop`,
`b-dialog`, `b-sec`, `b-note`, `b-callout`, `b-tag`, `b-chip`, `b-rows`, `b-facts`, `b-table`, map marks), active only
under `html.b-atlas`.

### 4.4 The case for a ramp change (written, not implemented)

Measured on the backend's `/presentation` (OKLCH L): sequential ramp low end `#cde2fb` 0.905, high end `#0d366b`
0.338; "no path" `#e9e8e3` 0.930. A "very low SINR" cell and a "no propagation path" cell differ by ΔL 0.025 and a
chroma of 0.041 against 0.007: on any map ground they are nearly the same colour, which is a scientific-reading risk,
not a styling one. Atlas's plate and veil keep both apart from the ground and the buildings, but not from each other.
Proposal for the owner and supervisor: either (a) start the display ramp at sample ≈ 32 (L 0.835), keeping the
256-sample semantics for reports, or (b) draw "no path" as a hatched neutral (e.g. 45° 2 px lines over the ground),
which also survives print and colour-vision deficiency. Either changes `bns.reporting.plotstyle` and every figure, so
it is a decision, not a direction's choice.

## 5. Screenshots (`docs/web-studio/phase7/b/`, 1920 × 1080 unless stated)

| State | Files |
|---|---|
| Studio overview (network, result layer, legend, results) | `ar-light-overview`, `ar-dark-overview`, `en-light-overview`, `en-dark-overview` |
| Selected-station inspector | `ar-light-inspector` (key values, card beside the station), `ar-dark-inspector`, `en-light-inspector` (More: docked) |
| Mixed-generation network | `ar-light-mixed-generation`, `ar-dark-mixed-generation`, `en-dark-mixed-generation` (BS-04 on four carriers with its own powers, the others on one; 3.5 GHz shown; by-generation figures) |
| Expanded carrier properties | `ar-light-carrier`, `ar-dark-carrier`, `en-light-carrier` (the custom 3.55 GHz carrier of the variant experiment, shown on the map) |
| Scientific results | `ar-light-results` (saved run, CDF), `ar-dark-results` (design, notes: details, classification, deviations, limitations), `en-light-results` (saved run, every carrier), extra `en-light-results-cdf` |
| Panels expanded / collapsed | `ar-light-expanded` (stage sheet, results, legend, pinned card), `ar-light-collapsed`, `ar-dark-collapsed` (pills only) |
| Design-system overview | `ar-light-system`, `ar-dark-system`, `en-light-system` (full page height) |
| Density 1366 × 768 | `ar-light-1366-overview`, `en-dark-1366-inspector` |
| Extra states | `ar-light-preview` (approximate preview, not ray-traced), `en-light-stale` (one edit: stale rail steps, dimmed map and figures), `ar-light-empty` (experiment without stations), `en-light-conflict` (save answered 409: the conflict dialog) |

## 6. Reuse, and what shared logic would need (for the lead)

Reused unchanged: `features/studio` store, data, design (result freshness), lifecycle, actions, placement, issues,
`CellValue`; `features/map` raster, colorize, basemap, geo; `features/preview` (usePreview); the generated API client;
`@/api/events`; `composables/shortcuts`. Copied and restyled inside `prototypes/b/`: the map (`AtlasMap.vue` from
`StudioMap.vue`), the chart (`AtlasChart.vue` from `Chart.vue`), the results computations (`ResultsSheet.vue` from
`ResultsDrawer.vue`), the station editor and bulk editor logic (`StationCard.vue`, `BulkCard.vue`), the carriers panel
logic (`CarriersSheet.vue`), the simulate flow (`SimulateSheet.vue` from `SimulateDialog.vue`). No production file was
edited.

Requests if Atlas is chosen (none is needed for the prototype):

1. `stageStates` (pure) belongs with `features/studio/design.ts`, with a unit test; the prototype could not add one
   (`tests/unit` is not this workstream's).
2. The map's label collision pass, `project()`, the result plate, the veil and the sheet insets go into
   `StudioMap.vue` at gate B (they are display-only).
3. Production strings that put a quantity inside an Arabic sentence (`studio.carriers.p676`, the CDF notes,
   `studio.result.fromRun` with a run id, …) need `<i18n-t>` with `<bdi>` slots or an isolate helper in the frontend
   (the backend has `i18n.isolate_quantities`). Backend limitation and deviation texts that contain identifiers
   (`synthetic_urban_low`, file paths) render in a mixed order in Arabic (`ar-dark-results.png`): they need first-strong
   isolates around identifiers in `bns.i18n`.
4. EIRP per station is not shown: the API gives none (the baseline peak EIRP of a preset does not apply to a station
   with its own power), and the interface must not derive one. If the card should show it, the backend has to provide
   it per station and carrier.
5. The run list (`GET /runs`) has no classification; the Results stage's run list therefore shows time, profile and
   backend only. Adding the classification result to the list would let the list show it without one request per run.

## 7. Not yet designed (or out of the prototype)

- Kept from production but not redesigned: line-of-sight profile, automatic planning, distribution, station import,
  "open a saved run as an experiment", experiment templates and New / Rename / Duplicate / Delete dialogs (Save as is
  designed), the first-run offer, the building inspector (a click outlines the building; no
  building card yet), the run log's attempt table beyond its basic style.
- Street and place labels on the basemap: need a local glyph set (PBF glyphs; Segoe cannot be redistributed, so an
  open font such as Noto Sans/Noto Sans Arabic would be bundled) — a dependency decision for the lead.
- Many stations: labels and collision tested with 4–5 stations; for hundreds the pass needs a spatial grid and
  clustering at low zoom.
- 3D view: works (production behaviour) but its styling (extrusion tones on the plate) was not reviewed.
- Touch and small windows below 1366 × 768: not designed.
- The other six screens: gate B.

## 8. Bundle size (`vite build`, 2026-11-29; gzip -9)

Direction B loads only on `/prototype/b` (lazy chunks; `PrototypeRoot` imports `AtlasStudio` and `AtlasSystem`
lazily):

| chunk | raw | gzip |
|---|---:|---:|
| `PrototypeRoot` (B: root, tokens, texts in both languages) JS | 22 959 B | 9 011 B |
| `PrototypeRoot` CSS (`atlas.css`) | 15 908 B | 3 081 B |
| `AtlasStudio` JS | 145 479 B | 40 610 B |
| `AtlasStudio` CSS | 36 420 B | 5 873 B |
| `AtlasSystem` JS | 19 591 B | 6 176 B |
| `AtlasSystem` CSS | 7 648 B | 1 678 B |
| shared B chunk (`KeyFigure`: field, segmented, badge, chart, states, toggle) JS | 12 120 B | 4 934 B |
| shared B chunk CSS | 8 506 B | 1 977 B |
| **total of Direction B's own chunks** | **268 631 B** | **73 340 B** |

The studio route also loads the production modules it reuses (`store`, `data`, `design`, `placement`, `actions`,
`raster`, `preview`, MapLibre, ECharts), which the production Studio loads as well.

### Production chunks

Method: two builds of the same working tree one after the other, one with `src/prototypes/b/` as this direction, one
with the gate-A placeholder of `HEAD` (Direction A and the other workstreams' files identical in both); file names carry
content hashes, so equal names mean equal bytes.

Found while measuring, and fixed:

- Tailwind generates its utilities from every source file into the eager `index.css`: one utility only Atlas used
  (`tw:m-4`) added a rule to the production stylesheet. Replaced by a class of the direction's own stylesheet.
- The shared `vue` vendor chunk exports exactly the Vue functions the application uses. Atlas added exports through
  `useId`, a detached `effectScope`, `v-model` on native text inputs (`vModelText`) and two small static template
  trees the compiler turned into `createStaticVNode`; through the new hash every chunk importing `vue` was renamed,
  `vuetify` included. All were replaced (a module counter for field ids, a component-scoped watch for the layout,
  `:value` + `@input`, a reactive attribute on the two static trees).

Result of the final comparison:

| | with the placeholder | with Atlas | |
|---|---:|---:|---|
| eager files (`index.html` preloads) | 7 files, 1 410 785 B raw / 373 308 B gzip | 7 files, 1 411 266 B raw / 373 545 B gzip | `vue`, `vuetify` (JS and CSS), `format`, `rolldown-runtime`, `index.css` **byte-identical**; `index.js` +481 B raw / +237 B gzip |
| vendor chunks (`maplibre`, `echarts`, `vue`, `vuetify`, `terra-draw`) | | | byte-identical |
| `StudioPage` | 108 834 B / 27 554 B | 109 121 B / 27 657 B | same modules; +287 B of import statements |

What still differs is inherent to a lazy route that reuses production modules (Direction A causes the same): the
router's dependency map in `index.js` lists the new chunks and the renamed shared chunks; the bundler moves modules
used by both `StudioPage` and `AtlasStudio` (`store`, `data`, `placement`, `actions`, `raster`, `plain`,
`useQueries`, a few Lucide icons) into shared chunks, so every screen chunk that imports one of them gets a new name.
No production module's code changes, and the production screens load no Atlas code.

## 9. Checks (2026-11-29, after the lead restored `node_modules` at 15:46)

| check | result |
|---|---|
| `pnpm typecheck` | exit 0 |
| `pnpm lint` | exit 0, no warnings (after `eslint --fix` of two attribute-order warnings in `StationsSheet.vue`) |
| `pnpm test` | 37 files, 217 tests passed; exit 1 because of one unhandled rejection in `features/studio/lifecycle.ts:309` (`… .catch` on `undefined`) raised while `tests/unit/studio-review.spec.ts` runs — production code that the functional-completion workstream is editing (uncommitted `lifecycle.ts`), not this direction's. `tests/unit/prototype-kit.spec.ts` (both directions' texts in both languages): 4 passed |
| `vite build --outDir <scratch>` | built; chunk comparison above |
| `playwright test -c tests/prototype/playwright.proto.config.ts direction-b` | 28 passed, against the temporary backend serving the scratch build |

## Fixes after the lead's review (2026-11-29)

- **Stage toolbar clipped in Arabic.** In RTL the second toolbar row cut its first item (Select) at the inline-start
  edge (`ar-light-overview.png`, x ≈ 1830–1848); English was correct. Fixed in `studio/StageToolbar.vue`; every shot
  retaken afterwards (Select fully visible in the Arabic overview).
- **51 colour declarations the browser dropped.** `rgb(var(--v-theme-x) / a)` is invalid with Vuetify 4's comma
  triplets (`rgb(21, 101, 192 / 0.06)`), so hover, selection, issue, warning and custom-class tints did not render
  (the same defect as the production audit's F21). All replaced with `rgba(var(--v-theme-x), a)`;
  `grep -rnE 'rgb\(var\(--[a-z0-9-]+\) */' src/prototypes/b` returns nothing. The shots were retaken after the
  change (15:56–16:00), so they show the tints.

Checked by the lead after both fixes: `pnpm typecheck`, `pnpm lint` (no warning), `pnpm test` 217 passed (exit 0),
`vite build` into a scratch folder ok.

## 10. Addendum: independent review (2026-11-29, evening)

All fixes are in `frontend/src/prototypes/b/` and `tests/prototype/direction-b.shots.ts`; no production file changed.
Every studio shot now asserts the mark positions and the toolbar before it is taken; all 29 images were retaken and
looked at again.

**Stage toolbar in Arabic (lead's finding).** Measured in the browser for every stage, in Arabic and English, at
1920 × 1080 and 1366 × 768: the row never overflowed (`scrollWidth` = `clientWidth`, no scroll offset). The cut
Select chip in the earlier `ar-light-overview.png` was a half-painted first capture of a cold browser (the command
sheet's surface ended mid-chip, every text sat where it does in the other shots). Two changes anyway:
- the row can no longer hide anything: `overflow-x: auto` (thin scrollbar only when it overflows, items never
  shrink), so in a narrower window or with longer texts every action stays reachable and keyboard focus scrolls it in;
- the shots wait for fonts and two frames, discard one capture, and assert that every toolbar item lies inside the
  row with no scroll offset; a separate test walks all five stages at 1366 × 768 in both languages.

**Colours dropped by the browser (51 declarations).** `rgb(var(--v-theme-x) / a)` is invalid with Vuetify 4's comma
triplets; all are `rgba(var(--v-theme-x), a)` now. The tints that render since then, with the text drawn on them
(WCAG 2, tint composited over the sheet):

| pair | light | dark |
|---|---:|---:|
| ink-2 on hover (ink 6 %) | 7.15 | 7.34 |
| warning tag on warning 8 % | 5.77 | 6.97 |
| custom tag on class-custom 8 % | 6.08 | 6.37 |
| instant tag on success 8 % | 5.86 | 6.85 |
| custom / warning callouts on 7 % | 6.18 / 5.87 | 6.47 / 7.07 |
| ink on the pressed preview tool (warning 14 %) | 13.63 | 11.25 |
| ink on the approximate-preview note (warning 8 %) | 14.88 | 12.61 |
| job state: info on info 6 % | 6.06 | 7.04 |
| danger button hover: error on error 8 % | 5.48 | 5.74 |
| classification badges on their 10 % tint | 5.28–5.90 | 6.17–7.00 |
| stale glyph (non-text) on stale 12 % | 5.43 | 6.42 |

The design-system page no longer lists "border-strong / surface" as a 3:1 pair: it bounds disabled fields only, which
WCAG 1.4.11 exempts.

**M1, station marks and the bearing handle off their points.** Cause: `position: relative` on `.b-stn` and
`.b-handle` in `atlas.css` (unlayered) beat MapLibre's `position: absolute` for markers (vendor layer), so the marks
stacked in normal flow, 16 px lower per marker. Fix: the marks never set `position` (an absolute marker is already the
containing block of its dot and label); the static specimens on the design-system page get their own positioning
context. Test (written first, failed with "S2 drawn 16.0 px from its point"): `marksOnTheirPoints()` compares each
marker's drawn centre with the map container's origin plus MapLibre's `translate()`; every studio shot asserts
≤ 1 px for every station and the handle.

**M2, save conflicts dropped silently.** `studio/ConflictDialog.vue`: the production dialog's choices on the same
lifecycle state (`life.conflict`, `reloadTheirs()`, `keepMine()` after a confirmation), in Atlas's surfaces, with the
backend's difference as a table. Mounted in the studio. Test (written first, failed): edit a station, save the same
experiment from "another tab" (PUT, 200), press Ctrl+S → the dialog opens with both choices (`en-light-conflict.png`),
"Reload their version" closes it and leaves a clean copy. It writes only to this temporary server's scratch
experiments. §7 corrected: the dialog is designed.

**Focus order.** The command sheet (experiment, stage rail, stage actions) is now first in the document, the map and
its marks after it; a test checks that the first Tab reaches the experiment switcher and the stage rail before any
station mark.

**Bundle and production chunks, measured again** (paired builds against the gate-A placeholder of `93a83e5`; a first
pair differed by other workstreams' concurrent edits, so the base was built again right after the Atlas build):
Direction B's own chunks 272 768 B raw / 74 600 B gzip (`AtlasStudio` JS 148 560 / 41 493, CSS 37 042 / 6 014;
`AtlasSystem` 19 544 / 6 170, CSS 7 648 / 1 676; shared `KeyFigure` 12 120 / 4 933, CSS 8 506 / 1 978; `PrototypeRoot`
23 476 / 9 255, CSS 15 872 / 3 081). Eager files: `vue`, `vuetify` (JS and CSS), `format`, `rolldown-runtime` and
`index.css` byte-identical; `index.js` +481 B raw / +222 B gzip (the router's dependency map); `index.html` identical
apart from that file's name. Vendor chunks (`maplibre`, `echarts`, `vue`, `vuetify`, `terra-draw`) identical;
`StudioPage` +292 B raw / +136 B gzip of import statements (modules it shares with `AtlasStudio` now come from shared
chunks).

**Checks after these fixes:** `pnpm typecheck` exit 0; `pnpm lint` exit 0 with no warning; shot suite 32 passed
(29 shots, the two toolbar walks, the focus-order test). `pnpm test`: 215 passed, 2 failed, exit 1. Both failures are
in `tests/unit/functional-completion.spec.ts` (archive answers), which the functional-completion workstream is editing
right now together with `features/data/archive.ts` (uncommitted); a rerun of that file alone gave 1 failed, 25 passed.
No test of this direction fails.

