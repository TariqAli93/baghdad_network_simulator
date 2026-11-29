# Local Web Studio — Phase 5: advanced features (2026-11-29)

Gate (roadmap): **documented assumptions, classifications, performance**. Conditions of 2026-11-29: the adopted
features complete, independent review, scientific regression, backend and frontend tests, security and concurrency
tests, import/export and recovery verified, measured performance, documentation and traceability, incomplete or
deferred extensions stated honestly. Part records: `phase5-planning.md`, `phase5-data.md`,
`phase5-studio-projects.md`; assumptions §§13–15 (provisional); the 8×8 proposal `docs/proposals/8x8-beam-steering.md`.

## A1–A18 audit (against the specification §7 and the code, not the assignments)

| Item | Specification | Status | Where / evidence |
|---|---|---|---|
| A1 | undo/redo for stations, technologies, area, heights | done | Studio store (P3); area drawing and observation edits (P3) |
| A2 | offline PMTiles for Baghdad, other areas when online | done | Baghdad archive (P2); a new area's basemap prepared only on confirmation, never replacing a file (P5) |
| A3 | `.bnsproj` export and import | done | `services/archive.py`: checksummed `EXPORT.json`, staging and rollback, attacks refused, GBA excluded, idempotent (`phase5-data.md`) |
| A4 | station import CSV, GeoJSON, KML | done | `bns.app.station_import` through the core's placement; Studio preview, one undoable edit |
| A5 | GeoTIFF grids, GeoJSON stations | done | P4 (`phase4-export-check.json`) |
| A6 | live validation incl. WRC-27 range and non-comparable runs | done | P3 checks; WRC-27 warning (P5, `configs/spectrum.yaml`, ITU-RES256); comparability (P4) |
| A7 | keyboard shortcuts and palette | done | `composables/shortcuts.ts`; Studio: A, V, G, M, F, C, Delete, Ctrl+Enter, Ctrl+S, Ctrl+Z/Y, 1–5 (by key code), Ctrl+K, Alt+1–7 |
| A8 | audit log with differences | done | P3 |
| A9 | autosave and recovery | done | P3 drafts |
| A10 | A/B comparison with a difference map | done | P4 |
| A11 | elevation and line-of-sight profile | done | `bns.geospatial.profile`; Studio inspector → map point; flat ground |
| A12 | field heights with photo and note, by priority | done | observations (P3); photos checked by content, metadata stripped (P5) |
| A13 | templates: research baseline, sensitivity | done | baseline and rain-rate templates (P5); height-model variants as a sensitivity case: owner's decision |
| A14 | publication figures SVG, 300 dpi PNG | done | P4 |
| A15 | dark mode (optional) | done functionally | light, dark, system (P1); the visual design is Phase 7 |
| A16 | storage panel and cleanup | done | `services/storage.py`: regenerable data only, recycle batches, refused while a run is active |
| A17 | scheduled runs, sleep stated (optional) | done | `jobs.not_before`; the Simulate dialog's statement; restart, two servers, cancel, time zones tested (P4 closure) |
| A18 | sync extension boundary and change journal (no server) | done (boundary only) | append-only change journal (P2); sync through a server is not built, by the specification |
| P11 | GA; 8×8 array with beam steering (optional) | GA done; **8×8 awaiting approval** | `bns.optimization.genetic`; the 8×8 proposal lists ten decisions; nothing implemented |
| U5 | faster placement | done | preview (P3), rule roofs (P4), automatic planning (P4), hexagonal distribution with roof snapping (P5) |

## Performance measured on this PC (development machine, 16 logical CPUs)

| Measurement | Value | Record |
|---|---|---|
| GA vs greedy on 20/40/80 candidates, 405 cells, 3.5 and 28 GHz | GA (one thread) 0.82–1.68 s, peak 1.7–2.4 MiB, 273–485 evaluations; greedy 0.04–0.30 s; GA on four threads 0.93–1.74 s (no gain) | `phase5-planning-bench.json` (`scaling`; 40 and 80 candidates pool three plans' candidates: a timing workload) |
| GA quality vs greedy on the 28 saved plan/band cases (seed 42) | never worse; equal on all 12 valid plans; better in 3 of the 16 cases of invalidated plans (comparison only); greedy and GA together 0.85–3.51 s | same (`ga_vs_greedy`); the reviewer's re-run matched 28 of 28 |
| Hexagonal distribution | 0.053–0.055 s per carrier; NLOS UMa radius 3,260 m (1.8 GHz), 1,537 m (3.5), 706 m (8), 511 m (15), 371 m (28) | same (`distribution_and_profile`) |
| Line-of-sight profile | median 16.25 ms, max 28.61 ms over 50 profiles in a scene of 2,521 buildings | same |
| Project export (study district) | 46.6 MB, 3,629 files (35 runs, 6 experiments, 1,611 cache entries, four scene builds) in 5.96 s including the import check (2.85 s alone) | `phase5-data-check.json` |
| Server start-up integrity check | 0.021 s (sizes only; hashing in the background); 0.405 s when hashing 200 files / 419 MB; server start 0.121 s | same |
| Cleanup offer on this PC | 121 of 2,170 cache entries (10.1 MB) unreferenced; referenced entries, runs, experiments, raw data, backups and scenes never offered | `phase5-data.md` |

## Independent review (2026-11-29)

A read-only review of the Phase 5 work (`fd88bce..e9851bd`, plus A17 and the WRC-27 core) found no critical and 9
major findings, all in data management, and several minor ones. It verified as correct:
- name attacks (fullwidth solidus, NFKC, streams, UNC, drives), symlinks, the schema and idempotent re-import;
- KML XXE and billion laughs; recycle restore; the basemap confirmation;
- the WRC-27 bands and the templates; nothing of the 8×8 proposal in code;
- the GA's determinism (28 of 28 identical on a re-run); the profile against a hand case (r1 4.5679 m, ν 2.1579,
  J 19.66 dB); the cell radius closing the link budget; the hexagonal coverage; the storage figures.

