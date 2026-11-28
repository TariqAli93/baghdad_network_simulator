# Local Web Studio — Phase 3: approximate placement preview (U5, spec v2.1 §5.1 step 4)

Branch `feature/local-web-studio`, 2026-11-28. The preview gives instant feedback while stations are placed or
dragged. **It is never a result**: not ray-traced, never stored, compared or reported, always shown under the
badge "Approximate preview (TR 38.901 + footprint blockage), not ray-traced". The model and its assumptions are
recorded in `docs/assumptions.md` section 12 (provisional). This document records what was measured on this PC. The
comparison with ray-traced runs below shows **how rough** the preview is. It is not a validation of either model.

## Parts

| Part | File | Tests |
|---|---|---|
| Model (no UI, no I/O) | `src/bns/analysis/approximate.py` | `tests/unit/test_approximate.py` (23) |
| Vectorised TR 38.901 element gain (the scalar function now delegates to it) | `src/bns/validation/analytic.py` | `tests/unit/test_analytic.py` |
| API (not registered in `main.py` yet) | `backend/bns_studio/api/preview.py` | `backend/tests/test_preview_api.py` (8) |
| Composable, badge, texts (not integrated in the studio page yet) | `frontend/src/features/preview/{preview.ts, PreviewBadge.vue, locales/}` | `frontend/tests/unit/preview.spec.ts` (12) |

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
costs two sequential round trips. It was not built, because the measured cost of the second request is the "meta +
grid" column below.

## Line of sight: algorithm and its cost

The suggested Shapely STRtree segment query (`tree.query(lines, predicate="intersects")`) was measured first, on the
real study district (2,521 buildings, one antenna position). It took **195 ms at 40 × 40 cells** and **1,029 ms at
100 × 100**: long diagonal segments have large bounding boxes, giving 186,000 and 1.16 million bbox candidates. A
station has three sector positions (roof edge), so this misses the budget by about ten times.

Used instead: the footprints rasterised once per experiment (1 m squares, 0.20–0.28 s, cached with the context),
and every segment sampled at least every metre. Segments are sorted by length and processed in blocks that share
one sample count, so a block is a plain `[segments, samples]` broadcast in float32 and int32 with one gather from a
uint8 or float32 table. Distinct antenna positions run on 4 threads (NumPy releases the GIL).

| Synthetic city of the unit test (1,346 buildings, 5,357 outdoor cells at 10 m, 4 stations × 3 sectors) | time |
|---|---|
| first version: ragged per-sample index arrays, float64 | 1.91–2.05 s |
| block broadcast, float32, 1 thread | 0.53–0.55 s |
| same, 2 / 4 / 8 threads | 0.32–0.35 / 0.25 / 0.23–0.24 s (4 kept: memory-bound beyond) |

## Measured performance (this PC: Windows 11, 16 logical processors, Python 3.13.9, NumPy 2.5.5, Shapely 2.2.0)

### Core, `bns.analysis.approximate.preview` (warm footprint raster, best of 5)

Real study district `tahrir_bab_al_sharqi_study` / `synthetic_urban-seed42+fp_3d_globfp` (2,521 buildings). The
4-station design is that of the acceptance run (BS-01 58 m, BS-02 23 m, BS-03 22 m, BS-04 21 m, own carriers).

| Grid | Stations / sectors on 1.8 GHz | Outdoor cells | height_2_5d | footprint_2d |
|---|---|---|---|---|
| 40 × 40 (preview profile, 25 m) | 1 / 3 | 405 | 11 ms | 11 ms |
| 40 × 40 | 4 / 12 | 405 | 38 ms | 39 ms |
| 100 × 100 (standard profile, 10 m) | 1 / 3 | 3,826 | 55 ms | 53 ms |
| 100 × 100 | 4 / 12 | 3,826 | 285 ms | 231 ms |

Unit-test budgets (synthetic city, asserted): 40 × 40 with 4 stations < 0.3 s; 100 × 100 < 1 s. Measured
0.25 s at 100 × 100 (5,357 outdoor cells, more than the study district).

### End to end through the server

Real uvicorn server on loopback, keep-alive client, gzip as the application serves it. Each request is a new drag
position (no preview-cache hit). 15 requests each, medians (p95).

| Case | Grid | `POST /preview/grid` | of which computation | metadata + grid (2 requests) |
|---|---|---|---|---|
| demonstration, 1 station, preview profile | 40 × 40 | **12.3 ms** (13.1) | 7.8 ms | 15.2 ms |
| 4 stations, preview profile | 40 × 40 | **35.7 ms** (37.3) | 31.1 ms | 39.2 ms |
| demonstration, 1 station, standard profile | 100 × 100 | 47.3 ms (49.0) | 42.2 ms | 50.3 ms |
| 4 stations, standard profile | 100 × 100 | 187.9 ms (200.5) | 182.5 ms | 190.6 ms |
| first request of a new configuration (context + raster) | 40 × 40 | 335 ms, once | | |

Target end to end < 150 ms for the preview profile: **met** (36 ms with 4 stations). The first version re-read
four configuration files per request for the baseline values (45 / 68 / 78 / 257 ms in the same four cases). They
are now cached with the context, whose key includes the configuration files' signature. Seen by the user: the 80 ms
pause after the last pointer movement (spec §5.5), plus the times above, plus the colouring in the Web Worker. The
API test asserts < 150 ms through the test client at 40 × 40.

## How rough the preview is: comparison with ray-traced runs

