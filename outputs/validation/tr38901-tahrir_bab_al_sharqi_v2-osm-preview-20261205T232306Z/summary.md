# Preliminary Simulation · Custom Experiment · Incomplete data · Validation Pending

## Ray tracing vs 3GPP TR 38.901 (model-to-model comparison)

Isotropic antenna at (0, 0) m, at least 8 m from any building; users at 1.5 m; profile preview (25 m cells, 1e+08 rays); mechanisms LOS + 2 reflections + first-order diffraction. LOS/NLOS from a line-of-sight-only trace: a cell's LOS share is its line-of-sight power over the cell-averaged free-space power; **LOS if the share is at least 0.9** (classification parameter), NLOS if it is 0, mixed (partly shadowed) otherwise. Mixed cells are counted and excluded from the error statistics, the exponent fits and the LOS-probability table. Error = traced − 3GPP path loss (positive: the ray tracer predicts more loss). Cells closer than 10 m are outside the models and excluded; unreached cells are counted, not averaged.

**Applicability.** Base-station heights equal the models' (25 m, 10 m); 0.5-100 GHz and 10 m-5 km hold. Not matched: the district (provisional, 99 % placeholder heights; UMi assumes the antenna below the rooftops, here most roofs are 9 m) and the statistical nature of the models (generic layouts, shadow fading σ). Agreement within about σ is the most that can be expected; it is a plausibility check, not a validation against measurements.

### UMa (base station 25 m); LOS share of classified outdoor cells 81 %

Outdoor cells in the model's range: 808: 536 LOS, 124 NLOS, **148 mixed (excluded)**.

| Band | LOS cells: mean / std / RMSE | NLOS cells: mean / std / RMSE | σ LOS / NLOS | Fitted exponent LOS below d'BP (whole range) / NLOS | d'BP | Unreached | Mixed excluded |
|---|---|---|---|---|---|---|---|
| 4G LTE 1.8 GHz | -5.3 / 2.6 / 5.9 dB (n=536) | -16.4 / 6.1 / 17.5 dB (n=124) | 4 / 6 dB | 1.80 (n=98; 1.80) / 2.20 | 288 m | 0 of 808 | 148 |
| 5G NR mid-band 3.5 GHz | -2.6 / 0.9 / 2.7 dB (n=536) | -14.7 / 6.4 / 16.0 dB (n=124) | 4 / 6 dB | 1.82 (n=489; 1.81) / 2.29 | 560 m | 0 of 808 | 148 |
| Candidate 6G upper mid-band 8 GHz | -2.5 / 0.8 / 2.6 dB (n=536) | -12.6 / 7.1 / 14.4 dB (n=124) | 4 / 6 dB | 1.81 (n=536; 1.81) / 2.49 | 1280 m | 0 of 808 | 148 |
| Candidate 6G 15 GHz 15 GHz | -2.5 / 0.8 / 2.6 dB (n=536) | -11.1 / 7.7 / 13.5 dB (n=124) | 4 / 6 dB | 1.81 (n=536; 1.81) / 2.65 | 2400 m | 0 of 808 | 148 |
| 5G NR mmWave 28 GHz | -2.5 / 0.9 / 2.6 dB (n=536) | -9.7 / 8.3 / 12.8 dB (n=124) | 4 / 6 dB | 1.81 (n=536; 1.81) / 2.83 | 4480 m | 0 of 808 | 148 |

| Distance | Classified cells | Mixed (excluded) | Traced LOS share | TR 38.901 LOS probability |
|---|---|---|---|---|
| 0-50 m | 2 | 0 | 100 % | 91 % |
| 50-100 m | 9 | 1 | 89 % | 47 % |
| 100-150 m | 11 | 5 | 73 % | 26 % |
| 150-200 m | 19 | 10 | 95 % | 16 % |
| 200-250 m | 34 | 9 | 85 % | 11 % |
| 250-300 m | 42 | 12 | 95 % | 8 % |
| 300-350 m | 69 | 7 | 87 % | 6 % |
| 350-400 m | 100 | 17 | 71 % | 5 % |
| 400-450 m | 108 | 19 | 69 % | 4 % |
| 450-500 m | 116 | 28 | 85 % | 4 % |
| 500-550 m | 72 | 17 | 96 % | 3 % |
| 550-600 m | 43 | 12 | 79 % | 3 % |
| 600-650 m | 24 | 8 | 71 % | 3 % |
| 650-700 m | 11 | 3 | 55 % | 3 % |