| Finding | Severity | Resolution |
|---|---|---|
| A refused archive was partly written | major | names refused (trailing dot or space, device names, colons, case collisions); `database.json` checked first; staging and rollback under the import lock (`682f1fe`) |
| A scene build changed in place | major | a scene variant folder is written whole, skipped when identical, refused otherwise |
| Archive area not checked for runs and experiments | major | every run and experiment parsed through `bns`; area, folder and id required |
| Forged path-gain cache entries accepted | major | only keys an imported run names, with shard, key and checksum matching and the key recomputed from the job |
| Photo checks bypassed on import | major | imported photos checked and stripped like uploads |
| Metadata left after the first scan | major | JPEG primary image only (APPn, COM, JPGn dropped, nothing after EOI); PNG chunk whitelist |
| GBA heights leaving in experiments | major | GBA-derived experiments excluded and named in `EXPORT.json` |
| Cleanup could recycle needed entries | major | every run and validation manifest scanned at any depth; refused while a run is active or a job queued or running |
| A failed cleanup left an orphan batch | major | journal written first and per item; failed moves undone, or a restorable incomplete batch |
| GA limits (population 2 grew to 500; penalty 0) | minor | checked in the core, 422 (`54702d9`) |
| Hypothetical station height unbounded | minor | bounded by the scene's tallest building; no invented range (`dbf363d`) |
| `created_in_studio` trusted a description | minor | `origin: studio`, or the description and the studio's creation record (`6ca8445`) |
| Other minors (malformed uploads, zip-bomb totals, scheduled jobs blocking builds, start-up hashing, basemap race, restore checks, documentation claims) | minor | fixed (`682f1fe`) |

**Remaining limit (stated):** the database never deletes a run (revision 0005). If an archive import fails after
the importer recorded a run, that run and its folder stay, the error names it, and importing the archive again
completes the import; everything else is rolled back.

**Found while integrating:** the Studio logged an error on every load (the distribution overlay deep-watched the map
instance; `2682e8e`); a user-created area broke the translation test (`c967d05`); 11 backend tests and 1 Streamlit
test read the demonstration experiment the user had edited in the studio. They now read the committed version
(`tests/fixtures`, `82619c8`); the user's file is untouched.

## Checks (2026-11-29, after all fixes, at `a032bf7`)

- `uv run pytest`: 1,502 passed, 1 skipped; `-m app` 66 passed; `-m perf` 3 passed; `-m engine` 7 passed (real
  Sionna RT); `ruff check backend` clean.
- Frontend: typecheck and lint clean; `pnpm test` 176 passed; `vite build` ok; API client regenerated, contract test
  passing.
- Playwright on a temporary server: 64 passed, 10 skipped, no server error. Temporary-root specs on their own servers:
  Phase 5 data 4, Phase 4 reports and roadmap 4, study-area write 1, all passed. The remaining skips are the opt-in
  real-run gate and specs whose data that server does not hold.
- Scientific regression unchanged: `phase4-history-check.json`, `phase4-regression-check.json` (637 arrays
  bit-identical), engine 7. Nothing in Phase 5 changed the engine, the radio system or a configuration value.

## Deferred or incomplete (stated, not hidden)

- **8×8 beam steering (P11, optional):** proposal and test plan only. Ten decisions are the owner's (approval beyond
  decision C5, codebook, power normalisation, interference rule, bands, sites, convergence run, wording, references).
- **A18:** only the boundary and the change journal exist (P2); sync through a server is not built, by the specification.
- Analysis minors from P4: side-by-side band maps, a pinned reference within one run, the LOS-probability figure.
- The GA gains nothing from threads (no process pool was added). The distribution's R is noise-limited: one station
  at 1.8 and 3.5 GHz over 1 km² is a starting suggestion, not a result. The profile assumes flat ground.
- Owner decisions open: height-model variants as a sensitivity case; the GBA values in `docs/building-height-data.md`;
  regenerating the fieldwork P2 list; the Phase 1.1 redesign brief text.

**Gate: met** for the adopted features (A1–A18 as specified, GA, U5); the 8×8 extension deferred as stated. Next: Phase 6, performance
and technical optimisation.
