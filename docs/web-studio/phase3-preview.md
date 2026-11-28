# Local Web Studio — Phase 3: approximate placement preview (U5, spec v2.1 §5.1 step 4)

Branch `feature/local-web-studio`, 2026-11-28. The preview gives instant feedback while stations are placed or
dragged. **It is never a result.** It is not ray-traced and never stored. In the application it is never compared,
ranked or reported as a result, and it is always shown under the badge "Approximate preview (TR 38.901 + footprint
blockage), not ray-traced". The model and its assumptions are recorded in `docs/assumptions.md` section 12
(provisional).

This document is the offline error assessment and the speed record. It compares the preview with ray-traced runs
to show **how rough** it is. That comparison is not a validation of either model.

**Record.** Every number below comes from `docs/web-studio/phase3-preview-check.json`, written by
`uv run python backend/tools/phase3_preview_check.py` (read-only: saved runs and experiments, and a temporary
server process with its own data folder). It was recorded on 2026-11-28 at 06:23:34 UTC on commit `95a12cb`, with no
uncommitted change in the preview code. The record holds the inputs (run ids, the SHA-256 of their manifests and
arrays, the job keys, the experiment files' SHA-256) and every number at full precision. `--markdown` prints the
tables from it.

## Parts

| Part | File | Tests |
|---|---|---|
| Model (no UI, no I/O) | `src/bns/analysis/approximate.py` | `tests/unit/test_approximate.py` (23, of which 2 under `-m perf`) |
| Vectorised TR 38.901 element gain (the scalar function delegates to it) | `src/bns/validation/analytic.py` | `tests/unit/test_analytic.py` |
| API, registered in `bns_studio.main.ROUTERS` | `backend/bns_studio/api/preview.py` | `backend/tests/test_preview_api.py` (8, of which 1 under `-m perf`) |
| Composable, badge, texts | `frontend/src/features/preview/{preview.ts, PreviewBadge.vue, locales/}` | `frontend/tests/unit/preview.spec.ts` (12) |
| Studio integration | `frontend/src/features/studio/StudioPage.vue`, `frontend/src/features/map/StudioMap.vue` | |
| Check behind this document | `backend/tools/phase3_preview_check.py` → `docs/web-studio/phase3-preview-check.json` | |

**In the Studio.**
- A toolbar toggle ("Approximate preview") turns the preview on, in the design view only.
- While it is on, the map shows the preview raster with `PreviewBadge` and its own legend. The layer is the shown
  layer when it can be previewed (received power, SINR, serving station), otherwise SINR.
- `StudioMap` emits `stationDrag` while a marker is dragged, and the preview follows the pointer.
- The preview never appears in the inspector, the results drawer, the metrics or a comparison.

### Model in one paragraph

For every sector a station transmits on the carrier (exactly the propagation jobs `bns.app.workspace.jobs` would
trace), the traced path gain is replaced by `G_tx(direction) − PL_TR38901(d2D, LOS/NLOS)`. Path loss comes from
`bns.validation.tr38901` (UMa for an antenna ≥ 25 m, UMi below, median, d2D < 10 m evaluated at 10 m and
flagged). LOS comes from the building footprints and roof heights (`height_2_5d`, default) or from the footprints
alone (`footprint_2d`). `G_tx` is the TR 38.901 element of the `tr38901` pattern. The rest is the core's own
evaluation, called rather than copied: `ws.radio_inputs`, `ws.loss_db`, `bns.simulation.network.network` →
`bns.analysis.link_budget`, and overlapping carriers as in `ws.other_carriers`.

### API

`POST /api/v1/preview` (JSON: grid metadata with WGS84 corners, label, note, assumptions) and
`POST /api/v1/preview/grid` (`application/octet-stream`, float32 little-endian, rows south to north, headers
`X-Grid-Shape`, `X-Grid-Sha256`, `X-Preview-Approximate: true`, `Server-Timing`). Both take the same body: an
`experiment_id` or an unsaved `config`, a `carrier_id`, a `layer` (`rx_power_dbm`, `sinr_db`, `serving_station`),
optionally `los_rule` and the `stations`. A station with `lon`/`lat` is placed by the core first (`ws.move`: roof
snapping, antenna = roof + mast, the core's refusals as `422 placement_<code>`). Other refusals are `422
no_transmitter`, `invalid_station` (a missing value, which arrives as null, is never filled in),
`preview_unavailable` (outside TR 38.901) and `experiment_unavailable`. Responses carry `Cache-Control: no-store`.

**Design chosen: the grid endpoint answers a drag in one round trip.** The metadata only changes with the experiment,
carrier and layer. The client fetches it with the first request and when the inputs settle; during a drag only grids
travel. A small LRU keyed by the request content (16 previews, float32 layers only) means a metadata request followed
by a grid request with the same body computes once. The alternative of an id plus `GET /preview/{id}/grid` always
costs two sequential round trips. It was not built; the measured cost of a second request is the "metadata + grid"
column below.

## Line of sight: algorithm and its cost

The suggested Shapely STRtree segment query (`tree.query(lines, predicate="intersects")`) was measured on the real
study district (2,521 buildings, one antenna position, every grid cell, best of 3):

| Grid | Segments | Bounding-box candidates | Intersecting pairs | Time |
|---|---|---|---|---|
| 40 × 40 | 1,600 | 185,854 | 16,960 | 169 ms |
| 100 × 100 | 10,000 | 1,162,101 | 106,171 | 900 ms |

Long diagonal segments have large bounding boxes. A station has three sector positions (roof edge), so this misses
the budget several times over.

Used instead:
- The footprints are rasterised once per experiment (1 m squares, 0.16–0.17 s, cached with the context).
- Every segment is sampled at least every metre.
- Segments are sorted by length and processed in blocks that share one sample count. A block is then a plain
  `[segments, samples]` broadcast in float32 and int32, with one gather from a uint8 or float32 table.
- Distinct antenna positions run on 4 threads; NumPy releases the GIL.
- A first version with per-sample index arrays in float64 was several times slower. It was replaced and is not
  kept, so it is not part of the record.

Synthetic city of the unit test: 1,346 buildings, 4 rooftop stations × 3 sectors, 1.8 GHz, default rule, best of 3.

| Grid | Outdoor cells | 1 thread | 2 threads | 4 threads (used) | 8 threads |
|---|---|---|---|---|---|
| 40 × 40 | 296 | 55 ms | 44 ms | 35 ms | 37 ms |
| 100 × 100 | 5,357 | 465 ms | 308 ms | 237 ms | 204 ms |

Four threads are kept so that the server, the browser and a running trace keep processors. Eight threads gave a
further 14 % at 100 × 100 in this record and nothing at 40 × 40.

## Measured performance (Windows 11, Intel64 Family 6 Model 191, 16 logical processors, Python 3.13.9, NumPy 2.5.5, Shapely 2.2.0)

### Core, `bns.analysis.approximate.preview` (warm footprint raster, best of 5)

Real study district `tahrir_bab_al_sharqi_study` / `synthetic_urban-seed42+fp_3d_globfp` (2,521 buildings, raster
1,303 × 1,303). The stations are those of the two runs below: the demonstration station, and the 4-station
acceptance design (BS-01 58 m, BS-02 23 m, BS-03 22 m, BS-04 21 m, own carriers).

| Grid | Stations / sectors on 1.8 GHz | Outdoor cells | height_2_5d | footprint_2d |
|---|---|---|---|---|
| 40 × 40 (preview profile, 25 m) | 1 / 3 | 405 | 7.6 ms | 7.0 ms |
| 40 × 40 | 4 / 12 | 405 | 28.4 ms | 28.1 ms |
| 100 × 100 (standard profile, 10 m) | 1 / 3 | 3,826 | 38.4 ms | 37.6 ms |
| 100 × 100 | 4 / 12 | 3,826 | 177.9 ms | 164.7 ms |

The unit-test budgets are 40 × 40 with 4 stations < 0.3 s and 100 × 100 < 1 s, on the synthetic city (asserted by
`uv run pytest -m perf`). The recorded times are 35 ms and 237 ms.

### End to end through the server

The studio server ran under uvicorn as a separate process (one worker, loopback), with a keep-alive client and gzip
as the application serves it. Each request is a new drag position, so the preview cache is never hit. There were 15
requests per case; the table gives medians, with p95 in parentheses.

| Case | Grid | `POST /preview/grid` | of which computation | metadata + grid (2 requests) |
|---|---|---|---|---|
| demonstration, 1 station, preview profile | 40 × 40 | **12.9 ms** (15.5) | 8.5 ms | 16.3 ms |
| 4 stations, preview profile | 40 × 40 | **36.6 ms** (38.6) | 31.5 ms | 40.3 ms |
| demonstration, 1 station, standard profile | 100 × 100 | 49.0 ms (60.2) | 44.0 ms | 51.1 ms |
| 4 stations, standard profile | 100 × 100 | 195.1 ms (221.3) | 189.8 ms | 198.9 ms |
| first request of a new configuration (context + raster) | 40 × 40 | 319 ms, once | | |

**Target met:** end to end < 150 ms for the preview profile (36.6 ms with 4 stations).

The baseline radio values and the station template are cached with the context; the context's key includes the
configuration files' signature. A first version re-read four configuration files per request and was slower; it is
not part of the record.

What the user sees is the 80 ms pause after the last pointer movement (spec §5.5), plus the times above, plus the
colouring in the Web Worker. `backend/tests/test_preview_api.py` asserts < 150 ms through the test client at
40 × 40 (`-m perf`).

### Changes against the first version of this document

The first version's speed figures were measured with scratch scripts before this record existed. The recorded
re-run differs, as machine timings do:

| Figure | First version | Now (recorded) |
|---|---|---|
| STRtree query | 195 ms / 1,029 ms | 169 ms / 900 ms |
| Synthetic city, 1 / 2 / 4 / 8 threads | 0.53–0.55 / 0.32–0.35 / 0.25 / 0.23–0.24 s | 465 / 308 / 237 / 204 ms |
| Core, height / 2D rule | 11 / 11, 38 / 39, 55 / 53, 285 / 231 ms | 7.6 / 7.0, 28.4 / 28.1, 38.4 / 37.6, 177.9 / 164.7 ms |
| Raster build | 0.20–0.28 s | 0.16–0.17 s |
| End to end, grid request | 12.3 (13.1), 35.7 (37.3), 47.3 (49.0), 187.9 (200.5) ms | 12.9 (15.5), 36.6 (38.6), 49.0 (60.2), 195.1 (221.3) ms |
| End to end, computation | 7.8, 31.1, 42.2, 182.5 ms | 8.5, 31.5, 44.0, 189.8 ms |
| End to end, metadata + grid | 15.2, 39.2, 50.3, 190.6 ms | 16.3, 40.3, 51.1, 198.9 ms |
| Cold start | 335 ms | 319 ms |

Other changes:
- The first version ran the server in the client's process; the record runs it in its own process.
- The first version's "memory-bound beyond 4 threads" is withdrawn: 8 threads were faster at 100 × 100 in this record.
- The ragged-array (1.91–2.05 s) and uncached-configuration (45 / 68 / 78 / 257 ms) figures are removed. That code
  no longer exists, so they cannot be re-measured.
- The error assessment below is **unchanged**: the re-run reproduced every value (the computation is
  deterministic).

## How rough the preview is: offline comparison with ray-traced runs

**Method.**
- The stations, radio values and carriers of each run are rebuilt with `ws.run_settings`, `ws.stations_from_run`,
  `ws.run_radio` and `ws.design_carriers`.
- Checks recorded for both runs: the job keys are reproduced exactly, the scene fingerprint equals the run's, and the
  outdoor mask is identical.
- The preview is computed for the same stations and compared cell by cell with the run's recorded `rx_power_dbm` and
  `sinr_db`.
- Δ = preview − ray-traced, over the outdoor cells. Every outdoor cell was reached by the trace.
- LOS/NLOS is the preview's class for the serving sector; "within 6 dB" is the share of cells with |Δ| ≤ 6 dB.

Both runs are Simulation Results on the synthetic height model (not validated). This is an indication of the
preview's error, nothing more.

### Demonstration run, one station (S1, rooftop, antenna 58 m, 3 sectors), standard profile, 3,826 outdoor cells

Run `multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-20261127T162816Z`.
With one station the serving station always agrees (100 %), so that column is left out here.

| Carrier | LOS rule | LOS share | Δ rx, all cells: median / p5 / p95 (within 6 dB) | LOS cells: median / p5 / p95 (n; within 6 dB) | NLOS cells: median / p5 / p95 (n) | Δ SINR median / p5 / p95 |
|---|---|---|---|---|---|---|
| 1.8 GHz | height_2_5d | 0.69 | **−1.6 / −28.8 / +0.1 dB (70 %)** | −1.1 / −4.1 / +0.1 (2,651; 98 %) | −21.7 / −31.4 / −3.4 (1,175) | +0.1 / −10.1 / +17.4 |
| 1.8 GHz | footprint_2d | 0.26 | −25.7 / −36.0 / +0.2 dB (14 %) | −2.0 / −29.2 / +6.6 (993; 46 %) | −27.6 / −36.6 / −10.5 (2,833) | −2.8 / −24.3 / +4.3 |
| 3.5 GHz | height_2_5d | 0.69 | −1.5 / −28.4 / +0.2 dB (71 %) | −1.1 / −3.5 / +0.2 (2,651; 98 %) | −21.0 / −31.1 / −1.0 (1,175) | +0.0 / −19.6 / +12.8 |
| 3.5 GHz | footprint_2d | 0.26 | −25.5 / −35.9 / +0.3 dB (14 %) | −1.7 / −29.2 / +6.7 (993; 47 %) | −27.4 / −36.5 / −8.7 (2,833) | −10.1 / −24.7 / +2.9 |
| 28 GHz | height_2_5d | 0.69 | −1.3 / −27.9 / +0.6 dB (72 %) | −1.0 / −3.3 / +0.2 (2,651; 98 %) | −20.2 / −30.8 / +6.4 (1,175) | −0.8 / −27.2 / +2.6 |
| 28 GHz | footprint_2d | 0.26 | −25.1 / −35.8 / +1.7 dB (16 %) | −1.4 / −29.1 / +7.1 (993; 47 %) | −27.1 / −36.3 / −3.3 (2,833) | −22.2 / −32.1 / +0.9 |

Median received power over the outdoor cells:

| Carrier | Ray-traced | Preview, height rule | Preview, 2D rule |
|---|---|---|---|
| 1.8 GHz | −39.6 dBm | −42.0 dBm | −64.4 dBm |
| 3.5 GHz | −45.6 dBm | −47.8 dBm | −70.2 dBm |
| 28 GHz | −63.9 dBm | −65.9 dBm | −88.2 dBm |

### Four stations, own carriers (acceptance run), preview profile, 405 outdoor cells

Run `multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-4sites-ws-20261127T205522Z`.
At 3.5 GHz, the custom carrier of BS-02 (3.55 GHz / 100 MHz) overlaps the band and interferes in both computations.

| Carrier | LOS rule | LOS share | Δ rx, all: median / p5 / p95 (within 6 dB) | LOS cells: median / p5 / p95 (n; within 6 dB) | NLOS cells: median / p5 / p95 (n) | Δ SINR median / p5 / p95 | same serving station |
|---|---|---|---|---|---|---|---|
| 1.8 GHz | height_2_5d | 0.87 | −1.6 / −23.4 / −0.1 dB (78 %) | −1.4 / −9.4 / −0.0 (352; 89 %) | −22.0 / −31.4 / −6.1 (53) | +8.7 / −3.9 / +19.8 | 75 % |
| 1.8 GHz | footprint_2d | 0.34 | −24.4 / −32.1 / +0.0 dB (15 %) | −8.7 / −31.3 / +5.0 (138; 41 %) | −26.4 / −32.3 / −16.8 (267) | +1.9 / −10.9 / +12.1 | 71 % |
| 3.5 GHz | height_2_5d | 0.58 | −9.4 / −26.2 / −2.4 dB (32 %) | −5.5 / −14.8 / −1.8 (236; 53 %) | −20.2 / −28.4 / −7.3 (169) | −0.0 / −5.3 / +14.6 | 77 % |
| 3.5 GHz | footprint_2d | 0.01 | −26.5 / −38.4 / −11.0 dB (2 %) | +2.0 / −2.7 / +8.6 (4; 75 %) | −26.7 / −38.4 / −12.1 (401) | −2.2 / −6.1 / +2.4 | 64 % |

Median received power over the outdoor cells:

| Carrier | Ray-traced | Preview, height rule | Preview, 2D rule |
|---|---|---|---|
| 1.8 GHz | −39.4 dBm | −41.9 dBm | −62.9 dBm |
| 3.5 GHz | −49.2 dBm | −57.2 dBm | −77.2 dBm |

### Reading

- **LOS cells, height rule:** within a few dB of the trace. The preview is about 1 dB low because the trace adds
  ground and wall reflections to the direct path. The error grows for the low antennas (21–23 m) at 3.5 GHz
  (median −5.5 dB), where a 1 m raster and flat roofs decide marginal sight lines.
- **NLOS cells:** the preview is about **20 dB low** (median). The TR's NLOS median describes deep urban NLOS. The
  traced street cells behind one low building are reached by a reflection or a diffraction over the roof. This is
  the preview's main bias: it makes the preview pessimistic in shadowed streets, never optimistic.
- **The 2D rule:** every footprint blocks, even under a rooftop antenna 50 m above it. It calls two to three times
  too many cells NLOS and underestimates received power by about 25 dB (median). It stays selectable
  (`los_rule=footprint_2d`) but is not the default (`docs/assumptions.md` 12.3).
- **SINR:** the median error is smaller than for power, because signal and interference are biased alike. But the
  p5–p95 spread is 15–30 dB, and the serving station differs in about a quarter of the cells of the 4-station
  design. The preview shows where a station roughly reaches and which streets it lights up. It gives no coverage
  number, and none is derived.
- **Possible improvement, not done:** a diffraction term in place of the TR NLOS median (for example ITU-R P.526
  single knife edge over the blocking roof) would likely reduce the NLOS bias. It would be a new model needing its
  own validation.
