# Phase 5: Network Planning extensions

Specification v2.1 §5.1 steps 2, 3 and 7 and A11: a genetic algorithm seeded with the greedy, a hexagonal station
distribution snapped to eligible roofs, a Poisson-disk candidate pool, and the elevation and line-of-sight profile.
Nothing here traces. The genetic algorithm reads the same cached path-gain matrices as the greedy and evaluates every
selection through the core network function, with every non-serving sector interfering. The distribution, the pool
and the profile are geometry and a link budget. The rules and values are *provisional*: `docs/assumptions.md` §15.

Both the greedy and the genetic algorithm are heuristics with **no optimality guarantee**. Neither gives a minimum
site count.

## 1. Core (`src/bns`)

| Module | What it does |
|---|---|
| `optimization/genetic.py` | `genetic_site_selection(coverage_of, n, target, greedy_selection=…, seed=42, …)`: binary chromosome over the candidates; first generation = the greedy selection plus random chromosomes at the greedy's share of the candidates (clamped to 1/n–0.5); tournament (3), uniform crossover (0.9), bit-flip mutation 1/n, elitism (2), population 40, at most 60 generations, stop after 15 without improvement. `fitness = sites + 10 × shortfall in percentage points`. Ties go to the higher coverage, then to the greedy seed, so the seed is kept unless something is strictly better. Memoised by bit string; optional thread pool (same result as one thread). Result `GeneticResult` with the seed and every setting in `params` |
| `app/planning.py` (additions) | `genetic(stacks, target, …)` (greedy and GA on a saved plan's cached stacks, the GA seeded with that greedy), `design_coverage` and `genetic_design` (the same over a Studio design's stations, `TracesMissing` with the count when a trace is not cached), `genetic_classification` (custom experiment; the deviation names the seed and settings; "not recorded" stays "not recorded") |
| `app/distribution.py` | `eligible_roofs` (the site rule: height, area, height classes, synthetic heights only on a synthetic dataset, never a monument, memorial or artwork), `poisson_disk` / `candidate_pool` (grid-hash dart throwing, tallest roof first, count against 20–40), `cell_radius` / `radius_for` (TR 38.901 UMa or UMi, LOS or NLOS, path loss + gas loss = peak EIRP + Rx gain − noise − coverage threshold, bisection inside 10 m–5 km, ends marked), `hexagonal_points` / `area_points` (√3·R lattice; every point whose cell reaches the area), `snap` (R-tree, nearest free roof within √3·R/2, closest pairs first, site-rule spacing), `distribute` (new stations, origin "plan") |
| `geospatial/profile.py` | `los_profile(buildings, tx, rx, f)`: exact entry and exit of every building the line crosses (STRtree), their heights, classes and sources, samples with the exact building edges, first Fresnel radius, the 60 % criterion, the worst point with ν (small-angle form of `bns.validation.analytic.fresnel_nu`) and an indicative ITU-R P.526 J(ν), the station's own roof flagged (`station_roof`), a receiver inside a building reported. `fresnel_radius_m`, `knife_edge_nu` |

## 2. API (`backend/bns_studio`, router `api/analysis.py`, service `services/planning.py`)

