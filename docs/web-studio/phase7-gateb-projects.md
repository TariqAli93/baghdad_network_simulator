# Phase 7 gate B: Projects, Study Area and the data panels in Atlas

Contract: `design-system.md` (§8 rules, §9 performance) and `phase7-functional-completion-audit.md` §6. Branch
`feature/local-web-studio`, uncommitted (the lead commits). Two engineers did this work. The first one rebuilt the
screens and was stopped before the checks. The second one fixed the type errors, closed the gaps listed below, ran the
checks and wrote this note. Stores, composables and pure modules (`projectActions`, `history`, `util`, `reasons`,
`archive`, `store`, `draw`, `geometry`, `observations`, `statistics`, `report`, `creation`) keep the logic. The
components only render it.

## What was built

| Screen | Layout | Files |
|---|---|---|
| **Projects** (`/projects`) | `Folio` content page. The index at the reading start holds the project register, then the studio-wide pages (background processes, research status, legacy import, incomplete run folders, each with a count badge). The page shows the selected project: a head with how the area was made, its actions, then facts (`dl`), experiments, runs. New project and Import are in `#screen-toolbar`, the project count in `#status-slot`. `[` folds the index | `ProjectsPage.vue`, `ProjectList.vue`, `ExperimentTable.vue`, `RunTable.vue`, `CarrierChips.vue`, `SortButton.vue`, `QueryState.vue`, `ProcessList.vue`, `ResearchStatus.vue`, `MigrationPanel.vue`, `IncompleteRuns.vue`, `ProjectArchiveDialog.vue` |
| **Study Area** (`/study-area`) | Map first: `StudioMap` runs edge to edge. A stage sheet at the start edge (resizable, folds to a pill) has the area and variant, then four tabs: data quality, drawing, data & builds, observations. A building sheet at the end edge opens when a building is selected. The legend sheet shows the height source or height ramp with counts. The toolbar holds fill, 2D/3D, the select / polygon / rectangle / circle tools, delete, undo and redo. The status line shows the cursor, the building count and "not saved" | `StudyAreaPage.vue`, `AreaPanel.vue`, `AreaLegend.vue`, `QualityReport.vue`, `AreaStatistics.vue`, `DrawList.vue`, `KeyboardDraw.vue` (new), `CreateAreaPanel.vue`, `LiveField.vue` (new), `DatasetPanel.vue`, `BuildCard.vue`, `ObservationsPanel.vue`, `ObservationEditor.vue`, `BuildingInspector.vue`, `IssueList.vue`, `keyboardDraw.ts` (new, pure) |
| **Data panels** (Settings › Data) | An Atlas level-2 dialog laid out like a Folio page: an index of four pages (storage, project archives, backups, offline basemap) and the page beside it. Tables use `.at-table` | `DataDialog.vue`, `StoragePanel.vue`, `ArchivePanel.vue`, `ArchiveExport.vue`, `ArchiveImport.vue`, `ArchiveFailureNote.vue`, `BackupsPanel.vue`, `BasemapPanel.vue`, `StationImportPanel.vue`, `FileField.vue` (new), `text.ts` (new) |

New texts are in each feature's own locale files, in both languages. Styles are scoped in the components. Nothing was
added to `atlas.css`, the eager stylesheet or the shared components.

## Feature checklist (UI path)

| Feature | Where |
|---|---|
| Project register from the database, or from the configured areas before any import. A pending row says why, by origin (created here / configured by hand) | Projects › index |
| New project: opens the Study Area draw tab with the form focused | Projects toolbar; palette; empty-register state |
| Import a project archive: checked first (plan, conflicts with codes), then imported. A refusal is translated, names the item and keeps the server's English under "Technical detail" | Projects toolbar › Import; palette; Data › Project archives |
| Export this project: built, then downloaded. GlobalBuildingAtlas values never enter an archive | Projects › project head › Export; palette; Data › Project archives |
| New project with this boundary: the form is filled with the exact rectangle and recorded as copied | Projects › project head; palette |
| How the area was made (entered / drawn / copied, translated) and the user's note, or the configured description | Projects › project head |
| Set active, open in the Studio, open the Study Area | Projects › project head; palette |
| Experiments: state, carriers, stations, file / processor, sort. Run again (explained when unavailable), open, rename, duplicate, delete with confirmation | Projects › Experiments |
| Runs: select, Compare (explained below two), view in the Studio, open as an experiment, report, invalid marks, classification | Projects › Runs |
| Background processes, research status, legacy import, incomplete run folders | Projects › index › studio-wide pages (`?view=`) |
| Loading, empty, unreachable server, a database project whose area is not configured here | Projects page states (`StateBlock`) |
| Drawing a polygon, rectangle or circle with the pointer (Terra Draw). The backend measures each outline: validity, area, perimeter, centroid, UTM zone | toolbar V P R C; Drawing tab › outlines |
| Drawing with the keyboard: Tab focuses the map, arrow keys move it, Enter places a point at the centre cross, Backspace removes the last one | Drawing tab › Draw with the keyboard; palette |
| New study area from the selected outline or from a typed centre and size. The proposal is checked live (enclosing rectangle, refusals, overlap warnings). Created as entered, drawn or copied | Drawing tab › New study area |
| OpenStreetMap snapshot: import a local file, or download from Overpass after a confirmation. A snapshot is never overwritten | Data & builds tab |
| Scene build in the background: queued / running / completed / failed, times, database import, log tail | Data & builds tab › build card |
| Height provenance of a building: value, category, source, method, reference, uncertainty, the original values | click a building › building sheet |
| Height editor: an observation with its method class (measured and documented = observed, storey count and visual estimate = estimated), photographs (add, replace, remove), undo and redo | building sheet › observation; Ctrl+Z / Ctrl+Y |
| Worklist (P0, P1, P2, S with the method classes each accepts), observations list, select a building by id | Observations tab |
| Data-quality report and statistics (counts by provenance, observation progress, methodology, site rule, tallest buildings) | Data quality tab |
| Fill by height source or by height, 2D/3D | toolbar; palette |
| Storage by category; cleanup of regenerable data into a recycle batch after a confirmation; restore or empty a batch; integrity check | Settings › Data › Storage |
| Backups: back up now, listed, verified, the restore command and its procedure | Settings › Data › Backups |
| Offline basemap: prepared only after a confirmed request; an existing archive is never replaced | Settings › Data › Offline basemap |
| Counts in plural forms (archive plan, import, export, build texts) | `archive.ts`, `lib/plural.ts` |
| Palette commands: Projects (new, import, export, same boundary, set active, open Studio / Study Area, each studio-wide page); Study Area (tools, 3D, fill, keyboard drawing, one per stage tab) | Ctrl+K |

