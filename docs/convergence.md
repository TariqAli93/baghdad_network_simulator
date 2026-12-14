# How many rays a map needs (Phase 4 convergence check)

Run 2026-11-26 with `scripts/run_convergence.py --area tahrir_bab_al_sharqi_v2`; full tables
in `outputs/runs/convergence/tahrir_bab_al_sharqi_v2/summary.md`.

## Set-up

- Full provisional area: 1 km × 1 km receivers at 1.5 m, traced at 5 m cells; 10 m and 25 m
  results are the same maps averaged over 2 × 2 and 5 × 5 cells.
- 8 cases: three sites (antenna heights 58 m, 15 m and 13 m) × two bands (3.5 and 28 GHz) on
  the OSM scene, plus the tallest site in both bands on a scene with a wider spread of
  assumed heights (1-8 storeys).
- Project baseline mechanisms (line of sight, 2 reflections, diffraction), isotropic antenna.
- Each map is compared with a 1-billion-ray map of the same case. A second 1-billion-ray map
  with another seed (2 instead of 1) is compared with it as well. Rays start on a deterministic
  (Fibonacci) lattice that depends only on the ray count, so both maps have identical
  line-of-sight and reflected power; only the random sampling of diffraction differs. This
  "floor" therefore measures the **diffraction sampling noise of the reference only**. It is not
  the error of the reference: the lattice-spacing error of 1e9 rays for line of sight and
  reflections is **not yet measured** (see "Open measurement" below).
- Measure: 95th percentile of the absolute difference over outdoor cells (dB), and the share
  of cells the reference reaches but the cheaper map misses.
- Criteria (provisional, chosen here): 25 m, within 3 dB and at most 2 % missed;
  10 m and 5 m, within 2 dB and at most 1 % missed.

## Results (worst of the 8 cases)

| Cell size | 1e7 rays | 1e8 rays | Two 1e9 maps, seeds 1 and 2 (diffraction noise only) |
|---|---|---|---|
| 25 m | 16.1 dB, 1.1 % missed | **2.9 dB, 0 %** | 1.0 dB, 0 % |
| 10 m | 32.1 dB, 11.9 % | 5.2 dB, 0.5 % | **2.0 dB, 0 %** |
| 5 m | 31.7 dB, 24.2 % | 25.9 dB, 4.1 % | 3.7 dB, 0.1 % |

The same pattern holds in every case: the low sites (13-15 m), whose signal reaches much of
the area only by diffraction, and the scene with taller buildings converge most slowly.
Both bands behave alike, as expected, because ray density does not depend on frequency.

## Profiles that follow (in `configs/simulation.yaml`)

| Profile | Cells | Rays per sector | Status |
|---|---|---|---|
| Preview | 25 m | 1e8 | **Validated for development**: meets its criterion in all 8 cases |
| Standard | 10 m | 1e9 | **Borderline convergence**, not fully converged: two 1e9-ray maps with different seeds (same ray lattice) agree within 1.4-2.0 dB, which is diffraction sampling noise only; there is no finer reference to check against, and the lattice error is unmeasured |
| Research | 5 m | not set | **Not determined (disabled)**. Not validated: even 1e9 rays leave about 3 dB of diffraction sampling noise between two seeds; more rays must be measured first (seed averaging reduces only the diffraction part) |

Cost on the development PC (Phase 0 benchmark): about 6 s per 1e8 rays and 60 s per 1e9 rays
per sector, independent of the cell size. Memory stays under 1 GB.

## Open measurement: lattice-spacing error of the reference

The 1e7 and 1e8 comparisons above do contain lattice error (their lattices differ from the
1e9 lattice), but nothing yet measures how far the 1e9-ray reference itself is from the
converged line-of-sight and reflected power. `scripts/run_convergence.py --floor-rays 2e9`
traces the floor map with 2e9 rays (seed 2), whose lattice differs from the reference's, so its
difference from the reference contains the lattice error as well as diffraction noise. It costs
about two minutes per case on the development PC (8 cases), plus the worker overhead, and has
**not been run**. Until it is, the standard profile's 1.4-2.0 dB is a lower bound of its map
error, not an estimate of it. The comparison now also reports the share of cells reached only
by the cheaper map (`spurious_share` in summary.json); the 2026-11-26 run predates that field.

## Correction to Phase 0

Phase 0 (`docs/benchmarks.md`, E5) concluded that 1e8 rays were enough for 10 m cells. That
was measured on a 400 m × 400 m block around one tall site. On the full 1 km² area the far
cells receive too few rays and 1e8 rays give 3.9-5.2 dB at the 95th percentile. The standard
profile was therefore raised to 1e9 rays, ten times the cost. Phase 0's statement stays in
its report as what was measured then; this file supersedes it for the profiles.

## What this means for the time budget

Site planning traces every candidate site in every band, with three sectors each. At the
standard profile that is about 3 minutes per candidate and band on the development PC; 30
candidates in 5 bands is roughly 7.5 hours, and the target laptop will be slower. The
preview profile is ten times faster and suitable for exploring candidates; final runs need
the standard profile. Whether that budget is acceptable belongs to the laptop measurement
that closes the Phase 0 gate.
