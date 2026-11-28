# Test plan: optional 8×8 beam-steering extension (P11)

**Status: plan for approval. No test is implemented.** The model and its derivations are in
`docs/proposals/8x8-beam-steering.md` (cited below as "the proposal", by section). If the
extension is approved, the tests come first (`CLAUDE.md`: test-first, with analytical cases for
anything scientific).

**Where the expected values come from.** They were computed on 2026-11-29 with NumPy, from the
formulas of the proposal (§3, §4, §6). They use the engine's conventions as read in Sionna RT 2.2.0:

- element order n = j·rows + i;
- array response a_n(û) = exp(+j2π d_n·û);
- TR 38.901 element
  A = −min(−(A_V + A_H), 30) + 8 dB, with A_V = −min(12((θ − 90°)/65°)², 30) and
  A_H = −min(12(φ/65°)², 30).

The engine tolerances come from the measurements in proposal §7 (this PC, CPU variant
`llvm_ad_mono_polarized`). Angles are in the panel frame (x = boresight, φ counter-clockwise)
unless stated otherwise.

| Group | Kind | Proposed file | Run with |
|---|---|---|---|
| T-A codebook and array factor | analytical, no engine | `tests/unit/test_beams.py` | `uv run pytest` |
| T-B power normalisation | analytical, no engine | `tests/unit/test_beams.py` | `uv run pytest` |
| T-C beam selection and interference | analytical, no engine | `tests/unit/test_beam_network.py` | `uv run pytest` |
| T-D job keys, cache, scope, classification | unit | `tests/unit/test_simulation_cache.py`, `test_validation_scope.py`, `test_classification.py` | `uv run pytest` |
| T-E engine | scientific, real engine | `tests/scientific/test_beams_engine.py` | `uv run pytest -m engine` |
| T-F beam convergence | measurement script | `scripts/run_convergence.py` (beam jobs) | before any reported number |
| T-G regression, extension off | unit + tools | existing suites, `backend/tools/phase4_regression_check.py`, a key-audit tool | every change |
| T-H performance | benchmark, informative | `scripts/diagnose_trace_time.py` (beam job) | on this PC and the laptop |

## T-A Codebook and array factor

