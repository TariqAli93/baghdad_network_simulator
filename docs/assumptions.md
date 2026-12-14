# Assumptions, provisional values and open decisions

> **Since Phase 2** the open decisions are consolidated in `docs/supervisor-decisions.md`
> (which replaces section 6 below), corrections to the project description are in
> `docs/project-description-corrections.md`, building heights in
> `docs/building-height-data.md`, and rain and gas losses in `docs/atmospheric-losses.md`.
> The configurable assumptions now live in `configs/` (`study_area.yaml`,
> `height_models.yaml`, `radio_system.yaml`, `atmosphere.yaml`), each marked approved or not.
> Sections 1-4 below remain the record of what Phase 0 assumed.
>
> **Since 2026-11-26/27** the supervisor's approvals (as reported by the project owner; no
> written reference) settle most open points of sections 3, 4 and 6; section 9 lists the
> approved configuration and what is still unspecified. Sections 3 and 6 are kept as history.

Every scientific assumption of the project is recorded here with its source and status.

- **Approved**: taken from the project description or decided with the supervisor.
- **Provisional**: needed to run the Phase 0 proof of concept; *not approved*; must not be
  used for thesis results until the supervisor agrees.
- **Unverified**: stated in the project description but not yet checked against a primary
  source (Phase 1).

## 1. Taken from the project description (approved baseline)

| Item | Value | Source |
|---|---|---|
| Study area | ~1 km² urban district of Baghdad with varied building heights | Section 3, Stage 2 |
| Scenarios | 1.8 GHz / 20 MHz, 3.5 GHz / 100 MHz, 28 GHz / 400 MHz, 8 GHz / 400 MHz, 15 GHz / 400 MHz | Table 1 (`configs/scenarios.yaml`) |
| Controlled comparison | Only band, bandwidth and number of sites change; map, transmit power, antenna heights and receiver grid stay fixed | Stage 3 |
| Receiver height | 1.5 m above street level | Stage 6 |
| Building material | Concrete | Stage 4 |
| Propagation mechanisms | Line of sight, up to two reflections, diffraction | Stage 4 |
| Extra losses | Rain and atmospheric gases for the higher bands | Stage 4 |
| Data rate | Shannon, `C = B log2(1 + SINR)`, reported at the 5th percentile; an upper bound | Section 6 |
| Site selection | Greedy, rooftop candidates on tall buildings; target agreed with the supervisor | Stage 8 |
| Validation | Against 3GPP TR 38.901 UMa and UMi, RMSE in dB | Stage 7 |
| 6G scenarios | **Candidate** research assumptions, not finalized 6G specifications | Section 8 |
| 3.5 GHz for Iraq | **Assumed** until operators publish allocations | Section 8 |

## 2. Fixed by the choice of engine (Sionna RT 2.2.0) — to be stated in the thesis

| Item | What the engine does | Status |
|---|---|---|
| Engine | Sionna RT instead of MATLAB SBR | Approved by supervisor (reported by the student, 2026-11-26) |
| Multipath combining | Power sum without phase, averaged over each receiver cell | Engine property |
| Diffraction | First-order, site -> wedge -> receiver, not combined with reflections | Engine limitation |
| Through-wall transmission | Off: buildings are opaque | Project choice, matches the MATLAB method |
| Diffuse scattering | Off | Project choice, matches the MATLAB method |
| Concrete | ITU-R P.2040-4: relative permittivity 5.24, conductivity 0.0462 f^0.7822 S/m (f in GHz) | Engine model, valid 1-100 GHz |
| Ground | Concrete, like the buildings (ITU ground types are undefined above 10 GHz) | Project choice, same as MATLAB's default terrain |
| Wedge table | 1,048,576 slots instead of Sionna's default 10,000 | Project change; see `docs/benchmarks.md`, E4 |
| Receiver antenna | Isotropic | Engine property of radio maps |
| Rain and gas loss | Not in the engine; to be added after tracing from ITU-R P.838 and P.676 | Planned for Phase 4 |

## 3. Provisional values used in Phase 0 only (not approved)

Phase 0 reports **path gain** only, so no transmit power, antenna gain, noise figure or
coverage threshold was needed, and none was invented.

| Item | Provisional value | Where | Why it was needed |
|---|---|---|---|
| Height of an untagged building | 9 m | `SceneSettings.default_height_m` | 97 % of the buildings in the test box have no height in OpenStreetMap |
| Storey height when only `building:levels` is tagged | 3 m per level | `SceneSettings.storey_height_m` | Convert levels to metres |
| Plausible height limit | 250 m | `SceneSettings.max_plausible_height_m` | Reject obviously wrong tags |
| Antenna above the roof | 3 m | `MAST_HEIGHT_M` in the scripts | A site position is needed to trace anything |
| Site choice | Tallest building within 250 m of the box centre | `rooftop_site` | Same |
| Wall thickness (reflection only) | 0.2 m | `SceneSettings.wall_thickness_m` | Parameter of the ITU slab formula |
| Ground thickness | 1 m | `SceneSettings.ground_thickness_m` | Thick enough to behave as solid ground |
| Footprint simplification | 0.3 m; pieces under 4 m² dropped | `SceneSettings` | Mesh robustness |
| Transmit antenna | Isotropic, vertical polarisation | `open_scene` | Simplest reference antenna |
| Receiver cells | 5 m (block) and 10 m (full box) | scripts | Benchmarking |
| Ray count | 10^8 per site | scripts | Chosen from E5 |
| Tolerances | 0.25 dB worst cell and 0.05 dB RMS against closed forms; 2 dB for diffraction checks | `TOL` in `poc_validate.py` | Pass/fail limits for the engine checks |
| Proof-of-concept area | Tahrir Square / Bab Al-Sharqi, centre 33.3280 N, 44.4085 E | `build_poc_scene.py` | Best compromise in the OSM survey; **not** the chosen study district |

## 4. Building data (the main data risk)

