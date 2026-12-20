# Coverage and data rate of 4G, 5G and candidate 6G in Baghdad

## Scope and main finding

This preliminary ray-tracing study covers Tahrir Square and Bab Al-Sharqi. One three-sector rooftop met the 95% outdoor-cell target in each band at −10 dB SINR. The result is highly sensitive to the definition of service. At a 0 dB threshold, even the best evaluated 28 GHz combination covered only 94.81%. These are simulations of a specific geometry and traffic assumption. They cannot determine the number of sites an operator should deploy.

## Study design

The 1 km × 1 km receiver square is centred on 33.3280° N, 44.4085° E, with a 150 m scene margin. Local x points east and y points north. The 26 November 2026 OpenStreetMap snapshot [3] was supplemented by 1,327 footprints from 3D-GloBFP [4]. Of 2,521 buildings, 10 have explicit OSM heights, four use storey information and 2,507 (99.4%) use synthetic heights with seed 42. None of the 81 required field observations was complete. The scene report records 2,156 merged solids, 33,999 triangles, no non-manifold edges and no degenerate triangles. These checks assess mesh integrity, not geographic accuracy.

Receivers are 1.5 m above ground. The 40 × 40 grid uses 25 m cells. Any contact with a building footprint excludes the entire cell. Only 405 of 1,600 cells remain (0.253125 km²). Coverage is the unweighted fraction of these 405 cells passing the SINR threshold. This mask favours open space and includes no pedestrian, road, water or population weighting. It can exclude narrow streets. The results do not measure service over the entire district.

The rooftop rule requires height ≥12 m, area ≥100 m² and 125 m spacing. The seven tallest of 30 eligible candidates were retained to bound CPU work. This restriction favours high sites. Sectors face 0°, 120° and 240° clockwise from north with 10° mechanical downtilt, 3 m above each roof and a nominal 1 m edge inset. The common reference site is OSM way 919688856 (55 m roof, 58 m antenna elevation, centre at 33.326817° N, 44.406589° E). The manifest records individual sector coordinates. The two candidate bands are exploratory scenarios within the broader IMT-2030 research context [1].

The simulation used a vertically polarized directional TR 38.901 pattern [2], 46 dBm total conducted power per sector and no second gain term. The traced pattern contains its 8 dBi peak gain. Receiver gain is 0 dBi. Clear-sky gas attenuation [6] is included without rain. Buildings use a common concrete material. The CPU radio maps [5] use 100 million launched samples per sector job, seed 1, direct paths, specular reflection, diffraction and maximum interaction depth two. No transmission through buildings, diffuse scattering or separate edge-diffraction option was enabled. The seven-site run used 90 existing keyed CPU maps and 15 freshly traced maps. The radio calculations and site searches were rerun. All 105 path-gain inputs passed cache integrity checks with no non-finite replacements detected.

The strongest sector supplies signal S. Power is integrated over its channel, not RSRP and not the sum of all sectors. Interference I is the linear sum of all other co-channel sector powers, including the two on the serving roof. With reuse one and activity α, SINR = S/(αI + kTB·10^(NF/10)), with T = 290 K, NF = 9 dB and baseline α = 1. The rate bound is B log₂(1 + SINR) bit/s for linear SINR. Spectral efficiency is the bound divided by bandwidth. This assumes one user occupying the full carrier without scheduling, protocol overhead, coding limits or resource sharing. It is not measured throughput. All percentiles include every outdoor cell, including those below threshold. P5 describes the lower tail, not a geographical cell boundary. Power, interference, SINR and efficiency below are spatial medians.

## A. Common rooftop

| GHz | MHz | Power dBm | Interference dBm | SINR dB | Coverage % | P5 Mbit/s | Median Mbit/s | P95 Mbit/s | bit/s/Hz |
|---|---|---|---|---|---|---|---|---|---|
| 1.8 | 20 | -37.75 | -56.10 | 17.93 | 100.00 | 29.27 | 119.57 | 253.23 | 5.98 |
| 3.5 | 100 | -43.59 | -62.38 | 17.96 | 100.00 | 136.35 | 598.91 | 1307.44 | 5.99 |
| 28.0 | 400 | -61.75 | -81.96 | 13.22 | 99.01 | 391.66 | 1783.26 | 3234.81 | 4.46 |
| 8.0 | 400 | -50.84 | -70.32 | 17.26 | 99.75 | 509.43 | 2304.11 | 4515.72 | 5.76 |
| 15.0 | 400 | -56.31 | -76.38 | 15.83 | 99.26 | 483.66 | 2118.40 | 3882.37 | 5.30 |

The 400 MHz cases isolate frequency more directly than the cross-generation comparison. Median serving power fell from −50.84 dBm at 8 GHz to −61.75 dBm at 28 GHz. The 8 GHz rate advantage over LTE also reflects twenty times the bandwidth. It cannot be attributed to a protocol improvement.

