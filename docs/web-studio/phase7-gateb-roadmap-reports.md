# Phase 7 gate B — 6G Roadmap and Reports & Export in Atlas

Contract: `design-system.md` (§3 content screens: `Folio`, §8 rules, §9 performance), `phase4-reports-roadmap.md` (what
the screens do), `phase7-functional-completion-audit.md` §6 (Reports: section list, no checkboxes). Branch
`feature/local-web-studio`; started in `54723f7` (partial, stopped for the token budget), finished uncommitted on
HEAD `f57eca3` (the lead commits). Logic (stores, queries, backend) unchanged; report content, numbers and scientific
labels are the backend's, never rewritten.

## What was built

Both screens are content screens: a `Folio` with an index (start), the page (middle) and an aside (end); the screen's
tools are in the top bar (`#screen-toolbar`).

| Screen | Part | File(s) |
|---|---|---|
| Roadmap | index: the four stages of `configs/roadmap.yaml` as a vertical tablist with per-kind counts (verified / results / questions), the roadmap note (no date is a deployment date) and the WRC-27 note (candidate 6G bands are research assumptions) | `StageIndex.vue`, `stages.ts` |
| Roadmap | page: the selected stage read as a document — items in their recorded order in sections by kind, each verified item with its registry IDs (`docs/references.md`), provisional results filled from saved records, open questions; pager to the previous / next stage | `StageDocument.vue`, `RoadmapResult.vue` |
| Roadmap | results: band comparison and capacity trade-off from the evidence run (Shannon median / p5 **and the recorded mapped rate p5 beside it**, the NR-based approximation for candidate 6G marked ≈ and labelled), site density from saved plans, TR 38.901 agreement; run, classification badge and notes in the caption | `RoadmapResult.vue`, `locales/atlas/*.json` + `atlasTexts.ts` (lazy) |
| Roadmap | aside: the student's recommendation (edit, save, conflict, unreadable file) and the 5G site-reuse indicator | `StudentNotes.vue`, `SiteReuse.vue` |
| Roadmap | texts of the recorded content (stage titles, purposes, items) translated item by item, shown as recorded English when stale; Latin/number runs isolated in Arabic | `content/{ar,en}.json`, `text.ts`, `isolate.ts`, `useText.ts` |
| Reports | toolbar: run choice, view switch (Report / Export / Parameters and sources) | `ReportsPage.vue`, `runText.ts` |
| Reports | page head: date, kind, profile, backend, dataset, classification badge, invalidated / GBA tags, run id; report language; open the printable HTML | `ReportsPage.vue` |
| Reports | Report view: the backend's printable report framed and restyled as an Atlas document (stylesheet appended, body unchanged) | `ReportPreview.vue`, `reportTheme.ts`, `outline.ts` |
| Reports | index: the rendered report's contents (jump, current section) and the sections every report holds as a list with check marks (no checkboxes, audit F12) | `ReportContents.vue`, `sections.ts` |
| Reports | Export view: printable HTML, ZIP without arrays, CSV / JSON statistics, GeoJSON, GeoTIFF (carrier/layer, outdoor-only), figures SVG or PNG (dpi 300 default, disabled for SVG with its reason), recorded files with what is left out; the GlobalBuildingAtlas exclusion stated for a GBA run | `ExportPanel.vue`, `exports.ts`, `reasons.ts` |
| Reports | Parameters view: parameters, scenarios (noise power, peak EIRP), rate mappings, each with its sources | `ParametersSection.vue`, `SourcePanel.vue`, `SourceList.vue` |
| Reports | aside: classification first, the run's facts, deviations, research fitness, GBA licence, the report's own scientific limitations | `RunSummary.vue` |

States: loading, load error with Retry, no stages / no runs (with the way to the Studio), no evidence run, no plan, no
validation, unknown result block (blocked), preview loading / error, invalidated run, notes conflict / failed /
unreadable, export busy / done / refused, GBA run.

**Eager payload.** Roadmap's and Reports' eager catalogues are smaller than before gate B (roadmap −2.2 kB en / −3.7 kB
ar raw, reports +2.1 / +2.7 kB: net −0.1 kB en, −1.0 kB ar); the recorded content translations and the three new
mapped-rate texts load with the Roadmap chunk. No change to `atlas.css` or any shared file.

## Feature checklist (UI path)

| Feature | Where |
|---|---|
| Stages with item counts; keyboard (Up/Down, reading-direction arrows, Home/End) | Roadmap › index |
| Verified evidence with registry citations | Roadmap › stage page › Verified evidence |
| WRC-27 context, candidate 6G as research assumptions, 3.5 GHz assumed | Roadmap › index note; site-reuse note; items |
| Band comparison, capacity trade-off with Shannon and mapped rate (NR-based approximation ≈ labelled) | Roadmap › Spectrum / Commercial stage › Provisional result; evidence run in the toolbar |
| Site density, TR 38.901 agreement | Roadmap › stage results |
| Student (owner) notes: edit, Ctrl+Enter save, Esc cancel, conflict, unreadable file | Roadmap › aside |
| 5G site reuse indicator (recorded runs only) | Roadmap › aside |
| Run choice; invalidated runs last and marked | Reports › toolbar › Run |
| Report preview as an Atlas document, language switch, open printable HTML | Reports › Report view; head actions |
| Report contents (jump) and the fixed section list | Reports › index |
| Exports HTML / ZIP / CSV / JSON / GeoJSON / GeoTIFF / figures SVG+PNG 300 dpi; recorded files; GBA exclusion | Reports › Export view |
| Parameters and sources (P17) | Reports › Parameters and sources view |
| Classification, deviations, limitations | Reports › aside, report banner |

## Checks (2026-11-30)

| Check | Result |
|---|---|
| `pnpm typecheck` | no error in Roadmap / Reports files (errors elsewhere belong to uncommitted work in projects / study-area / data) |
| `pnpm lint` | exit 0 |
| `pnpm test` | exit 0 — 45 files, 306 passed (`roadmap-stages.spec.ts` gains the lazy-text test) |
| `phase7-gateb-roadmap-reports.spec.ts` (8741, scratch build, temporary data) | 6 passed: both languages, keyboard, report body identical to the served report, section list without inputs, no sideways scroll at 1366 × 768, mapped-rate cell for every band row |
| `phase4-reports-exports`, `phase4-roadmap-notes` (8742, `serve_phase4_root.py`) | 6 passed (exports download, GBA run offers no per-building file, notes saved / conflict / unreadable, site reuse) |
| Shots, Arabic light 1920 × 1080 (`phase7/gateb-roadmap-reports/ar-light-*`) | Roadmap spectrum stage with the mapped column, Reports preview and export: no page error, no hidden overflow |

## Incomplete

- Dark and English shots and the 1366 shots were taken by the first engineer before the mapped-rate column; not retaken
  (scope cut). The full shot script is `tests/prototype/gateb-roadmap-reports.shots.ts`.
- The start-up performance series was not run for these screens (lead).
