# Phase 7 gate A — Direction A, "Instrument"

Contract: `phase7-prototypes.md` (Direction A column). Requirements: `deferred-ui-redesign.md` §0, §2 and the sixteen
issues of §3. This record is the direction engineer's; the lead decides at the gate.

- Studio: `/prototype/a` · design-system overview: `/prototype/a/system`
- Code: `frontend/src/prototypes/a/**` (no production file changed) · shots: `frontend/tests/prototype/direction-a.shots.ts`
  → `docs/web-studio/phase7/a/` (24 PNG, native resolution, real data of this computer, 2026-11-29)
- Review deep links (applied once the experiment has loaded, then removed from the address):
  `?experiment=<id>&run=<id>&select=<id,id>&carrier=<id>&inspect=<carrier id>&layer=<layer>&tab=<summary|cdf|…>`

## 1. Audit of the Studio this direction started from

What the production Studio (`features/studio/*`, `features/map/*`, Phase 6) does well and is **kept unchanged** in
behaviour: every science path (the store's undoable working copy, `design.ts` validation / trace status / evaluation
with debounce and superseded answers, `lifecycle.ts` save with 409 conflicts and drafts, `actions.ts` core-computed
edits, `placement.ts` roof snapping, the approximate preview, the grid/raster worker, the event-driven job list), the
keyboard map, the docked `WorkspaceLayout` idea and the reading-direction-aware splitters. The prototype reuses these
modules as they are and calls the API exactly as production does; production components that hold flows rather than
look (SimulateDialog, ConflictDialog, NameDialog, StationSources, AutoPlan, LosProfile, FirstRunOffer, SourcePanel,
CellValue) are embedded unchanged.

What the audit found and this direction **changes**, and why:

| Found in the production Studio | Change in Direction A | Why |
|---|---|---|
| One undivided top row: experiment, tools, carriers, layer, preview, roofs, 2D/3D, Simulate (overflows at 1366, issue 3) | A command strip of five engraved groups with container-query priorities and an overflow menu | Groups make the row scannable; priorities keep it on one line at 1366 × 768 (shot `ar-light-1366-overview`) |
| Map overlays: result state, run banner, classification, draft, plan legend, hints, legend all float over the map | Docked rails: a caption rail above the map (what the raster is, map controls) and a scale rail below it (legend); notices in one row under the strip; hints in the status line | "Never over the map" (contract); the legend can no longer cover results (issue 6) |
| Network panel in tabs (network / carriers / settings / display); sparse list (issue 8) | One scrolling pane: a filterable, groupable station table with multi-selection and a per-station carrier matrix, the carriers, the layers, the station sources | Everything of the network visible at once (tool-centric); mixed-generation networks readable at a glance |
| Inspector: Vuetify outlined fields with floating labels, large switches (issue 4); bulk editor a different form | One property-sheet system for station, several stations (mixed values), carrier, building, cell and — with nothing selected — the experiment itself | The same eye path for every object; experiment settings found where every other parameter is |
| Carrier properties only as a list item with an inline form | A carrier property sheet: identity, spectrum, gas attenuation, standing, every station's stored values on it, the result on it | "Expanded carrier properties" as a first-class object |
| Results drawer: tabs, a table, notes below; classification matched by substring | Summary = table + classification dimensions + deviations + limitations side by side; when the bay is tall, the SINR and rate CDFs below the table; badges by exact result code with a glyph per class (issue 13) | Figures never apart from their scientific standing |
| Status bar repeats run id and engine, prototype marker (issue 11) | Status line: session facts once (server, engine, dataset, cursor, zoom, measure, selection, tool hint, one prototype marker); run ids only in the caption rail and the results bay | One home per fact |
| `rgb(var(--v-theme-x) / a)` in scoped styles | `color-mix(in srgb, rgb(var(--v-theme-x)) a%, transparent)` | The Vuetify 4 theme variables are comma triplets; `rgb(r,g,b / a)` is invalid CSS and renders nothing (measured: computed `rgba(0,0,0,0)`). See §8 |

## 2. Design decisions

**Who and what.** An RF engineer or the supervising student on a 16 GB laptop or a 1080p desk display, in long
sessions: placing rooftop stations in Baghdad, editing per-carrier antenna values, reading SINR maps, CDFs and the
classification of every figure. Feel: a calibrated measurement instrument — graphite front panel, engraved legends,
monospaced readouts, one signal colour. Calm and exact, not "old engineering software": no bevels, no gradients, no
grey-on-grey.