| ID | Test | Expected | Tolerance | Derivation |
|---|---|---|---|---|
| A1 | Element order of `PlanarArray(2, 2)`: positions of n = 0…3 (in λ) | (0, −0.25, +0.25), (0, −0.25, −0.25), (0, +0.25, +0.25), (0, +0.25, −0.25) | exact | §2: y = d_H(j − (cols−1)/2), z = −d_V(i − (rows−1)/2), n = j·rows + i. The engine check (E6) compares with `normalized_positions`; already confirmed for 8×8, 8×1 and 2×1 in the measurements |
| A2 | Unit norm of every codebook precoder | ‖p_k‖² = 1 | 1e-12 | §3.3: 64 entries of magnitude 1/8 |
| A3 | Orthogonality | \|p_kᴴ p_l\| = 0 for k ≠ l | 1e-12 (measured 4.4e-16) | §3.3: u_k − u_l = (k − l)/4 gives sums of 8th roots of unity |
| A4 | Pointing angles φ_k = asin((2k − 7)/8) | −61.045, −38.682, −22.024, −7.181, 7.181, 22.024, 38.682, 61.045° | 1e-3° | §3.3 |
| A5 | Broadside precoder 1/8·[1…1]: array gain and peak gain | \|aᵀp\|² = 64, i.e. **18.0618 dB**; G = **26.0618 dBi** | 1e-4 dB | §3.2: aᵀp = 64/√64 = 8; element 8 dBi at boresight, so the element pattern changes by 0 dB |
| A6 | Gain in each steering direction: element gain there + 18.0618 dB | element 7.8535 / 6.6223 / 3.7501 / −2.5841 dBi gives **25.9153 / 24.6841 / 21.8119 / 15.4777 dBi** (\|φ\| = 7.181 / 22.024 / 38.682 / 61.045°) | 1e-4 dB | §3.4: the change of the element pattern at the steering angle is 8 − 7.8535 = 0.1465 dB at 7.18° |
| A7 | Maximum of element × array factor (beam squint toward boresight) | 25.9213 dBi at ±6.90°; 24.7469 at ±21.00°; 22.0731 at ±36.35°; 16.7773 at ±54.20° (all at panel elevation 0) | ±0.002 dB, ±0.05° (grid 0.05° × 0.1°) | numerical maximum of A·\|AF_H\|²\|AF_V\|²/64 |
| A8 | Upper bound | \|a(û)ᵀp\|² ≤ 64 at 10⁵ random directions, every beam | exact (≤ 64 + 1e-9) | Cauchy-Schwarz, §3.2 |
| A9 | Crossover and coverage of the sector | DFT crossover −3.8665 dB; 8-element half-power width 12.80°; best beam over ±60° in the panel horizontal plane ≥ element + 14.195 dB (largest margin 18.062 dB); smallest best-beam gain 15.49 dBi at ±48.59° | 1e-3 dB, 0.01° | §3.3: crossover at half spacing, [sin(π/2)/(8 sin(π/16))]² |
| A10 | Parseval identity | mean_k \|a(û)ᵀp_k\|² = \|AF_V(u_z)\|²/8 = \|a_colᵀ p_col\|² for an 8 × 1 column with p_col = 1/√8 | 1e-12 (measured 1e-14) | §6.3 |
| A11 | Vertical nulls of the 8 rows | 14.478°, 30.000°, 48.590° from the panel broadside. Ground distances with 10° tilt: 32.9 / 17.9 / 9.2 m (h = 15 m), 65.9 / 35.8 / 18.3 m (30 m), 98.8 / 53.6 / 27.5 m (45 m) | 1e-3° / 0.1 m | §3.4: sin offset = m/(N·d), m = 1, 2, 3 |
| A12 | Steering sign | A precoder built for +38.68° has its largest response at u_y > 0 (counter-clockwise); the conjugate precoder points to −38.68° | exact | §3.2 with Sionna's +j convention; confirmed in the engine (E2) |
| A13 | World directions with 10° mechanical tilt | azimuth from boresight ±7.29 / ±22.33 / ±39.11 / ±61.42°; depression 9.92 / 9.26 / 7.79 / 4.82° | 0.01° | rotation R_y(10°) of (cos φ_k, sin φ_k, 0) |
| A14 | Far field 2D²/λ and aperture side 8·λ/2 | 0.525 / 0.979 / 1.836 / 4.197 / 8.161 m; side 4.28 / 7.99 / 14.99 / 34.26 / 66.62 cm (28 / 15 / 8 / 3.5 / 1.8 GHz) | 1 mm | §2; D = aperture diagonal = 7·0.5·√2 λ |

## T-B Transmit-power normalisation

| ID | Test | Expected | Tolerance | Derivation |
|---|---|---|---|---|
| B1 | Conducted power per sector | P·Σ\|p_n\|² = P: 46 dBm stays 46 dBm; 27.9382 dBm per element | 1e-12 dB | §4 |
| B2 | Element radiated efficiency by numerical integration (2400 × 4800 midpoint grid) | η_E = 0.6568 (Sionna `compute_gain` prints 65.68 %) | 5e-4 | §4.1 |
| B3 | Isotropic elements, λ/2 linear array, steered to 40° | radiated power / conducted = **1** | 1e-12 | R_mn = sinc(2\|d_m − d_n\|) = δ_mn for integer half-wavelength distances |
| B4 | Isotropic elements, 8 × 8 planar: closed form pᴴRp | broadside 0.679986; beams (inner to outer) 0.698096, 0.758947, 0.905017, 1.637939; numerical integration equals the closed form | 1e-6 closed form; 1e-5 integration (measured equal to 6 digits) | §4.1; physical check: two-sided broadside directivity 64/0.68 = 19.7 dBi ≈ 2π·16 = 20.0 dBi |
| B5 | TR 38.901 element, 8 × 8: radiated power relative to the single element | beams (outer to inner) −1.7834, +1.4973, +3.4419, +4.3338 dB; broadside +4.4422 dB; codebook mean +2.4282 dB | 0.005 dB | §4.1 |
| B6 | P-B scale factors and peak gains | factors = −B5 per beam (+1.78, −1.50, −3.44, −4.33 dB, outer to inner); peak gains 17.26 / 20.31 / 21.24 / 21.58 dBi | 0.01 dB | §4 option P-B |
| B7 | P-B never changes a job key | Two evaluations of the same cached beam maps, one with P-A and one with P-B, use identical job keys and no new trace | exact | the normalisation is radio-side |
| B8 | Peak EIRP | element 54.00 dBm; broadside 72.0618 dBm; codebook beams (inner to outer) 71.915 / 70.684 / 67.812 / 61.478 dBm | 1e-3 dB | 46 dBm + A5/A6 |
| B9 | No added gain | For an arrayed carrier, `RadioSystem` refuses `tx_antenna_gain_dbi ≠ 0` and an EIRP definition; `received_power_dbm` receives the conducted power only | exact | `CLAUDE.md`: never add a gain on top of a traced pattern |
| B10 | Informative: directivity of the broadside beam | 26.0618 − 10·log10(η_E·10^0.44422) = 23.445 dBi; aperture limit 10·log10(4π·16) = 23.033 dBi | 0.01 dB | §4.1 |

