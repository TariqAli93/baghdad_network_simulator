# Phase 7 gate B — Network Planning and Analysis in Atlas

Contract: `design-system.md` (§8 rules, §9 performance), `phase4-planning-analysis.md`, `phase5-planning.md`,
`phase7-functional-completion-audit.md` §6. Branch `feature/local-web-studio`; the rebuild was started in `06fd466`
(partial, stopped for the token budget) and finished uncommitted on top of `f57eca3` (the lead commits).

## What was built

- **`/planning`** is a map screen: production `StudioMap` edge to edge (`controls=false` is not used: the map's own
  controls keep to the free map through `insets`), three `Sheet`s 12 px off the edges — *Site plans* (reading start:
  the recorded plans, the plan's result per band, selected sites), *Planning tools* (bottom: curve, history, sites vs
  frequency, re-evaluation, genetic algorithm, profile as one `Segmented` view switch) and the legend (`RampLegend`
  with band and planning-grid choice). The top bar holds the 2D/3D and candidate-roof switches and the two Studio
  links. Classification badges and the plan's limitations are on every plan, result and re-evaluation.
- **`/analysis`** (comparison and scientific validation) uses `Folio`-style content sheets: a run index at the reading
  start, the page with `AnSection` sections, `.at-table` everywhere (one table style), `Chart` in the Atlas chart
  theme (series colours from the backend), `StateBlock` for every loading / empty / error / blocked state.
- Embedded in the Studio with their props and events unchanged: `LosProfile`, `AutoPlan`, `DistributePanel`,
  `GeneticPanel`, `ReevaluatePanel` (checked by `phase5-studio-planning-tools`).
- Finished in this pass: the A/B refusal (grids differ) is shown in the interface language with the server's English
  in a collapsed "Technical detail" (it was the raw English message inside an Arabic sentence); the shots script waited
  for an English word on the Arabic validation page (fixed to a language-neutral wait).

## Feature checklist (UI path)

| Feature | Where |
|---|---|
| Saved plans (area, variant, profile, backend, candidates, classification) | Planning › Site plans sheet |
| Result per band: sites, coverage vs target, density; "a sufficient set, never a minimum"; stop reason | Site plans sheet › band rows and key figures |
| Selection history (steps, candidate, building, coverage before/after, gain) | Planning tools › Curve / History |
| Sites vs frequency | Planning tools › Frequency |
| Re-evaluation from the cache (load, SINR threshold, coverage target; refused out of range with the reason; changed values = sensitivity case; show on map) | Planning tools › Re-evaluate |
| Automatic planning — SINR greedy over the experiment's stations, heuristic, never minimal | top bar "Automatic planning" → `studio.request 'autoplan'` (Studio results › Automatic planning) |
| Approximate placement — hexagonal distribution on eligible roofs, not optimised | top bar "Approximate placement" → `studio.request 'distribute'` (Studio Stations stage) |
| Genetic algorithm seeded by the greedy, compared with it, reproducible (seed) — a heuristic | Planning tools › Genetic |
| Line-of-sight profile (site → clicked point; I inspects the map centre) | Planning tools › Profile; map click |
| Planning grid on the map: covered, uncovered, SINR, serving site; cell readout | legend › planning grid; map click / I |
| One run: key figures, per-carrier table, by generation, CDFs with the −40 dB floor note, network vs each site alone | Analysis › Comparison › One run |
| Runs side by side with the core's comparability check | Comparison › Runs (`?runs=a,b`) |
| A/B maps with B − A from the core; refused when the grids differ (fields listed, maps stay side by side); same-cell readout in A, B, B − A | Comparison › A / B |
| Recorded analyses: TR 38.901 RMSE, threshold × load sensitivity, height sensitivity, limitations | Comparison › Recorded |
| Validation categories (analytical, TR 38.901, MATLAB, field) kept apart | Validation › Categories |
| TR 38.901 evidence (UMa/UMi, LOS/NLOS, RMSE chart, path-loss scatter); applicability warning | Validation › 3GPP TR 38.901 |
| Engine experiments E1–E5 and ray-count convergence | Validation › Engine records |
| Validation scope of every run (key, classification, what is missing); nothing validated outside its scope | Validation › Scopes |
| MATLAB cases: export a package, import results, B1 comparison not recorded by default, "validates nothing by itself" | Validation › MATLAB (side sheet and section) |
| B1 agreement criterion as approved | Validation › side sheet |
| Figures: every chart SVG and PNG ×4; publication figures 150–600 dpi (300 default) | chart download button; Reports & Export (linked hint) |

## Checks (2026-11-30, own server 8731 on a copy of the database, scratch build)

| Check | Result |
|---|---|
| `pnpm typecheck` | exit 0 |
| `pnpm lint` | exit 0 |
| `pnpm test` | 45 files, 306 passed |
| e2e `phase4-planning-plans`, `phase4-planning-autoplan`, `phase5-planning-tools`, `phase4-analysis-comparison`, `phase4-analysis-validation`, `phase7-gateb-planning-analysis` (1366 × 768 and 1920 × 1080, ar and en: sheets inside the window, no overlap, toolbar fits, no sideways scroll) | 23 passed; after the A/B change the analysis + gate B specs again 13 passed |
| e2e `phase5-studio-planning-tools` (the Studio's embedding) | 2 passed |
| Shots | `phase7/gateb-planning-analysis/ar-light-1920-*.png` (planning, analysis and validation states; git-ignored) |

## Incomplete

- Shots only Arabic light 1920 (scope cut); dark, English and 1366 sets not taken (the script makes them:
  `tests/prototype/gateb-planning-analysis.shots.ts`). `validation-matlab` needs the case's `receivers.csv` locally.
- Analysis at 1920 × 1080 is checked by the shots only, not by an e2e assertion.
- Not measured: the interleaved performance series (§9).
- The recorded stop reason is shown translated with the recorded English beside it (as recorded); the lead may prefer
  the English only in a tooltip.
