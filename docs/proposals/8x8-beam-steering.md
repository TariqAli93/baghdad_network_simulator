# Proposal: optional 8×8 antenna array with beam steering (P11)

**Status: proposal for approval. Nothing is implemented.** No file under `src/`, `scripts/`,
`configs/`, `backend/` or `frontend/` was changed. Written 2026-11-29 on branch
`feature/local-web-studio`. Test plan with expected values: `docs/proposals/8x8-beam-steering-tests.md`.

Requirement: P11 ("8×8 antenna array with beam steering", optional in
`Project_Description_4G_5G_6G_Baghdad.pdf`); web specification v2.1 §5.1 step 8, which reads in
translation: *"8×8 array (P11, optional): a limited codebook of 8 beams per sector, each beam a
stored trace; a beam-selection model sets the wanted signal, the interference and the power
normalisation under documented assumptions; the best beams of a cell must not be summed as if they
were broadcast simultaneously without constraint. The cost is ×8 traces, so it runs only for the
upper bands and the final sites."*

## 0. Summary

- **The engine supports it directly.** Sionna RT 2.2.0 forms a beam inside the radio-map solver.
  Each traced ray is combined coherently over the array elements with a per-transmitter precoding
  vector (`RadioMapSolver(..., precoding_vec=...)`). One solver call gives one beam's path-gain
  map. Per-element maps are neither needed nor usable.
- **Verified on this PC in free space.** An 8×8 array with the TR 38.901 element matches
  Friis × element pattern × |array factor|² in the main-lobe cells: median within 0.003 dB, 95 %
  within 0.14 dB. The beam points where the precoder says, and the codebook identities hold to
  10⁻⁶ (section 7).
- **Proposed model:**
  - 8 orthogonal DFT beams per sector in panel azimuth, at the approved 10° mechanical downtilt;
  - the approved 46 dBm conducted power and the unit-norm precoder, so the array gain lives in the
    traced path gain and is never added;
  - serving beam = strongest received (sector, beam) pair;
  - one beam per sector at a time;
  - interference = expected power of every other sector over its codebook (uniform beam use by
    default), times the approved activity factor. With one beam per sector this reduces exactly to
    today's formula.
- **Measured cost (study district, 28 GHz, preview profile, one sector):**

  | Trace | Time | Relative to the element |
  |---|---|---|
  | Element trace | 8.9 s | — |
  | One 8×8 beam | 12.2 s | ×1.37 |
  | One sector's 8 beams | ~98 s | ×11 |

  Peak memory stays under 1 GB. A beam map takes 7.6 KB on disk.
- **Classification.** The extension is off by default, always a Custom Experiment with an
  "8×8 beam-steering extension" tag, never the Research Baseline and never Validated.
- **Two scientific caveats need a decision:**
  - this array model does not conserve radiated power (up to +4.4 dB over the single element;
    section 4);
  - beam maps may need more rays than the element maps (section 7.3).

## 1. Decisions this touches

| Recorded decision | Effect of the extension |
|---|---|
| A3 (`docs/approval-record.md`): TR 38.901 element traced, **no array gain**, the controlled experiment | Unchanged. The research baseline keeps one element per sector; the extension is a separate custom experiment |
| C5 (`docs/supervisor-decisions.md`): array gain per band as **"discussion only, by link-budget arithmetic"** | The extension goes beyond C5: it traces the array. **Needs explicit approval (D1).** |
| `docs/methodology.md` §2: deployment interpretation as a discussion, "not by building a second simulator" | The extension reuses the same engine, cache and radio pipeline; it adds one antenna option and one interference rule |

## 2. What the installed engine supports (read in `.venv`, Sionna RT 2.2.0, mitsuba 3.9.1, drjit 1.5.0)

| API | What it does |
|---|---|
| `sionna.rt.PlanarArray(num_rows, num_cols, vertical_spacing=0.5, horizontal_spacing=0.5, pattern, polarization, polarization_model="tr38901_2")` (`antenna_array.py`) | Elements in the local y-z plane, boresight along local +x; positions in wavelengths. Element n = j·rows + i (column-first; i row from the top, j column from the left), y = d_H(j − (cols−1)/2), z = −d_V(i − (rows−1)/2) |
| `Scene.tx_array` | One array for every transmitter of a scene |
| `AntennaArray.rotate(wavelength, orientation)`, used by `Scene.sources` / `_endpoints` | Element positions turn with the `Transmitter` orientation; the existing sector yaw and downtilt therefore orient the panel |
| `RadioMapSolver.__call__(scene, center, orientation, size, cell_size, measurement_surface, precoding_vec, samples_per_tx, max_depth, los, specular_reflection, diffuse_reflection, refraction, diffraction, edge_diffraction, diffraction_lit_region, seed, rr_depth, rr_prob, stop_threshold, check_cells_area, modified_scene)` | `precoding_vec = (real, imag)` as `mi.TensorXf` of shape `[num_tx, num_tx_ant]` (one precoder per transmitter) or `[num_tx_ant]` (shared). Default: (1/√N)·[1,…,1], the broadside beam |
| `RadioMapSolver._synthetic_array_weighting` | Per ray: w = Σ_k p_k exp(+j 2π d_k·r̂/λ), with r̂ the departure direction. Transpose product, no conjugation (the docstring says so) |
| `PlanarRadioMap.add_paths` | `a += aw @ e_field; a = squared_norm(a)`: coherent over the elements of each path, then power summed over paths and the cell area |
| `_evaluate_first_order_diffraction` | The same weighting, with the direction from the transmitter to the diffraction point |
| `RadioMap.path_gain` | `[num_tx, ny, nx]`: one map per transmitter, so several beams can share one call |
| `AntennaPattern.compute_gain()` | The `tr38901` element: directivity 9.83 dB, gain 8.00 dBi, radiated efficiency 65.68 % (its docstring) |