## T-C Beam selection and interference (radio level, synthetic arrays)

The interference toy works in units of the noise power: N = 1, best serving beam S = 100, and one
interfering sector whose beams give I_b = (8, 4, 2, 1, 0.5, 0.25, 0.125, 0.125). The expected
values follow from proposal §6.1, §6.4:

| ID | Rule | Interference | SINR (linear / dB) | Shannon rate (bit/s/Hz) |
|---|---|---|---|---|
| C1 | I-U uniform | 2 | 33.333333 / 15.2288 | 5.101538 |
| C2 | I-U, α = 0.5 | 1 | 50.000000 / 16.9897 | 5.672425 |
| C3 | I-L, π = (½, ¼, ⅛, ⅛, 0, 0, 0, 0) | 5.375 | 15.686275 / 11.9552 | 4.060590 |
| C4 | I-W worst beam | 8 | 11.111111 / 10.4576 | 3.598259 |
| C5 | forbidden sum (must never be produced) | 16 | 5.882353 / 7.6955 | 2.782902 |

Tolerance 1e-6 on every value.

| ID | Test | Expected |
|---|---|---|
| C6 | Jensen bound | mean over a uniformly random interfering beam of log2(1 + S/(I_b + N)) = **5.520613** ≥ 5.101538 (C1); the reported rate is the lower value |
| C7 | Serving (sector, beam) | argmax over every (s, b) of R_s,b; ties take the first index; gas loss is equal for all beams of one sector, so it never changes the beam inside a sector |
| C8 | Forbidden-sum guard | The signal equals max_b R_s*,b, never Σ_b; the serving sector's other beams never appear in its cells' interference. Duplicating the serving sector's beam maps leaves the SINR of the cells it serves unchanged |
| C9 | Activity factor | α scales the interference only; α = 0 gives SNR = S/N |
| C10 | Ordering of the rules | at every cell I-U ≤ I-W and I-L ≤ I-W; the forbidden sum ≥ I-W |
| C11 | Load-weighted shares | π_s,b = n_s,b/n_s from the serving map; Σ_b π_s,b = 1; a sector serving no outdoor cell gets 1/8 each |
| C12 | **Reduction to the baseline** | With one beam per sector, `beam_network` gives layers and a summary `np.array_equal` to `network()`: on random stacks and on the cached stack of a saved run |
| C13 | Mixed network | Sectors with 8 beams and sectors with one element on the same carrier: the single-element sectors enter with π = 1; the serving rule and the SINR follow §6.1 cell by cell (hand-built 2 × 2 grid) |
| C14 | Other carriers | An arrayed interfering carrier contributes share × α × Σ_s Σ_b π_s,b R_s,b (`spectral_overlap`); with an overlap of 0 the results are bit-identical to no other carrier |
| C15 | Assumption record | The summary records the rule (I-U / I-L / I-W), the normalisation (P-A / P-B), the codebook id and the activity value |

## T-D Job keys, cache, validation scope and classification

