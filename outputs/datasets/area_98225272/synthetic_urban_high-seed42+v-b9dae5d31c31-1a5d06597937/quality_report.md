# Dataset quality report: area_98225272

Role: provisional study area. Approved as study district: no.

**NOT fit for research:** the area is a provisional study area, not the study district; 94.6 % of buildings have placeholder heights.

## Where the building heights come from

| Category | Buildings | Share of buildings | Share of footprint area |
|---|---|---|---|
| observed | 36 | 1.4 % | 4.9 % |
| estimated | 99 | 4.0 % | 10.4 % |
| placeholder | 2361 | 94.6 % | 84.7 % |

| Source | Buildings | Share of footprint area |
|---|---|---|
| model:synthetic_urban_high:apartments | 131 | 13.4 % |
| model:synthetic_urban_high:commercial | 944 | 36.8 % |
| model:synthetic_urban_high:large_commercial | 34 | 12.7 % |
| model:synthetic_urban_high:small_residential | 518 | 12.3 % |
| model:synthetic_urban_high:standard_residential | 734 | 9.5 % |
| osm:building:levels | 99 | 10.4 % |
| osm:height | 36 | 4.9 % |

**Synthetic Urban Model** `synthetic_urban_high` (synthetic-urban-1, high scenario, seed 42): 2361 of 2496 buildings (94.6 %) have estimated building heights from the model; 0 plain placeholders remain. Classes: apartments 131, commercial 944, large_commercial 34, small_residential 518, standard_residential 734. These are modelling assumptions, not measurements; real footprints and known heights are unchanged.

## Height values

| Category | Min | Median | Max |
|---|---|---|---|
| observed | 0.4 m | 40.0 m | 96.0 m |
| estimated | 3.0 m | 48.0 m | 51.0 m |
| placeholder | 3.0 m | 12.0 m | 36.0 m |

## Geometry

- Buildings: 2496; without any height information: 2361; with more than one height source: 25; where sources disagree: 0.
- Relations read: 24; with missing members: 0; duplicate footprint pairs: 10.
- Built share of the receiver area: 11.7 %.
- Elements skipped while reading: none.
- Cleaning: {'buildings_split_into_pieces': 0, 'dropped_small': 33, 'overlaps_resolved': 326, 'buildings_outside_area_or_too_small': 88, 'footprints_before_merge': 2496, 'solids_after_merge': 2122, 'different_height_contacts': 411}.
- Mesh: 44532 triangles, 32459 wedges, 0 non-manifold edges, 0 degenerate triangles.

## Height warnings (1)

- way/591660855: height=30 m contradicts building:levels=3