Consequences:

- **A beam map is one ordinary trace with a precoder.** Per-element maps (×64) cannot be combined
  into a beam: a radio map stores power summed over paths, so the cross terms between elements are
  lost.
- **`PathSolver` with a synthetic array would allow re-steering after tracing, but is not proposed.**
  It returns point receivers, not cell averages, so its results would not be the
  convergence-checked radio-map quantity.
- **The model is a plane-wave synthetic array.** One ray family leaves the array centre and the
  element phases are added analytically. This is valid in the far field (2D²/λ with D the aperture
  diagonal):

  | Band | Far-field distance |
  |---|---|
  | 28 GHz | 0.53 m |
  | 15 GHz | 0.98 m |
  | 8 GHz | 1.84 m |
  | 3.5 GHz | 4.2 m |
  | 1.8 GHz | 8.2 m |

  The model ignores blockage of individual elements; the aperture is 4.3 cm at 28 GHz and 34 cm at
  3.5 GHz.
- **Several beams in one call are not used.** The call traces samples × beams rays in one
  wavefront with 32-bit indices, so 8 beams × 10⁹ rays (the standard profile) cannot share a call
  (inferred from the code, not tested). Section 7.3 adds a second reason: a batched call changes
  the Monte-Carlo realisation.
- **No helper is needed.** Sionna RT has no codebook or steering helpers (`sionna-phy` is not
  installed). The precoders are 64 complex numbers per beam, computed with NumPy.

## 3. Array model and codebook

### 3.1 Geometry and element

| Item | Proposal | Basis |
|---|---|---|
| Array | 8 × 8 uniform planar array, d_H = d_V = 0.5 λ, 64 elements per sector | P11; Sionna `PlanarArray` defaults; half-wavelength spacing as in the 3GPP panel model (`3GPP-TR38901` §7.3) |
| Element | The approved TR 38.901 Table 7.3-1 element (65°, 8 dBi, 30 dB front-to-back; Sionna `"tr38901"`), traced | `3GPP-TR38901`, `ITU-M2412`; unchanged from the baseline |
| Polarisation | V, one port per element (64 ports), as `configs/simulation.yaml` | Dual polarisation would give 128 ports and needs a polarisation-precoding rule: out of scope |
| Panel orientation | Exactly the approved sector antenna: bearings 0/120/240°, 10° mechanical downtilt (`setup.sector_antennas`) | The array broadside equals today's element boresight, so the comparison isolates the array |
| Mast position | The approved roof-edge position per sector (site rule) | unchanged |
| Per band | The same 8 × 8 at every band where it is used, so the aperture shrinks with frequency (side 4.3 cm at 28 GHz, 8.0 cm at 15 GHz, 15.0 cm at 8 GHz, 34.3 cm at 3.5 GHz) | **Decision D2** (alternative: same physical aperture, more elements at higher bands) |

### 3.2 Array factor, beam and gain

The notation follows the engine exactly:

- In the panel frame (x = boresight, y = left, z = up), a direction is û(θ, φ), with θ the zenith
  angle and φ the azimuth counter-clockwise from boresight.
- The element positions are d_n, in wavelengths.
- The array response is a_n(û) = exp(+j 2π d_n·û).

With a precoder p ∈ ℂ⁶⁴, ‖p‖ = 1, the power pattern and the traced radio map of the beam are:

```
G_p(û) = G_E(û) · |a(û)ᵀ p|²
g_p(c) = (1/|C|) ∫_C Σ_paths n  G_p(û_n,dep) · |h_n,iso(s)|² ds      (what the solver returns)
```

Here G_E is the TR 38.901 element gain and h_n,iso is the path coefficient between isotropic
antennas.

**Steering.** A beam at û₀ uses p(û₀) = conj(a(û₀))/√64. Then a(û₀)ᵀp = 64/√64 = 8, so the
array factor in power is 64, i.e. **+18.06 dB over one element** in the steering direction.
Cauchy-Schwarz gives the power bound ‖a‖²‖p‖² = 64 in every direction, so the array never adds
more than 18.06 dB.

**Separable form.** a_n factors into α_j(u_y)·β_i(u_z), with u_y = sinθ sinφ and u_z = cosθ. A
precoder p_n = f_j v_i / 8 with |f_j| = |v_i| = 1 gives

```
a(û)ᵀp = AF_H(u_y) · AF_V(u_z) / 8,    AF_H = Σ_j α_j f_j,   AF_V = Σ_i β_i v_i
```

### 3.3 The codebook: 8 orthogonal DFT beams in azimuth ("dft8-v1")