| ID | Test | Expected |
|---|---|---|
| D1 | **Golden keys** (current code, 2026-11-29): `job()` of `tests/unit/test_simulation_cache.py` | `6c6281a2ad159b9ed7ae09fa0d9a2a32ee81f1edaf0d34bc228fee709f753636` |
| D1 | The same fixture at 28 GHz with `Antenna("tr38901", "V", (π/2, radians(10), 0))` | `b47f8f03f75147b0012d89f5daaab56de781b976db418203de4e385031e7539c` |
| D1 | `validation_scope.key` of that sector's scope (grid of the fixture, 10⁹ rays, seeds (1,)) | `083e3d9eb934ce94` |
| D2 | Without an array, `key_fields()["antenna"]` has exactly the keys pattern, polarization, orientation_rad | exact |
| D3 | Each of rows, cols, d_V, d_H, codebook id, beam index and precoder changes the key | parametrised like `test_every_propagation_dependency_changes_the_key` |
| D4 | No beam key equals the element key of the same sector | exact |
| D5 | `to_dict` / `from_dict` round trip with and without an array; a stored dict without `array` loads as `None` | exact |
| D6 | Key audit (read-only tool; the cache is git-ignored): `PropagationJob.from_dict(manifest["job"]).key()` equals the stored key for every entry of `data/cache/pathgain` | 2,158 of 2,158 entries today |
| D7 | The validation scope with an array differs from the one without; the baseline scope key stays D1 | exact |
| D8 | The worker's scene key separates array geometries; a batch mixing element and beam jobs traces each with its own `tx_array`, and never two beams in one solver call | exact (unit test on the grouping function) |
| D9 | Classification: an extension forces Custom Experiment; result is never Research Baseline or Validated Research Results, even with matching evidence; label contains "8×8 beam-steering extension"; `as_dict` has no `extensions` key when empty | exact |
| D10 | i18n: the new keys exist in `ar` and `en` | `tests/unit/test_i18n.py` |

## T-E Engine tests (`-m engine`, small, CPU)

Free-space geometry for E1-E4: transmitter (0, 0, 30 m), yaw 0 (east), downtilt 10°, 28 GHz, empty
scene, receivers on the 1.5 m plane, line of sight only, 10⁸ rays.

| ID | Test | Expected | Tolerance (measured on this PC) |
|---|---|---|---|
| E1 | Map 400 × 400 m centred at (200, 0), 4 m cells; traced map against (λ/4πr)²·G_E(û)·\|a(û)ᵀp\|² at the cell centres, over cells within 10 dB of the analytical maximum: element, broadside, beam +38.68°, 8 × 1 column | \|median\| ≤ 0.05 dB, p95 ≤ 0.3 dB, peak cell within ±1 cell | element 0.000 / 0.022 dB; broadside −0.003 / 0.067; beam +38.68° −0.002 / 0.143; column 0.000 / 0.075 |
| E1h | Hand check at the boresight ground point: grid of 21 × 21 cells of 2 m centred at (161.632, 0), so the central cell's centre is where the boresight meets the plane (r = 164.125 m). Path gain there: 28 GHz broadside **−79.6326 dB**, element −97.6944, column −88.6635; 15 GHz −74.2113 / −92.2731 / −83.2422; 8 GHz −68.7513 / −86.8131 / −77.7822 | Friis 20·log10(4πr/λ) = 105.6944 / 100.2731 / 94.8131 dB, plus 8 + 18.0618 (broadside), 8 (element) or 8 + 9.0309 (column) | 0.1 dB (cell average against centre) |
| E2 | Pointing: the peak cell of each of the 8 beams | world azimuth of the peak at the beam's squinted maximum: ±7.0°, ±20.9°, ±36.35°, ±53.6 to 54.8° | ±2.5° (measured: exactly these) |
| E3 | Two sites in free space: A as above, B at (400, 0, 30 m) facing west (yaw π), both 10° tilt. Mean of B's 8 beam maps against E[I] = P(λ/4πr)²G_E\|AF_V\|²/8; SINR of `beam_network` against S/(E[I] + N), with S = max_b of A's analytical beams and N = −78.9546 dBm (400 MHz, NF 9 dB, kT = −173.9752 dBm/Hz) | equal | 0.3 dB in cells within 10 dB of the maxima |
| E4 | Parseval in the engine: mean of 8 beams (one call each) against the 8 × 1 column | free space: max relative difference ≤ 1e-5 (measured 1.2e-6). Phase 0 block scene, LOS + specular only: ≤ 1e-5 (deterministic part; `docs/benchmarks.md`: 2 parts in 10⁷). With diffraction: median ≤ 1 % (measured 0.35 % for an orthogonal 2 × 1 pair) | as stated |
| E5 | A 1 × 1 `PlanarArray` with the explicit precoder [1 + 0j] against today's call without a precoder, LOS + specular | relative difference ≤ 1e-6 | deterministic part |
| E6 | `PlanarArray(rows, cols).normalized_positions` equal the order `bns` builds precoders for | 8 × 8, 8 × 1, 2 × 1 | exact (1e-6) |
| E7 | One beam per call: the same beam job traced alone and inside a sector batch | maps within the run-to-run spread of the element (outdoor p95 ≤ 2 dB at preview; measured element 1.6 dB) | a batched solver call failed this (p95 8.2 dB) and is therefore not used |

