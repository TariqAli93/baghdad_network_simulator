# Phase 7 gate B — the Simulation Studio in Atlas

Contract: `design-system.md` (§8 rules, §9 performance), `phase7-direction-b.md`, `phase7-functional-completion-audit.md` §6.
Branch `feature/local-web-studio`, uncommitted on HEAD `bb560e1` (the lead commits). Scope was cut by the owner while
this work ran (token budget): one Arabic light 1920 × 1080 shot per state, checks limited to typecheck / lint / unit
tests; the lead runs the full e2e suite and the performance series.

## What was built

`/studio` is the Atlas canvas: the map (production `StudioMap`, `controls=false`, sheet insets, result plate, bearing
handle) runs edge to edge in the content layer; everything else floats 12 px off its edges.

| Part | File(s) | Notes |
|---|---|---|
| Experiment (top bar, `#screen-toolbar`) | `ExperimentBar.vue`, `NameDialog.vue` | switcher with the area's experiments; New, From template ▸ (templates, Duplicate as candidate 6G), Save as, Rename, Duplicate, Discard edits, Delete (confirm); saved / unsaved state; saved or deleted elsewhere; undo, redo, Save; newest run's report. Disabled items say why (`reasons.ts`) |
| Command sheet | `StageRail.vue`, `StageToolbar.vue` | rail Area → Stations → Carriers → Simulate → Results with done / stale / running / not started and error counts (`stages.ts`, pure, unit-tested); Simulate (`ExplainedAction`); row 2 = the current stage's actions only (fill, rule roofs, 2D/3D; map tools, add at centre, approximate preview; carrier reset; profile, backend, traces to compute; result source, run, colour range) |
| Stage sheet (start edge, resizable, folds to a pill) | `sheets/AreaSheet.vue`, `StationsSheet.vue`, `StationSources.vue`, `CarriersSheet.vue`, `SimulateSheet.vue`, `RunsSheet.vue` | see the checklist |
| Results sheet (bottom, resizable, folds to a headline pill) | `ResultsSheet.vue` | key figures of the shown carrier, then one view: every carrier, CDF, by generation, notes, automatic planning (`AutoPlan`), profile (`LosProfile`), run log; wide tables scroll inside the sheet (headings wrap), never clipped |
| Legend | `LegendCard.vue`, `CarrierSwitch.vue` | `RampLegend` with the layer menu, the carrier switch (wraps for six carriers), display options (opacity, sector bearings, beamwidth) |
| Status row | `StatusStack.vue`, `RunProgress.vue`, `features/preview/PreviewBadge.vue` | result state / saved run banner, approximate preview label (not ray-traced), running job with real counts and Cancel, draft restore / discard, distribution preview, profile pick hint, tool hint, live bearing |
| Cards | `cards/StationCard.vue`, `BulkCard.vue`, `BuildingCard.vue`, `CellCard.vue` | station card beside the station (pin, More docks it); bulk card for several; building and grid-cell cards pinned to the end edge |
| Dialogs | `SimulateDialog.vue`, `ConflictDialog.vue` (+`DiffList.vue`), `StationImportDialog.vue`, `FirstRunOffer.vue` | Atlas `.at-dialog` |
| Page | `StudioPage.vue` | wiring only (stores and composables unchanged), geometry from `stages.ts`, shortcuts, palette commands, context menu, toast |

Removed (replaced): `NetworkPanel`, `InspectorPanel`, `StationEditor`, `BulkEditor`, `CarriersPanel`, `SettingsPanel`,
`DesignSection`, `ResultsDrawer`, `ResultState`, the old `StationSources`. Kept unchanged: `store`, `data`, `design`,
`actions`, `lifecycle`, `placement`, `issues`, `templates`, `reasons`, `useReasons`, `overlay`, `CellValue`, `MapLegend`
(Planning uses it).

**Texts.** The Studio's new texts (146 keys) are in `features/studio/locales/atlas/{ar,en}.json`, merged into `studio.*`
by `atlasTexts.ts` when the Studio chunk loads, so they are not in the eager payload; 24 unused keys were removed from
`features/studio/locales/{ar,en}.json` (eager catalogue −1.9 kB ar / −1.6 kB en raw); four texts that named the old tabs
or toolbar were reworded. Styles are scoped in the Studio's components (no new Tailwind utility, nothing added to
`atlas.css`).

**Fixed on the way.** The building inspector was unreachable in production (the map click's inspection cleared the
building it had just selected); a click on a building now opens the building card, on open ground the cell card.
Popover lists scroll inside the window (the experiment menu and the saved-run lists ran off a 768 px screen).

## Feature checklist (UI path)