## B. Densification at full load

The fixed growth sequence activates roofs 1 through n in height order. Site count equals sites per gross km². The table shows the seven-site endpoint. The CSV and Figures/Densification.png contain the intermediate cases.

| GHz | MHz | Power dBm | Interference dBm | SINR dB | Coverage % | P5 Mbit/s | Median Mbit/s | P95 Mbit/s | bit/s/Hz |
|---|---|---|---|---|---|---|---|---|---|
| 1.8 | 20 | -35.36 | -40.46 | 2.94 | 100.00 | 12.59 | 31.40 | 106.02 | 1.57 |
| 3.5 | 100 | -41.31 | -46.65 | 3.01 | 100.00 | 65.85 | 158.48 | 541.89 | 1.58 |
| 28.0 | 400 | -59.58 | -65.37 | 3.02 | 100.00 | 238.23 | 634.75 | 2144.28 | 1.59 |
| 8.0 | 400 | -48.57 | -54.14 | 3.14 | 100.00 | 259.12 | 645.49 | 2206.68 | 1.61 |
| 15.0 | 400 | -54.11 | -59.86 | 3.10 | 100.00 | 254.34 | 641.93 | 2192.69 | 1.60 |

At 28 GHz, coverage rose from 99.01% to 99.51% and then 100% with one, two and three sites. By seven sites, P5 had fallen from 391.66 to 238.23 Mbit/s. At 3.5 GHz, median interference rose from −62.38 to −46.65 dBm, while median serving power rose by only 2.29 dB. Median SINR fell from 17.96 to 3.01 dB. The calculation does not estimate aggregate spatial capacity or load balancing.

## C. Planning and threshold sensitivity

The existing greedy algorithm ranks additions by coverage after recalculating interference and prunes redundant sites. The target remains 95%. An independent enumeration of all 127 non-empty subsets per band checks feasibility within the seven-roof pool. The following entries are maximum coverage percentages across subsets. A failed target is not a requirement for a particular additional site count.

| GHz | Smallest feasible count at −10 dB | Best at −10 dB (%) | 0 dB (%) | +5 dB (%) | +10 dB (%) |
|---|---|---|---|---|---|
| 1.8 | 1 | 100.00 | 100.00 | 93.33 | 88.89 |
| 3.5 | 1 | 100.00 | 100.00 | 89.14 | 80.49 |
| 28.0 | 1 | 100.00 | 94.81 | 74.57 | 59.01 |
| 8.0 | 1 | 100.00 | 99.51 | 82.22 | 67.90 |
| 15.0 | 1 | 100.00 | 98.77 | 80.25 | 64.20 |

The greedy plan stopped at roof 1 in every baseline case. More than one rooftop may tie. With three sectors and negligible noise, each interfering sector is no stronger than S. The interference-only ratio is therefore at least 1/2 (−3.01 dB) at full load. Noise can lower SINR below that value. This explains why −10 dB has limited power to discriminate between single-site plans. No approved received-power cutoff was available. The 0, +5 and +10 dB thresholds are exploratory stress tests. No tested subset met 95% at +5 dB or +10 dB. There is no claim of global optimality.

## D. Reuse and gaps

Both simulated 5G reference networks selected roof 1. These are hypothetical sites, not an inventory of deployed Iraqi infrastructure. Reusing either plan matched independent candidate planning at −10 dB without an additional roof. Uncovered cell centres in metres relative to the study centre follow.

- 8 GHz — (362.5, 437.5) m.
- 15 GHz — (262.5, 337.5), (287.5, 337.5), (362.5, 437.5) m.

At +5 dB, the 3.5 GHz planner returned roof 5 and the 28 GHz planner returned roof 1. Neither donor plan met that stricter target. Reusing roof 5 covered 54.32% at 8 GHz and 38.77% at 15 GHz. Reusing roof 1 covered 81.48% and 80.25%. Independent planning gave 82.22% on roof 2 and 80.25% on roof 1. No additional combination in the tested pool closed the gap. Other locations, interference coordination and antenna changes require separate tests.

## E. Validation and sensitivity

### Numerical stability and building heights

At 3.5 GHz on roof 1, the seed-2 repeat kept the launch lattice and varied diffraction sampling. The absolute change in best-sector power had a median of 0.011 dB and a 95th percentile of 0.386 dB. This does not test finer spatial resolution or convergence with ray count. The approved 10 m, one-billion-sample profile lacks final-scene convergence evidence. These 25 m results remain preliminary.

| 3.5 GHz case | Power dBm | SINR dB | Median Mbit/s | Coverage % |
|---|---|---|---|---|
| low | -43.605 | 18.170 | 605.780 | 100.00 |
| baseline | -43.595 | 17.960 | 598.914 | 100.00 |
| high | -43.820 | 17.722 | 591.116 | 100.00 |
| seed2 | -43.578 | 18.050 | 601.865 | 100.00 |