## Changed by the second engineer

- `ProjectsPage.vue`: the project body now renders under `v-else-if="area"`. This narrows the type and fixes the 10
  `vue-tsc` errors.
- `StudyAreaPage.vue`: one palette command per stage tab. The disabled Delete, Undo and Redo now state why they are
  unavailable (`ExplainedAction`, new `studyArea.reasons.*` in ar and en).
- `IssueList.vue`: names in refusal and warning texts are isolated (FSI…PDI). The Arabic overlap warning showed
  "100) tahrir_bab_al_sharqi" in the wrong order.
- `RunTable.vue`: below 1080 px of table width, the experiment column truncates at 11 rem (the full name is in its
  title). At 1366 px the runs table now fits: it used to scroll sideways by 13 px in Arabic and 66 px in English.
- `tests/prototype/gateb-projects.shots.ts`: three script fixes, no product change.
  - The archive download URL now resolves against the server under test.
  - The tiny fixture's build can finish before the first poll; the "running" shot is taken only when that state is seen.
  - The script waits for the experiment menu to close before reopening it.
  - The script now merges `shots.json` across workers.

## Checks (2026-11-30)

| Check | Result |
|---|---|
| `pnpm typecheck` | exit 0 (was 10 errors in `ProjectsPage.vue`) |
| `pnpm lint` | exit 0 |
| `pnpm test` | exit 0, 45 files, 306 passed. This includes `study-area-keyboard-draw` and `study-area-live-field` (15) |
| E2E, read-only server 8721 (own data, copy of `outputs/experiments`, scratch build) | `phase4-projects-history`, `study-area-validation`, `phase4-reports-study-area`, `phase7-functional-completion`, `screens`. First build: 46 passed, 1 failed (`phase4-projects-history` experiments test), and that test passed when rerun alone. After the changes: 47 passed. `study-area-validation` was run again after the `IssueList` change: 2 passed |
| E2E, temporary roots | 8722 (`serve_temp_root.py`): `study-area-write` and `phase7-projects-register` (areas) passed. 8724 (a fresh `serve_temp_root.py` root, final build): the same 2 passed. `study-area-write` creates `e2e_area`, so it fails on a root where it already ran; it needs a fresh root each time. 8723 (`serve_phase5_root.py`): `phase5-data-archive`, `phase5-data-photo`, `phase5-data-storage` ×2 and `phase7-projects-register` (archives) passed on both builds, 5 each |
| Shots script (all looks: ar light / ar dark / en light at 1920, the main states at 1366), 8721 + 8722 + 8723 | 127 shots taken. No page scrolls sideways and the detector found no clipped content at 1366 × 768 or 1920 × 1080, in ar or en. One wide table scrolled inside its frame at 1366; it was fixed (see above) and re-measured |
| Shots kept | `docs/web-studio/phase7/gateb-projects/ar-light-1920-{projects-overview,area-overview,area-new-area,data-storage}.png` (git-ignored). The full set is for the lead |

## Incomplete / for the lead

- Not run: the performance series, the full e2e suite, and dark / English shot review by eye. Shots were checked only by
  the overflow detector, except the four Arabic light shots above.
- `configs/study_area.yaml` in the working tree holds test areas (`ertretre`, `zxczxczx`, `zxczxczxc`, `hdhdhdhd`) that
  appear as pending projects. They were not added by this work, and nothing here touched that file.
- The storage table's "Size" heading sits over the bar column rather than the figures. This is cosmetic and was left as
  built.
