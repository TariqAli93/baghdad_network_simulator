# Local Web Studio — Phase 7 functional completion audit (2026-11-29)

Requirement: the owner's message "Phase 7 — Additional Mandatory Functional Completion Audit" (2026-11-29): inspect the
whole frontend and backend for disabled controls, phase-related restrictions, placeholder and prototype messages,
unimplemented or partial features, disconnected frontend and backend functionality and broken interactions; connect
what exists, complete what is missing, explain every legitimately disabled control by its actual prerequisite, keep
deferred optional features documented and never present them as done; regression tests for every defect.

Branch `feature/local-web-studio`, uncommitted work begun on `93a83e5`, HEAD now `e59f63d` (Team B; the lead commits). Production files only
(`phase7-prototypes.md`, file ownership); nothing in `src/bns`, `configs/`, `app/`, `scripts/`, the prototypes, the
router, the styles or the plugins was changed. The backend was changed only for the review follow-ups F23 and F25
(`services/archive.py`: refusal and conflict codes; `services/areas.py`, `api/areas.py`: how an area was created).

## 1. How the audit was done

| Step | Method | Record |
|---|---|---|
| Static sweep | every `disabled` / `:disabled` / `aria-disabled` binding (83 in templates) and its condition; every text naming a phase, "later", "soon", "not yet", "prototype", "placeholder" in both locales and the templates; TODO/FIXME/XXX/HACK in `frontend/` and `backend/` (none found); every generated API operation (219) checked for a caller in the UI, including callers through hand-built URLs; every route, navigation entry, palette command, shortcut registration (`useShortcuts`), context menu, dialog and settings entry; translation keys used in code against both catalogues (0 missing; 106 dynamic keys checked live); immediate watchers for use before declaration | scripts in the audit's scratch folder (`sweep/keys.mjs`, `sweep/tdz.mjs`) |
| Live sweep | a studio on port 8731 with its own data folder and a copy of `outputs/experiments` (real runs read only); all seven screens in Arabic and English at 1600 × 900: every visible control with its text, accessible name, title and disabled state; then tabs, menus, drawer tabs, the Data dialog tabs, the command palette, the shortcut list and the settings dialog (no click that writes); the Studio toolbar's geometry at 1366, 1600 and 1920 px in both languages (is any control painted over by another?) | `sweep/sweep.mjs`, `sweep2.mjs`, `toolbar3.mjs`; screenshots before and after |
| Requirements audit | every row of `traceability.md` marked done, checked for the UI path that proves it (section 4) | this record |
| Fixes | test-first where the logic is pure (reasons, project register, archive answers, pending projects); every defect has a unit or end-to-end regression test | sections 6–7 |

## 2. Findings

Severity: **major** = a mandatory function unreachable or presented as unavailable although it exists, a control that
cannot be used, or a false statement about the application; **minor** = misleading or stale text, a missing
explanation, a cosmetic or console defect without lost function. No critical finding (nothing lost or corrupted data,
nothing showed a wrong scientific value). **22 findings: 12 major (F1–F7, F9, F10, F17, F20, F21), 10 minor (F8, F11–F16,
F18, F19, F22); all fixed** (F4 by an honestly named replacement, section 5). F20 and F21 were found by the Direction A
engineer and relayed by the coordinator during this audit. The independent review of Phase 7 then found three more
minor defects in this work (**F23–F25**, all fixed test-first; section 2a).

