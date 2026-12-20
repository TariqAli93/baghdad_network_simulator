# Custom Experiment · Estimated Building Heights · Validation Pending

## Ray tracing vs 3GPP TR 38.901 (model-to-model comparison)

Isotropic antenna at (0, 0) m, at least 8 m from any building; users at 1.5 m; profile preview (25 m cells, 1e+08 rays); mechanisms LOS + 2 reflections + first-order diffraction. LOS/NLOS from a line-of-sight-only trace: a cell's LOS share is its line-of-sight power over the cell-averaged free-space power; **LOS if the share is at least 0.9** (classification parameter), NLOS if it is 0, mixed (partly shadowed) otherwise. Mixed cells are counted and excluded from the error statistics, the exponent fits and the LOS-probability table. Error = traced − 3GPP path loss (positive: the ray tracer predicts more loss). Cells closer than 10 m are outside the models and excluded; unreached cells are counted, not averaged.

**Applicability.** Base-station heights equal the models' (25 m, 10 m); 0.5-100 GHz and 10 m-5 km hold. Not matched: the district (provisional, 99 % placeholder heights; UMi assumes the antenna below the rooftops, here most roofs are 9 m) and the statistical nature of the models (generic layouts, shadow fading σ). Agreement within about σ is the most that can be expected; it is a plausibility check, not a validation against measurements.

### UMa (base station 25 m); LOS share of classified outdoor cells 42 %

Outdoor cells in the model's range: 405: 127 LOS, 177 NLOS, **101 mixed (excluded)**.

| Band | LOS cells: mean / std / RMSE | NLOS cells: mean / std / RMSE | σ LOS / NLOS | Fitted exponent LOS below d'BP (whole range) / NLOS | d'BP | Unreached | Mixed excluded |
|---|---|---|---|---|---|---|---|
| 4G LTE 1.8 GHz | -6.0 / 3.3 / 6.8 dB (n=127) | -18.1 / 7.9 / 19.8 dB (n=177) | 4 / 6 dB | 1.72 (n=32; 1.78) / 1.03 | 288 m | 0 of 405 | 101 |
| 5G NR mid-band 3.5 GHz | -3.0 / 1.5 / 3.3 dB (n=127) | -16.7 / 8.6 / 18.7 dB (n=177) | 4 / 6 dB | 1.78 (n=99; 1.79) / 1.08 | 560 m | 0 of 405 | 101 |
| Candidate 6G upper mid-band 8 GHz | -2.8 / 1.3 / 3.1 dB (n=127) | -15.0 / 9.5 / 17.8 dB (n=177) | 4 / 6 dB | 1.79 (n=127; 1.79) / 1.20 | 1280 m | 0 of 405 | 101 |
| Candidate 6G 15 GHz 15 GHz | -2.8 / 1.3 / 3.1 dB (n=127) | -13.9 / 10.3 / 17.3 dB (n=177) | 4 / 6 dB | 1.79 (n=127; 1.79) / 1.28 | 2400 m | 0 of 405 | 101 |
| 5G NR mmWave 28 GHz | -2.8 / 1.3 / 3.0 dB (n=127) | -12.9 / 11.2 / 17.1 dB (n=177) | 4 / 6 dB | 1.79 (n=127; 1.79) / 1.36 | 4480 m | 0 of 405 | 101 |

| Distance | Classified cells | Mixed (excluded) | Traced LOS share | TR 38.901 LOS probability |
|---|---|---|---|---|
| 0-50 m | 2 | 0 | 100 % | 91 % |
| 50-100 m | 8 | 1 | 88 % | 47 % |
| 100-150 m | 10 | 3 | 80 % | 26 % |
| 150-200 m | 6 | 4 | 100 % | 16 % |
| 200-250 m | 9 | 2 | 67 % | 11 % |
| 250-300 m | 5 | 6 | 60 % | 8 % |
| 300-350 m | 19 | 7 | 47 % | 6 % |
| 350-400 m | 43 | 13 | 26 % | 5 % |
| 400-450 m | 48 | 16 | 23 % | 4 % |
| 450-500 m | 60 | 19 | 25 % | 4 % |
| 500-550 m | 41 | 18 | 44 % | 3 % |
| 550-600 m | 27 | 7 | 52 % | 3 % |
| 600-650 m | 21 | 4 | 57 % | 3 % |
| 650-700 m | 5 | 1 | 100 % | 3 % |