| Feature | Where |
|---|---|
| Stations: list grouped on air / off, filter, checkbox, Ctrl, Shift ranges, issue marks, own-carrier / hypothetical tags | Stations stage |
| Add on the map, at the map centre (Shift+A), by coordinates; move by drag (G / card) or by coordinates; core placement and refusals | map, Stations stage, card More |
| Station card: site, height, power, carriers (struck through when not on), state, traced k/n, mast, mode all / own / own-empty, per-carrier values, pattern and on/off, bearings, origin, remove | select a station |
| Bearing handle (drag, arrows ±1°, Shift ±15°) | selected station on the map |
| Bulk edit (values, on/off, carrier on/off, remove) | select several |
| Rule roofs, open a saved run as an experiment (check, refusal, radio note), distribution (preview, add as one edit), import from a file, remove all | Stations stage, lower sections |
| Carriers: on/off, show, properties (preset, generation, gas, transmitting stations, traces, candidate 6G / assumed, WRC-27 warning), frequency / bandwidth (refusals), add from preset, equal bandwidth, remove added, reset | Carriers stage; reset in its toolbar |
| Mixed-generation networks, custom carriers | station card own carriers; Carriers stage; results by generation |
| Dataset variant, synthetic share, new-station template, apply to all, mechanisms and site rule, reset to the research baseline | Area stage |
| Design checks (errors / warnings), classification preview with deviations | Simulate stage |
| Radio values (instant) with the source of each value (`SourcePanel`), resolution (profile, cell, rays), backend, receiver height | Simulate stage and its toolbar |
| Simulate (saves first; scope; estimate; allowance; target; start later), progress with Cancel, completion / failure toast | Simulate button, Ctrl+Enter; status row |
| Results: key figures, every carrier, CDF, generations, notes (details, other-carrier interference, classification, deviations, limitations), run log with attempts | results sheet |
| Saved runs, foreign run from Projects (`?run=`), report link | Results stage; status row banner |
| Automatic planning (also Planning › Automatic planning → `studio.request 'autoplan'`) | results sheet › Automatic planning |
| Distribution from Planning (`studio.request 'distribute'`) | opens the Stations stage with the distribution panel |
| Line-of-sight profile (pick a point; repick; close) | station card → profile; results sheet › Profile |
| Approximate preview, labelled not ray-traced, never a result | Stations toolbar; status row and legend notes |
| Stale results dimmed with their note; layer and carrier choice; colour range; 2D/3D; fit; candidate roofs | rail, legend, toolbars, map controls |
| Templates, New / Rename / Duplicate / Delete / Save as, discard edits, drafts and recovery, conflict dialog, deleted / changed elsewhere | experiment bar; status row; dialogs |
| First-run offer (no experiment in the area) | centred card |
| Building card, grid-cell card, context menu (add, inspect, measure, copy) | map click / right click, I |
| Shortcuts V A G M P F C Shift+A I Esc Delete Ctrl+Z/Y Ctrl+S Ctrl+Enter [ ] B 1–5; palette commands incl. one per stage | — |

## Checks (2026-11-30)

| Check | Result |
|---|---|
| `pnpm test` | exit 0 — 46 files, 308 passed (incl. new `tests/unit/studio-stages.spec.ts`, 13: stage states, issue counts, stored layout, geometry, the Atlas catalogue's parity and merge) |
| `pnpm lint` | exit 0 |
| `pnpm typecheck` | exit 2 — 10 errors, all in `src/features/projects/ProjectsPage.vue` (the stopped Projects engineer's uncommitted work); none in Studio files |
| Studio e2e, before the scope cut, on my server (8711, scratch build) | 47 + 15 passed in two runs covering `studio-lifecycle`, `phase4-studio-parity`, `studio-integration`, `studio-preview`, `phase5-studio-*`, `concurrency-multitab`, `screens`, `phase7-functional-completion` (one parity failure — the saved-run list ran off the window — fixed and rerun green) |
| Shots | `docs/web-studio/phase7/gateb-studio/ar-light-*.png`, 24 states, Arabic light 1920 × 1080, all taken without a page error |

Tests adapted where only a selector moved (behaviour unchanged): the panel tabs became stage-rail steps
(`openStage`) and results views (`resultsView`), the carrier band became the legend's carrier switch (`showCarrier`),
EngField puts the test id on its input, the load slider is a field (`radio-load`), the carrier edit opens from
`carrier-expand-<id>`, the station's bearing is under the card's More, the profile point is a free map point, the run
banner carries `data-run` (helpers: `tests/e2e/studio-helpers.ts`). Replaced (behaviour changed): the WorkspaceLayout
folding test of `phase7-functional-completion` now checks that folding the stage sheet keeps the map edge to edge and
widens the results sheet. `studio-gate` (opt-in real run) was adapted but not run.

## Incomplete / for the lead

- Not done after the scope cut: 1366 px, dark and English shot sets; the perf series against HEAD; the full e2e suite.
- `StudioMap` (lead): the bearing handle's arrow keys also reach MapLibre's keyboard handler (Shift+Arrow rotates the
  map while turning the bearing) — the handle's keydown needs `stopPropagation()`.
- The keyboard shortcut list still says "[ ]" = side panels and "B" = results drawer; in the Studio they fold the
  stage sheet, pin the card (or fold the legend) and fold the results sheet.
- The prototype folder can go; it still uses `studio.results.from` and `studio.stations.ruleRoofs`, kept for it.