```
u_k = (2k − 7)/8,  k = 0 … 7
f_k,j = exp(−j π (j − 3.5) u_k)
v_i = 1
p_k,n = f_k,j v_i / 8,  with j = n div 8, i = n mod 8   (Sionna element order)
```

**Pointing.** Panel azimuth φ_k = asin(u_k) at zero electrical tilt, which gives ±7.18°, ±22.02°,
±38.68° and ±61.05°. Positive values point counter-clockwise, to the left seen from the antenna;
the free-space trace confirmed the sign (section 7.1). With the 10° mechanical tilt, the world
directions are:

| Beam | Azimuth from boresight | Depression below the horizon |
|---|---|---|
| ±7.18° | ±7.29° | 9.92° |
| ±22.02° | ±22.33° | 9.26° |
| ±38.68° | ±39.11° | 7.79° |
| ±61.05° | ±61.42° | 4.82° |

**Orthogonality.** pₖᴴpₗ = δₖₗ, because u_k − u_l = (k − l)/4 makes the column sum a full cycle
of 8th roots of unity.

**Why this codebook:**

- 8 beams of a uniform 8 × 8 aperture cannot tile a 120° sector in both azimuth and elevation. The
  beamwidth is 12.8° (numerical half-power width), and 120°/12.8° ≈ 9.4 beams are needed in
  azimuth alone.
- A 4 (azimuth) × 2 (elevation) grid would place each azimuth crossover on the first null of the
  8-column array factor (spacing 0.5 in u = two null widths), leaving gaps deeper than 13 dB.
- The DFT set crosses at −3.87 dB of the array factor. In the panel's horizontal plane the best
  beam is at least 14.2 dB above the element over ±60°.
- It covers the sector edge (beam peaks at ±54° to ±61°).
- It gives the closed form of the expected interference (section 6.3).

**Elevation pointing.** The approved 10° mechanical downtilt, with no electrical tilt. A common
electrical tilt on top is a parameter for **decision D3**; 0° keeps the approved downtilt
definition.

### 3.4 Gains of the codebook (TR 38.901 element; `analytic.py`, exact to the digits shown)