**Signature.** (1) *Engraved legends*: small captions above every group (command strip, sheet sections, rails, the
legend). (2) *Readouts*: every quantity in IBM Plex Mono with tabular figures and a quieter unit, one LTR run in both
languages. (3) *Survey marks*: stations are a ring with a centre dot on a halo (rooftop), a diamond (hypothetical),
dashed and hollow (off or not on the shown carrier) — the same mark in the station table, the carrier sheet, the
system page and on the map. (4) *Docked rails*: the map's caption and scale live on its edges.

| Dimension | Decision |
|---|---|
| Composition | Docked: map centre; network (start edge), inspector (end edge), results bay (below the map); 1 px splitters with a 7 px grab area, pointer and keyboard (arrows, Shift = 48 px, Enter / double click folds); folded panes become 26 px labelled strips with live summaries (station count; the selection; classification + coverage / SINR / rate of the shown carrier). Sizes and folds persist in the studio's `ui` store under the screen key `proto-a` |
| Workspace | Tool-centric: Experiment · Tools · Carriers · View · Run, then palette, language, theme. Below 1500 px of strip: 2D/3D, sectors, fit and the palette's word leave (overflow menu); below 1440 px: preview and rule roofs leave, the job readout and palette shrink to icons; below 1240 px: the experiment name narrows and the saved state shows as its dot |
| Hierarchy | Property sheets: label (start, 44 %) → value (end, 56 %), groups with engraved headers and counts, all expanded by default (a per-viewer fold memory in `localStorage`). Multi-selection uses the same sheet; a value the stations differ in reads *mixed* and a value typed applies to all |
| Type | IBM Plex Sans / Plex Sans Arabic, 12 px body (13 px Arabic, line height 1.6), legend 10.5 / 11 px, title 13 / 14 px, readout 16 px; Plex Mono 400 + 500 (the 500 face is loaded with this chunk only) |
| Surfaces | Flat, hairlines, radius 2 (controls) / 3 (panels) / 4 (max), no shadows; menus and dialogs one surface step up with a strong hairline. Dark designed first (graphite, hue ≈ 255, near-zero chroma); light is the paper variant (warm drafting-paper neutral) |
| Accent | Trace cyan (`#55c4e4` dark / `#0b6a8a` light) for selection, focus, the active tool and the one primary action (Simulate). Info shares it (running state) |
| Interaction | Keyboard-first: Ctrl+K palette (the page's commands through the production registry `provideCommands`), every production shortcut, Ctrl+A, arrow keys in the station table, Enter / Esc / ↑↓ (Shift ×10) in fields; inline editing in the sheet (commit on Enter or blur: one undo step per value); multi-select (click, Shift range, Ctrl toggle, select-all box); context menus on stations (table row and map mark: right click or the keyboard's context-menu key; a focused mark also takes Shift+F10) and on the map |