| ID | Screen | Control / feature | What was wrong | Evidence | Sev. | Fix |
|---|---|---|---|---|---|---|
| F1 | Projects | toolbar **New project** | disabled, "Available in phase 2" (`PhaseButton`), although study areas are created in the Study Area screen since Phase 3 | `ProjectsPage.vue:140` (before); `shots/before/en_projects.png` | major | opens the Study Area's new-area form (draw tab, form scrolled in, name field focused); `projectActions.newProject` |
| F2 | Projects | toolbar **Import** | disabled, "Available in phase 5", although the `.bnsproj` import exists since Phase 5 (reachable only through Settings › Storage › Data › Archives) | `ProjectsPage.vue:141` | major | opens the archive import (check first, then import) in a dialog: `ProjectArchiveDialog` + `ArchiveImport` |
| F3 | Projects | header **Export** | disabled, "Available in phase 5", although the export exists since Phase 5 | `ProjectsPage.vue:219` | major | opens the archive export of the selected project in a dialog (`ArchiveExport`) |
| F4 | Projects | header **Duplicate** (project) | disabled, "Available in phase 2"; no project duplication exists in the backend and no requirement asks for one (A3 is import/export; experiments are duplicated from the experiments table) | `ProjectsPage.vue:218`; `traceability.md` (no row) | major | replaced by the function it can honestly offer: **New project with this boundary** — the new-area form filled with the project's centre, receiver size and building margin and a free name (`<area>_copy`); the backend's proposal shows the same rectangle before anything is saved. Only the boundary is copied (stated in the button's tooltip): runs are immutable records of the area they were made for, so copying them would fabricate history. A full project copy is not built (section 5) |
| F5 | Network Planning | toolbar **Run planning** | disabled, "Available in phase 3", although automatic planning (the SINR greedy over a design from cached traces, P10) exists in the Studio since Phase 4 | `PlanningPage.vue:182`; `shots/before/en_planning.png` | major | **Automatic planning** opens the Studio's results drawer on its automatic-planning tab for the open experiment (`studio.request`, `studioLink.ts`); palette command too |
| F6 | Network Planning | toolbar **Approximate placement** | disabled, "Available in phase 4", although the hexagonal distribution snapped to eligible roofs (U5) exists in the Studio since Phase 5 | `PlanningPage.vue:181` | major | opens the Studio's network panel with the distribution panel open; its own texts keep it labelled as an approximate, not ray-traced suggestion |
| F7 | every screen | status bar badge **Prototype** | tooltip: "edits stay in this browser and are not saved. Simulations start only from saved experiments" — false since Phase 3 (saves, drafts, runs) | `StatusBar.vue:28`; `app.prototypeNote` | major | **Design under review** with a true statement: the visual design awaits approval; functions, saved data and results are complete and in use |
| F8 | Projects | list footer note | "The project register (create, duplicate, import, export) arrives in phases 2 and 5" / "… arrive in phase 5" | `projects.prototypeNote`, `projects.databaseNote` | minor | what a project is and where the list comes from |
| F9 | Projects | project list (database mode) | a study area created in the studio was not listed as a project until a later data import (the database's project rows are made only by the importer, which runs at start, after a scene build and with an archive import): New project led to an area the Projects screen did not show | `GET /projects` (1 project) vs `GET /study-areas` (10 areas) on the 8732 temporary root; `shots/final` before the fix: 3 of 7 areas listed | major | configured areas without a project row are listed after the database's projects, marked "added to the studio database by the next data import" (`util.rowsWithPending`) |
| F10 | Simulation Studio | toolbar at 1366–1600 px | controls painted over each other: at 1600 px (English) the map tools covered the experiment menu, Undo and Redo (not clickable: Playwright "subtree intercepts pointer events"), the result layer and preview buttons covered carriers 8.0–28.0 GHz; at 1366 px Redo; Arabic at 1600 px two carriers | `shots/before/toolbar-en-1600.png`; `toolbar.mjs` output | major | the experiment part never narrower than its controls (only the name truncates, `clamp(7rem, 11vw, 15rem)`); the tools scroll sideways when the window is too narrow instead of overlapping; Simulate stays in view outside the scroll area. Checked at 1366/1600/1920 px, both languages: nothing covered |
| F11 | Network Planning | drawer tab **Re-evaluate from the cache** | `ReferenceError: Cannot access 'F' before initialization` on every opening: the immediate watcher wrote `result` before its `const` declaration (temporal dead zone); Vue caught it, the form still filled | live sweep console; `ReevaluatePanel.vue:56` | minor | `result` declared before the watcher; e2e checks the tab opens without a script error |
| F12 | Reports & Export | **Report sections** | 11 checked, disabled checkboxes suggested a section choice that does not exist (every report holds every section; legacy parity had none) | `ReportsPage.vue:191` | minor | a plain list with check marks; the existing note says the report is always complete |
| F13 | Analysis › Validation | category "Analytical verification" | "Not yet served by this interface", while the engine experiments E1–E3 are shown on the same tab | `analysis.validation.categories.analyticalEvidence` | minor | points to the experiments shown below and to `docs/validation.md` §§1–2 |
| F14 | 6G Roadmap | fallback of an unknown result block | "not shown in the prototype" (unreachable with today's `configs/roadmap.yaml`: all four metrics have views) | `roadmap.result.unknownMetric` | minor | says the configuration names a block the studio has no view for |
| F15 | Analysis › A/B | (unused text) | "… not exposed by the interface yet" — an orphan key, never shown | `analysis.ab.config.notCompared` | minor | removed |
| F16 | Network Planning | empty state | "Plans are recorded by scripts/plan_sites.py" only — no pointer to the UI path | `planning.noPlans` | minor | names the Studio's automatic planning as well |
| F17 | Studio, Projects, Study Area, Data | legitimately disabled controls | Vuetify's disabled buttons take no pointer events, so their titles never showed: Simulate (four conditions), Save (errors), the newest run's report, Save as / Rename / Duplicate / Duplicate as candidate 6G / Delete (menu), Place on rule roofs, Open as a new experiment, Import stations, Distribute; Run again (three conditions), Compare, View (antenna placement), Open as experiment (non-network kinds); Create study area; archive export, check and import | live sweep (Run again, Compare, Open as a new experiment disabled with no visible reason) and the review of every `disabled` binding (the rest) | major | `ExplainedAction` (focusable wrapper, tooltip on hover and focus, `aria-describedby`) with the actual prerequisite from `features/*/reasons.ts`; menu items show the reason as their subtitle (section 3) |
| F18 | shell | keyboard shortcut list | registered keys missing: F (fit), C (candidate roofs), Shift+A, I, Shift+? itself; no word on which screen a key acts | `ShortcutsDialog.vue` vs `useShortcuts` registrations | minor | listed, with the scope of single keys; a unit test fails when a registered key is not listed |
| F19 | Projects / Data | archive import | the prerequisite (the archive's study area configured here with the same centre, receiver area, margin and OSM snapshot) was not stated before an import, and the refusal came as the server's English text in the Arabic interface | `services/archive.py:685` (`area_not_configured`, `area_differs`) | minor | the rule is shown above the file field; `area_not_configured`, `area_differs`, `conflicts`, `busy`, `too_large` and `no_space` are explained in both languages. Verified across two temporary roots (section 7). The limitation itself stays (section 5) |
| F20 | every screen with side panels | folding the start panel (`[`, double-click on the splitter) | `WorkspaceLayout` hid folded panes with `display: none` and let the grid place the rest automatically: with the start panel folded, the viewport (map) dropped into the zero-width first column and the inspector took the whole width (found by the Direction A engineer, relayed by the coordinator; confirmed by the new e2e check failing on the old layout's geometry) | `WorkspaceLayout.vue` (before) | major | every pane on its own grid line (start 1, splitter 2, viewport 3, splitter 4, end 5; rows 1–3 in the centre); e2e: folding keeps the viewport beside the inspector, en and ar |
| F21 | every screen | 46 style rules with an alpha on a theme colour | `rgb(var(--v-theme-x) / a)`: Vuetify 4 stores theme colours as comma triplets, so the browser read `rgb(r, g, b / a)` and dropped the declaration — selected rows (network panel, results drawer, plan and project lists), the splitter hover, the classification-badge and preview-badge tints, the command palette, nav rail and job menu highlights, sheet tables rendered transparent (found by the Direction A engineer, relayed) | 22 files; `grep 'rgb(var(--… /'` | major | `rgba(var(--x), a)` in all 46 rules of Team B's files; measured after: badge `rgba(122, 76, 194, 0.1)`, selected station row `rgba(65, 70, 200, 0.1)`, nav rail `rgba(65, 70, 200, 0.13)`; a unit test scans the production sources. The 47th rule is the lead's (`src/styles/main.css:101`, section 8) |
| F22 | Simulation Studio | draft recovery (A9) | undoing every edit back to the saved state left the autosaved draft on the server, so the next opening offered to "restore" edits the user had taken back (seen on the audit server: a draft differing from the saved file only by `backend`) | `GET …/demo-research-baseline-network/draft` on 8731; `lifecycle.ts` autosave watcher | minor | when the working copy is clean again, the draft this session wrote is deleted after its own write has finished (never overtaking it); a unit test covers both cases (written draft deleted; nothing written, nothing deleted) |

### 2a. Review follow-ups (independent review of Phase 7, relayed by the coordinator)

| ID | Screen | Control / feature | What was wrong | Evidence | Sev. | Fix |
|---|---|---|---|---|---|---|
| F23 | Projects / Data | archive refusals, conflicts and counts (F19 only partly done) | only 6 of the 30 refusal codes had texts: the rest showed the server's English (Arabic: "تعذّر: Not a ZIP archive: File is not a zip file"); conflict reasons rendered in English; the plan, import and export texts had no plural forms ("1 تشغيلات و1 تجارب؛ 0 ملفًا", older than the audit) | `features/data/archive.ts:23-29`, `ArchiveImport.vue` (review) | minor | the service lists its codes (`ARCHIVE_CODES`, 30) and gives every plan conflict a code (`CONFLICT_CODES`: folder, cache entry, file, observation); both languages have a text for each, the item a refusal names is shown as recorded and the server's English as a collapsed technical detail; counts take the CLDR plural form of bns.i18n (`lib/plural.ts`: Arabic six forms, English two). Measured: a non-ZIP file now reads "الملف ليس أرشيف ZIP (‎.bnsproj): لم يُكتب شيء."; the Arabic plan "المنطقة tahrir_bab_al_sharqi_study: تشغيل واحد، تجربة واحدة. للكتابة: لا ملفات. موجود هنا مسبقًا: 56 ملفًا. جديد: لا أرصاد." A backend test fails when a code the service raises is unlisted or has no text in either language |
| F24 | Projects | pending note | every configured area without a database project was labelled "Created here" — also hand-configured ones (the Phase 0 fixture `tahrir_bab_al_sharqi` on a temporary root) | `util.rowsWithPending`, `projects.pending` (review) | minor | the note follows the area's origin (`created_in_studio` from its creation record): "Created in the studio; it becomes a database project with its first scene build", or "Configured in configs/study_area.yaml and not in the studio database: the data import adds a study area once it has a scene, an experiment or a run" (`pendingNote`) |
| F25 | Study Area / Projects | provenance of a created area | an area typed in as a centre and size (New project, New project with this boundary) was recorded as "from a drawn rectangle" in the description and the configuration's comment; a boundary copy did not name its source; the description showed in English in the Arabic header | `services/areas.py:370, :500` (review) | minor | the method is recorded: `entered` (centre and size), `drawn` (rectangle by its bounds, polygon, circle) or `copied` with `copied_from` — checked against the source's rectangle and margin (422 `copy_unknown_area`, `copy_mismatch`), sent by the form only while the copied boundary is unchanged; description and comment say so (keeping the core's "Created in the studio on " marker); the creation record keeps `method`, `copied_from` and the user's own text; `GET /study-areas` gives `creation` (for older records the method is read from the recorded shape, the user's text from the old description); the Projects header shows it translated, the stored English stays as recorded |

Not a product defect, recorded for the lead:
- **E1** `phase4-studio-parity.spec.ts:74` fails on a server whose experiments folder is a copy of `outputs/experiments`:
  the test expects the committed demonstration experiment (1 station, `S1`), the owner's working copy has 4 stations
  (`S1`–`S4`), so `S2` exists after every edit is undone. The check now compares the station list after undo with the
  list before the edits (same intent): 5/5 on both folders (section 7).
- **E2** during the audit `pnpm lint` failed on `src/prototypes/a/shell/CommandStrip.vue:29` (Direction A's file, since
  fixed by its owner); the final `pnpm lint` exits 0 with 2 warnings in `src/prototypes/b/studio/StationsSheet.vue`.

## 3. Disabled controls that remain, with their prerequisite

Every control below is disabled only by a condition the user can see or change; the wrapper (`ExplainedAction`,
`data-reason` attribute) or the adjacent text says which.

| Screen | Control | Disabled while | How the UI explains it |
|---|---|---|---|
| Studio | Simulate (toolbar; Ctrl+Enter) | no experiment open; no carrier selected; no enabled station; validation errors | tooltip and screen-reader text: "Open or create an experiment first." / "Select at least one carrier (Carriers tab)." / "Add or enable at least one station." / "Fix the errors before simulating" |
| Studio | Save, Save as | validation errors (the core refuses them) | tooltip / menu subtitle "Fix the errors before saving" |
| Studio | Rename, Duplicate, Duplicate as candidate 6G, Delete (experiment menu) | the experiment exists only as a recovered copy (deleted elsewhere) | menu subtitle "This experiment is not saved as a file (deleted elsewhere): save it as a new experiment first." |
| Studio | report of the newest run | the experiment has no run | tooltip "No run of this experiment yet" |
| Studio | Place on rule roofs | the design is being checked; no roof meets the site rule | tooltip (two texts) |
| Studio | Open as a new experiment | no saved run chosen; the core refuses the run | tooltip "Choose a saved run of this area above." or the core's refusal (also shown above the button) |
| Studio | Import stations from a file | the experiment is not saved as a file | tooltip (as Rename) |
| Studio | Suggest stations (distribution) | no experiment open; no carrier shown | tooltip "Choose the carrier to work on in the toolbar." |
| Studio | Undo, Redo | nothing to undo or redo | standard meaning; shortcut in the title |
| Studio | Simulate dialog: Start; "shown carrier only" | validation errors; no carrier selected; a later start without a time | the dialog's own lines: "Fix the errors before simulating", the start-time field |
| Studio | station editor: bearing, sectors, downtilt | the station's pattern is isotropic (only power applies) | the pattern field beside them (unchanged) |
| Studio | results drawer: Saved run | the experiment has no saved run | the Metrics tab says "No run of this experiment yet" (unchanged) |
| Projects | Run again | a run of the experiment is running or queued; no selected carrier; no enabled station | tooltip with the specific reason |
| Projects | Compare (n) | fewer than two runs selected | tooltip "Select two or more runs to compare them in Analysis" |
| Projects | View in the Studio | antenna-placement run (tables, no map) | tooltip "… open its report." |
| Projects | Open as an experiment | not a network run (single site, antenna placement) | tooltip naming the run's kind |
| Projects | Import legacy data | an import is running | the panel's progress line (unchanged) |
| Projects | process Cancel | the job is already cancelling | the job's state shown beside it (unchanged) |
| Study Area | Create study area | no centre/size or outline; no name; the server is checking; the proposal has errors | tooltip with the specific reason; the errors are listed above it |
| Study Area | Selected outline (form source) | no outline drawn | the drawing hint above the form |
| Study Area | Delete outline, Undo, Redo; Apply observations; Select (building id); Import snapshot; Build | nothing selected / to undo; no observation; no id typed; no file chosen; no snapshot | standard meaning or adjacent text ("No observation recorded…", "An OpenStreetMap snapshot is needed first") |
| Network Planning | Re-evaluate, Compare with the greedy, Count pool | a value outside the backend's range | the field's own error message |
| Network Planning | a selected site in the list | the plan recorded no roof position for it | the row says "No recorded roof position" |
| Analysis | MATLAB: export, compare, record | no TR 38.901 folder; no file or case; already recorded | adjacent texts (unchanged) |
| Reports | export buttons | an export is being built; no run, grid or figure chosen | the selects beside them |
| Data dialog | Build the archive; Check the archive; Import | no area / no file / conflicts listed | tooltip ("Choose a .bnsproj file first.", "The archive conflicts with data already here …") |
| Data dialog | cleanup, backups, verify | another data action is running; nothing to clean | the counts beside them |

## 4. Requirements audit (`traceability.md`, rows marked done)

UI path = what a user clicks; "e2e" names the end-to-end test that exercised it in this audit (section 7).

| Row | UI path | Proof here | Verdict |
|---|---|---|---|
| P1 | Projects › New project → Study Area form → Create → snapshot import or fetch → Build | e2e `phase7-projects-register` (areas), `study-area-write` (temporary root) | usable (fetch not exercised: it needs the internet) |
| P2 | Study Area › Observations → building → method, height, photo → Apply | `study-area-write`, `phase5-data-photo` | usable |
| P3 | Studio › Carriers (presets locked, custom carriers refused by the core) | `studio-lifecycle` ("a refused carrier is explained") | usable |
| P4 | Projects › select runs › Compare → Analysis (comparability check) | `phase4-analysis-comparison` | usable |
| P5 | engine | unchanged; `-m engine` not needed (nothing near the engine changed) | — |
| P6, P7 | Studio › Simulate (job), results drawer, result layers | `studio-lifecycle`, `phase4-studio-parity` (mocked job), `screens` (recorded results); real run gate opt-in, not run | usable |
| P8 | Studio › results › CDF; Reports › exports (CSV/JSON) | `phase4-studio-parity`, `phase4-reports-exports` (temporary root) | usable |
| P9 | Analysis › Validation | `phase4-analysis-validation` | usable |
| P10 | Network Planning (saved plans, re-evaluation); Planning › **Automatic planning** → Studio | `phase4-planning-plans`, `studio-integration`, `phase7-functional-completion` | usable; the Planning toolbar now reaches the Studio's planning (F5) |
| P11 | Planning › drawer › Genetic algorithm | `phase5-planning-tools` | GA usable; 8×8 beam steering deferred, not shown anywhere in the UI |
| P12 | Analysis › Comparison (one run, runs, A/B) | `phase4-analysis-comparison` | usable |
| P13 | 6G Roadmap (stages, notes, site reuse) | `phase4-roadmap-notes` (temporary root) | usable |
| P14–P16 | Reports (report, limitations, classification) | `phase4-reports-exports`, `phase7-functional-completion` (sections list) | usable |
| P17 | Studio › Settings › source of a value; Reports › Parameters | `studio-integration` | usable |
| P18 | Analysis › Validation › MATLAB | `phase4-analysis-validation` (export; compare skipped without a case) | usable as far as this computer holds a case |
| U1 | every edit, SSE events | `screens` (event stream), `concurrency-multitab` | usable; the row's status text ("prototype (P1) … SSE in P2") is outdated (section 8) |
| U2–U4 | server; database; Study Area drawing | `screens`, `study-area-validation` | usable |
| U5 | Studio preview, rule roofs, automatic planning, distribution; Planning › Approximate placement | `studio-preview`, `phase5-studio-planning-tools`, `phase7-functional-completion` | usable (F6) |
| U6 | seven screens, settings as a dialog | live sweep | usable; the row still says "prototype (P1)" (section 8) |
| C1 | Arabic default and English | live sweep in both, `i18n.spec`, `functional-completion.spec` | usable; row says "prototype (P1)" (section 8) |
| C2 | Projects › Run again, processes, cancel | `phase4-projects-history` (mocked job) | usable |
| C3–C7 | cache, manifests, classification, profiles/backend, height sensitivity | `phase4-studio-parity`, `phase4-analysis-comparison` | usable |
| A1 | Undo/Redo in Studio and Study Area | `phase4-studio-parity`, `study-area-write`, `phase7-functional-completion` | usable |
| A2 | offline basemap | `offline` | usable |
| A3 | Projects › Import / Export (now); Settings › Data › Archives | `phase7-projects-register` (archives), `phase5-data-archive`; cross-root refusal (section 7) | usable, with the stated prerequisite (F19, section 5) |
| A4 | Studio › Import stations from a file | `phase5-studio-station-import` | usable |
| A5 | Reports › GeoTIFF, GeoJSON | `phase4-reports-exports` | usable |
| A6 | Studio checks, WRC-27 warning | `phase5-studio-templates`, `studio-lifecycle` | usable |
| A7 | shortcuts, palette | `screens`, `phase7-functional-completion`, unit test of the list | usable (F18) |
| A8 | audit rows written on every studio write | backend tests only | stored; **no endpoint or screen lists the audit log** — the requirement's text does not ask for a viewer (section 8) |
| A9 | drafts and recovery | `studio-lifecycle` | usable |
| A10 | Analysis › A/B difference | `phase4-analysis-comparison` | usable |
| A11 | Studio inspector › profile; Planning › profile | `phase5-studio-planning-tools`, `phase5-planning-tools` | usable |
| A12 | observations with photo | `phase5-data-photo` | usable |
| A13 | Studio › New from template; duplicate as candidate 6G | `phase5-studio-templates`, `phase4-studio-parity` | usable |
| A14 | Reports › figures | `phase4-reports-exports` | usable |
| A15 | theme switch | live sweep (top bar, palette, settings) | functional; visual design is gate B |
| A16 | Settings › Data › Storage | `phase5-data-storage` | usable |
| A17 | Simulate › Start later | `phase4-studio-parity` (dialog) | usable |
| A18 | change journal only | — | deferred by the specification; not shown in the UI |

## 5. Deferred or not built (stated, not presented as done)

| Item | Status | How it is labelled |
|---|---|---|
| P11 8×8 array with beam steering | proposal awaiting the owner's ten decisions (`docs/proposals/8x8-beam-steering.md`); nothing implemented | not shown in the UI; `phase5-advanced.md`, `traceability.md` |
| A18 sync through a server | boundary and change journal only, by the specification | not shown in the UI |
| Full copy of a project (area + data + experiments + runs) | not built; no requirement asks for it. Runs are immutable records of their own area; copying them under another area would fabricate history | the Projects button is "New project with this boundary" and its tooltip says exactly what is and is not copied |
| Import of an archive whose study area is not configured here | refused by the backend ("create it with the same definition first"); creating the area from the archive's definition would import an area definition (and possibly its approval state) from another computer: an owner decision | the rule is stated before import; the refusal is explained in both languages |
| Choosing report sections | not a requirement (legacy parity had none) | the report states it always holds every section |
| Audit-log viewer (A8) | not built; the rows exist | — (section 8) |

## 6. For the redesign (gate B): user-visible controls and flows added or changed

Logic lives outside the components (stores, composables, pure modules), so the approved direction can restyle them:

| Where | Control / flow | Logic |
|---|---|---|
| Projects toolbar | **New project** (outlined, Plus) → Study Area draw tab, form focused | `features/projects/projectActions.ts` (`newProject`), `study-area/store.createPending` |
| Projects toolbar | **Import** (text, FolderInput) → dialog `ProjectArchiveDialog` (import) | `features/data/archive.ts` (`useArchiveImport`) |
| Projects header | **New project with this boundary** (text, FolderPlus) → form filled with the boundary | `projectActions.sameBoundary`, `copyName`, `boundaryOf` |
| Projects header | **Export** (text, Download) → dialog (export of the selected project) | `archive.ts` (`useArchiveExport`) |
| Projects list | pending row note ("added to the studio database by the next data import") | `util.rowsWithPending` |
| Projects palette | New project, Import a project archive, New project with this boundary, Export this project | `ProjectsPage` commands |
| Planning toolbar | **Approximate placement** (text, Sparkles), **Automatic planning** (outlined, Play), with explanatory titles; palette commands | `features/planning/studioLink.ts`, `studio.request` |
| Studio | the request opens the results drawer's Automatic planning tab, or the network panel with the distribution open | `ResultsDrawer`, `NetworkPanel`, `StationSources` watchers |
| Studio toolbar | experiment name truncates to `clamp(7rem, 11vw, 15rem)`; tools in a sideways-scrolling area; Simulate outside it | `StudioPage`, `ExperimentBar` |
| Studio, Projects, Study Area, Data | `ExplainedAction` around legitimately disabled buttons; menu-item subtitles with the reason | `components/ExplainedAction.vue`, `features/{projects,studio,study-area}/reasons.ts`, `studio/useReasons.ts` |
| Data dialog and Projects dialogs | archive panels split into `ArchiveExport` and `ArchiveImport`; the area rule; translated refusals | `archive.ts` (`archiveFailure`) |
| Reports | section list with check marks (no checkboxes) | — |
| Status bar | **Design under review** badge, focusable, truthful tooltip | — |
| Every screen | panes on explicit grid lines (folding a panel never moves the others); alpha on theme colours written `rgba(var(--x), a)` | `components/WorkspaceLayout.vue` |
| Simulation Studio | undoing every edit removes the autosaved draft | `features/studio/lifecycle.ts` |
| Data dialog and Projects dialogs (F23) | a refusal: translated text, the named item, the server's English in a collapsed "Technical detail"; conflict reasons translated; counts in plural forms | `features/data/ArchiveFailureNote.vue`, `archive.ts` (`archiveFailure`, `conflictText`, `planText`, `importedText`, `builtText`), `lib/plural.ts` |
| Projects list (F24) | the pending note names its reason by origin (created here / configured by hand) | `util.pendingNote` |
| Study Area new-area form (F25) | a note while the form holds a copied boundary ("The boundary of X … recorded as copied") or after it was changed ("… recorded as an entered centre and size") | `study-area/store.copySource`, `copiedFrom` |
| Projects header (F25) | for an area created in the studio: how it was made, translated, and the user's own note; for a configured area: its description as written | `study-area/creation.ts` (`creationText`) |
| Shortcut list | F, C, Shift+A, I, Shift+? rows and the scope note | — |

## 7. Tests added and checks run

### Tests added (regression tests of the findings)

| Test | Covers |
|---|---|
| `frontend/tests/unit/functional-completion.spec.ts` (19) | no catalogue text in either language names an availability phase or a prototype, and no production source references `PhaseButton` / `comingInPhase` (F1–F8, F13–F15); `ExplainedAction` disables, takes focus, describes and shows the reason, and leaves an available control alone (F17); every reason function of Projects, Studio and Study Area (F17); `copyName`, `boundaryOf`, `useProjectActions` (F1, F4); `rowsWithPending` (F9); `usePlanInStudio` (F5, F6); `archiveFailure` in both languages (F19); every key a screen registers is in the shortcut list (F18); no `rgb(var(--x) / a)` in the production sources outside `src/styles` (F21) |
| `frontend/tests/unit/studio-review.spec.ts` (+1) | a draft written for edits that were all undone is deleted; a clean copy that wrote none deletes nothing (F22) |
| `frontend/tests/unit/planning-phase5-components.spec.ts` | VTooltip stubbed for DistributePanel's explained button (no behaviour change) |
| `frontend/tests/e2e/phase7-functional-completion.spec.ts` (17; read-only server) | no screen shows a phase or prototype text or a phase-disabled control, ar and en (F1–F8, F13, F14); New project opens the form, nothing created (F1); New project with this boundary fills the exact rectangle, the backend's proposal agrees, nothing created (F4); Import and Export dialogs with the area rule (F2, F3, F19); Planning opens the Studio's automatic planning and distribution (F5, F6); the Studio toolbar paints no control over another at 1366 and 1600 px in en and ar, the experiment menu opens, Simulate stays in view (F10); folding the start panel keeps the viewport beside the inspector, en and ar (F20); Simulate explains a missing station and recovers after undo (F17); Compare and Run again explain themselves (F17); Reports' section list has no inputs (F12); the re-evaluation tab opens without a script error (F11); the shortcut list and the status bar statement (F7, F18) |
| `frontend/tests/e2e/phase7-projects-register.spec.ts` (2; temporary roots) | New project creates a study area listed at once (pending when the database has other projects, F9); New project with this boundary creates a copy with exactly the original's centre, receiver size and margin and nothing else (F4); Export and Import from the Projects screen, archive downloaded, checked and imported idempotently (F2, F3) |
| `frontend/tests/e2e/phase4-studio-parity.spec.ts` (changed) | the rule-roof undo check compares the station list after undo with the list before the edits instead of assuming the committed demonstration's single station (E1) |

### Checks (2026-11-29; servers on ports 8731–8737 with their own data, never 8600)

Servers: 8731 read-mostly (own data folder, a copy of `outputs/experiments` — the owner's working copy, real runs read
only); 8735 the same with the committed demonstration experiment; 8732, 8736 and 8737 `serve_temp_root.py`; 8733
`serve_phase5_root.py`; 8734 `serve_phase4_root.py`. The frontend was built only into the scratch folder.

| Check | Result |
|---|---|
| `uv run pytest` (full default selection) | 1,528 passed, 1 skipped, 76 deselected (12 min 29 s); run before the frontend-only fixes F20–F22; no backend or core file had changed then (the review follow-ups F23 and F25 changed the backend later: the full run after them is in the next table) |
| `uv run pytest -m app` (Streamlit, unchanged) | 66 passed |
| `uv run pytest -m engine` | not run: nothing near the engine, the radio system or a configuration changed |
| `uv run python backend/tools/phase4_regression_check.py --out <scratch>/phase4-regression-check.json` | 27 workspace runs compared (all), 660 arrays, 0 differing; 1,757 summary values, 0 mismatches; 20 fields recorded only by newer code (as in Phase 4). The committed JSON was not touched |
| `uv run ruff check backend` | all checks passed |
| `pnpm typecheck` | clean |
| `pnpm lint` | exit 0: 0 errors, 2 warnings (attribute order) in `src/prototypes/b/studio/StationsSheet.vue` (Direction B). An earlier run failed on a Direction A file since fixed by its owner; `eslint` over the production code and tests was clean throughout |
| `pnpm test` (vitest) | 37 files, 217 passed (197 before the audit + 20 new) |
| Playwright, full suite on 8731 (final build, after every fix) | 81 passed, 12 skipped (11 temporary-root tests, run on their own servers below, and the opt-in real-run gate `studio-gate`), 0 failed. Earlier full runs in this audit: the baseline before any change 63 passed / 1 failed (E1); one run with a first-load timing failure of `studio-lifecycle` (canvas not visible within 5 s), which passed 5/5 on its rerun and in every later full run |
| `phase4-studio-parity.spec.ts` after its fix | 5 passed on 8731 (working copy, 4 stations) and 5 passed on 8735 (committed, 1 station) |
| Temporary-root specs (final build) | 8737 (fresh root): `phase7-projects-register` (areas) passed in configuration mode and again in database mode (pending row), `study-area-write` passed; 8733: `phase7-projects-register` (archives), `phase5-data-archive`, `phase5-data-storage` ×2, `phase5-data-photo` — 5 passed; 8734: `phase4-reports-exports` ×2, `phase4-roadmap-notes` ×2 — 4 passed |
| Cross-root archive refusal (ad-hoc script, Projects › Export on 8732 → Projects › Import on 8733) | en: "The archive's study area e2e_area is not configured on this computer. Create it with the same definition first …; nothing was written." ar: the same in Arabic |
| Studio toolbar geometry (1366/1600/1920 px, en/ar) | before: covered controls at 1366 and 1600 px; after: none covered, Simulate in view |
| Eager start-up payload (`index.html` assets, gzip level 6, as `tests/perf/frontend.perf.ts`) | 370.2 kB at HEAD (built from `git archive HEAD`) → 375.5 kB with the audit (+5.3 kB): the new texts in both languages (all locales are eager by design) and the shared `ExplainedAction` (~1 kB). First paint and blocking time were not re-measured |
| Computed colours after F21 (8731) | classification badge `rgba(122, 76, 194, 0.1)`, selected station row `rgba(65, 70, 200, 0.1)`, nav rail `rgba(65, 70, 200, 0.13)` |
| HTTP 5xx | 0 in the access logs of 8731 (29,315 lines) and 8735; the temporary-root servers log no access lines (their logs hold only Windows connection-reset notices when the browser closes the event stream) |

### Checks after the review follow-ups F23–F25 (2026-11-29)

| Check | Result |
|---|---|
| New tests | `backend/tests/test_phase7_audit.py` (11): every refusal code raised is registered and every plan conflict carries a registered code; every code has a text in en and ar; entered, drawn and copied boundaries recorded truthfully (description, comment, record, API); a copy that is not its source's boundary, or of an unknown area, is refused and nothing written; an older record's method from its recorded shape. `frontend/tests/unit/functional-completion.spec.ts` (+7, 26 in all): refusals by code with the item and the English detail, the fallback, conflicts by code, CLDR forms against bns.i18n's rule, the Arabic and English plan/import/export texts, the pending note by origin, the copy recorded only while unchanged, the translated creation text. E2E: `phase7-projects-register` checks the recorded `entered` and `copied` methods, the copy note and the header; `phase5-data-archive` asserts the translated refusal |
| `uv run ruff check backend` | all checks passed |
| Affected backend tests (`test_phase7_audit`, `test_areas_create`, `test_phase5_archive`, `test_phase5_data_api`, `test_contract`) | 126 passed |
| `uv run pytest` (full, after every backend change) | 1,539 passed, 1 skipped, 76 deselected (7 min 34 s) |
| `pnpm typecheck`; `pnpm lint`; `pnpm test` | clean; exit 0 (0 errors); exit 0, 37 files, 224 passed. The API client was regenerated with `pnpm gen:api` (`StudyAreaCreation`, `copied_from`) |
| E2E on the rebuilt scratch dist | 8731 `phase7-functional-completion` 17 passed; 8734 (fresh temporary root, the list from the configuration) `phase7-projects-register` (areas) and `study-area-write` 2 passed; 8732 (temporary root with a database project, pending path) `phase7-projects-register` (areas) 1 passed; 8733 `phase7-projects-register` (archives), `phase5-data-archive`, `phase5-data-storage` ×2, `phase5-data-photo` 5 passed |
| UI checks (ad-hoc scripts) | Projects › Import of a non-ZIP file: ar "الملف ليس أرشيف ZIP (‎.bnsproj): لم يُكتب شيء.", en "The file is not a ZIP archive (.bnsproj): nothing was written.", detail "Not a ZIP archive: File is not a zip file"; Arabic export and plan texts as quoted in F23 |

## 8. For the lead (lead-owned files, open questions)

**`traceability.md` (lead-owned), rows whose status text no longer matches the code:**
- U1: "prototype (P1): instant local edits with undo/redo; job state polled (SSE in P2)" — edits are saved through the
  API with drafts and conflict handling (P3), the event stream reconciles (P2).
- U6: "prototype (P1)" — seven screens and the settings dialog; every toolbar action is functional (this audit).
- C1: "prototype (P1)" — Arabic default and English, the same keys and no phase texts enforced by tests.
- §8 and §10 (engineering rows): "done in the prototype" / "prototype (P1)".
- A3: add "reachable from Projects › Import / Export; an archive's study area must be configured here with the same
  definition (owner decision open, section 5)". P10 and U5: add the Planning toolbar's way into the Studio's planning
  and distribution. A8: "stored; no endpoint or screen lists the audit log".
- A line for this record (`phase7-functional-completion-audit.md`).

**`src/styles/main.css` (lead-owned), line 101** — the text-selection colour is dropped by the browser for the reason of
F21. Exact change:

```diff
   ::selection {
-    background: rgb(var(--v-theme-primary) / 0.28);
+    background: rgba(var(--v-theme-primary), 0.28);
   }
```

The unit test of F21 leaves `src/styles/**` out because it is the lead's; once the line is changed, drop
`'!../../src/styles/**'` from its glob so the whole production source is checked.

**Missing translation keys reported at run time** (`studio.reasons.checking`, `pickRun`, `noExperiment`): the code using
them was written a few minutes before the texts were added; both catalogues hold all three, and the key scan of every
literal `t()` / `te()` call finds 0 missing in either language.

**Stray empty files in the repository root** (`{`, `out.push([a`, `$(grep`, and later `m.type()`): very likely mine.
Their names match arrow functions (`=> {`, `=> out.push([a, b])`, `(m) => m.type()`) that stood inside quoted strings of
my shell commands; the shell tool evidently still treated the `>` as a redirection into the repository root (its
working directory). The coordinator removed the first three; I removed `m.type()`. My last edits went through files
written with the editor, never through shell strings.

**Direction prototypes** (`phase7-prototypes.md`): Direction A mounts the production `StationSources`; it now carries the
explained buttons and opens the distribution on the studio store's `request` (no prop or event changed). The new
controls of section 6 are what gate B must carry.

**Open decisions for the owner** (nothing built for them): (a) may an archive import add its study area's definition
when this computer lacks it, and with which approval state; (b) a full project copy (no requirement asks for one);
(c) an audit-log viewer for A8; (d) the Studio toolbar holds more controls than fit below about 1,900 px — the scroll
fallback keeps every control reachable, the redesign decides what to group or hide; (e) F25: three areas in the owner's
`configs/study_area.yaml` (`zxczxczx`, `zxczxczxc`, `hdhdhdhd`) were typed in as a centre and size (their creation
records show it) but their comment and description say "from a drawn rectangle"; the studio never rewrites the
configuration, and the interface now shows "entered" for them from the record. Correcting the three texts is the
owner's edit.

**Housekeeping:** while measuring the toolbar, screenshots were written by mistake to `C:\c\Users\dev\AppData\Local\
Temp\claude\…\scratchpad\p7-functional\shots\after\` (48 PNG files under `C:\c`, a path-conversion slip of the shell);
the removal was refused by the session's safety check, so the folder `C:\c` is left for the owner to delete. Nothing
else was written outside the scratch folder and the files listed in section 6.
