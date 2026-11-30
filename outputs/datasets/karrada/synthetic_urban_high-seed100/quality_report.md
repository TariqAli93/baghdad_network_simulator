# Dataset quality report: karrada

Role: provisional study area. Approved as study district: no.

**NOT fit for research:** the area is a provisional study area, not the study district; 100.0 % of buildings have placeholder heights.

## Where the building heights come from

| Category | Buildings | Share of buildings | Share of footprint area |
|---|---|---|---|
| observed | 0 | 0.0 % | 0.0 % |
| estimated | 0 | 0.0 % | 0.0 % |
| placeholder | 436 | 100.0 % | 100.0 % |

| Source | Buildings | Share of footprint area |
|---|---|---|
| model:synthetic_urban_high:apartments | 10 | 18.9 % |
| model:synthetic_urban_high:commercial | 57 | 32.4 % |
| model:synthetic_urban_high:large_commercial | 1 | 0.8 % |
| model:synthetic_urban_high:small_residential | 185 | 10.4 % |
| model:synthetic_urban_high:standard_residential | 183 | 37.5 % |

**Synthetic Urban Model** `synthetic_urban_high` (synthetic-urban-1, high scenario, seed 100): 436 of 436 buildings (100.0 %) have estimated building heights from the model; 0 plain placeholders remain. Classes: apartments 10, commercial 57, large_commercial 1, small_residential 185, standard_residential 183. These are modelling assumptions, not measurements; real footprints and known heights are unchanged.

## Height values

| Category | Min | Median | Max |
|---|---|---|---|
| placeholder | 3.0 m | 9.0 m | 33.0 m |

## Geometry

- Buildings: 436; without any height information: 436; with more than one height source: 0; where sources disagree: 0.
- Relations read: 7; with missing members: 0; duplicate footprint pairs: 0.
- Built share of the receiver area: 4.0 %.
- Elements skipped while reading: none.
- Cleaning: {'buildings_split_into_pieces': 1, 'dropped_small': 3, 'overlaps_resolved': 139, 'buildings_outside_area_or_too_small': 60, 'footprints_before_merge': 436, 'solids_after_merge': 311, 'different_height_contacts': 109}.
- Mesh: 6413 triangles, 4674 wedges, 0 non-manifold edges, 0 degenerate triangles.

## Height warnings (0)

None.