### UMi (base station 10 m); LOS share of classified outdoor cells 18 %

Outdoor cells in the model's range: 808: 127 LOS, 586 NLOS, **95 mixed (excluded)**.

| Band | LOS cells: mean / std / RMSE | NLOS cells: mean / std / RMSE | σ LOS / NLOS | Fitted exponent LOS below d'BP (whole range) / NLOS | d'BP | Unreached | Mixed excluded |
|---|---|---|---|---|---|---|---|
| 4G LTE 1.8 GHz | -14.2 / 5.2 / 15.1 dB (n=127) | -19.3 / 6.7 / 20.4 dB (n=586) | 4 / 7.82 dB | 1.90 (n=13; 1.84) / 1.39 | 108 m | 0 of 808 | 95 |
| 5G NR mid-band 3.5 GHz | -9.5 / 3.7 / 10.2 dB (n=127) | -17.9 / 6.9 / 19.2 dB (n=586) | 4 / 7.82 dB | 1.72 (n=28; 1.84) / 1.49 | 210 m | 0 of 808 | 95 |
| Candidate 6G upper mid-band 8 GHz | -5.4 / 1.2 / 5.5 dB (n=127) | -16.5 / 7.2 / 18.0 dB (n=586) | 4 / 7.82 dB | 1.85 (n=90; 1.84) / 1.74 | 480 m | 0 of 808 | 95 |
| Candidate 6G 15 GHz 15 GHz | -5.0 / 0.8 / 5.1 dB (n=127) | -15.5 / 7.5 / 17.2 dB (n=586) | 4 / 7.82 dB | 1.84 (n=127; 1.84) / 1.99 | 900 m | 0 of 808 | 95 |
| 5G NR mmWave 28 GHz | -5.0 / 0.8 / 5.1 dB (n=127) | -14.6 / 7.9 / 16.6 dB (n=586) | 4 / 7.82 dB | 1.84 (n=127; 1.84) / 2.26 | 1680 m | 0 of 808 | 95 |

| Distance | Classified cells | Mixed (excluded) | Traced LOS share | TR 38.901 LOS probability |
|---|---|---|---|---|
| 0-50 m | 2 | 0 | 100 % | 86 % |
| 50-100 m | 9 | 1 | 89 % | 33 % |
| 100-150 m | 11 | 5 | 73 % | 17 % |
| 150-200 m | 21 | 8 | 38 % | 11 % |
| 200-250 m | 34 | 9 | 24 % | 8 % |
| 250-300 m | 43 | 11 | 16 % | 7 % |
| 300-350 m | 66 | 10 | 17 % | 6 % |
| 350-400 m | 105 | 12 | 12 % | 5 % |
| 400-450 m | 117 | 10 | 13 % | 4 % |
| 450-500 m | 135 | 9 | 13 % | 4 % |
| 500-550 m | 80 | 9 | 19 % | 3 % |
| 550-600 m | 50 | 5 | 18 % | 3 % |
| 600-650 m | 29 | 3 | 17 % | 3 % |
| 650-700 m | 11 | 3 | 9 % | 3 % |

Fitted exponent n from PL = A + 10 n log10(d3D), least squares, at least 11 cells (— otherwise). LOS: over the LOS cells with d2D up to the breakpoint d'BP, the range of the model's exponent (UMa 2.2, UMi 2.1); in brackets the fit over all LOS cells, which mixes both sides of d'BP and is not comparable with 2.2 / 2.1. NLOS: over all NLOS cells (the NLOS formula has one slope: UMa 3.91, UMi 3.53). Published measured exponents near 7-17 GHz: about 1.8-2.3 in line of sight and 2.6-2.7 without (docs/related-studies.md R4-R6).
Run time 209 s. Figures: pathloss_UMa.png, pathloss_UMi.png, los_probability.png.