| Beam (panel azimuth) | Element gain there | Gain in the steering direction | True maximum (beam squint toward boresight) |
|---|---|---|---|
| broadside (not in the codebook; Sionna's default precoder) | 8.00 dBi | **26.06 dBi** | 26.06 dBi at 0° |
| ±7.18° | 7.85 dBi | 25.92 dBi | 25.92 dBi at ±6.90° |
| ±22.02° | 6.62 dBi | 24.68 dBi | 24.75 dBi at ±21.00° |
| ±38.68° | 3.75 dBi | 21.81 dBi | 22.07 dBi at ±36.35° |
| ±61.05° | −2.58 dBi | 15.48 dBi | 16.78 dBi at ±54.20° |

Codebook average (uniform beam use, section 6.3): G_E(û)·|AF_V(u_z)|²/8, i.e. 17.03 dBi at
boresight. The horizontal array gain averages out; the vertical gain of 9.03 dB stays.

**The vertical pattern near the site.** The 8-row aperture has nulls 14.48°, 30.0° and 48.59°
below the panel broadside. With the 10° tilt they fall on the ground at these distances:

| Antenna height above the receivers | First null | Second null | Third null |
|---|---|---|---|
| 15 m | 33 m | 18 m | 9 m |
| 30 m | 66 m | 36 m | 18 m |
| 45 m | 99 m | 54 m | 28 m |
| 56.5 m (measured site) | 124 m | 67 m | 35 m |

The single element has no such nulls. Reflections, diffraction and cell averaging fill them in
part (measured in section 7.2). Real panels use vertical sub-arrays or tapering; neither is
modelled.

## 4. Transmit-power normalisation

- **Conducted power is unchanged.** It stays the approved 46 dBm per sector carrier
  (`configs/radio_system.yaml`). The precoder has unit norm, ‖p‖² = Σ|p_n|² = 1, so the 64 elements
  share it: 27.94 dBm each for this constant-modulus codebook.
- **Where the gain appears.** Only inside the traced path gain g_{s,b}(c), which contains
  G_E·|aᵀp|², exactly as today's traced 8 dBi:
  - received power = P_cond + 10·log10 g − losses;
  - `tx_antenna_gain_dbi` stays 0;
  - the 18.06 dB is never added;
  - the existing refusals stay in force (`RadioSystem`: gain with a traced pattern, EIRP with a
    traced pattern). The implementation adds one more: an arrayed carrier with an EIRP definition
    or a non-zero added gain is refused.
- **EIRP compared with today's sector:**

  | Antenna | Peak EIRP |
  |---|---|
  | Single element | 54.0 dBm |
  | 8×8, broadside | 72.06 dBm |
  | 8×8, codebook beams (inner to outer) | 71.92 / 70.68 / 67.81 / 61.48 dBm |

  `RadioSystem.peak_eirp_dbm` must report the beam value for arrayed carriers. Regulatory caps:
  `CEPT-ECC-1106` (3.5 GHz, no obligatory in-block limit); the EIRP caps of `3GPP-TR38802`
  Annex A must be read from the document before any comparison is quoted.

### 4.1 Radiated power is not conserved by this model

The engine (like every "element pattern × array factor" model without mutual coupling) radiates

```
TRP_p / P_cond = (1/4π) ∮ G_E(û) |a(û)ᵀ p|² dΩ = Σ_mn p_m p_n* R_mn,
R_mn = (1/4π) ∮ G_E(û) e^{j2π(d_m − d_n)·û} dΩ,   R_nn = η_E
```

η_E = 0.6568 is the element's own share: the TR 38.901 element radiates 65.7 % of its input in
this model, which is already true of the baseline. By numerical integration (2400 × 4800 points)
the radiated power of a beam, relative to the single-element sector, is:

| Precoder | Radiated power relative to one element |
|---|---|
| Broadside | **+4.44 dB** |
| Inner beams (±7.18°) | +4.33 dB |
| ±22.02° | +3.44 dB |
| ±38.68° | +1.50 dB |
| Outer beams (±61.05°) | −1.78 dB |
| Mean over the codebook | +2.43 dB |

**Physical check.** The broadside beam has peak gain 26.06 dBi but directivity 23.44 dBi, close to
the aperture limit 10·log10(4π·(4λ)²/λ²) = 23.03 dBi. The model radiates 1.8× the conducted power
in that beam because the 8 dBi element overstates the embedded element gain of a λ/2 × λ/2 cell
(π, i.e. 4.97 dBi).

**Cross-check with isotropic elements:**

- R_mn = sinc(2|d_m − d_n|) in closed form; the broadside beam gives 0.680, equal to the numerical
  integral.
- The ±61° beams give 1.638.
- For a λ/2 linear array R = I exactly, so the radiated power is 1 for any steering.

**Options (decision D4):**

| Option | What it does | Consequence |
|---|---|---|
| **P-A, proposed default** | Unit-norm precoder (conducted-power normalisation). The convention of the engine and of ITU-R composite beam models (proposed registry entry `ITU-M2101`, section 13) | Keeps the approved 46 dBm and element exactly. The model's radiated-power surplus raises both signal and interference against the baseline and is reported as a limitation |
| **P-B, equal radiated power; reported beside P-A** | Each beam map is scaled by η_E/TRP_b, a constant per beam (+1.78, −1.50, −3.44, −4.33 dB from the outer to the inner beams), so every beam radiates what the single-element sector radiates. Peak gains become 17.26 / 20.31 / 21.24 / 21.58 dBi (outer to inner) | A radio-side scale like a power change: **no re-tracing, not part of any job key** |

Recommendation: report P-A and P-B together. They bracket the effect of the model's
non-conservation.

## 5. Beam selection (serving)

For every sector s on the carrier and every beam b of its codebook B_s:

```
R_s,b(c) = P_s · g_s,b(c) / L_s(c)
```

P_s is the conducted power (W), g the traced map of that beam, and L_s the gas (and rain) loss
from the sector position, the same for all its beams.

```
(s*, b*)(c) = argmax over (s, b) of R_s,b(c)        (first index on ties, as numpy.argmax)
S(c)        = R_s*,b*(c)
```

- The serving rule is the existing one, "strongest received sector after antenna pattern and gas
  loss", extended over beams. It is a max-RSRP beam selection and ignores interference, as today.
- **One beam per sector per time slot.** While c is served, sector s* transmits beam b* only. Its
  other beams serve other cells in other slots, so they are neither signal nor interference at c.
  There is no simultaneous multi-beam (MU-MIMO) transmission and no power split between beams.
- **The forbidden construction** of the specification is refused and pinned by tests. The signal
  is never Σ_b R_s*,b. A sector's interference is never Σ_b R_s,b, nor max_b R_s,b while
  b* serves.
- **Rate.** The rate in the slot is the full-carrier Shannon bound B·log2(1 + SINR) (and the
  approved 3GPP mapping beside it), as in the baseline. The time a sector spends on other beams is
  not modelled beyond the existing illustrative equal-share rate per sector.

## 6. Interference

### 6.1 Model

Each other sector s ≠ s* is active with probability α (`interference_activity`, approved 1.0).
When active, it transmits beam b with probability π_s,b (Σ_b π_s,b = 1), independently of the other
sectors. Its interference at c is then a random variable with expectation

```
E[I(c)] = α · Σ_{s ≠ s*(c)} Ī_s(c),       Ī_s(c) = Σ_b π_s,b R_s,b(c)
SINR(c) = S(c) / (E[I(c)] + α·X(c) + N)
```

N is the noise power of the carrier. X(c) is the in-band share of other carriers
(`network.spectral_overlap`); for an arrayed carrier X uses the same expectation Ī.

**Baseline reduction.** A sector with one antenna has |B_s| = 1 and π = 1, so
Ī_s = R_s and E[I] = α(Σ_s R_s − R_s*): today's formula exactly. A mixed network
(some sectors arrayed, some not) needs no special case.

**What the reported SINR means.** It is the SINR at the expected interference. For fixed S and N,
f(x) = log2(1 + S/(x + N)) is convex in x:

```
f''(x) = (1/ln2)[(x+N)⁻² − (x+N+S)⁻²] > 0
```

By Jensen's inequality E_beams[f(I)] ≥ f(E[I]), so the reported Shannon rate is a **lower bound**
on the rate averaged over the interferers' beam choices.

### 6.2 Beam-use rule π (decision D5)

| Rule | π_s,b | Meaning | Proposed role |
|---|---|---|---|
| **I-U uniform** | 1/8 | Beams cycled equally (round robin over beams), independent of users | **Default** |
| I-L load-weighted | n_s,b / n_s: outdoor cells served by (s, b) over cells served by s; uniform if s serves none | Round robin over one user per served outdoor cell, the picture behind the coverage maps. Closed form, because serving does not depend on interference | Alternative |
| I-W worst case | the interferer points its strongest beam at c: Ī_s = max_b R_s,b | Upper bound on interference | Sensitivity case |
| Forbidden | Σ_b R_s,b | All beams at once | Never; pinned by a test |

### 6.3 Closed form for the uniform rule (Parseval)

Σ_k |AF_H,k(u_y)|² = 8‖α‖² = 64 for every direction. Hence

```
(1/8) Σ_k G_k(û) = G_E(û) |AF_V(u_z)|² / 8 = G of an 8 × 1 vertical column with p = 1/√8
```

This holds per ray, so in any scene the mean of a sector's 8 beam maps equals the map of an 8 × 1
column. The engine confirms it to 1.2 × 10⁻⁶ in free space (section 7.1). Under I-U the expected
interference therefore needs no extra trace, and the column gives an independent check.

### 6.4 Two-site toy case (units of noise power)

S = 100, N = 1. The interferer's eight beams give I_b = 8, 4, 2, 1, 0.5, 0.25, 0.125, 0.125.

| Rule | Interference | SINR | Shannon rate (bit/s/Hz) |
|---|---|---|---|
| Uniform | 2 | 33.33 (15.23 dB) | 5.1015 |
| Uniform, α = 0.5 | 1 | 50.00 (16.99 dB) | 5.6724 |
| Load-weighted, π = (½, ¼, ⅛, ⅛, 0, 0, 0, 0) | 5.375 | 15.686 (11.96 dB) | 4.0606 |
| Worst beam | 8 | 11.11 (10.46 dB) | 3.5983 |
| Forbidden sum | 16 | 5.88 (7.70 dB) | 2.7829 |

Jensen check: the mean rate over a uniformly random interfering beam is 5.5206 ≥ 5.1015 bit/s/Hz.
The free-space two-site case with traced beams is in the test plan (T-E3).

### 6.5 Where it goes in the code (after approval)

| Function | Change |
|---|---|
| `bns.analysis.link_budget.sinr(received_w, noise_w, *, interference_activity, external_interference_w=None, interfering_w=None)` | New optional `interfering_w` [sector, …] (the Ī_s). Without it, the existing code path runs unchanged (bit-identical) |
| `bns.simulation.network.beam_network(beam_stack, sector_site, outdoor, inputs, extra_loss_db, beam_rule, external_interference_w=None)` | New, beside `network()`. `beam_stack` is ragged per sector (8 or 1 maps). It returns `NetworkResult` plus `serving_beam` and the beam-use shares, and records `BEAM_ASSUMPTION` (rule, normalisation, codebook) in the summary. `network()` and `multi_site()` stay untouched |
| `bns.app.workspace` (`StationCarrier.array`, `jobs`, `_network_inputs`, `evaluate`, `received_power_w`) | Routes a carrier to `beam_network` only when a station on it has an array |

## 7. Measurements on this PC

Development measurements of the engine, **not results.**

**Set-up:**

- **Machine:** i5-14400F (10 cores, 16 threads), 31.8 GB, Ultimate Performance power plan, CPU
  variant `llvm_ad_mono_polarized`.
- **Isolation:** every trace ran through `bns.simulation.propagation.compute` and
  `bns.runtime.run_isolated`, with a temporary path-gain cache and work folder in the session
  scratchpad. The array traces used an experimental worker module passed through the existing
  `worker_module` argument (scratchpad only). Nothing was written to `data/cache/pathgain`,
  `outputs/` or `configs/`.
- **Side effect:** the workers added 51 compiled kernels to `data/cache/drjit`, the Dr.Jit compile
  cache (not results, git-ignored, safe to delete).
- **Budget:** 14 preview-profile trace-equivalents in the city (slightly above the requested ~10;
  the last 3 settled questions 7.3 raised) plus 12 cheap empty-scene traces.
- **Timing caveat:** web-studio servers of another session were running on this PC (load
  unknown). Every time is a single measurement and should be repeated, as `docs/benchmarks.md`
  §4.3 advises.

### 7.1 Free space against the analytical model

Set-up: 28 GHz, empty scene, transmitter 30 m above a 1.5 m plane, yaw 0, 10° downtilt,
4 m cells, 10⁸ rays, line of sight only. Errors are over the cells within 10 dB of the analytical
maximum.

| Case | Median error | 95 % abs. error | Peak cell |
|---|---|---|---|
| Single element (production worker) | 0.000 dB | 0.022 dB | identical |
| 8 × 8 broadside (p = 1/8) | −0.003 dB | 0.067 dB | ±1 cell |
| 8 × 8 beam +38.68° | −0.002 dB | 0.143 dB | identical |
| 8 × 1 column (p = 1/√8) | 0.000 dB | 0.075 dB | identical |

Identities and pointing:

- **Codebook mean = column map (Parseval, section 6.3):** largest relative difference
  1.2 × 10⁻⁶.
- **Beam pointing:** the beam peaks land at +36.35° for the +38.68° beam (the squint predicted in
  3.4). Positive u_y turns counter-clockwise, which confirms the precoder sign
  p = exp(−j2π d·û₀)/√N for Sionna's +j convention.

### 7.2 City: study district, preview profile

Set-up:

- **Scene:** `tahrir_bab_al_sharqi_study`, variant `synthetic_urban-seed42+fp_3d_globfp`
  (synthetic heights).
- **Site:** the tallest rule candidate (way/919688856, antenna 58 m), sector 1 (bearing 0°),
  28 GHz.
- **Settings:** 25 m cells, 10⁸ rays, two reflections plus diffraction; 405 outdoor cells.

| Trace | Seconds | Peak commit |
|---|---|---|
| Element, production worker | 8.9 (9.2 on a repeat) | 0.86 GB |
| 8 × 1 column | 9.6 | — |
| 8 × 8, one beam per call | **12.2 (×1.37)** | — |
| 8 × 8, 8 beams in one call | 95.3 (11.9 per beam: no saving) | 0.94 GB |

Worker start-up: 2-5 s. First-compilation crashes (0xC0000409, 0xC0000374) happened in 4 of the
10 worker launches of these measurements, once in the production single-element worker as well.
`run_isolated` retried them and all results came from clean exits. New array kernels will compile
again on the laptop.

Best beam compared with the element (dB):

| Cells | p5 | Median | p95 |
|---|---|---|---|
| In front of the sector (±60°, 82 cells) | +2.4 | **+16.0** | +17.6 |
| Outside the front (323 cells) | −12.2 | +2.8 | +16.0 |

- **In front:** only 3.7 % of the cells are below the element.
- **Outside the front:** 37.8 % are below the element. These cells would be served by the other
  two sectors of a full site. Behind and beside the tilted panel they fall in the vertical side
  lobes: 95 % of them have an effective vertical factor 8·g_column/g_element < 2.44.
- **Codebook mean against the element** (the expected interference of an arrayed sector under
  I-U): median −1.9 dB over the outdoor cells.

### 7.3 Monte-Carlo realisations (affects caching and convergence)

| Comparison (outdoor cells) | Median | p95 | Max |
|---|---|---|---|
| Same element job traced twice (same seed, separate processes) | 0.019 dB | 1.6 dB | 5.5 dB |
| 2 × 1 pair, orthogonal precoders in separate calls: mean against the element map, relative | 0.35 % | 82 % (p99) | — |
| Beam 3 traced alone against beam 3 inside an 8-beam call | 0.26 dB | **8.2 dB** | 33.5 dB |

**Element twice.** Re-tracing is not bit-reproducible today. This is already documented
(`docs/benchmarks.md` §3.4 and §7: diffraction "repeats within the noise").

**2 × 1 pair.** The pair's relative spread is of the same size as the element's own run-to-run
spread (p99 75 %). Linearity holds, and separate calls with the same seed share most of the random
stream.

**Beam 3, alone and batched.** A batched call draws other random numbers (other sample lanes): a
different realisation of the diffraction part. Consequences:

1. **One beam per solver call**, the same seed for every beam. Then a beam's map does not depend
   on which other beams were traced with it, as the job-key rule requires. The beams of one sector
   also share common random numbers, so beam selection is not driven by independent diffraction
   noise.
2. **Beam maps may need more rays than element maps.** The batched realisation of one beam
   differs by 8.2 dB at p95. Two independent preview element maps were not compared here; the
   convergence record (`docs/convergence.md`: preview within 2.9 dB of 10⁹ rays for 95 % of cells)
   suggests a few dB for them. This is an indication, not a measurement. A plausible cause:
   diffraction is sampled without regard to the narrow pattern. Taking the maximum over 8 noisy maps also biases
   the serving signal upward (selection bias). **Beam convergence must be measured before any
   number is reported** (test plan T-F). The approved profiles were measured for single elements
   and do not transfer.

## 8. Job keys, caching and cost

**Job key.**

- `bns.simulation.jobs.Antenna` gains an optional field
  `array: ArrayBeam | None = None`. `ArrayBeam` holds rows, cols, d_V, d_H, codebook id
  (`dft8-v1`), beam index and the precoder: 64 complex values rounded to 10⁻¹², or their SHA-256,
  in the key.
- `key_fields()` **omits the field when it is `None`**, so every existing key stays byte for
  byte. Pinned:

  | Fixed input | Current key |
  |---|---|
  | Isotropic job | `6c6281a2…753636` |
  | Sector job | `b47f8f03…e7539c` |
  | Scope | `083e3d9eb934ce94` |

  The 2,158 cache entries keep their names.
- A beam is therefore a distinct antenna configuration: its traces can never mix with
  single-element traces. The engine fingerprint is unchanged, because the engine is the same.

**Engine and worker.**

- `open_scene` builds `PlanarArray(8, 8, …)` when the job has an array.
- `path_gain_map` passes `precoding_vec` **only** when an array is given; the baseline call is
  literally the current code.
- The worker's scene key adds the array geometry.
- One beam per solver call. The beams of one (sector, band) share a worker at preview (~12 s
  each); at standard (~100 s each) each beam gets its own worker, following the ≥ 30 s commit rule.

**Validation scope.** `bns.analysis.validation_scope.scope` must include the array in each antenna
entry (again omitted when `None`). Without this, a beam run with the same pattern and orientation
would share the baseline's scope and could inherit its validation evidence. This is a safety
requirement of the change.

**Cost.** Each sector needs ×8 traces at ×1.37 the time each: about ×11 per sector.

- **Bands (decision D6):** 8, 15 and 28 GHz is the strict reading of "upper bands". 3.5 GHz is
  optional (64-element panels are the usual 5G mid-band deployment). 1.8 GHz never.
- **Sites (decision D7):** the final sites of an existing planning or workspace run only. No greedy
  over candidates with beams: that would be ×8 for every candidate.

| Example (this PC) | Beam traces | Preview (12.2 s each, measured) | Standard (≈ 1.37 × 75 s ≈ 100 s each, estimate) |
|---|---|---|---|
| 4 sites × 3 sectors × 3 bands | 288 | ≈ 1.0 h | ≈ 8 h |
| 6 sites × 3 sectors × 3 bands | 432 | ≈ 1.5 h | ≈ 12 h |
| 6 sites × 3 sectors × 4 bands (with 3.5 GHz) | 576 | ≈ 2.0 h | ≈ 16 h |

- The standard-profile beam time was **not measured**. It is the measured preview ratio applied to
  the 75 s median standard element trace (`docs/benchmarks.md` §12).
- Worker start-up adds 2-5 s per worker.
- The laptop factor is unmeasured, and the beam convergence (7.3) may require more rays, which
  scales the time linearly.

**Disk.** 7.6 KB per 25 m beam map (measured) and about 40 KB per 10 m map (scaled from the
cache: 6.2 KB at 25 m, 154 KB at 5 m), plus a manifest of about 2-5 KB (it records the precoder).
288 maps take about 3 MB at preview and about 13 MB at standard; the cache is 38 MB today.

## 9. Classification and presentation

**Classification.**

- `bns.analysis.classification` gets `BEAM_EXTENSION = "8×8 beam-steering extension"` and a field
  `extensions: tuple[str, ...] = ()`.
- Any extension forces `configuration = Custom Experiment`, whatever the overrides. The deviations
  name the codebook, normalisation and interference rule. `result` can never be Research Baseline
  or Validated Research Results.
- `as_dict` writes `extensions` only when non-empty, so the records of existing runs are unchanged.
- Validation stays **Validation Pending**:
  - the scope includes the array (section 8);
  - no convergence record and no MATLAB case exist for arrays (`validation/matlab` prepares
    single-element cases only).
- Example label: "Custom Experiment · 8×8 beam-steering extension · Estimated Building Heights ·
  Validation Pending".

**UI and reports.**

- A badge on every result of such a run.
- A fixed report section stating the codebook, P-A and P-B, the interference rule, the
  radiated-power caveat (4.1), the vertical-null caveat (3.4) and the convergence status (7.3).
- A beam-use chart per sector.
- i18n keys in `ar` and `en` (e.g. `classification.extension.beam_8x8`: "8×8 beam-steering
  extension" / "امتداد اختياري: مصفوفة هوائيات 8×8 مع توجيه الحزمة").
- In the web studio: the `radio_profiles.array` field of the specification (none | 8x8),
  default none.

**Off by default, never blocking.**

- No existing script, profile or preset creates an array job. The default everywhere is
  `array = None`.
- The only producers would be a new `scripts/run_beam_extension.py` (final sites of a saved run →
  beam traces for the chosen bands → a separate run folder) and, later, an explicit studio toggle.
- Its settings would live in a separate `configs/beam_extension.yaml` (status candidate), which
  `bns.analysis.research_baseline` does not read. The baseline fingerprints are therefore
  unaffected.
- A failure in the extension cannot change a baseline run: other keys, other run folders, and
  `network()` untouched.

## 10. Validation (details and expected values in the test plan)

| Group | Content |
|---|---|
| Analytical, no engine | Unit norm and orthogonality; pointing; broadside +18.06 dB (26.06 dBi); per-beam gains; crossover −3.87 dB; envelope ≥ element + 14.2 dB; Parseval identity; radiated power (isotropic ULA = 1 exactly, planar 0.680, TR 38.901 table); EIRP; toy interference; Jensen bound; forbidden sum |
| Engine (`-m engine`) | Free-space beam against Friis + element + array factor (7.1 tolerances); pointing; Parseval in free space and on the Phase 0 block with LOS + reflection; a 1 × 1 array with an explicit precoder against today's call |
| Scientific regression, extension off | Golden keys; all 2,158 cache keys recomputed; every saved workspace run re-evaluated from the cache bit-identical (`backend/tools/phase4_regression_check.py`, last 26 runs / 637 arrays / 1,665 values); `beam_network` with one beam per sector `array_equal` to `network()`; research baseline unchanged; all suites. Re-tracing is not bit-reproducible (7.3), so regression is defined on cached path gain, as the project already does |
| Convergence | Beam maps at 10⁸ and 10⁹ rays (and two seeds) on the final scene before any reported number |

## 11. Dependencies and performance

- **Dependencies.** No new package. NumPy computes the precoders; the API is already in Sionna RT
  2.2.0; no `sionna-phy`, TensorFlow or PyTorch; CPU-first unchanged.
- **Memory.** 0.94 GB peak commit per worker with 8 beams in one call, 0.86 GB for the element.
  The 16 GB laptop is not a constraint.
- **Time.** ×1.37 per trace (the 64-element weighting per ray) and ×8 traces per sector. In free
  space the overhead is ×3.8 (0.53 s → 2.0 s), because tracing is trivial there.
- **Disk.** Negligible (section 8).

## 12. Risks and open questions

1. **Radiated power (4.1).** The element × array-factor model radiates up to +4.4 dB more than the
   conducted power in the broadside direction. P-B is the remedy; which option is primary is D4.
2. **Vertical nulls near tall sites (3.4).** Rings of low gain at 35-124 m around a 58 m mast. The
   uniform aperture is an idealisation.
3. **Convergence and selection bias (7.3).** No beam result is reportable before a beam
   convergence measurement. More rays may be needed (time ×, linear).
4. **What is not modelled:** mutual coupling, dual polarisation, MU-MIMO, beam-management
   overhead, CSI or beam-tracking errors, user-side beamforming, scheduling.
5. **Coverage criterion.** SINR ≥ −10 dB already saturates in the baseline
   (`docs/supervisor-decisions.md`). The extension's effect shows in the SINR and rate
   percentiles more than in coverage.
6. **Comparison with the baseline.** Array gain and the model's radiated-power surplus change
   together. Reporting P-A with P-B separates them.
7. **Windows compile crashes** on new kernels (4 of 10 worker launches here). Handled by
   `run_isolated`; the laptop compiles again.
8. **Engine limits:** batched calls hit 32-bit wavefront indices at 10⁹ rays (inferred, not
   tested), and one array serves a whole scene. Both are avoided by one beam per call.

## 13. Proposed registry entries (none cited until checked)

| Proposed ID | Document | Would support | How to check |
|---|---|---|---|
| `ITU-M2101` | Rec. ITU-R M.2101-0 (02/2017), "Modelling and simulation of IMT networks and systems for use in sharing and compatibility studies", Annex 1 §5 (IMT base-station beamforming antenna pattern) | The element-plus-array-factor composite pattern with 1/√(N_H N_V) weights, i.e. option P-A | Open the ITU-R PDF, confirm the composite-pattern formula, the weight normalisation and the correlation factor ρ; mark **Read** |
| `VANTREES2002` | H. L. Van Trees, *Optimum Array Processing* (Part IV of *Detection, Estimation, and Modulation Theory*), Wiley, 2002 | Array factor, uniform planar arrays, DFT (orthogonal) beams, beam crossover | Confirm the bibliographic record in a library catalogue (**Record**); read the planar-array chapter before citing a result |
| `BALANIS2016` | C. A. Balanis, *Antenna Theory: Analysis and Design*, 4th ed., Wiley, 2016 | Directivity of planar arrays and the aperture limit 4πA/λ² | As above |

Already registered and used here: `3GPP-TR38901` (element Table 7.3-1; panel geometry §7.3),
`ITU-M2412`, `ITU-M2292`, `3GPP-TR38914` (array sizes "up to" per band, `docs/radio-parameters.md`
§4), `3GPP-TR38921`, `3GPP-TR38802`, `CEPT-ECC-1106`, `SIONNA-RT`, `SIONNA-TR`, `HOYDIS2023`,
`SHANNON1949`.

## 14. Decisions requested from the user and the supervisor

| ID | Question | Proposal |
|---|---|---|
| **D1** | Implement P11 as a traced custom experiment, beyond C5 ("discussion only")? | Yes, as an optional extension, never the baseline |
| D2 | Same 8 × 8 at every band (shrinking aperture) or same aperture? | Same 8 × 8, 0.5 λ, V, TR 38.901 element |
| D3 | Codebook and elevation | `dft8-v1`: 8 orthogonal azimuth beams, approved 10° mechanical tilt, 0° electrical tilt |
| D4 | Power normalisation | P-A (unit-norm precoder, 46 dBm conducted) as primary, P-B (equal radiated power) always reported beside it |
| D5 | Interference beam-use rule | I-U uniform (default); I-L as alternative; I-W as worst-case sensitivity |
| D6 | Bands | 8, 15, 28 GHz; 3.5 GHz on request; never 1.8 GHz |
| D7 | Sites | The final sites of the research-baseline planning run on the study district |
| D8 | Profile | Preview for development; standard only after the beam convergence check (≈ 8 h for 4 sites × 3 bands on this PC, estimate) |
| D9 | Classification text (en/ar) and "never Validated" until array-specific convergence and MATLAB evidence exist | As in section 9 |
| D10 | Registry additions | The three entries of section 13, checked by the student before citing |

If approved, the order of work is:

1. Test-first analytical module (codebook, gains, radiated power).
2. Key, scope and worker change, with the regression tests.
3. `beam_network`.
4. Engine tests.
5. Beam convergence.
6. Script.
7. Classification, report and i18n.
8. Studio toggle (web Phase 5).

Then `docs/assumptions.md` (a new section, values *provisional*), `docs/references.md`,
`docs/validation.md` and `docs/implementation-plan.md` are updated.