| Endpoint | Body → answer |
|---|---|
| `POST /api/v1/planning/genetic` | `run_id`, `scenario`, optional target, load, threshold and GA settings → greedy and GA arms (selected, sites, coverage, fitness, generations, evaluations, history, seconds), `better`, overrides, classification, label "evaluated from the cache (not a saved run)". 409 when a trace left the cache, 422 `value_range` |
| `POST /api/v1/planning/auto/genetic` | Studio design `config`, `carrier`, `target`, GA settings → the same arms over the design's stations and the `patch` that keeps the GA selection (apply with `/planning/auto/apply`). 409 `traces_missing` with `jobs` and `missing` |
| `POST /api/v1/planning/distribute` | `config`, `carrier`, `model` (UMa, UMi), `los` → `radius` (the full link budget), `spacing_m`, lattice `points` (roof, distance, reason, `inside_area`), new `stations` (Station records), `positions` (lon, lat), counts, note "not an optimised or minimal set". Nothing saved |
| `POST /api/v1/planning/candidates` | `config`, optional `min_spacing_m` (default: the site rule's 125 m) → Poisson-disk pool, `count`, `eligible`, `in_range` of 20–40 |
| `POST /api/v1/planning/profile` | `area`, `variant`, `station` (x, y or lon, lat, and `antenna_height_m` above ground), `point` (x, y or lon, lat), `frequency_hz`, optional `rx_height_m` (default the configured receiver height), `samples` → the profile. Buildings are cached per dataset file |

Backend tests: `backend/tests/test_phase5_planning_api.py` (read-only on the real data).

## 3. Frontend (`frontend/src/features/planning`)

- `GeneticPanel.vue`: drawer tab "Genetic algorithm" on the Planning screen. Settings checked against the backend
  ranges, both arms in one table, the verdict (better / same; "worse" would be a defect), the convergence chart with
  the greedy's fitness as a line, seed note, classification badge.
- `LosProfile.vue`: reusable. On the Planning screen (drawer tab "Line-of-sight profile"), the station is the site
  selected in the greedy steps or on the map, the point is the last point clicked on the map. The chart shows the
  surface, the line of sight, the first Fresnel zone and the 60 % boundary. Beside it: the verdict, the buildings
  crossed with height and class (own roof marked), and the worst point.
- `DistributePanel.vue`: for the Studio (mounted by the Studio engineer).
- Helpers `genetic.ts`, `profile.ts`, `distribute.ts`, store `DrawerTab` + `profilePoint`, locales (ar, en).

### Integration notes for the Studio

```vue
<DistributePanel :config="design" :carrier="carrierId" :disabled="busy"
                 @add="(stations) => addStationsAsOneEdit(stations)"
                 @preview="(points) => drawPreview(points)" />
<LosProfile :area="area" :variant="variant" :frequency-hz="carrier.frequency_hz"
            :station="{ station_id, x, y, antenna_height_m }" :point="{ lon, lat }" />
```

- `add` carries `bns.app.workspace.Station` records exactly as the core placed them (rooftop, origin `plan`, ids after
  the design's own). Append them in **one** undoable edit. The panel closes its suggestion after emitting.
- `preview` carries `{ lon, lat, kind: 'station' | 'unplaced' | 'candidate', id }`; an empty list clears it.
- Answers for an older design are ignored (`designSignature`, like AutoPlan).
- `LosProfile` needs a sized container (two columns, chart at least 180 px high). `antenna_height_m` is above
  ground. The point may be `null`; the component then asks for one.

## 4. GA against the greedy (executed, `phase5-planning-bench.json`)

Same candidates, same cached stacks, seed 42, recorded load and threshold, targets = recorded and 1.0.

- **Valid plans** (3 site plans of the study district, synthetic height variants low, baseline and high, 29–33
  candidates, preview profile, GPU traces; custom experiments): 12 cases (2 bands × 2 targets × 3 plans). The GA
  found **nothing better in any** case. Greedy and GA select the same 1 site (3.5 GHz) or 1–2 sites (28 GHz) at the
  same coverage. 0.9–1.7 s for both together (an earlier run on the same data: 1.9–3.6 s).
- **Invalidated development plans** (20 candidates; algorithm comparison only, not results): 16 cases. GA better in 3,
  all at 28 GHz where the greedy stopped below target ("no candidate raises coverage"):

| Plan (invalidated) | Target | Greedy: sites, coverage, fitness | GA: sites, coverage, fitness | Generations, evaluations |
|---|---|---|---|---|
| …120657Z | 1.00 | 4, 97.90 %, 25.04 | 6, 99.38 %, 12.19 | 33, 706 |
| …120649Z | 0.95 | 3, 91.34 %, 39.63 | 5, 92.70 %, 28.02 | 25, 582 |
| …120649Z | 1.00 | 3, 91.34 %, 89.63 | 5, 92.70 %, 78.02 | 25, 582 |

The GA buys coverage with sites at the provisional rate of 10 sites per percentage point. A different penalty gives
a different trade-off.

## 5. Benchmarks (this PC: 16 logical CPUs, Intel family 6 model 191; working tree on 6ca8445; timings vary between runs by up to a factor of two)

Scaling on 20, 40 and 80 candidates. The 40 and 80 pools combine the three valid plans' candidates (same area and
grid, 405 outdoor cells), so they measure time only and are not a planning result. Peak memory is the Python peak
(tracemalloc).

| Band, target | Candidates | Greedy s / MiB | GA (1 thread) s / MiB | GA (4 threads) s |
|---|---|---|---|---|
| 3.5 GHz, 0.95 | 20 / 40 / 80 | 0.04 / 0.07 / 0.15, 0.3 MiB | 0.96 / 1.11 / 1.40, ≤ 2.2 MiB | 1.00 / 1.30 / 1.62 |
| 28 GHz, 1.0 | 20 / 40 / 80 | 0.13 / 0.18 / 0.30, ≤ 0.8 MiB | 1.31 / 1.68 / 1.64, ≤ 2.4 MiB | 1.36 / 1.71 / 1.52 |

The GA needed 273–485 evaluations and stopped after 15 generations without improvement each time. On this small
grid, four threads are not faster: each evaluation is short and holds the GIL. The API uses one.

Distribution and profile (study district, `synthetic_urban-seed42+fp_3d_globfp`): 270 eligible roofs in 0.05 s; Poisson-disk pool at
125 m: **30 candidates (in 20–40)** in 0.003 s; distribution 0.05 s per carrier; 50 profiles over 2,521 buildings:
median 16.3 ms, max 28.6 ms (42 of 50 random roof-to-point paths blocked).

Cell radius and suggestion per carrier (same dataset, configured radio values; `cell_radius` in the bench JSON, every
preset carrier, UMa and UMi, NLOS and LOS):

| Carrier | UMa NLOS R | Points / stations | UMi NLOS R | Points / stations | LOS |
|---|---|---|---|---|---|
| 1.8 GHz | 3,260 m | 1 / 1 | 4,255 m | 1 / 1 | 5 km limit (UMa, UMi) |
| 3.5 GHz | 1,537 m | 1 / 1 | 1,807 m | 1 / 1 | 5 km limit |
| 8 GHz | 706 m | 5 / 3 | 741 m | 5 / 1 | UMa 5 km limit, UMi 3,845 m |
| 15 GHz | 511 m | 7 / 6 | 507 m | 7 / 6 | UMa 5 km limit, UMi 3,770 m |
| 28 GHz | 371 m | 7 / 6 | 347 m | 7 / 6 | UMa 5 km limit, UMi 3,656 m |

Points without a station lie outside the 1 km × 1 km receiver area with no eligible roof within √3·R/2. The radius is
noise-limited, with the median path loss and no interference. It is a starting suggestion, not a coverage result.

## 6. Tests run (2026-11-29)

- Python unit: `test_genetic.py` 12, `test_distribution.py` 14, `test_profile.py` 9, `test_planning_reevaluation.py`
  23; backend `test_phase5_planning_api.py` 7. All pass. Full suite (`uv run pytest -q`): 1406 passed, 1 failed:
  `test_i18n.py::test_every_scenario_area_and_roadmap_item_has_a_translation`, because of an uncommitted study area
  `ertretre` in `configs/study_area.yaml` (created in the studio on 2026-11-28, no translation; not part of this
  work). `-m perf`: 3 passed. `ruff check backend`: clean.
- Frontend: `planning-phase5.spec.ts` 9 and `planning-phase5-components.spec.ts` 8 pass; `pnpm typecheck`, `pnpm lint`
  clean, `pnpm test` 172/172.
- Playwright on an own server (free port, temporary data and experiments folders): `phase5-planning-tools.spec.ts`
  4/4 and the Phase 4 planning specs 4/4.

## 7. Limitations and open points

- The GA parameters, the penalty weight, the R estimate, the hexagonal rule, the snapping and the Poisson-disk rule
  are provisional (§15), not reviewed by the supervisor.
- Flat ground: no terrain model. Buildings are prisms of their current heights. On synthetic datasets these are
  model draws, not measurements.
- The Planning map draws no line between the station and the profile point. `features/map` was not changed.
- Thread-parallel GA evaluation gives no speed-up on preview grids. A process pool was not added.