### UMi (base station 10 m); LOS share of classified outdoor cells 20 %

Outdoor cells in the model's range: 405: 72 LOS, 284 NLOS, **49 mixed (excluded)**.

| Band | LOS cells: mean / std / RMSE | NLOS cells: mean / std / RMSE | σ LOS / NLOS | Fitted exponent LOS below d'BP (whole range) / NLOS | d'BP | Unreached | Mixed excluded |
|---|---|---|---|---|---|---|---|
| 4G LTE 1.8 GHz | -13.5 / 6.2 / 14.9 dB (n=72) | -11.6 / 17.2 / 20.7 dB (n=265) | 4 / 7.82 dB | 1.88 (n=12; 1.82) / 2.07 | 108 m | 19 of 405 | 49 |
| 5G NR mid-band 3.5 GHz | -9.3 / 4.3 / 10.3 dB (n=72) | -10.9 / 18.0 / 21.0 dB (n=265) | 4 / 7.82 dB | 1.68 (n=24; 1.82) / 2.17 | 210 m | 19 of 405 | 49 |
| Candidate 6G upper mid-band 8 GHz | -5.5 / 1.5 / 5.8 dB (n=72) | -10.3 / 19.0 / 21.6 dB (n=265) | 4 / 7.82 dB | 1.80 (n=48; 1.83) / 2.32 | 480 m | 19 of 405 | 49 |
| Candidate 6G 15 GHz 15 GHz | -5.1 / 1.1 / 5.2 dB (n=72) | -9.9 / 19.8 / 22.1 dB (n=265) | 4 / 7.82 dB | 1.83 (n=72; 1.83) / 2.42 | 900 m | 19 of 405 | 49 |
| 5G NR mmWave 28 GHz | -5.1 / 1.1 / 5.2 dB (n=72) | -9.5 / 20.7 / 22.7 dB (n=265) | 4 / 7.82 dB | 1.83 (n=72; 1.83) / 2.52 | 1680 m | 19 of 405 | 49 |

| Distance | Classified cells | Mixed (excluded) | Traced LOS share | TR 38.901 LOS probability |
|---|---|---|---|---|
| 0-50 m | 2 | 0 | 100 % | 86 % |
| 50-100 m | 8 | 1 | 88 % | 33 % |
| 100-150 m | 10 | 3 | 80 % | 17 % |
| 150-200 m | 9 | 1 | 67 % | 11 % |
| 200-250 m | 9 | 2 | 44 % | 8 % |
| 250-300 m | 7 | 4 | 29 % | 7 % |
| 300-350 m | 20 | 6 | 20 % | 6 % |
| 350-400 m | 49 | 7 | 10 % | 5 % |
| 400-450 m | 59 | 5 | 10 % | 4 % |
| 450-500 m | 74 | 5 | 9 % | 4 % |
| 500-550 m | 53 | 6 | 13 % | 3 % |
| 550-600 m | 31 | 3 | 26 % | 3 % |
| 600-650 m | 22 | 3 | 23 % | 3 % |
| 650-700 m | 3 | 3 | 33 % | 3 % |

Fitted exponent n from PL = A + 10 n log10(d3D), least squares, at least 11 cells (— otherwise). LOS: over the LOS cells with d2D up to the breakpoint d'BP, the range of the model's exponent (UMa 2.2, UMi 2.1); in brackets the fit over all LOS cells, which mixes both sides of d'BP and is not comparable with 2.2 / 2.1. NLOS: over all NLOS cells (the NLOS formula has one slope: UMa 3.91, UMi 3.53). Published measured exponents near 7-17 GHz: about 1.8-2.3 in line of sight and 2.6-2.7 without (docs/related-studies.md R4-R6).
Run time 123 s. Figures: pathloss_UMa.png, pathloss_UMi.png, los_probability.png.