Low and high variants shift the synthetic floor distribution towards class minima and maxima using the same footprint-specific random draws. They preserve the footprints and the reference roof. This sensitivity applies to one roof and band only. At seven sites and 3.5 GHz, reducing interference activity from 100% to 50% and 25% raised median SINR from 3.01 to 6.02 and 9.03 dB. Activity scales interference only.

### Comparison with TR 38.901 [2]

Separate isotropic transmitters at the district centre used 25 m urban macro (UMa) and 10 m urban micro (UMi) heights. Direct-only gain divided by cell-averaged free-space gain determines line of sight (LOS) at ≥0.9 and NLOS at zero. Mixed cells and unreached points are excluded from error statistics. UMi had 19 unreached cells per band. UMa had none. Bias is traced minus reference path loss. Negative bias means the trace predicts less loss.

| Model | GHz | LOS n | LOS bias dB | LOS RMSE dB | NLOS n | NLOS bias dB | NLOS RMSE dB | Mixed n |
|---|---|---|---|---|---|---|---|---|
| UMa | 1.8 | 127 | -5.95 | 6.83 | 177 | -18.14 | 19.78 | 101 |
| UMa | 3.5 | 127 | -2.99 | 3.33 | 177 | -16.66 | 18.75 | 101 |
| UMa | 8.0 | 127 | -2.8 | 3.09 | 177 | -15.04 | 17.8 | 101 |
| UMa | 15.0 | 127 | -2.78 | 3.06 | 177 | -13.93 | 17.34 | 101 |
| UMa | 28.0 | 127 | -2.77 | 3.05 | 177 | -12.92 | 17.08 | 101 |
| UMi | 1.8 | 72 | -13.49 | 14.86 | 265 | -11.63 | 20.75 | 49 |
| UMi | 3.5 | 72 | -9.32 | 10.26 | 265 | -10.87 | 21.04 | 49 |
| UMi | 8.0 | 72 | -5.55 | 5.75 | 265 | -10.25 | 21.56 | 49 |
| UMi | 15.0 | 72 | -5.11 | 5.22 | 265 | -9.85 | 22.11 | 49 |
| UMi | 28.0 | 72 | -5.1 | 5.21 | 265 | -9.5 | 22.74 | 49 |

The UMa NLOS bias ranged from −18.1 to −12.9 dB. Generic statistical street models and cell-averaged deterministic rays describe different environments. Synthetic heights and the UMi assumption of a transmitter below surrounding rooftops further limit comparison. The discrepancy warrants field calibration.

### MATLAB cross-check

Independent recomputation from linear sector gains for one and seven sites across all bands gave a maximum absolute per-cell rate difference of 3.77e-11 Mbit/s. This measures arithmetic agreement only.

A second comparison used MATLAB shooting and bouncing rays, concrete surfaces, up to two reflections and one diffraction. It compared isotropic point receivers at cell centres with cell-averaged radio maps. The criterion is median absolute LOS path-loss difference ≤2 dB. RMSE and NLOS are separate. The smaller sample extends the check to 8 GHz. Samples overlap and are not pooled. Differences below use matched, reached points.

| Sample size | GHz | Class | Matched | Median absolute dB | RMSE dB | LOS criterion |
|---|---|---|---|---|---|---|
| 20 | 3.5 | LOS | 10 | 0.39 | 2.452 | met |
| 20 | 3.5 | NLOS | 10 | 2.328 | 4.57 | — |
| 20 | 8.0 | LOS | 10 | 0.394 | 2.699 | met |
| 20 | 8.0 | NLOS | 10 | 1.309 | 5.069 | — |
| 200 | 3.5 | LOS | 100 | 0.587 | 2.984 | met |
| 200 | 3.5 | NLOS | 100 | 3.312 | 5.42 | — |
| 200 | 28.0 | LOS | 100 | 0.527 | 4.225 | met |
| 200 | 28.0 | NLOS | 100 | 3.316 | 6.861 | — |

Agreement at selected points does not validate the rooftop results. Neither comparison replaces field measurements. Priorities for Iraq are to survey roof heights and site locations, measure representative streets, repeat the analysis on a converged grid, and assess arrays, indoor service and traffic before considering deployment.

## Reproduction and evidence

Experiment_Results.csv contains the fixed growth series, activity cases, greedy plans and both reuse strategies. Unsuffixed performance columns are medians. A plan row records the selected set even when it misses 95%. Subsets.csv reports percentages for all combinations. The manifest stores scenario parameters, sector positions, job keys and SHA-256 checksums. Evidence/fresh contains the seven-roof planner record. Evidence/retry contains the complete five-band propagation comparison. Evidence/partial is the earlier three-band subset used for the small MATLAB sample. Evidence/plan contains the six-roof cache check. The numeric inputs and MATLAB outputs are included for audit. The scientific references are in References.md.