- Source: OpenStreetMap via the Overpass API, snapshot of 2026-11-25 23:55 UTC, stored with
  its SHA-256 in `data/raw/osm/` (ODbL licence). 1,220 building outlines in the 1.3 km box;
  8 buildings mapped as multipolygon relations are **not yet read** (to fix in Phase 2).
- After merging, the box has 453 building solids: 10 with a `height` tag, 4 with
  `building:levels`, **439 with the 9 m placeholder**.
- Survey of seven central districts (2026-11-25): in every district with dense footprints,
  fewer than 4 % of buildings carry a height or levels tag. No dense district is usable
  without adding heights.
- Consequences: (1) every Baghdad number produced in Phase 0 demonstrates the method only;
  (2) Phase 2 must obtain heights, either by field observation entered with JOSM as the
  project description foresees, or from a modelled dataset whose error must then be stated:
  3D-GloBFP (CC BY 4.0, reported RMSE 1.9-14.6 m) or GlobalBuildingAtlas (CC BY-NC 4.0,
  reported RMSE about 5.9 m in Asia). Microsoft's footprints have no heights for Iraq and
  Google Open Buildings 2.5D does not cover Iraq.
- Known bad data to guard against: near Jadriya 82 outlines are each tagged `height=170`, and
  some outlines carry contradicting `height` and `building:levels`. The pipeline warns about
  contradictions and ignores implausible values instead of extruding them.

## 5. Statements in the project description, checked in Phase 1 (2026-11-26)

Sources, clauses and the exact corrected wording are in `docs/references.md`, section 9.

| Statement | Result |
|---|---|
| Zain Iraq launched the first commercial 5G service in Iraq in 2026 | **Not supported.** The cited article exists but is uncorroborated; the operator's own investor material lists Iraq as 4G, and the regulator is reported as planning a 5G auction for 2027. As of November 2026 no commercial 5G launch in Iraq could be confirmed |
| 3GPP Release 21 timeline (March 2027 to end 2028, freeze March 2029) | **Confirmed.** Decided in the joint TSG#112 session on 10 June 2026 (cite RP-260868, not "RAN#112"). Stage 3 freezes in December 2028; March 2029 is the ASN.1/OpenAPI freeze |
| 400 MHz is the widest 6G carrier agreed by 3GPP in June 2026 | **Partly correct.** 400 MHz is the agreed maximum carrier for the 7 GHz range (March 2026) and the evaluation bandwidth at 7 and 15 GHz in TR 38.914. It is not "the widest", and no carrier maximum exists yet for 15 GHz |
| WRC-27 agenda item 1.7 bands; Region 1 share 7.75-8.4 GHz | **Partly correct.** Region 1: 7.125-7.25 GHz and 7.75-8.4 GHz. 4.4-4.8 GHz applies to Regions 1 and 3 only. 14.8-15.35 GHz applies to all regions |
| CEPT document PTA(23)047 | **Mis-attributed.** It is an industry contribution to a CEPT group, not a CEPT position |
| 5th-percentile user is the ITU definition of user experienced data rate | **Confirmed**, in Report ITU-R M.2410-0 §4.3 (add this report to the reference list) |
| 1.8 GHz (Band 3) is used by Iraqi operators | **Confirmed** by the regulator. The 20 MHz carrier width is not documented anywhere and stays an assumption |
| 3.5 GHz, 100 MHz assumed for Iraq | **Supported as an assumption.** The regulator's plan names 3.4-3.8 GHz with 100 MHz blocks; nothing is assigned yet |

Still open after Phase 1:

- The rain rate for Baghdad (ITU-R P.837-8 map value) was not found in any published source.
- No per-carrier bandwidth has been agreed for 6G around 15 GHz.
- Iraq's own position on WRC-27 agenda item 1.7 was not found.
- The ITU report with the 6G technical requirements is due for approval on 1 December 2026.
- The two newest Iraqi 5G items (25 November 2026) rest on single press sources.

## 6. Decisions needed from the supervisor before Phase 3

1. **Study district and the source of building heights** (section 4).
2. **Transmit power and antenna.** Identical isotropic antennas at all bands build in about
   24 dB more free-space loss at 28 GHz than at 1.8 GHz. Real higher-band systems recover
   part of it with array gain. The comparison needs a stated rule: equal antenna gain, or
   per-band gains with sources.
3. **Antenna height above the roof**, and the rule for choosing candidate rooftops.
4. **Coverage threshold** (which received-power definition: total carrier power or per
   resource element) and the **coverage target** (90 / 95 / 99 % are examples only).
5. **Receiver noise figure**, and the **interference assumption** (full reuse and full load
   is the usual worst case).
6. **Rain rate and atmospheric conditions** for Baghdad (ITU-R P.837 / P.676 inputs).
7. **Reflection depth**: the description says two. E4 measured how much three and five add
   on the test block; confirm two.
8. **Acceptance tolerances** in section 3, and the **time budget** for a full study on the
   laptop.
9. Whether the **diffraction limitation** (section 2) is acceptable as documented, or
   whether MATLAB cross-checks should target it specifically in Phase 7.

Added by the Phase 1 review (details in `docs/references.md` and `docs/related-studies.md`):

10. **Background section of the thesis:** replace the "first commercial 5G launch" statement
    (section 5) and apply the other corrections listed in `docs/references.md`, section 9.
11. **4G frequency:** keep the nominal 1.8 GHz or use the Band 3 downlink centre, 1842.5 MHz
    (0.2 dB difference in free-space loss).
12. **Rate model:** the description uses pure Shannon capacity. Most related studies apply a
    loss factor or a cap (for example 3GPP TR 36.942: factor 0.6, cap 4.4 bit/s/Hz). Decide
    whether to report such a variant beside the Shannon value.
13. **Rain rate for Baghdad:** to be read from the ITU-R P.837-8 digital maps or supplied.
    Gas loss is negligible at all five bands (at most about 0.15 dB over the study area).