## T-F Beam convergence (before any reported number)

The approved profiles were measured for single elements (`docs/convergence.md`). They do not
transfer to beams (proposal §7.3).

| ID | Measurement | Acceptance (decision for the supervisor) |
|---|---|---|
| F1 | Final scene, 2 sites × 1 sector × 2 bands (15, 28 GHz) × 8 beams: maps at 10⁸ rays and two independent 10⁹-ray maps (seeds 1 and 2) | The same criteria as the profiles: preview informative (single elements: 2.9 dB for 95 % of cells against 10⁹); standard accepted if two 10⁹ maps agree like the single elements (1.4-2.0 dB for 95 % of cells, no cell missed). Cost about 32 beam traces at 10⁹ rays (≈ 1 h on this PC, estimate) plus 32 at 10⁸ |
| F2 | Selection bias: best-beam map at 10⁸ rays against the mean of the two 10⁹ best-beam maps | Report the median and p95 bias in dB; a profile is acceptable for beams only if the bias is within its convergence tolerance |

## T-G Scientific regression with the extension off

Re-tracing is not bit-reproducible even today (proposal §7.3: the same element job traced twice
differed by 0.019 dB median, 1.6 dB p95 outdoors; `docs/benchmarks.md` §7). Regression is
therefore defined, as the project already does, on cached path gain and on everything computed
from it.

| ID | Check | Expected |
|---|---|---|
| G1 | `uv run pytest`, `uv run pytest -m engine`, `uv run pytest -m app`, backend tests | all pass unchanged; no existing test edited |
| G2 | D1 golden keys and D6 key audit | unchanged; 2,158 of 2,158 |
| G3 | `backend/tools/phase4_regression_check.py`: every saved workspace run evaluated again from its recorded configuration and the cache | arrays bit-identical and summaries equal; last record 26 runs, 637 arrays, 1,665 values. Run it once before the change to fix the reference count |
| G4 | `link_budget.sinr` without `interfering_w`, and `network()` / `multi_site()` | `np.array_equal` to outputs pinned from the current code on seeded random inputs (fixture written before the change) |
| G5 | `scripts/research_baseline.py` | every item "baseline"; `configs/beam_extension.yaml` is not read |
| G6 | Classification of every saved run, recorded against recomputed | identical; no `extensions` field appears |
| G7 | No array by default | `experiment.jobs_for`, `workspace.jobs` on presets and every existing script produce no `Antenna.array` |
| G8 | Report of a baseline run | byte-identical HTML apart from the date line; no extension section |

## T-H Performance (informative)

| ID | Measurement | Reference on this PC (preview, study district, 28 GHz) |
|---|---|---|
| H1 | Seconds per beam trace / element trace | 12.2 / 8.9 s (×1.37); 8 × 1 column 9.6 s (×1.08); 8 beams in one call 95.3 s (no saving). Standard profile: to measure (estimate ≈ 100 s per beam) |
| H2 | Peak worker commit | ≤ 1.5 GB (measured 0.94 GB; element 0.86 GB) |
| H3 | Cache size per beam map | 7.6 KB at 25 m; about 40 KB at 10 m (to confirm) |
| H4 | First-compilation retries of new array kernels | logged per attempt with exit code (measured: 4 of 10 worker launches retried, all results from clean exits) |
