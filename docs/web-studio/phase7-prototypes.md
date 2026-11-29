# Local Web Studio — Phase 7 gate A: two Simulation Studio directions

Requirements: `deferred-ui-redesign.md` §0 (Phase 7 brief of 2026-11-29), §2 (requirements on record) and §3 (the
sixteen mandatory issues). This file is the contract both direction engineers work from.

## How a prototype runs

- `/prototype/a` and `/prototype/b` open a direction's Simulation Studio; `/prototype/a/system` and
  `/prototype/b/system` its design-system overview. The route is outside the production shell (`meta.bare`,
  `src/App.vue`), each direction is its own lazily loaded chunk (`src/prototypes/PrototypeHost.vue`), so the production
  screens and their start-up payload are unchanged until a direction is approved.
- `src/prototypes/kit.ts`: `useDirectionTheme(direction, palettes)` registers the direction's light and dark palette
  as Vuetify themes `proto-<d>-light|dark` and follows the studio's theme choice; `useDirectionMessages(namespace,
  {ar, en})` merges the direction's texts (`protoA.*`, `protoB.*`) when it opens. Palettes use the production colour
  names (`src/styles/tokens.ts`, `Palette`) so the approved direction can replace the production tokens one for one;
  a direction may add names of its own.
- Real data only: the prototypes use the studio's own stores, composables and generated API client (`features/studio`
  `store.ts`, `data.ts`, `design.ts`, `actions.ts`, `issues.ts`, `placement.ts`, `features/map/*`, `@/api/generated`).
  Nothing is mocked, invented or retouched; a value the API does not provide is not shown.
- Runnable for the owner: after `pnpm build`, the owner's studio serves both at
  `http://127.0.0.1:8600/prototype/a` and `/prototype/b`.

## Data for the screenshots (this computer, 2026-11-29)

| State | Experiment / run |
|---|---|
| Studio overview, station inspector, expanded/collapsed panels | `demo-research-baseline-network` (4 stations, 5 carriers, 2 runs; the owner's working copy) |
| Mixed-generation network | `exp-20261127T200551-acceptance-mixed-generation-netw-43a0` (stations with their own carriers) |
| Mixed-generation results, custom carrier | `exp-20261127T201127-acceptance-variant-bs-02-on-3-55-6662` (6 carriers incl. 3.55 GHz, 1 run) |
| Scientific results drawer | a run of the demonstration or of the variant (real summaries, CDF, classification) |

## Required shots per direction (`tests/prototype/<direction>.shots.ts` → `docs/web-studio/phase7/<d>/`)

1920 × 1080 at device scale factor 1 unless stated; names `<lang>-<theme>-<state>.png`.

| State | Shots |
|---|---|
| Studio overview (network on the map, a result layer) | ar-light, ar-dark, en-light, en-dark |
| Selected-station inspector | ar-light, ar-dark, en-light |
| Mixed-generation network | ar-light, ar-dark, en-dark |
| Expanded carrier properties | ar-light, ar-dark, en-light |
| Scientific results drawer | ar-light, ar-dark, en-light |
| Panels expanded / collapsed | ar-light-expanded, ar-light-collapsed, ar-dark-collapsed |
| Design-system overview | ar-light, ar-dark, en-light |
| Density check at 1366 × 768 | ar-light overview, en-dark inspector |

## File ownership (Phase 7 runs three workstreams at once)

| Owner | Files |
|---|---|
| Direction A engineer | `frontend/src/prototypes/a/**`, `frontend/tests/prototype/direction-a.shots.ts`, `docs/web-studio/phase7-direction-a.md`, `docs/web-studio/phase7/a/**` |
| Direction B engineer | the same with `b` |
| Functional completion audit (Team B) | production code: `frontend/src/features/**`, `src/app/**` (not `router.ts`), `src/components/**`, `src/i18n/locales/**`, `backend/**`, their tests, `docs/web-studio/phase7-functional-completion-audit.md` |
| Lead | `src/App.vue`, `src/app/router.ts`, `src/prototypes/kit.ts`, `PrototypeHost.vue`, `tests/prototype/shots.ts` and its config, `src/styles/**`, `src/plugins/**`, `traceability.md`, this file |

Direction engineers never edit production files: a needed change to shared logic is reported to the lead (a direction
may copy a production component into its folder to restyle it). The audit team keeps new behaviour in stores and
composables, not only in components, and lists every user-visible addition in its record, so the approved direction
carries it at gate B.

## The two directions (defined by the lead so that they differ in kind, not colour)

| | Direction A — "Instrument" | Direction B — "Atlas" |
|---|---|---|
| Composition | docked: the map fills the centre; network (left), inspector (right) and results (bottom) are edge-docked panels with splitters, never over the map; collapsed panels become labelled edge strips | canvas: the map runs edge to edge; panels are floating sheets anchored to the map edges with a gap, appearing per task; collapsed sheets become small pills on the map |
| Workspace organisation | tool-centric: everything of the network visible at once; one structured command strip (Experiment · Tools · Carriers · View · Run) with overflow | workflow-centric: a stage rail (Area → Stations → Carriers → Simulate → Results) with done / current / stale / not started; the toolbar shows the current stage's actions |
| Information hierarchy | property sheet: label/value rows, all parameters visible, grouped by section; multi-selection edits in the same sheet (mixed values shown as such) | progressive disclosure: a station card with the few values that matter, "more" expands the full set; results lead with key figures, details below |
| Typography | IBM Plex Sans / Plex Sans Arabic, compact scale (12–13 px body), every quantity in Plex Mono with tabular figures, units in a quieter tone | the Windows UI fonts (Segoe UI Variable, Segoe UI with its Arabic; system fallbacks), larger scale (14–15 px body), large tabular numerals for key figures, no monospace in the UI |
| Surfaces | flat, 1 px hairlines, radius 2–4 px, no shadows, dark designed first; light as a paper variant | layered: two elevation levels with soft shadows (never glass), radius 10–12 px, light designed first; dark as a deep-slate variant |
| Interaction | keyboard-first: command palette central, inline editing in the sheet, multi-select and bulk edit, context menus | direct manipulation: on-map handles (sector bearing, station drag), contextual card at the selection that can be pinned, segmented controls |

Both directions: map-first; Arabic RTL as the default and LTR English; map, coordinates and chart axes never
mirrored; numbers and units as LTR runs; the backend's scenario colours and result colour ramps (`/presentation`,
`bns.reporting.plotstyle`) unchanged (a direction may change the basemap, building and overlay styling, opacity and
the legend; a proposed ramp change is written up with evidence, not implemented); classification badges by exact
codes (Preliminary Simulation, Custom Experiment, Sensitivity Analysis, Research Baseline · Validation Pending,
Validated Research Results) readable in both themes; an approximate preview always labelled as not ray-traced;
every interaction state (hover, focus, active, disabled with its reason, loading, error, empty, stale, selected);
visible focus; WCAG AA contrast; minimum 1366 × 768; no new dependency; Phase 6 performance protected (a direction's
chunk loads only on its route).

## Gate A decision (2026-11-29)

The owner chose **Direction B "Atlas"** ("b", after reviewing both directions on the gate A page and in the studio at
`/prototype/a` and `/prototype/b`). Gate B builds the Atlas design system across all seven production screens.

Not answered with the choice, so the safe defaults hold until the owner decides otherwise: the backend's result colour
ramp stays unchanged (a scientific-visualisation decision; options in `phase7-direction-a.md` §5 and
`phase7-direction-b.md`), and the basemap shows no street labels (a local glyph set would have to be added and
shipped).

Gate B carries every feature of Phases 2–6 and of the functional completion audit (its "for the redesign" list), the
Studio flows Atlas did not design at gate A (line-of-sight profile, automatic planning and distribution with the
Planning screen's `studio.request`, station import, opening a run as an experiment, templates and New / Rename /
Duplicate / Delete, the source panel, the first-run offer, the building card) and the review's gate B notes. Direction
A is not carried forward; its code is removed once Atlas is in production (git history keeps it).