14. **Validation scope:** the 3GPP UMa and UMi formulas are defined for base stations at 25 m
    and 10 m. Decide how to compare rooftop sites of other heights (report as outside the
    stated range, or add validation sites at those heights).
15. **What counts as agreement:** published comparisons of ray tracers with street
    measurements report errors of about 8-12 dB, so a ray tracer and a statistical model
    should not be expected to agree within a few dB.

## 7. Deviations from the master brief

| Brief | What was done | Why |
|---|---|---|
| Target laptop runs the benchmark | Benchmarked on a development PC (i5-14400F, 32 GB) as a proxy, CPU only, with a 10 GB memory cap | The laptop was not available; decided with the user. The time part of the gate is decided on the laptop |
| MATLAB primary if licensed | Sionna RT is the single engine; MATLAB only cross-checks | MATLAB is not on the development PC; supervisor approved Sionna RT |
| `requirements.lock` | `uv.lock` is the lock; `requirements.lock` is exported from it | `uv` manages the environment |
| Parquet for numerical results | `.npz` + JSON in Phase 0 | Storage layer comes later |
| Project structure | See `docs/architecture.md`, section 7 | |

## 8. Multi-site assumptions (Phase 6, provisional)

Development values; part of decision A3 (`docs/supervisor-decisions.md`).

| Assumption | Value used | Status |
|---|---|---|
| Carrier sharing | every sector of every site on one carrier (reuse 1) | candidate (`frequency_reuse`) |
| Interference activity (load of non-serving sectors) | 1.0, full load | candidate (`interference_activity`) |
| Co-located sectors | interfere like any other sector | modelling choice, stated in every summary |
| Serving rule | strongest received sector after pattern and gas loss | modelling choice (no handover margin) |
| Scheduling and load sharing | none: Shannon bound for one user with the whole carrier | modelling choice; rates are upper bounds, more sites cannot raise them by sharing load |
| Candidate sites (development run) | the four receiver-area roofs with observed height ≥ 10 m, ≥ 100 m apart, antenna at an interior roof point, 3 m mast | development; A4 open (roof-edge placement, see `docs/validation.md` §6) |

## 9. Approved research baseline (reported 2026-11-26 and 2026-11-27, final)

Values live in the configuration files (single source of truth); this table says where, and
what is still open. Reconciled record: `docs/approval-record.md`.

| Assumption | Approved | File | Note |
|---|---|---|---|
| Study district | Tahrir Sq / Bab Al-Sharqi, 33.3280 N 44.4085 E, 1000 × 1000 m, 150 m margin | `study_area.yaml` | research results need the field observations |
| Footprints | OSM + missing footprints from 3D-GloBFP (footprints only) | `study_area.yaml` | footprint and height provenance recorded separately |
| Heights | observation > OSM height > OSM storeys × 3.0 m > authorised dataset (none) > model > placeholder; for simulation experiments the Synthetic Urban Model fills every missing height (seed 42, low/baseline/high) | `study_area.yaml`, `height_models.yaml` | synthetic heights are modelling assumptions (`docs/synthetic-urban-model.md`); 3D-GloBFP heights and GlobalBuildingAtlas not height sources |
| Observations | P0-P1 measured or documented (4); P2 measured or documented preferred, storey-based fallback (34); S storey counts (43); P3 via height sensitivity | `study_area.yaml` | 190 before 2026-11-27 (kept in `history`); storey counts stay *estimated* |
| Radio system | 46 dBm conducted per sector carrier; TR 38.901 element traced (8 dBi peak, 65°), added gain 0; 3 sectors; 10° downtilt; no array gain; isotropic rx at 1.5 m; NF 9 dB; 290 K | `radio_system.yaml` | gain double counting refused on loading |
| Coverage | SINR ≥ −10 dB on 95 % of outdoor cells | `radio_system.yaml` | |
| Interference | reuse 1, load 1.0, co-located sectors interfere, strongest sector serves, no scheduler | `radio_system.yaml` | |
| Atmosphere | clear sky (gas, no rain) | `atmosphere.yaml` | rain 18.6 mm/h only as a sensitivity case |
| Rates | Shannon (all bands) + LTE TR 36.942 (4G), NR TR 38.921 (5G), NR-based approximation (candidate 6G) | `radio_system.yaml` | `docs/rate-mapping-verification.md` |
| Site rule | 3 m mast; roof edge facing each sector, 1 m inset; candidates with observed or storey-based heights, roof ≥ 12 m, ≥ 100 m², ≥ 50 m apart, 20-40; monuments never candidates; SINR greedy | `site_rule.yaml`, `radio_system.yaml` | thresholds may be refined after the survey (documented, geometric) |
| Sector bearings | compass 0/120/240° (0 = north, clockwise) = ray-tracer yaw 90/330/210° | `radio_system.yaml` | runs before 2026-11-27 used yaw 0/120/240° (compass 90/330/210°), recorded in their manifests |
| Profiles, backend | standard 10 m / 1e9 (research baseline), preview 25 m / 1e8, 5 m disabled; CPU for research-baseline runs, GPU and auto for development and custom experiments | `simulation.yaml` | standard to be re-evaluated on the final scene |
| Validation | TR 38.901 UMa/UMi kept; MATLAB external; median \|Δ\| in LOS cells ≤ 2.0 dB, RMSE and NLOS separately; 2-3 reflection-then-diffraction cases | `approvals.yaml` | MATLAB not run yet |

These values are the research baseline (`configs/research_baseline.yaml`). A run with other values
is a custom or sensitivity experiment and records the values it used; no approval is needed.


## 10. Simulation workspace: custom carriers and placement (2026-11-27, custom experiments only)

Decisions recorded by the project owner on 2026-11-27 (`docs/simulation-workspace.md`): the workspace
is the landing page; manual placement on a roof that satisfies the site rule is not by itself a
deviation from the research baseline, but is recorded as **manual placement** (never as an automatic
selection); hypothetical placements are allowed and are custom experiments. Placement is a
classification dimension of its own (`bns.analysis.classification`: automatic / manual / hypothetical).

