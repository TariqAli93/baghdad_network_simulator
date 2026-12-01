# Dataset quality report: area_cb78bb40

Role: provisional study area. Approved as study district: no.

**NOT fit for research:** the area is a provisional study area, not the study district; 96.3 % of buildings have placeholder heights.

## Where the building heights come from

| Category | Buildings | Share of buildings | Share of footprint area |
|---|---|---|---|
| observed | 0 | 0.0 % | 0.0 % |
| estimated | 17 | 3.7 % | 3.7 % |
| placeholder | 448 | 96.3 % | 96.3 % |

| Source | Buildings | Share of footprint area |
|---|---|---|
| model:synthetic_urban:apartments | 2 | 1.1 % |
| model:synthetic_urban:commercial | 51 | 12.2 % |
| model:synthetic_urban:large_commercial | 4 | 25.1 % |
| model:synthetic_urban:small_residential | 266 | 45.4 % |
| model:synthetic_urban:standard_residential | 125 | 12.5 % |
| osm:building:levels | 17 | 3.7 % |

**Synthetic Urban Model** `synthetic_urban` (synthetic-urban-1, baseline scenario, seed 50): 448 of 465 buildings (96.3 %) have estimated building heights from the model; 0 plain placeholders remain. Classes: apartments 2, commercial 51, large_commercial 4, small_residential 266, standard_residential 125. These are modelling assumptions, not measurements; real footprints and known heights are unchanged.

## Height values

| Category | Min | Median | Max |
|---|---|---|---|
| estimated | 6.0 m | 6.0 m | 21.0 m |
| placeholder | 3.0 m | 6.0 m | 27.0 m |

## Geometry

- Buildings: 465; without any height information: 448; with more than one height source: 0; where sources disagree: 0.
- Relations read: 3; with missing members: 0; duplicate footprint pairs: 1.
- Built share of the receiver area: 7.9 %.
- Elements skipped while reading: none.
- Cleaning: {'buildings_split_into_pieces': 0, 'dropped_small': 4, 'overlaps_resolved': 82, 'buildings_outside_area_or_too_small': 50, 'footprints_before_merge': 465, 'solids_after_merge': 306, 'different_height_contacts': 121}.
- Mesh: 5483 triangles, 4060 wedges, 0 non-manifold edges, 1 degenerate triangles.

## Height warnings (0)

None.
