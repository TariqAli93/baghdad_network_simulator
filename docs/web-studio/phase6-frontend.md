# Local Web Studio — Phase 6: frontend performance and technical cleanup (2026-11-29)

Brief §18: "Performance improvements must be evidence-driven." Everything below was measured in Google Chrome 158
(Playwright, channel `chrome`, 1366×768) against a studio of my own on 127.0.0.1:8681 (temporary database and
experiments folder, the repository's runs, scene datasets and offline basemap), serving a build from a scratch folder.
Numbers come from `docs/web-studio/phase6-frontend-perf.json` (raw samples, CPU load at the start of every series, the
state of the user's studio). Nothing here is an estimate; where something was not measured, the reason is given.

Machine: Intel Core i5-14400F (16 logical CPUs), 31.8 GB, NVIDIA GeForce RTX 3060, Windows 11 Pro 10.0.26300, Node 22.22.3.
The user's studio answered on 127.0.0.1:8600 at the start of every series (one `GET /api/v1/health`; nothing else was
sent to it). Every timing series ran under the shared measurement lock.

## The measurement suite

| | |
|---|---|
| Run | `BNS_STUDIO_URL=http://127.0.0.1:8681 BNS_PERF_DIST=<static folder of that server> BNS_PERF_LABEL=<name> pnpm exec playwright test -c tests/perf/playwright.perf.config.ts [--grep startup]` (`BNS_PERF_N` samples, default 7; `BNS_PERF_HEAPSNAP=1` adds heap snapshots; `BNS_PERF_SCRATCH` keeps the CPU profiles) |
| Files | `frontend/tests/perf/` (`playwright.perf.config.ts`, `frontend.perf.ts`, `lib.ts`), its own `tsconfig.perf.json`. The e2e config's `testDir` is `tests/e2e`, so `pnpm e2e` never runs it |
| Output | merged into `docs/web-studio/phase6-frontend-perf.json` under `series[BNS_PERF_LABEL]`; hand-written parts (`series_notes`, `changes`, `left_alone`) are kept |
| Marks | `src/lib/perf.ts`: User Timing marks `bns:*` (map created / loaded / idle; grid requested / loaded / decoded; image posted to and answered by the colouring worker, with its colour and PNG-encode times; image set on the map and the first idle frame showing it; preview sent / answered / refused). Off unless the page was opened with `window.__BNS_PERF__ = true`, which only the suite's init script sets |
| In-page | long tasks (PerformanceObserver), the navigation rail's first render (MutationObserver), an input-ready probe (first task after it that runs within 50 ms), rAF frame sampling, weak references to WebGL canvases, chart containers and workers, object-URL counts; CDP for forced GC, heap and DOM counters, CPU profiles, heap snapshots and emulated latency |

Series in the result file: **before** (Phase 5 code, commit 8d256ce, plus the marks), **after_chunks** (change 1 and the
cleanup only; bundle and startup), **after** (final build), **after_rerun** (startup again on the final build while
another program's python process used about 15 cores; 1.5–1.8× slower in every stage including first paint, recorded
and not used). The startup series of **after** began at 14.6 % / 13.7 % CPU load (cold / warm) against 7.9 % / 6.6 %
before; its map-stage medians are reported but not claimed as gains or losses.

## What was measured (before)

| # | Measurement | Before (median, p95 where useful) |
|---|---|---|
| 1 | Bundle | JS 3,362 kB raw / 1,003 kB gzip in total. **Eager from index.html: 1,966 kB / 564 kB, including `echarts` (670 kB / 228 kB)**. Payload per screen (JS raw/gzip): Projects 1,593/524 kB, Study Area 2,894/871, Studio 3,015/907, Planning 2,891/872, Analysis 2,923/879, Roadmap 1,551/511, Reports 1,554/513 |
| 2 | Startup, Studio, cold | FCP 236 ms, shell rendered 202, shell input-ready 230, map load 538, map idle 860, result layer 1,290; 2 long tasks between FCP and map idle, blocking 147 ms, longest 134 ms. Warm: FCP 156, input-ready 149, map idle 655, blocking 166. Projects cold (`/` without an active project): FCP 228, input-ready 222 |
| 3 | Map interaction (4 stations + 100×100 layer, 2D and 3D) | frame interval 6.1 ms (p95 6.2, max 12.2), 0 frames over 33 ms, 0 long tasks |
| 4 | Station drag → preview on the map | 114.5 ms (p95 118.6) from the last pointer move: 92.5 ms wait to send (the specified 80 ms pause), request 5.5, worker 2.5, map 13. With 250 ms emulated latency 19 of 20 superseded requests aborted, no late answer applied; continuous movement sends nothing until the pointer pauses |
| 5 | Saved multi-site run → first layer | 49 ms (request 28.4 ms in parallel meta + float32 cells, decode 0, worker 3.8 of which colour 0.3 and PNG encode 2.4, map upload 10.7). Layer switch 28 ms. Four layers chosen 40 ms apart under 250 ms latency: 6 of 8 grid requests aborted, only the last layer loaded |
| 6 | Largest grid on this PC | 100×100 cells (40,000 bytes, 16 kB transferred) — 36 valid multi-site runs compared; rendered in 49 ms; JS heap +0.1 MB |
| 7 | Memory, 10 rounds through the seven screens | DOM nodes 5,826, listeners 599, WebGL canvases alive 4 (1 in the document), chart containers 2, workers 7 — all constant from round 2; heap +0.38 MB per round (rounds 2–10), which the snapshot diff (rounds 3 → 10) puts in V8 compiled code; detached DOM nodes 3,034 → 3,034. **No leak** |

## Bottlenecks found and what was changed

### 1. Vendor chunks captured Vue, so ECharts was eager on every screen

Evidence: `vite.config.ts` used `manualChunks(id)` with substring tests, and a rolldown chunk group also takes the
dependencies of what it matches. `vue-echarts` imports `vue`, so the "echarts" chunk contained Vue's runtime
(`@vue/runtime-core`, `reactivity`, `shared`: source maps of the build), index.html preloaded it, and the entry imported
40 bindings from it. Every screen therefore downloaded, parsed and evaluated ECharts and zrender before the application
mounted. The start-up CPU profile showed 203 ms self time in "echarts.js". The "maplibre" chunk also carried Terra Draw
(142.6 kB): `terra-draw-maplibre-gl-adapter` contains "maplibre-gl".

Change: `frontend/build/chunks.ts` (unit-tested) and `vite.config.ts` use rolldown's `output.codeSplitting.groups`
matched by whole package name: `vue` (vue, @vue/*) at the highest priority so no library group can capture it,
`maplibre`, `terra-draw` (both packages), `echarts` (echarts, zrender, vue-echarts), `vuetify` (vuetify, @vuetify/*, and
vite-plugin-vuetify's virtual style modules, so the CSS is unchanged in effect: `vuetify` and `index` CSS keep their
hashed names; nine page CSS files have new hashes at equal sizes, identical once the Vue `data-v-…` scoped ids are
normalised (Phase 6 review m7).

| | Before | After |
|---|---|---|
| Eager from index.html (raw / gzip) | 1,966 / 564 kB (index, echarts, vuetify, shared) | 1,360 / 361 kB (index, vue, vuetify, shared) |
| Projects, Roadmap, Reports JS (gzip) | 524, 511, 513 kB | 321, 309, 311 kB |
| Study Area / Studio / Planning / Analysis JS (gzip) | 871 / 907 / 872 / 879 kB | 668 / 873 / 838 / 846 kB |
| Studio cold: FCP, shell rendered, input-ready (after_chunks) | 236, 202, 230 ms | 196, 158, 187 ms |
| Studio warm: FCP, input-ready (after_chunks) | 156, 149 ms | 144, 133 ms |
| Projects cold: FCP, input-ready (after_chunks) | 228, 222 ms | 204, 189 ms |
| Final build (after): Studio cold FCP / input-ready; Projects cold FCP / input-ready | 236 / 230; 228 / 222 ms | 204 / 196; 196 / 190 ms |

The profile after the change attributes the former 203 ms to Vue (now `vue.js`, 117–188 ms) and leaves ECharts at
7–11 ms self time on the Studio start: the gain is that ECharts is no longer loaded and evaluated before the first
paint, and not at all on screens without charts. (The Projects "before" series started at 21 % CPU load; its gain is
consistent with the Studio's, measured at 7.9 %.)

### 2. The buildings reached MapLibre as a deep reactive proxy

Evidence (Studio start-up CPU profile after change 1): one busy period with `GeoJSONSource._sendWorkerUpdate >
sendAsync` = 134.6 ms — MapLibre serialising the study area's ≈ 2,500 footprints (0.9 MB) for its worker, walking every
property through Vue's proxy traps (`get`, `track`). Vue Query keeps a query's data in `reactive()` unless `shallow` is
set (`@tanstack/vue-query` useBaseQuery), and StudioMap passed `props.buildings` straight to `addSource`/`setData`.

Change: `StudioMap.vue` hands MapLibre `toRaw(props.buildings)` (the map only reads it). Regression test
`tests/unit/studio-map-raw.spec.ts` (failed before the change).

| Studio | Before | After |
|---|---|---|
| `sendAsync` in the start-up profile | 134.6 ms | 11.9 ms |
| Cold: long tasks FCP → map idle, blocking time | 2, 147 ms | 1, 75 ms |
| Warm: long tasks, blocking time | 2, 166 ms | 1, 84 ms |
| JS heap after the Studio settled | 22.5 MB | 20.2 MB |

The remaining long task (median 119–125 ms) is the first render of the Studio screen: Vue component effects ≈ 90 ms,
Vuetify component set-up ≈ 50 ms, MapLibre map creation ≈ 38 ms. Every panel rendered is visible; spreading the first
render over frames is a design question, left to Phase 7.

## Measured and left alone (already fast)

- **Map interaction**: 6.1 ms frames (the display's refresh), no frame over 33 ms, no long task, in 2D and 3D, before
  and after; the profile during a gesture is MapLibre rendering only, no Vue work.
- **Station drag**: ≈ 113 ms from the last pointer move to the preview on the map, ≈ 92 ms of which is the specified
  80 ms pause (spec §5.5, unchanged). Request 6 ms, worker 3 ms, map 9–13 ms. 8 of the 12 scripted positions were open
  ground, refused by the core (rooftop only), as a drop would be.
- **Cancellation**: superseded preview and grid requests are aborted (AbortController in the preview scheduler; Vue
  Query's AbortSignal through the Orval mutator to `fetch`), and late answers are dropped.
- **Result rendering and the largest grid**: 45–49 ms for 100×100 cells; grids travel as float32 binary into typed
  arrays and a Web Worker end to end (colouring 0.3 ms, PNG encode 2.2–2.4 ms off the main thread). MapLibre 6 can take
  an ImageBitmap directly; that would save at most the ≈ 2 ms encode and part of the 10 ms upload: not done.
- **Lazy-loading the Studio's charts** (ECharts behind the CDF and profile tabs): after change 1 ECharts costs 7–11 ms
  on the Studio start and its 202 kB gzip travel over the loopback: not worth a change.
- **zod and the data dialog in the entry chunk**: the whole entry costs 11–14 ms self time at start: left.
- **Memory**: no leak (see table above; the after series repeats it: heap 47.13 MB at round 10 against 47.14 before,
  same counters, detached DOM 3,046 → 3,047).

## Technical cleanup

**Dead code removed** (survey: reachability from `main.ts` incl. dynamic imports and `import.meta.glob`, every exported
name searched in src, tests and configs; every candidate then checked by hand):
- `registerIcons` (`src/plugins/icons.ts`), `LANGS` (`src/i18n/index.ts`), type `ImportRow` (`src/features/data/schemas.ts`):
  referenced nowhere.
- `setStationCarrier` (`src/features/studio/store.ts`): used only by a unit test; the Studio switches a station's carrier
  through the core (`actions.stationCarrier`). That test case now builds the station's own carriers with `newCarrier`
  and keeps its assertions on `newCarrier` and `setStationValue` (used by the app); only the dead function's call went.
- 50 interface texts, removed from both languages (`tests/unit/i18n.spec.ts` still passes): `stage.*` (4), `common.apply,
  save, open, search, details, notAvailable, of, show, hide, collapse, expand`, `settings.version, dataFolder, shortcuts`,
  `units.*` (10; Qty prints units itself), `events.connecting`, `analysis.validation.matlab.import, .folder`,
  `analysis.validation.scope.title`, `data.archives.download`, `planning.reeval.valuesChanged`, `preview.label`,
  `projects.runs.open`, `roadmap.notes.saving`, `roadmap.reuse.carrier`, `studio.run.running, panel.results,
  carriers.status, carriers.generation, carriers.selected, carriers.added, display.candidates, results.rxP5,
  results.otherCarriers, results.cells, results.notTraced, check.placement`. Method: each key looked up as a whole
  literal, as the prefix of a template literal or `'…' +` concatenation (124 dynamic patterns: `t(\`job.${state}\`)`,
  `te(\`studyArea.category.${c}\`)`, `studio.issues.${code}` …), and in backend and tests. Kept although no `t()` names
  them: `roadmap.stages.*`, `roadmap.items.*`, `roadmap.recordedNote` (read directly from the catalogue by
  `features/roadmap/text.ts`).
- One stray empty file my own shell command had created in the repository root was deleted.

**Unused npm dependencies: none.** Every dependency is imported by src, tests or a config (`@types/node`: tsconfig
`types`; `@vue/tsconfig`: tsconfig `extends`; `sass-embedded`: compiles `src/styles/vuetify-settings.scss` for
vite-plugin-vuetify; `eslint`, `typescript`, `vue-tsc`: scripts). package.json is unchanged, so no reinstall was needed.

**Duplicated logic shared:**
- `src/lib/format.ts`: `ghz`, `mhz`, `pct`, `mbps`, `db`, `stamp` — previously defined in `analysis/runs.ts` and
  `projects/util.ts` (`ghz` and `stamp` in both) and copied into 14 components; the identical copies and 4 inline `ghz`
  expressions now import it (CarriersPanel's 4-decimal editor value, ReevaluatePanel's one-decimal `mbps` and the
  command palette's 2-decimal label differ and were kept).
- `errorMessage(e, offline)` in the same module replaces 21 copies (16 files) of the "server offline / backend message /
  error" expression. Two variants existed; the shared one is the variant that shows an `Error`'s message, so the former
  `String(e)` sites no longer prefix a non-API error with its class name ("TypeError: …" → "…"). API errors and the
  offline text are unchanged.
- `categoryLabel` and `roleLabel` (`features/projects/util.ts`): the height-category label (6 components) and the study
  area's role label (3 components).

**Defect fixed (found while measuring):** opening `/studio?run=<id>` in a fresh tab showed the design instead of the run:
the run was applied before an experiment had been chosen, and loading that experiment reset the view.
`pendingRunReady` (`features/studio/data.ts`, unit-tested) makes the run wait until the experiment being opened has
loaded. Projects › View was not affected (it sets the experiment first).

Kept: the generated client (not regenerated), the Phase 1 visual design (CSS unchanged in effect, review m7), RTL
and Arabic.

## Checks (2026-11-29, final source)

- `pnpm typecheck`, `pnpm lint`: clean. `pnpm test`: 192 passed (35 files; 176 at Phase 5, +16 new).
- `pnpm build --outDir <scratch>`: ok, no warning (rolldown prints a `[PLUGIN_TIMINGS]` notice; into a scratch folder, so the user's studio on 8600 kept serving its
  own `frontend/dist`; a plain `pnpm build` writes the same output there).
- Playwright (`BNS_EXPERIMENTS_DIR=<temporary> BNS_STUDIO_URL=http://127.0.0.1:8681`, final build): 64 passed, 10 skipped
  (the nine temporary-root specs and the opt-in real-run gate), 4.1 min. Temporary-root specs on their own servers with
  the same build: Phase 5 data (`serve_phase5_root.py`, 8682) 4 passed; Phase 4 reports and roadmap (`serve_phase4_root.py`,
  8683) 4 passed; study-area write (`serve_temp_root.py`, 8684) 1 passed. My server's access log has no 5xx response;
  the temporary-root servers log at warning level and logged no error or traceback.
- `pnpm exec playwright test -c tests/perf/playwright.perf.config.ts`: 6 passed per series (bundle, startup, interaction,
  drag, result incl. large grid, memory; 10.6 min with heap snapshots).

## Limits and what was not measured

- One PC, loopback only: transfer sizes are reported, but no network latency other than the emulated 250 ms runs.
- The largest grid on this PC is 100×100; larger grids were not measured (none exists).
- Station-drag latency includes the backend's placement and preview compute inside "request" (5–6 ms here); 8 of the
  12 scripted positions were refused by the core, so the distribution has 4 shown moves per series.
- Analysis A/B maps, Planning re-evaluation maps and the Study Area drawing tools were not timed separately: they use
  the same grid path (binary, worker, StudioMap) measured above.
- The measurement marks remain in the code, inert unless the suite enables them.

## Independent review (2026-11-29) and fixes

A read-only review of `8d256ce..0c0c1a1` found no critical or major frontend finding; the minor ones:

- **m1 — a map-idle gain the series notes rule out (corrected).** The warm map idle 655 → 557 ms came from the
  `after` series (13.7 % CPU load vs 6.6 %), whose map-stage medians are not compared (series notes); the same series'
  cold map idle was 903.6 vs 860.1 ms. Neither is claimed; the table above keeps the long tasks and blocking time.
- **m2 — profile-derived numbers without raw data.** `cpu_profile_cold` is empty in the record: the 203 ms ECharts self
  time, `sendAsync` 134.6 → 11.9 ms, the ≈ 45 ms in proxy traps and the 90/50/38 ms first-render split were read from
  the `.cpuprofile` files of the measuring run (kept in the engineer's scratch folder, not in the repository). They
  are stated as profile readings; the long-task and blocking-time medians beside them are in the record.
- **m4 — `toRaw` is shallow.** The gain is the Studio's and Analysis A/B's (the query's own collection); Study Area and
  Planning build their collection from the reactive data, so its coordinate arrays stay proxies there. Not a
  regression, not measured as a bottleneck on those screens; the unit test's description now says so.
- **m5 — a run link could wait forever (fixed).** With the experiment list (or the experiment being opened) failing
  to load, `/studio?run=…` never showed the run. `pendingRunReady` now shows it at once when what it waits for failed
  (`failed`; unit test failed before the fix).
- **m7 — "CSS byte-identical" (corrected above).**

Verified by the review: the chunk build reproduces the recorded file names, has no static import cycles and loads
ECharts only from the `Chart` chunk; none of the 50 removed texts is used literally or through a dynamic key; nothing
depended on the "TypeError:" prefix; the perf marks are inert; every spot-checked number matches the record.
