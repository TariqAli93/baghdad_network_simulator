# Fieldwork package regenerated: tahrir_bab_al_sharqi_study (difference report)

Generated 2026-11-29 11:40 UTC by `backend/tools/fieldwork_regenerate.py` (software commit `93a83e5`), variant `osm+fp_3d_globfp`. **A proposal, not the configured worklist**: `configs/study_area.yaml` (`observations.worklist`) still names `outputs/datasets/tahrir_bab_al_sharqi_study/fieldwork/observation_priorities.csv`, which was not changed. Adopting this list is the owner's decision.

| Priority | Existing package | Regenerated |
|---|---:|---:|
| P0 | 3 | 3 |
| P1 | 1 | 1 |
| P2 | 34 | 25 |
| P3 | 152 | 161 |
| S | 43 | 43 |
| required (P0, P1, P2, S) | 81 | 72 |

- P2: 22 in both, 12 only in the existing package, 3 only in the regenerated one.
- Rows: 233 existing, 233 regenerated; added 0, removed 0, priority changed 15.
- Data changes (current height, category, source, footprint or position of a listed building between the existing package and today's dataset): 0.
- Attribution: the same script and data with `shadowing_buildings` from `db9b92d^` **reproduce the existing package exactly** (priority, shadow lines, map number and data columns of every row): every difference comes from the corrected shadowing function, none from the data.
- Observations preserved: 0 filled rows found in `outputs/datasets/tahrir_bab_al_sharqi_study/fieldwork/observation_template.csv`; 0 carried into the new template, 0 kept for buildings no longer listed.
- Existing package untouched: 5 files, SHA-256 identical before and after: True.

## Buildings whose priority changed

| Building | Change | Old map no. | New map no. | Shadow lines old / new | Reason |
|---|---|---:|---:|---|---|
| way/1537439405 | P3 -> P2 | 41 | 17 | 4 / 16 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/763390922 | P3 -> P2 | 43 | 11 | 3 / 32 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/901843554 | P3 -> P2 | 62 | 9 | 0 / 47 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| 3d_globfp/rec/698820 | P2 -> P3 | 37 | 159 | 6 / 0 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| 3d_globfp/rec/698836 | P2 -> P3 | 30 | 170 | 8 / 0 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/1176968508 | P2 -> P3 | 29 | 30 | 8 / 8 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/1176968512 | P2 -> P3 | 32 | 37 | 7 / 5 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/1176968520 | P2 -> P3 | 15 | 32 | 20 / 7 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/1177380411 | P2 -> P3 | 31 | 33 | 7 / 7 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/1537432793 | P2 -> P3 | 12 | 31 | 22 / 8 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/1537439358 | P2 -> P3 | 27 | 39 | 9 / 3 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/1537439364 | P2 -> P3 | 36 | 102 | 6 / 0 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/1537439385 | P2 -> P3 | 28 | 114 | 9 / 0 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/1537439407 | P2 -> P3 | 38 | 125 | 5 / 0 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |
| way/901843539 | P2 -> P3 | 24 | 34 | 12 / 7 | priority rule: P2 share of shadow lines recomputed with the current shadowing function (the db9b92d^ function reproduces the existing package on the same data) |

Map numbers are renumbered by the script (priority order, then shadow lines, area, id): a building's map number changes even when its priority does not; the template and the map of this folder go together.

Script output (regenerated):

```
<temporary root>\outputs\datasets\tahrir_bab_al_sharqi_study\fieldwork: P0 3, P1 1, P2 25, P3 161, S 43; 233 rows
shadow lines: 1837; P2 covers 625 of 691 lines blocked by worklist buildings; 28 blocking buildings are not on the worklist (largest: [(10, 'way/901843499'), (9, 'way/901843502'), (7, 'way/745209243')])
```

Script output with the `db9b92d^` function:

```
<temporary root>\outputs\datasets\tahrir_bab_al_sharqi_study\fieldwork: P0 3, P1 1, P2 34, P3 152, S 43; 233 rows
shadow lines: 895; P2 covers 532 of 587 lines blocked by worklist buildings; 17 blocking buildings are not on the worklist (largest: [(8, 'way/901843499'), (6, 'way/863860515'), (6, '3d_globfp/rec/696202')])
```