| Assumption | Value used | Status |
|---|---|---|
| Custom carrier frequency | the intersection of every model applied at the carrier (`bns.app.carriers.supported_ranges_hz`): the scene materials as the installed Sionna RT defines them (ITU-R P.2040; concrete 1-100 GHz and 110-330 GHz, read from the engine's table), gas attenuation (ITU-R P.676 Annex 1: 1-1000 GHz) and the antenna element (3GPP TR 38.901 pattern: 0.5-100 GHz; the isotropic antenna adds no limit). With the baseline sector antenna: **1-100 GHz**. Nothing outside is extrapolated. Numerical limits: none narrower (the radio map and the rate formulas do not depend on the frequency; the ray count follows the cell size, `docs/convergence.md`, and was measured only at the five carriers) | technical limit, *provisional* |
| Gas loss at a custom carrier | **changed 2026-11-27** (authorised addition of ITU-Rpy). The five preset carriers keep their tabulated values (`docs/atmospheric-losses.md`), so the research baseline and every earlier run are unchanged. Any other carrier gets the sea-level specific attenuation of ITU-R P.676 Annex 1 (line by line) in the same reference atmosphere, computed by ITU-Rpy 0.4.0 (edition P.676-12, the edition that library implements); the value, the edition and the library version are stored in the carrier and in the run manifest. ITU-Rpy reproduces the five stored values to 0.0001 dB/km (`tests/unit/test_atmosphere.py`). Before this change an untabulated carrier between 1 and 30 GHz ran without gas loss (recorded "omitted", at most 0.19 dB/km) and one above 30 GHz was refused; runs recorded that way are read as recorded and never recomputed. Gas loss is applied after ray tracing, so the path-gain cache does not depend on it; the evaluation of a run compares the recorded carrier, including its gas value | *provisional* |
| Custom bandwidth | 0.1 MHz up to a quarter of the carrier frequency: path gain, materials and gas loss are evaluated at the centre frequency only | technical limit, *provisional* |
| Radio values and rate mapping of a custom carrier | those of its preset (e.g. NR for a variant of the 5G preset, the NR-based approximation for a candidate 6G preset), with the carrier's bandwidth for noise and rates; the mapping is per Hz and does not depend on the frequency | *provisional* |
| Classification | any carrier that differs from its preset makes the run a Custom Experiment and names the values; selecting fewer than five presets is not a deviation | rule |

## 11. Mixed-generation networks (2026-11-27, custom experiments)

A station may transmit on its own set of carriers (4G, 5G and candidate 6G at once, or one generation
only), each with its own transmit power, antenna pattern, number of sectors, sector bearing, downtilt and
on/off state; its position and antenna height are the station's. A station without its own carriers
transmits on every selected carrier with one set of values: the research baseline, the experiment scripts
and every experiment and run before this change. Code: `bns.app.workspace` (StationCarrier, on_carrier,
evaluate), `bns.simulation.network.spectral_overlap`; tests `tests/unit/test_mixed_network.py`.

| Assumption | Value used | Status |
|---|---|---|
| Who serves on a carrier | only the stations transmitting on that carrier; every other sector on the same carrier interferes (reuse 1, as section 8) | rule |
| Interference from other carriers | a transmitter on another carrier interferes with the share of its received power that falls inside the victim carrier's channel: overlap of the two channels / the interferer's bandwidth (its power spread evenly over its channel). Identical channels: share 1 (co-channel); channels that do not overlap: 0 | *provisional* |
| Adjacent-channel leakage and receiver selectivity | not modelled: carriers whose channels do not overlap never interfere, and the share inside an overlapping channel is not reduced by filtering. Optimistic for adjacent and neighbouring channels | *provisional*, limitation |
| Path gain of an interferer | traced at the interferer's own carrier frequency (with its own antenna); used for the overlapping part of its channel | *provisional* |
| Activity of other carriers | the same interference activity (load) as the carrier's own interferers | *provisional* |
| Results by generation | in every cell the generation's carrier with the highest SINR serves (rate, received power and serving station are that carrier's); a cell is covered if any of the generation's carriers covers it. A presentation of the per-carrier results, not a cell-selection or load-balancing model | *provisional* |
| Classification | a station with its own carriers is a Custom Experiment when they differ from the selected carriers or from the baseline values; the deviations name each station's carriers and each value that differs | rule |