Script: the stations, radio values and carriers of each run are rebuilt with `ws.run_settings`, `ws.stations_from_run`
and `ws.run_radio` (job keys reproduced exactly), and the run's outdoor mask is checked to be identical. The
preview is computed for the same stations and compared cell by cell with the run's recorded `rx_power_dbm` and
`sinr_db`. Δ = preview − ray-traced, over outdoor cells (every outdoor cell was reached by the trace). LOS/NLOS is
the preview's class for the serving sector. Both runs are Simulation Results on the synthetic height model
(not validated). This is an indication of the preview's error, nothing more.

### Demonstration run, one station (S1, rooftop, antenna 58 m, 3 sectors), standard profile, 3,826 outdoor cells

Run `multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-20261127T162816Z`.

| Carrier | LOS rule | LOS share | Δ rx, all cells: median / p5 / p95 (within ±6 dB) | LOS cells: median / p5 / p95 (n) | NLOS cells: median / p5 / p95 (n) | Δ SINR median / p5 / p95 |
|---|---|---|---|---|---|---|
| 1.8 GHz | height_2_5d | 0.69 | **−1.6 / −28.8 / +0.1 dB (70 %)** | −1.1 / −4.1 / +0.1 (2,651; 98 % within 6 dB) | −21.7 / −31.4 / −3.4 (1,175) | +0.1 / −10.1 / +17.4 |
| 1.8 GHz | footprint_2d | 0.26 | −25.7 / −36.0 / +0.2 dB (14 %) | −2.0 / −29.2 / +6.6 (993) | −27.6 / −36.6 / −10.5 (2,833) | −2.8 / −24.3 / +4.3 |
| 3.5 GHz | height_2_5d | 0.69 | −1.5 / −28.4 / +0.2 dB (71 %) | −1.1 / −3.5 / +0.2 | −21.0 / −31.1 / −1.0 | 0.0 / −19.6 / +12.8 |
| 3.5 GHz | footprint_2d | 0.26 | −25.5 / −35.9 / +0.3 dB (14 %) | −1.7 / −29.2 / +6.7 | −27.4 / −36.5 / −8.7 | −10.1 / −24.7 / +2.9 |
| 28 GHz | height_2_5d | 0.69 | −1.3 / −27.9 / +0.6 dB (72 %) | −1.0 / −3.3 / +0.2 | −20.2 / −30.8 / +6.4 | −0.8 / −27.2 / +2.6 |
| 28 GHz | footprint_2d | 0.26 | −25.1 / −35.8 / +1.7 dB (16 %) | −1.4 / −29.1 / +7.1 | −27.1 / −36.3 / −3.3 | −22.2 / −32.1 / +0.9 |

Median received power over the outdoor cells at 1.8 GHz: ray-traced −39.6 dBm; preview −42.0 dBm (height rule),
−64.4 dBm (2D rule).

### Four stations, own carriers (acceptance run), preview profile, 405 outdoor cells

Run `multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-4sites-ws-20261127T205522Z`.
At 3.5 GHz the overlapping custom carrier of BS-02 (3.55 GHz / 100 MHz) interferes in both computations.

| Carrier | LOS rule | LOS share | Δ rx, all: median / p5 / p95 (within ±6 dB) | LOS cells: median / p5 / p95 (n) | NLOS cells: median / p5 / p95 (n) | Δ SINR median / p5 / p95 | same serving station |
|---|---|---|---|---|---|---|---|
| 1.8 GHz | height_2_5d | 0.87 | −1.6 / −23.4 / −0.1 dB (78 %) | −1.4 / −9.4 / 0.0 (352) | −22.0 / −31.4 / −6.1 (53) | +8.7 / −3.9 / +19.8 | 75 % |
| 1.8 GHz | footprint_2d | 0.34 | −24.4 / −32.1 / 0.0 dB (15 %) | −8.7 / −31.3 / +5.0 (138) | −26.4 / −32.3 / −16.8 (267) | +1.9 / −10.9 / +12.1 | 71 % |
| 3.5 GHz | height_2_5d | 0.58 | −9.4 / −26.2 / −2.4 dB (32 %) | −5.5 / −14.8 / −1.8 (236) | −20.2 / −28.4 / −7.3 (169) | 0.0 / −5.3 / +14.6 | 77 % |
| 3.5 GHz | footprint_2d | 0.01 | −26.5 / −38.4 / −11.0 dB (2 %) | (4 cells) | −26.7 / −38.4 / −12.1 (401) | −2.2 / −6.1 / +2.4 | 64 % |

### Reading

- **LOS cells** (height rule): within a few dB of the trace. The preview is about 1 dB low because the trace adds
  ground and wall reflections to the direct path. The error grows for the low antennas (21–23 m) at 3.5 GHz
  (median −5.5 dB), where a 1 m raster and flat roofs decide marginal sight lines.
- **NLOS cells**: the preview is about **20 dB low** (median). The TR's NLOS median describes deep urban NLOS,
  while the traced street cells behind one low building are reached by a reflection or a diffraction over the
  roof. This is the preview's main bias. It makes the preview pessimistic in shadowed streets, never optimistic.
- **The 2D rule** makes every footprint block a rooftop antenna 50 m above it. It calls two to three times too
  many cells NLOS and underestimates received power by about 25 dB (median). It stays selectable
  (`los_rule=footprint_2d`) but is not the default (`docs/assumptions.md` 12.3).
- **SINR** errors are smaller in the median than power errors (signal and interference are biased alike), but the
  p5–p95 spread is 15–30 dB and the serving station differs in about a quarter of the cells. The preview shows
  where a station roughly reaches and which streets it lights up; it gives no coverage number, and none is derived.
- A diffraction term in place of the TR NLOS median (e.g. ITU-R P.526 single knife edge over the blocking roof)
  would likely reduce the NLOS bias. It is not done: it would be a new model needing its own validation.