**The compact engineering field (issue 4).** A 22 px inset well (the `field` token, darker than the panel), a 1 px
hairline box with a 3:1 `field-line` rule underneath (the identifying edge, WCAG 1.4.11), value in Plex Mono aligned to
its unit, the unit as a suffix, no floating label. The well is an LTR island in Arabic too, so "−10 dB" always reads as
one run. States: hover, focus (accent box), refused (red rule + the backend's message under the row), locally refused
("not a number: nothing changed"), mixed (placeholder), disabled (dashed, with its reason under the field), read-only
(a plain readout). Toggles are native checkboxes with `role="switch"`; a mixed toggle shows a dash.

**Map (issue 5).** Labels are placed per frame (`map/labels.ts`): candidates are the middles of the angular gaps
between a station's sector bearings (largest first), then compass points away from the wedges; a candidate that would
cover another label or mark is refused and one that covers wedges is penalised; a label that fits nowhere is hidden
(the mark keeps its name as accessible name and tooltip, and shows it on hover and focus). Selected stations' labels are
never hidden (primary filled with the accent, others outlined). Wedges get a halo under their edge so they stay legible
over a raster of their own hue, and each sector shows its bearing axis as a dashed hairline.

## 3. The sixteen issues (§3 of `deferred-ui-redesign.md`)

| # | Issue | Direction A |
|---|---|---|
| 1 | Ramp ends vanish on the light / dark map | Ramp unchanged (the backend's). Mitigated with the map ground (warm paper / graphite), the receiver-area frame, building outlines over the raster and opacity. The case for a ramp change is in §5 with measurements; not implemented |
| 2 | No basemap, no labels | The offline PMTiles basemap is drawn from this direction's map tokens (`basemapLayers(palette)`). **Street and place labels are not designed**: MapLibre needs glyph files, which are not in the repository (an offline asset decision for the lead) |
| 3 | Toolbar density at 1366 × 768 | Command strip with groups, priorities and overflow (§2); verified in `ar-light-1366-overview` and `en-dark-1366-inspector` |
| 4 | Heavy outlined fields and switches | Compact engineering field and property-sheet rows (§2); every sheet uses them |
| 5 | Markers covered by wedges; many stations | Survey marks on halos, collision-aware label placement, wedge halos, selected / off / hypothetical states (§2) |
| 6 | Legend covers results | Legend docked as the scale rail under the map; key texts give way to swatches on a narrow map |
| 7 | Inconsistent tables, tabs, sections | One table style (`.tbl`), one tab style, one section system (`SheetSection`) across network, inspector, results and log within the Studio. Other screens: not in scope at gate A |
| 8 | Sparse network lists, no grouping / filter / multi-select | Filter by id, filters (all / on / off / own carriers / with issues), grouping (mount, carrier mode), select-all, Shift/Ctrl selection, arrow keys, carrier matrix per row, issue counts |
| 9 | Report preview in legacy style | Out of the Studio's scope (Reports screen). The Studio's report link is in the experiment menu |
| 10 | Charts partly themed | `results/ChartA.vue`: hairline axes, Plex Mono ticks, recessive solid grid, flat tooltip with mono values, dashed axis pointer, no animation; legend in HTML with text tokens (dataviz rule: text never wears the series colour); custom carriers dashed (they share their preset's colour) |
| 11 | Status / top bar repetition | Each fact has one home (§1 table) |
| 12 | Study-area drawing needs pointer | Out of the Studio's scope (Study Area screen). Within the Studio every pointer action has a keyboard route: add / move by coordinates, Shift+A / I at the map centre, context menu by keyboard |
| 13 | Badges matched from text | `ui/ClassBadge.vue` matches the exact result codes of `bns.analysis.classification` (`Preliminary Simulation`, `Custom Experiment`, `Sensitivity Analysis`, `Research Baseline · Validation Pending`, `Validated Research Results`, `Simulation Results`), a glyph per class, an unknown code shown as recorded. Badge text measured as rendered on its own 8 % tint: ≥ 6.18:1 (light) and ≥ 6.68:1 (dark) on the pages shot; ≥ 5.27:1 over every surface by computation (addendum) |
| 14 | Arabic typography not reviewed | Plex Sans Arabic one step up, line height 1.6, never tracked or upper-cased (the English legends are), mixed runs isolated (`<bdi>`, first-strong isolates in palette labels), quantities LTR, labels clamp to two lines instead of truncating. Specimens on the system page |
| 15 | Plain, inconsistent empty / loading / error states | One pattern: a hairline card with title, cause and the next step (no experiment, loading with a sweep bar, server unreachable with Retry), rail chips for grid / building failures, empty network table with how to add a station, sheet notes for every disabled control |
| 16 | Holistic colour review | Two complete palettes designed as systems (§4), every text token ≥ 4.5:1 on every surface, field rule and focus ≥ 3:1, colour reserved for data and state |

## 4. Tokens and measured contrast (WCAG 2, computed from the token values)

Every production token name is defined, plus `field`, `field-line`, `map-halo`. Text tokens against every surface:

#### Dark (designed first)

| token | hex | background | surface | surface-bright | surface-variant | surface-sunken |
|---|---|---:|---:|---:|---:|---:|
| ink | `#e7eaee` | 16.23 | 15.43 | 14.32 | 14.77 | 16.02 |
| ink-2 | `#aab2bd` | 9.15 | 8.70 | 8.07 | 8.33 | 9.03 |
| ink-3 | `#8a93a2` | 6.32 | 6.01 | 5.58 | 5.75 | 6.24 |
| primary | `#55c4e4` | 9.70 | 9.23 | 8.56 | 8.83 | 9.57 |
| success | `#57c08e` | 8.71 | 8.28 | 7.68 | 7.92 | 8.59 |
| warning / stale | `#e2aa4c` | 9.41 | 8.95 | 8.30 | 8.56 | 9.28 |
| error | `#f27c73` | 7.37 | 7.01 | 6.51 | 6.71 | 7.28 |
| class-preliminary | `#9da5b1` | 7.88 | 7.49 | 6.95 | 7.17 | 7.78 |
| class-custom | `#bb98f3` | 8.30 | 7.89 | 7.32 | 7.55 | 8.19 |
| class-sensitivity | `#8eaefc` | 8.96 | 8.52 | 7.91 | 8.16 | 8.84 |
| class-baseline | `#4cc7b4` | 9.45 | 8.99 | 8.34 | 8.60 | 9.33 |
| class-validated | `#57c08e` | 8.71 | 8.28 | 7.68 | 7.92 | 8.59 |

on-primary / primary 9.34 · field-line / field 3.59 · field-line / surface 3.46 · focus / surface 9.23 · focus /
map-background 9.45 · border / surface 1.27 · border-strong / surface 1.67. Other values: background `#0a0c0f`, surface
`#101317`, surface-bright `#171b21`, surface-variant `#14181d`, surface-sunken / field `#0c0e11`, border `#232932`,
border-strong `#343c48`, on-primary `#061318`, secondary `#b9c1cc`, map-background / map-halo `#0d1014`, map-building
`#232a32`, map-building-line `#3a434f`, map-area `#e7eaee`.

#### Light (paper variant)

| token | hex | background | surface | surface-bright | surface-variant | surface-sunken |
|---|---|---:|---:|---:|---:|---:|
| ink | `#15171a` | 14.37 | 16.91 | 17.96 | 15.75 | 15.74 |
| ink-2 | `#464a51` | 7.12 | 8.38 | 8.90 | 7.81 | 7.80 |
| ink-3 | `#5c6169` | 4.99 | 5.87 | 6.23 | 5.47 | 5.46 |
| primary | `#0b6a8a` | 4.88 | 5.74 | 6.10 | 5.35 | 5.35 |
| success | `#1d6b45` | 5.18 | 6.10 | 6.48 | 5.68 | 5.68 |
| warning / stale | `#8a5a0b` | 4.74 | 5.57 | 5.92 | 5.19 | 5.19 |
| error | `#b8352f` | 4.68 | 5.51 | 5.85 | 5.13 | 5.13 |
| class-preliminary | `#50565d` | 5.94 | 6.99 | 7.42 | 6.51 | 6.50 |
| class-custom | `#653aab` | 6.12 | 7.20 | 7.65 | 6.70 | 6.70 |
| class-sensitivity | `#28529c` | 6.05 | 7.12 | 7.56 | 6.63 | 6.63 |
| class-baseline | `#0b605a` | 5.93 | 6.97 | 7.41 | 6.50 | 6.49 |
| class-validated | `#18603d` | 6.05 | 7.11 | 7.56 | 6.63 | 6.62 |

Classification colours as badge text on their own 8 % tint (§11), lowest over any surface: light preliminary 5.30,
custom 5.44, sensitivity 5.39, baseline 5.27, validated 5.38; dark preliminary 6.11, custom 6.42, sensitivity 6.85,
baseline 7.23, validated 6.73.

on-primary / primary 6.10 · field-line / field 3.27 · field-line / surface 3.51 · focus / surface 5.74 · focus /
map-background 4.76 · border / surface 1.34 · border-strong / surface 1.93. Other values: background `#e7e6e1`, surface
`#f9f8f5`, surface-bright `#ffffff`, surface-variant `#f1f0ec`, surface-sunken / field `#f1f0eb`, border `#dad8d1`,
border-strong `#b8b5ac`, on-primary `#ffffff`, secondary `#3d424a`, map-background `#e6e3db`, map-building `#ccc8bf`,
map-building-line `#9f9a90`, map-area `#15171a`, map-halo `#f9f8f5`.

Hairlines (`border`, `border-strong`) are decorative separators, not component boundaries; every input's boundary is
its `field-line` rule (≥ 3:1). Hue choices: classification hues are spaced ≥ 30° apart and away from the accent (custom
violet ≈ 300°, sensitivity blue ≈ 262°, accent cyan ≈ 222°, baseline teal ≈ 182°, validated green ≈ 152°); warning and
stale share amber (both mean "look again"); sensitivity moved off amber (production) so amber means one thing. The
system page recomputes all of these live (`tokens.ts: contrast()`).

Spacing: 4 px grid; fixed rows: strip 50, notice 28, pane head 30, section 26, row 26, table 26, status 22, edge strip
26 px. Radii 2 / 3 / 4 px. Elevation: none; one surface step plus a hairline per level.

## 5. Data colours (unchanged) and the case for a ramp review (issue 1)

Scenario colours, site colours, the sequential ramp and the "no path" colour are the backend's (`/presentation`),
unchanged. Measured against this direction's map ground (WCAG luminance contrast):

| | dark map `#0d1014` | light map `#e6e3db` |
|---|---:|---:|
| ramp low end `#cde2fb` | 14.41 | **1.03** |
| ramp high end `#0d366b` | **1.60** | 9.32 |
| "no path" `#e9e8e3` | 15.54 | **1.05** |

Scenario colours as lines on the panel surface: dark — lte_1800 4.22, nr_3500 5.82, c6g_8000 6.62, c6g_15000 8.60,
nr_28000 6.92; light — 4.16, 3.01, 2.65, **2.04**, 2.53 (below 3:1 for c6g_8000, c6g_15000, nr_28000). The charts
therefore always carry an HTML legend in text tokens, the selected carrier's line is thicker, and the metrics table is
the table view of every curve.

**Case (for the owner, not implemented):** one sequential ramp cannot have both ends visible on both map grounds; its
light end disappears on the light map, its dark end on the dark map, and "no path" is the light map's own tone. Options
to evaluate with the supervisor: (a) theme-specific display ranges of the same hue (start the light theme at the ramp's
25 % step and end the dark theme at its 85 % step), keeping the scientific mapping value → position; (b) a perceptually
uniform single-hue ramp whose ends both sit mid-lightness; (c) a darker "no path" grey for the light theme. Any change
belongs in `bns.reporting.plotstyle` so maps, charts and reports stay one system.

## 6. Shots (`docs/web-studio/phase7/a/`, 1920 × 1080 unless stated)

| State | Files | Data |
|---|---|---|
| Studio overview (saved run's SINR layer) | `ar-light-overview`, `ar-dark-overview`, `en-light-overview`, `en-dark-overview` | demo experiment, run …-4sites-ws-20261129T024922Z, 1.8 GHz |
| Selected-station inspector | `ar-light-inspector`, `ar-dark-inspector`, `en-light-inspector` | demo, S2, design view (evaluated from the cache) |
| Mixed-generation network | `ar-light-mixed-generation`, `ar-dark-mixed-generation`, `en-dark-mixed-generation` | acceptance mixed-generation experiment, BS-04 (four own carriers), 3.5 GHz |
| Expanded carrier properties | `ar-light-carrier`, `ar-dark-carrier`, `en-light-carrier` | acceptance variant, custom carrier `nr_3500.f3550b100` |
| Scientific results drawer | `ar-light-results`, `ar-dark-results`, `en-light-results` | acceptance variant, its saved run, bay at 560 px: table, interference note, CDFs, classification, 34 deviations |
| Panels expanded / collapsed | `ar-light-expanded`, `ar-light-collapsed`, `ar-dark-collapsed` | demo (S3 selected) / overview with all three panes folded |
| Design-system overview (full page height) | `ar-light-system`, `ar-dark-system`, `en-light-system` | tokens, type, space, components, real CDF |
| Density 1366 × 768 | `ar-light-1366-overview`, `en-dark-1366-inspector` | as overview / inspector |

Shots were taken from my own server (`BNS_STUDIO_DATA` / `BNS_EXPERIMENTS_DIR` in a scratch folder, port 8711) serving
a scratch build; nothing was saved, simulated or created.

**Map readiness.** Each Studio shot waits until the map has drawn its state. Waiting for network idle plus a fixed
delay is not enough, and the first run produced an `ar-light-inspector` with an empty map. `map/InstrumentMap.vue`
writes `data-idle` on its root. It is `1` only after MapLibre's `idle` event with every tile loaded, and it goes back
to `0` on any data load or move. Next to it, `data-basemap`, `data-raster` and `data-buildings` record what was loaded
at that point. The spec requires `data-idle=1`, basemap `1`, raster `1` and a non-zero building count, in two passes
separated by a quiet period. The suite was then run again in full.

## 7. Not yet designed (or carried unchanged)

- Street and place labels on the basemap (glyph assets, §3 issue 2).
- Production flows embedded without restyling: Simulate dialog, conflict dialog, name dialog, station sources
  (rule roofs, reopen a run, import, distribute), automatic planning, line-of-sight profile, the source panel,
  first-run offer. They take this direction's theme colours but keep the production look (Vuetify fields).
- 3D view: unchanged production behaviour (extrusions in this direction's building colours); no 3D-specific styling.
- Run progress over the map: the running state is in the caption rail and the job readout; the detailed production
  progress card (current station, sector, counts, cancel) lives in the job menu and run log, not as its own panel yet.
- A per-cell value readout under the cursor (it needs a value lookup in the grid at the pointer; the inspector's cell
  sheet shows clicked cells).
- Requests from other screens (`studio.request`): the embedded production `StationSources` consumes `'distribute'`,
  but it unfolds the production Studio's `studio` left panel, not this direction's `proto-a` network pane, so with
  the network pane folded the distribution opens out of sight. `'autoplan'` (open automatic planning in the results
  bay) is not consumed by this direction yet. Both belong to gate B.
- The other six screens (gate B).

## 8. Findings for the lead (shared logic; not changed by this direction)

1. **Invalid colour syntax in production styles.** 43 production rules use `rgb(var(--v-theme-x) / a)` (e.g.
   `features/studio/NetworkPanel.vue` selected rows, `ResultsDrawer.vue`, `WorkspaceLayout.vue` splitter hover,
   `components/ClassificationBadge.vue` via `--cls`, `app/CommandPalette.vue`, `styles/main.css` selection). Vuetify 4
   stores theme colours as comma triplets (`249,248,245`), so these resolve to `rgb(249,248,245 / 0.1)`, which is
   invalid; the browser drops the declaration (measured computed background `rgba(0, 0, 0, 0)`). This direction uses
   `color-mix(in srgb, rgb(var(--v-theme-x)) 10%, transparent)`.
2. **Chunks.** Importing the production modules (as the contract requires) makes Rolldown move shared modules out of
   the Studio's chunks. Measured by building HEAD and HEAD + only `src/prototypes/a` from the same tree export:
   eager payload (JS + CSS from `index.html`, gzip) 370,192 → 370,289 B (+97 B, 0.03 %); `StudioPage` 160,186 /
   42,473 → 107,987 / 27,584 B (raw / gzip) and `StudioMap` 73,353 / 20,255 → 13,158 / 4,684 B, their code now in
   shared chunks `SimulateDialog` (53,394 / 16,127), `perf` (60,403 / 15,938), `reevaluate` (14,196 / 5,023), `layers`
   (708 / 366). The Studio loads the same code from more files (≈ +2 kB gzip across these chunks). It disappears when
   the prototypes are removed at gate B; if it must not exist meanwhile, a `codeSplitting` group for the prototypes in
   `build/chunks.ts` (lead-owned) is the place.
3. **Production `WorkspaceLayout`** hides its splitters with `v-show`; a hidden grid item leaves the grid flow, so a
   folded start panel lets the centre fall into the splitter's track (this direction places every dock item
   explicitly: `shell/DockFrame.vue`).
4. While shooting, the console showed missing keys `studio.reasons.checking | pickRun | noExperiment` in both languages
   from production code of the parallel functional workstream (not this direction's).

## 9. Bundle (this direction's chunks, from `vite build`)

Build of HEAD plus only `src/prototypes/a` (raw / gzip, Node zlib default level; Vite's own report rounds the same
chunk to 218.0 / 63.2 kB): `PrototypeRoot` (Direction A) **218,336 / 62,923 B** JS and **59,972 / 10,088 B** CSS;
`SystemPage` (lazy, `/prototype/a/system` only) 26,112 / 7,624 B JS and 11,802 / 2,461 B CSS; the
`ibm-plex-mono-latin-500` woff2 / woff is loaded with this chunk only. None of it is in the eager payload; see §8.2 for
the effect on the production chunks.

## 10. Checks

Run in `frontend/` on 2026-11-29 against the working tree: `pnpm typecheck` exit 0, `pnpm lint` exit 0, `pnpm test`
37 files / 215 tests passed, `vite build --outDir <scratch>/dist` built; the 24 shots passed
(`playwright test -c tests/prototype/playwright.proto.config.ts direction-a`, BNS_STUDIO_URL = my server).

After the review fixes (§11), same tree and same server:
- `pnpm typecheck` exit 0 and `pnpm lint` exit 0.
- `pnpm test` exit 0, 37 files / 224 tests. The count grew with the parallel workstream's tests.
- An earlier run failed: once while the generated API client was being regenerated, and once on that workstream's
  uncommitted archive spec. Neither involved Direction A files.
- The scratch build succeeded.
- 24 of 24 shots passed, taken again with the map readiness wait. 23 PNGs changed: the darker light badge tokens, the
  translated CDF notes and the isolated quantities. `ar-dark-inspector` is unchanged.

## 11. Addendum — Phase 7 review (2026-11-29)

The independent review found three minor defects in this direction. All three are fixed, and every shot was taken again.

1. **Badge contrast.** In light, the Preliminary Simulation badge read 4.44:1 against its own tint, and so did the
   Simulation and unknown-code badges, which share its colour. AA needs 4.5:1, and §3 had claimed ≥ 4.9:1 from the token
   alone.
   - Fix: the five light classification tokens are darker: preliminary `#62686f` → `#50565d`, custom `#6f45b8` →
     `#653aab`, sensitivity `#2c5aa8` → `#28529c`, baseline `#0f6b63` → `#0b605a`, validated `#1d6b45` →
     `#18603d`. The dark tokens did not change.
   - The tint itself stays at 8 %. `tokens.ts` now exports `BADGE_TINT`, `mixHex()` and `badgeContrast()`, and the
     system page lists each class colour against its own tint over the least favourable surface.
   - Computed: light ≥ 5.27:1 (on `background`, the lowest), dark ≥ 6.11:1.
   - Rendered: I measured every badge in Chrome, from its computed text colour and the composited background
     (`tools/measure.mjs` in my scratch folder). On the system page, light ranges from 6.18:1 (preliminary,
     simulation, unknown) to 6.37:1 (custom); dark from 6.68:1 (preliminary) to 7.93:1 (baseline). In the Studio, the
     Custom Experiment badge reads 6.37:1 in light and 7.02:1 in dark.
2. **Untranslated backend text and LTR runs.**
   - The CDF figures no longer show the backend's English `rule` text. Under the summary's CDFs and in the CDF tab,
     the notes are the production texts `studio.cdf.*` (cells, floored, left out), which exist in both languages.
   - Quantities and identifiers inside sentences are now their own LTR runs: `ui/isolate.ts` + `ui/Isolated.vue`
     (number with unit, ratios such as `4.51:1`, ranges, `identifier = value`, ids such as `BS-02` or
     `nr_3500.f3550b100`).
   - Where: validation issues (e.g. "على بعد 41 m … 50 m", "tx_power_dbm = 95"), deviations, limitations, the
     interference note, CDF notes, dataset and trace-time notes, action errors and notes, and the system page's notes.
3. **Disabled Simulate.**
   - Simulate uses the production pattern: `components/ExplainedAction.vue` with `useStudioReasons()`
     (`features/studio/useReasons.ts`). The wrapper takes keyboard focus, shows the reason as a tooltip on hover and
     focus, and gives it to screen readers through `aria-describedby`.
   - The reason is also shown in text beside the button when the command strip is at least 1,440 px wide. I checked
     this on an experiment without stations: the wrapper takes focus, the tooltip is visible, and the description reads
     "أضف محطة واحدة على الأقل أو فعّلها".
   - The same pattern now covers Save, the result-layer select and the results bay's Saved-run toggle (production
     `runViewReason`). Experiment-menu items that are unavailable give their production reason as a second line.

Gate B notes (no change now): see §7, `studio.request`.

Checks after the fixes: see §10.