The five presets do not overlap (1.8/20, 3.5/100, 8/400, 15/400 and 28/400 GHz/MHz), so experiments made of
presets only give exactly the results they gave before: the extra term is zero (tests:
`test_without_other_carriers_the_results_are_bit_identical`, the demonstration run's values).

## 12. Approximate placement preview (not a result)

While stations are placed or dragged, the Local Web Studio shows an *approximate preview* of received
power, SINR and serving station on one carrier, computed in tens of milliseconds without ray tracing
(spec v2.1 §5.1 step 4, U5). Code: `bns.analysis.approximate` (tests `tests/unit/test_approximate.py`),
served by `backend/bns_studio/api/preview.py`; speed and the offline error assessment in
`docs/web-studio/phase3-preview.md` (recorded by `backend/tools/phase3_preview_check.py` in
`docs/web-studio/phase3-preview-check.json`). Everything in this section is *provisional*.

**Rule.** A preview is never a result. It is not stored (no run, no database row, no artifact). In the
application it is never compared with a run or another preview, ranked or reported as a result, and it is never
shown without its badge "Approximate preview (TR 38.901 + footprint blockage), not ray-traced". No coverage
figure is derived from it. Results come only from ray-traced path gain (`bns.app.workspace.evaluate`).

The offline error assessment in `docs/web-studio/phase3-preview.md` compares the preview with ray-traced runs, but
only to measure how rough it is. It is not a validation of either model, and its numbers are not results.

### 12.1 What replaces the ray-traced path gain

| Assumption | Value used | Status |
|---|---|---|
| Path loss | 3GPP TR 38.901 V19.5.0 Table 7.4.1-1 **median** path loss (`bns.validation.tr38901`, the functions of the TR 38.901 validation), LOS or NLOS per cell; shadow fading not included | *provisional* |
| Scenario | UMa for an antenna at least 25 m above ground (the UMa height of the TR), UMi street canyon below | *provisional* |
| Heights in the formulas | the actual antenna height of each sector and the experiment's receiver height. The TR states hBS = 25 m (UMa) and 10 m (UMi): other heights are evaluated, not changed, and listed per station in the preview's assumptions (`applicability`) | *provisional*, extrapolation flagged |
| Distance below 10 m | evaluated at 10 m (the TR's lower bound of d2D), counted per station (`cells_below_min_distance`) | *provisional* |
| Frequency | 0.5-100 GHz (the TR's range, checked with `tr38901.applicable`); a carrier outside is refused, never extrapolated | technical limit |
| Antenna gain | the TR 38.901 Table 7.3-1 element (8 dBi, 65°) of the `tr38901` pattern towards each cell, with the sector's bearing and downtilt (`bns.validation.analytic.tr38901_element_gains_dbi`, the function the engine tests compare the traced pattern with); 0 dBi for `iso`. The TR path loss is between isotropic antennas, so the pattern gain is added **once**, where a trace carries it inside its path gain; the power term is the one the core adds to a traced path gain (`bns.app.workspace.radio_inputs`: conducted power for a traced pattern), so no gain is counted twice | rule |
| Antennas, positions, powers | exactly the propagation jobs `bns.app.workspace.jobs` would trace for the stations on the carrier (`on_carrier`: enabled stations and carriers only; sector bearings, downtilt, roof-edge positions) | rule |

### 12.2 What is the core's own evaluation (called, not re-implemented)

Gas and rain loss (`bns.app.workspace.loss_db`, `bns.propagation.atmosphere`); the strongest sector serves,
every other sector on the carrier interferes, co-located sectors included, at the experiment's interference
activity; thermal noise k·T·B plus the noise figure (`bns.simulation.network.network`,
`bns.analysis.link_budget`); other carriers overlapping in frequency interfere with their spectral-overlap
share (section 11). Cells outside the experiment's outdoor mask are not estimated.

### 12.3 Line of sight from the footprints

| Assumption | Value used | Status |
|---|---|---|
| LOS rule (default) | `height_2_5d`: LOS if the straight line from the sector antenna to the cell (receiver height) stays above every roof it passes over, with the recorded roof heights (flat-roof prisms, the station's own roof included). The TR's LOS probability is not used | *provisional* |
| Alternative rule | `footprint_2d`: LOS if the 2D segment crosses no footprint (any footprint blocks whatever its height; the station's own building excluded, the antenna stands on it). Selectable (`los_rule`) | *provisional* |
| Why the height rule is the default | the 2D rule was specified first. Measured against the ray-traced demonstration run (one rooftop station at 58 m, 1.8 GHz), it calls 74 % of the outdoor cells NLOS: received power is underestimated by a median 25.7 dB and 14 % of cells are within 6 dB. The height rule calls 31 % NLOS, median -1.6 dB, 70 % within 6 dB (`docs/web-studio/phase3-preview.md`). A rooftop antenna far above its surroundings is not blocked by a low building in 2D projection | *provisional*, decision of the preview's author, for review |
| Evaluation | footprints on a 1 m raster (a square belongs to a building when its centre is inside; overlaps keep the taller), every segment sampled at least every 1 m | *provisional* |

### 12.4 What the preview leaves out

Specular reflections and diffraction (the ray tracer's mechanisms): NLOS cells take the TR's statistical
NLOS median, which in the study district is about 20 dB below the traced power of shadowed street cells
(median; `docs/web-studio/phase3-preview.md`). Shadow fading. Building materials and the 3D meshes
(footprints and recorded heights only). Outdoor-to-indoor cells. The preview of a candidate 6G carrier uses
the same TR 38.901 model (defined up to 100 GHz); the 6G bands stay candidate research assumptions.

## 13. Study areas created in the studio (Phase 3, 2026-11-28)

The Local Web Studio's Study Area screen creates study areas, imports their OpenStreetMap data, builds their
scenes with the unchanged `scripts/build_dataset.py` and records building observations
(`docs/web-studio/phase3-studio.md`, "Study Area"). Code: `bns.geospatial.area_outline`, `bns.geospatial.osm_xml`,
`osm_source.store_snapshot`, `heights.write_observations_csv`; `backend/bns_studio/services/areas.py` and
`dataset_builds.py`. Tests: `tests/unit/test_area_outline.py`, `test_osm_files.py`, `test_observation_export.py`,
`backend/tests/test_areas_*.py`.

| Assumption | Value used | Status |
|---|---|---|
| Simulated area of a drawn outline | the core's study area is a rectangle, so a drawn polygon, rectangle or circle becomes its **enclosing local rectangle**: the axis-aligned rectangle (x east, y north) of the local transverse Mercator frame centred on the rectangle itself (found from the outline's centroid, then re-centred until the outline is symmetric to 0.1 mm), the frame the core uses for the area. An outline's edges are straight lines in longitude and latitude (as GeoJSON describes them) and curve in the local frame (a 4 km edge along a parallel bows by 0.2 m), so the outline is densified (points at most 25 m apart along every edge) before its extent is taken: the rectangle contains the edges, not only the vertices, to 0.1 mm (a 25 m chord departs from its edge by about 1e-5 m). A circle of radius r becomes 2r × 2r around its centre; a centre and size typed in are the core's rectangle as entered. The whole rectangle is simulated; the outline is kept for display only (`outputs/studio/areas/<name>.json`) and never masks results | *provisional* |
| Values written to `configs/study_area.yaml` | centre rounded to 1e-7° (about 1 cm); sizes enlarged by twice the shift that rounding caused, then rounded up to 0.1 m, so the rectangle still contains the outline, edges included, to 0.1 mm | rule |
| Size limits | refused: a side under 100 m (fewer than ten 10 m cells) or over 4,000 m, or more than 4 km² (the proposed maximum of `api/geometry.py`, enforced as a refusal: traces were measured only on the 1 km² area, `docs/benchmarks.md` §4.1: 0.85 GB peak, time proportional to the rays). Warnings: below 0.25 km² (proposed minimum), above 1 km² (the profiles' ray counts were measured on the 1 km² area, `docs/convergence.md`; receivers farther from a site than measured), the outline covering less than half of its rectangle, overlap with a configured area. Latitude within ±84° | technical, *provisional* |
| Building margin | 0–1,000 m, 150 m by default (every configured area uses 150 m); a smaller margin is a warning | *provisional* |
| Role of a new area | `provisional study area`, `approved: false`, snapshot named after the area; existing entries are never changed or deleted (editing an area means creating a new one). Names are 3–48 characters `[a-z][a-z0-9_]`, never a Windows device name (CON, PRN, AUX, NUL, COM0–9, LPT0–9); a description with a character that is not printable text (C0 and C1 controls, DEL, unpaired surrogates, line and paragraph separators, U+FFFE/U+FFFF) is refused. The new file is built and verified in memory before anything is written, then written atomically and only if it still holds the bytes that were read, under a cross-process lock (`outputs/studio/locks/`) | rule |
| A local OpenStreetMap file | stored as the area's new snapshot with its SHA-256 (never overwriting one). Overpass JSON is stored byte for byte; an `.osm` XML file is converted to the Overpass form the pipeline reads (buildings only, coordinates from the file's own nodes, nothing repaired: a way or member missing from the file stays without geometry and is counted by the parser) and kept beside it (`<name>.source.osm`, own SHA-256). The file is taken to be OpenStreetMap data (ODbL, recorded as such). A file whose outermost buildings stop more than 100 m short of a side of the area's box is a warning (it may have been cut smaller than the area) | *provisional* |
| Online download | only on an explicit confirmation; `osm_source.fetch_snapshot` for the area's box plus 20 m (as `build_dataset.py --fetch`) | rule |
| Observations recorded in the studio | one per building and area; method classes and the accepted classes per worklist priority as `configs/study_area.yaml` (measured/documented = observed, storey count/visual estimate = estimated); a storey count without a height becomes storeys × 3.0 m when a scene is built (the core's rule). They never change an existing scene. Since schema 0006 (Phase 5) the observation's free-text `method` (instrument, drawing, count) is recorded and written to the exported observations file's `method` column; observations recorded before carry an empty method | rule |
| Applying observations | every current observation of the area is written to a new file `data/raw/heights/<area>/studio-<UTC>.csv` (the fieldwork template's columns), and a new variant is built from it with the base variant's height model, seed and datasets (read from the variant name). The same observations give the same file content and therefore the same variant: applying them again is refused; after a failed build the existing file with the same SHA-256 is reused instead of a duplicate (nothing in `data/raw` is ever deleted) | rule |
| Scene builds | one at a time, never while a simulation is queued or running (they share the CPU); a variant that exists is never rebuilt in place. After a server stop, a build whose process has ended is settled from its log: completed and imported when the log has the summary line and `scene.xml` exists (exit code then unknown, noted), interrupted otherwise; an import left running is run again | rule |

## 14. 5G site reuse at the upper mid-band (roadmap indicator, Phase 4, 2026-11-28, *provisional*)

The project description asks the roadmap to consider reusing 5G sites for the upper mid-band (P13). The indicator
is read from recorded runs only; nothing is traced, re-evaluated or estimated for it. Code:
`bns.app.evidence.site_reuse` (definition text `SITE_REUSE_DEFINITION`), served by `GET /api/v1/roadmap/site-reuse`;
tests `tests/unit/test_site_reuse.py`, `backend/tests/test_phase4_reports_api.py`. Values from executed runs are
in `docs/web-studio/phase4-reports-roadmap.md`.

| Assumption | Value used | Status |
|---|---|---|
| Which runs count | recorded single-site, multi-site and site-plan runs that are not invalidated (`configs/invalidated_runs.yaml`), of any classification; each row carries its run's classification and is never presented as validated unless the run is | *provisional* |
| "5G site set" and "6G carrier" | a carrier whose preset is `nr_3500` (5G NR mid-band; the 3.5 GHz band for Iraq is *assumed*) and a carrier whose preset is `c6g_8000` or `c6g_15000` (candidate 6G upper mid-band, a research assumption); custom frequencies or bandwidths of these presets count and are flagged custom | *provisional* |
| Same sites | exactly the same set of stations transmits both carriers: a workspace run's recorded `transmitting_stations` per carrier, a script run's sites (every site carries every carrier), a site plan's two greedy selections. A different set gives no row. Per-carrier antenna settings (bearings, tilt, power) may differ; the row says so (`same_antenna_settings`) | *provisional* |
| The indicator | the 6G carrier's recorded coverage fraction and 5th-percentile Shannon rate (an upper bound) over the outdoor cells, i.e. what the 5G site set reaches at the upper mid-band, beside the 5G carrier's recorded values, the difference in coverage (6G − 5G) and the mapped 3GPP rate (an NR-based approximation for candidate 6G, labelled). Both carriers' coverage thresholds are reported; rows whose thresholds differ are marked | *provisional* |
| Missing values | a value the run did not record stays empty; nothing is filled in or interpolated. With no qualifying run the roadmap says "not available: no run with both carriers on the same sites" | rule |
| Ordering | runs of the approved study district first; runs of development datasets after them, marked as such (each row carries the area's recorded role and the classification's dataset class); within each, best scientific class first (validated research results, research baseline, simulation results, sensitivity analysis, custom experiment, preliminary simulation), then newest | rule |
| Not included | load or scheduling beyond the run's recorded activity factor, beamforming or array gain (excluded from the controlled experiment), site acquisition, backhaul or power constraints; a reuse share of sites that "could" host a sector is not computed (it would need a criterion the supervisor has not set) | limitation |

## 15. Planning extensions (Phase 5, 2026-11-29, *provisional*)

Specification v2.1 §5.1 steps 2, 3 and 7 and A11. None of these traces: the genetic algorithm reads the same cached
path-gain matrices as the greedy, the distribution and the candidate pool are geometry and a link budget, the profile
is geometry. Code: `bns.optimization.genetic`, `bns.app.planning` (`genetic`, `genetic_design`,
`genetic_classification`), `bns.app.distribution`, `bns.geospatial.profile`; tests `tests/unit/test_genetic.py`,
`test_distribution.py`, `test_profile.py`, `test_planning_reevaluation.py`; measurements in
`docs/web-studio/phase5-planning.md` and `phase5-planning-bench.json`. None of these values has been reviewed by the
supervisor.

| Assumption | Value used | Status |
|---|---|---|
| Genetic algorithm | binary chromosome over the candidate sites; first generation = the greedy selection plus random chromosomes with each site on at the greedy's share of the candidates (at least 1/n, at most 0.5); tournament selection (3), uniform crossover (0.9), bit-flip mutation 1/n per gene, elitism (2), population 40, at most 60 generations, stop after 15 without improvement; fixed seed 42 (any seed may be given; it is recorded with every setting). Ties: lower fitness, then higher coverage, then the greedy seed itself, then the bit string, so the greedy selection is kept unless something is strictly better | *provisional* |
| Fitness | sites + 10 × max(0, target − coverage) in percentage points (one percentage point of shortfall costs as much as 10 sites). Valid penalty: greater than 0, at most 10⁶ per request; 0 or less is refused (without a coverage term the fitness rewards removing every site), and a very small positive penalty can still make the empty network the fittest. The settings are checked in one place (`bns.optimization.genetic.check_settings`, the API answers 422 with its message): population at least max(tournament, elite + 1) = 3, patience at least 1, seed non-negative; coverage from the core network function on the cached stacks, every non-serving sector interfering (`bns.app.planning.evaluate`, `bns.simulation.network`); an empty selection has coverage 0 and is never evaluated | *provisional* |
| What the GA result is | a heuristic over the given candidates with no optimality guarantee, like the greedy; reported beside the greedy on the same candidates (sites, coverage, fitness, generations, evaluations). Never a minimum site count. Its selection is a custom experiment (`genetic_classification`: the deviation names the seed and settings); a plan whose configuration was not recorded stays "not recorded" | rule |
| Cell radius R | per carrier: the distance where the 3GPP TR 38.901 path loss (`bns.validation.tr38901`; UMa or UMi as chosen, LOS or NLOS as chosen, the model's own base-station height 25 m or 10 m, receiver at the grid height) plus the carrier's gas loss equals peak EIRP + receive gain − noise (kTB + NF) − coverage threshold, all from the configured radio values (`configs/radio_system.yaml`). Noise-limited (no interference), no shadow fading, median path loss; bisection inside the model's 10 m – 5 km range, a radius at either end is marked, never extrapolated | *provisional* |
| Hexagonal rule | lattice points √3·R apart (rows 1.5·R apart, odd rows offset by half a spacing) through the receiver-area centre; every point whose cell reaches into the receiver area (the box grown by R) is kept, so the cells cover the whole area | *provisional* |
| Roof snapping | each lattice point to the nearest free eligible roof (R-tree) within √3·R/2, closest point–roof pairs first, one roof per point, no two stations (including the design's existing rooftop stations) closer than the site rule's spacing (125 m); a point without one is reported with the reason, and whether it lies inside the area. The stations are a suggestion the user edits (origin "plan", automatic placement), never an optimised or minimal set | *provisional* |
| Candidate eligibility and Poisson-disk pool | eligible roofs are the site rule's (`configs/site_rule.yaml`: minimum roof height and area, observed or storey-based heights, synthetic heights only on a Synthetic Urban Model dataset, never a monument, memorial or artwork); thinned by dart throwing in the site rule's order (tallest roof first) over a grid hash of cell r/√2, so every kept roof is at least r from the others and every dropped one closer than r to a kept one (identical to the site rule's own spacing pass); the count is reported against the 20–40 target, the spacing is the user's to adjust | *provisional* |
| Line-of-sight profile | straight line from the antenna to the point over flat ground at 0 m (the scene's ground plane) and the dataset's buildings as flat-roofed prisms of their current heights (each with its height class and source); exact entry and exit from the footprints; first Fresnel radius √(λ d1 d2 / (d1 + d2)) on horizontal distances; "Fresnel clear" when the surface stays 0.6 r1 below the line everywhere; the knife-edge parameter ν = h √(2 (d1 + d2) / (λ d1 d2)) (the small-angle form of `bns.validation.analytic.fresnel_nu`) and the ITU-R P.526 J(ν) at the worst point are indicative only; the station's own roof is flagged (own-roof shadow). Geometry: received power comes from the ray tracer | *provisional* |


### Objective-driven subset planning (Task 11, provisional algorithm choices)

The candidate roof pool uses the existing site rule; a bounded seeded sample is not a claim of optimal siting.
The search considers physical station subsets with fixed configured carrier membership and radio values. Preliminary
metrics use every Nth outdoor cell in row-major order; finalist metrics use all outdoor cells of the same cached
ray-traced grid. Coverage is the minimum across selected carriers (each carrier's existing coverage definition),
SINR is the minimum of their outdoor fifth percentiles, rate is the minimum median Shannon upper bound. A carrier
without transmitters has zero coverage/rate and unavailable SINR. The balanced score is the weighted average of
coverage, q/(1+q) for worst-carrier median spectral efficiency q (bit/s/Hz), and 1-count/max_sites. The minimum-site
objective ranks target-feasible subsets first by count, then coverage; infeasible subsets are explicitly labelled.
These are configurable planning preferences, not validated radio parameters. Beam width four, bounded seeded subset
exploration, candidate and trial limits are computational heuristics; results are never globally optimal by claim.
No new ray tracing is done in this search; missing traces must be acquired through the existing simulation workflow.


Task 12: locked enabled stations are mandatory in every subset; station count, power and spacing constraints apply to
them too. Alternative comparisons use the same current full-grid cache evaluation and worst-carrier metrics as Task 11;
no ranking is produced for differing scientific scopes. This is a planning policy, not a new propagation assumption.


Study-area UX revision: earlier provisional creation-size refusal (100–4000 m / 4 km²) is now advisory only.
This is an input workflow change, not an extension of convergence evidence. Technical projection/geometry and
execution resource constraints still apply; the simulation continues to use its enclosing rectangle.

## 16. Coverage criteria, interference floor and validation classification (2026-12-06, *provisional*)

| Item | Rule | Status |
|---|---|---|
| Three coverage criteria | Every carrier summary reports, over the outdoor cells: SINR coverage (best-server SINR ≥ the SINR threshold), received-power coverage (best-server received power ≥ `rx_power_threshold_dbm`) and combined coverage (both). The run's criterion (`coverage_threshold.definition`: `snr_db`, `rx_power_dbm` or `combined`) decides `covered`, `coverage_fraction`, the maps and every planning algorithm, so planning, maps and reports use one definition. A criterion without a threshold is reported as "not set", never as a number | rule |
| Received-power threshold | `rx_power_threshold_dbm` is **undecided** in the research baseline: no source gives one value comparable across the five bands (`docs/radio-parameters.md` §4: −91 dBm LTE Band 3 at 20 MHz, about −85.5 dBm n78 at 100 MHz, −79.3 dBm EIS n257 at 400 MHz, nothing at 8 and 15 GHz). The project description (§6) defines coverage by received power, so the value is a decision for the supervisor or a radio engineer. A run may set it as a custom experiment (override `rx_power_threshold_dbm`, −150 to 0 dBm), recorded in the manifest. An undecided parameter has no value and is not part of the baseline fingerprint | *provisional* |
| SINR interference floor | With K co-channel transmitters, the strongest serving and load a, every interferer is at most as strong as the server, so best-server SINR ≥ −10 log10(a (K − 1)) where noise and other carriers are negligible (one 3-sector site at full load: −3.0 dB). Each summary records this floor and whether the SINR threshold lies below it. The approved −10 dB threshold lies below the floor for every network of up to 10 sectors at full load (equal at 11), so SINR coverage there can only be lost to noise (range): this, not an error, is why SINR coverage is close to 100 % in small dense layouts. Results are not changed | analytical |
| Maximum received power | `rx_power_dbm_max` (best server, outdoor cells) is recorded so that unusually high values can be checked against free space (54 dBm peak EIRP at 10 m gives about −23 dBm at 1.8 GHz) | diagnostic |
| LOS classification in the TR 38.901 comparison | A cell is LOS when its line-of-sight-only traced power is at least 0.9 of the cell-averaged free-space power, NLOS when it is zero, and mixed otherwise; mixed cells are excluded from the error statistics, exponent fits and LOS-probability table and counted. The threshold (`--los-threshold`) is recorded with every result. Before 2026-12-06 any LOS ray in a cell made it LOS | *provisional* |
| Path-loss exponent | The LOS exponent is fitted below the breakpoint d'BP only (the range of TR 38.901's 2.2 / 2.1); the whole-range fit is reported beside it. NLOS keeps one whole-range fit | rule |
| UMa user height | hE is fixed at 1 m, so UMa is refused for users above 13 m; the UMa LOS probability includes C′(hUT) | rule |
| Convergence floor | Two 1e9-ray maps with different seeds measure diffraction sampling noise only (rays start on a deterministic lattice). The lattice-spacing error of the reference is not measured yet (`run_convergence.py --floor-rays 2e9`); the 1.4–2.0 dB floor is a lower bound | open measurement |
| Site selection (SINR greedy) | Candidates are added by best whole-network coverage, continuing past local stalls up to the site limit; the shortest prefix meeting the target is reported, then sites whose removal keeps the target are removed one at a time (highest remaining coverage first, ties lowest index). If the target is never met, the highest-coverage prefix is reported. The result is the smallest feasible count found among the evaluated candidates (heuristic), never a minimum; pruning and the full addition path are recorded. Before 2026-12-06 the greedy stopped at the first stall and did not prune | rule |
| Genetic algorithm result | Evolution still uses sites + penalty × shortfall (§15), but the returned and compared selection is ranked lexicographically: target met, then fewer sites, then higher coverage (none meets the target: higher coverage, then fewer sites); ties keep the greedy seed. "Better than the greedy" uses the same order | rule |
| Objective search budget | Singleton evaluations are capped so every size up to `max_sites` keeps a share of the budget; for the minimum-site objective growth stops at the first size meeting the target on the sampled cells, and the best set of that size and the two sizes below it are evaluated on the full grid before ranking. Sizes never evaluated are reported (`sizes_not_evaluated`) | rule |
| Candidate pool and site density | `plan_sites.py` uses the whole rule pool by default; a `--max-candidates` cap that removes candidates is a recorded deviation (custom experiment). Sites per km² use the receiver box (gross, including buildings: `density_area_definition`); the outdoor area (outdoor cells × cell area) is recorded beside it | rule |
| Site density in multi-site and workspace runs | Sites per km² = stations transmitting on the carrier / receiver-box area (as for site plans); runs before 2026-12-06 show a value derived from their recorded station count and receiver grid extent, labelled "derived" | rule |
| 5G site reuse copy | "Duplicate as candidate 6G" keeps the 5G mid-band preset `nr_3500` on the same stations beside the 8 and 15 GHz presets, so the site-reuse indicator (§14) gets its reference; the bands do not overlap (spectral overlap 0), so the 6G results are unchanged | rule |
