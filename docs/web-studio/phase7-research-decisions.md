# Local Web Studio — Phase 7: research decisions handled beside the redesign (2026-11-29)

Four items the owner set apart from the visual prototyping ("do not allow unrelated research decisions to block Phase 7
visual prototyping"). For each: what was asked, the evidence, the finding, the proposal and what needs the owner's or
the supervisor's decision. **Nothing in the scientific core changed**: no file in `src/bns`, `configs/`, `scripts/`,
the research baseline, the classification rules or an approved value was edited. The only repository files written
are this record, the new tool `backend/tools/fieldwork_regenerate.py` and the new folder
`outputs/datasets/tahrir_bab_al_sharqi_study/fieldwork-regenerated-20261129/` (item 3). No studio on 8600 was
contacted, no database opened, nothing written to `data/raw/`, `data/cache/` or an existing output; the test areas
(ertretre, zxczxczx, zxczxczxc, hdhdhdhd) and the `flat_9m` dataset were only read. Scratch work (scripts, local-only
values, crash logs) is outside the repository.

GlobalBuildingAtlas (CC BY-NC 4.0) per-building heights are **not written in this record**: item 1 names where a value
is quoted and whether it agrees with its source, never the value next to its building.

---

## 1. The GlobalBuildingAtlas values in `docs/building-height-data.md`

**Asked.** "Review the two GlobalBuildingAtlas values against their original sources before proposing changes." The
Phase 4 review (`phase4-parity.md`, "Not changed, for the project owner") recorded that `docs/building-height-data.md`
(from commit `e0d8a8e`, the GBA evaluation of Phase 5) quotes two per-building GBA heights; whether to replace them was
left to the owner.

**The two values.** The two building-identified GBA heights of §12's table, both added by `e0d8a8e`:

| | Where (`docs/building-height-data.md`) | Building | Reference height (OSM tag) |
|---|---|---|---|
| V1 | line 257 (also lines 26, 69, 187 and four other documents, below) | the tagged tower `way/919688856` ("Turkish Restaurant", 14 storeys) | 55 m |
| V2 | line 258 | `way/82967076` (outside the receiver area) | 60 m |

A third per-building GBA value in the same section has no building id next to it: line 276, the building containing
the 31 m² structure `way/645196998` (that building is `way/901843554`, found geometrically below). §2 lines 67-69
quote five more GBA values matched by OSM id (from the Phase 2 partial read), without ids.

**Evidence (all read-only; the script and its local-only output are in the scratch folder, not the repository).**

- *The original file.* The cached tile `data/cache/datasets/gba/e040_n35_e045_n30.json` (378,494,857 bytes): SHA-256
  equal to `configs/height_datasets.yaml` (`1d1246f8…d102`, Hugging Face `zhu-xlab/GBA.LoD1`, revision
  `9da24b3a8dce`). The study-area extract `data/raw/heights/gba/tahrir_bab_al_sharqi_v2.json`: SHA-256 equal to its
  manifest (`d53a0f8b…c4c4`).
- *Each value against the tile* (key `osm<way id>IRQ`, exactly one record per building, no part records): V1, V2 and the
  other four §2 values agree with the tile rounded to the written precision (0.1 m), and the extract holds the identical
  float for each. The line-276 value agrees with the GBA height of `way/901843554` in the `osm+gba` scene (the
  structure lies 100 % inside it). The Phase 2 partial read (another GBA file, read by range requests on 2026-11-26)
  and the Phase 5 tile give the same values for the five tagged buildings.
- *The dataset's own documentation.* Zhu, X. X., Chen, S., Zhang, F., Shi, Y., Wang, Y.: "GlobalBuildingAtlas: an
  open global and complete dataset of building polygons, heights and LoD1 3D models", Earth Syst. Sci. Data 17,
  6647–6668, 2025, https://doi.org/10.5194/essd-17-6647-2025 (read on https://essd.copernicus.org/articles/17/6647/2025/
  on 2026-11-29), and the dataset card https://huggingface.co/datasets/zhu-xlab/GBA.LoD1 (read the same day):

  | Statement in `docs/building-height-data.md` | Source says | Agreement |
  |---|---|---|
  | Per building, from a 3 m height map; imagery mainly 2019 | "a spatial resolution of 3 m × 3 m"; "satellite imagery from 2019", "supplemented with images from 2018" (PlanetScope) | yes |
  | RMSE 5.5 m globally, 5.9 m in Asia, against official 3D city models in 28 cities | "The global average height RMSE of GBA.LoD1 stands at 5.5 m"; "… North America (5.3 m), and Asia (5.9 m)"; "LoD1 building data from government sources across 28 cities" | yes |
  | Trained on 168 cities, none in the Middle East | "168 city-scale RoIs worldwide"; Europe 109, North America 39, Oceania 17, "Asia and South America contribute only two and one cities"; no LiDAR for Africa | 168 yes; "none in the Middle East" **not verifiable**: the two Asian cities are named only in Table A1, an image that could not be read |
  | The authors state high-rise heights are underestimated | section "Underestimation of the heights in high-rise building areas"; "tends to underestimate building heights in some South American and Asian cities" | yes |
  | A building's GBA height (implicit) | "This height value was determined by selecting the maximum height within each building's footprint" (§4.5.2) | not stated in our docs; worth adding: the tower's value is the **maximum** predicted pixel inside its footprint, so the underestimate is not an averaging effect |
  | `var` "is not defined in the dataset card and is not used" (§12; also `bns.geospatial.gba`, `configs/height_datasets.yaml`) | the card mentions `height` and `var` without defining `var`; the paper defines the per-building uncertainty as "the variance at the location where the maximum value was taken" of four test-time predictions (§4.4.3, §4.5.2), unit not given | true of the card; the paper gives a **probable** meaning (an inference: the field name is not tied to the sentence in either source) |
  | Licence CC BY-NC 4.0; footprints ODbL; card warns about combining | card: metadata `cc-by-nc-4.0`, "licensed under the CC BY-NC 4.0 license", combining "may create license implications"; paper: OSM and Microsoft footprints "under the Open Database License (ODbL)" | yes |
  | Citation (`configs/height_datasets.yaml`): ESSD preprint essd-2025-327 | the card now cites the published article (ESSD 17(12), 6647–6668, 2025) | **outdated** |

- *Licence status of the committed text* (scan of every tracked text file at `93a83e5` for a building id and one of its
  GBA heights on one line or JSON record, plus a search for unidentified quotations; the scan prints ids and line
  numbers, never values). The repository **does contain per-building GBA values, not only aggregates**:
  - `docs/building-height-data.md` lines 26, 67-69, 187, 257-258, 276; `docs/implementation-plan.md` lines 489 and 496;
    the tower's value in `docs/supervisor-decisions.md` (74, 95), `docs/supervisor-checklist.md` (55) and
    `docs/licensing.md` (52, which already flags these quotations "to confirm").
  - Tracked output files: `outputs/datasets/tahrir_bab_al_sharqi_v2/gba_evaluation.md` (a 14-building table with
    every GBA height, and the tower's value with its `var`), `gba_evaluation.json` (`tower_gba_m`),
    `outputs/datasets/tahrir_bab_al_sharqi_v2/osm+gba/quality_report.md` and `.json` (6 buildings with conflicting
    sources, each with its GBA height). `configs/distribution.yaml` keeps all of them out of the clean archive, but
    they are in the repository tree. That contradicts CLAUDE.md ("per-building values stay local (git-ignored); only
    aggregate evaluation results are in the repository") and `docs/supervisor-decisions.md` A2 ("only aggregate
    evaluation results are committed").
  - History: `e0d8a8e` (tags `v0.5.0`, `v0.5.0-multisite-application`) holds the 646-building extract and the
    1,194-row `gba_buildings.csv`; `0fb4052` removed both from the tree. Not rewritten (needs explicit approval).
  - Scan false positives: four placeholder rows of the two `height_worklist.csv` files (study district 1, v2 3) and one
    row of the committed `observation_priorities.csv` (and the same row of the regenerated one, item 3), where a number
    on the row (the 9 m placeholder or a coordinate) coincides with that building's GBA height; their source is
    `placeholder`, not GBA.

**Finding.** Both values, and the five other quoted ones (four in §2, one on line 276), are correct: they reproduce the original file exactly at the
written precision, and the surrounding statements agree with the GBA paper and card, except that "none in the Middle
East" cannot be verified, `var` has a probable definition in the paper, and the project's citation is the preprint.
The open question is the licence, not the numbers.

**Proposal (for the owner; nothing changed).**

1. Numbers: no correction.
2. Wording: in §2 add that a GBA height is the maximum of the 3 m height map within the footprint (§4.5.2); in §2/§7
   say "the two Asian training cities are named only in Table A1 (not read)" instead of "none in the Middle East";
   in §12, `bns.geospatial.gba` and `configs/height_datasets.yaml` say that the paper defines a per-building
   variance of four predictions as the uncertainty and that `var` is probably that value (unit not given), still not
   used. Update the citation to ESSD 17, 6647–6668, 2025, doi:10.5194/essd-17-6647-2025, and extend the registry entry
   `GBA` in `docs/references.md` with the article, the Hugging Face dataset and revision, and how it was checked
   (registry rule of CLAUDE.md).
3. Licence, choose one:
   - **(a) keep the quotations** as cited scientific evaluation (non-commercial thesis use with attribution, which the
     licence permits) and amend CLAUDE.md and A2 to say so; or
   - **(b) aggregates only in the repository**: replace each per-building value with an aggregate or a comparative
     statement (for example "the tagged 55 m tower is assigned a low-rise height"), keep the exact table
     only in the local, git-ignored evaluation, and untrack the four output files (`git rm --cached` plus
     `.gitignore`; the files stay on disk). The recommended option, because it is what CLAUDE.md already states.
   - In both cases the history question (`e0d8a8e`) stays as `docs/licensing.md` records it: distribute the clean
     archive, never the repository.

**Decision needed.** Owner: (a) or (b); whether to apply the wording and citation corrections (configs and core
docstring are touched only with that approval). No supervisor approval is requested (CLAUDE.md: all decisions are
approved); `docs/licensing.md` already marks the quotation question "to confirm", which option (b) would settle.

---

## 2. Height-model comparisons as sensitivity cases

**Asked.** "Treat height-model comparisons as sensitivity cases only when consistent with the existing scientific
classification rules." Open since Phase 5 (`phase5-studio-projects.md` A13: the low/high Synthetic Urban Model
variants "are datasets … bns classifies them by their dataset, not as a Sensitivity Analysis").

**How a run is classified today (code).**

- *Configuration* (`src/bns/analysis/classification.py`): `configuration_class` (lines 96-103) returns Sensitivity
  Analysis only when the radio overrides are a non-empty subset of `SENSITIVITY_KEYS` = coverage threshold, coverage
  target, interference activity, rain rate (line 43), and there is no deviation; any deviation (profile, backend,
  placement, carriers, station values) makes it a Custom Experiment. The deviations come from
  `bns.simulation.experiment.baseline_deviations` (`experiment.py` 188-199: profile and backend only),
  `bns.app.workspace.deviations` (`workspace.py` from line 688) and `bns.app.carriers.deviations`, combined in
  `bns.app.workspace.classify` (743-768). **The dataset variant,
  and so the height model, is never an override or a deviation.**
- *Dataset* (`dataset_class`, lines 106-115): Complete only for the study district with `fit_for_research`;
  Estimated Building Heights whenever the variant's quality report has a `height_model` (any model); Incomplete
  otherwise.
- *Result* (`Classification.result`, 61-69): a baseline configuration on Estimated Building Heights is "Simulation
  Results"; any other configuration shows the configuration class.
- Tests pin this: `tests/unit/test_classification.py` lines 15-29 (`{"height_model": {"name": "mixed"}}` → Estimated)
  and 32-46.

**Test run on real data** (`bns.analysis.classification.classify` / `from_manifest`, scratch script, read only):

| Study-district variant (`data/scenes/tahrir_bab_al_sharqi_study/…/quality_report.json`), baseline configuration | Dataset | Result |
|---|---|---|
| `synthetic_urban-seed42+fp_3d_globfp` (primary variant) | Estimated Building Heights | Simulation Results |
| `synthetic_urban_low-seed42+fp_3d_globfp` | Estimated Building Heights | Simulation Results |
| `synthetic_urban_high-seed42+fp_3d_globfp` | Estimated Building Heights | Simulation Results |
| `flat_9m-seed42+fp_3d_globfp` | Estimated Building Heights | Simulation Results |
| `osm+fp_3d_globfp` | Incomplete data | Preliminary Simulation |
| `osm` | Incomplete data | Preliminary Simulation |

Recorded runs: all 34 study-district manifests with a recorded classification were re-classified from their own
overrides, deviations and dataset quality and gave their recorded class (34 of 34). The three runs on the low/high
scenarios are Custom Experiments only because of their GPU backend (and, for the two site plans, the preview profile);
the same runs on the CPU at the standard profile would be "Simulation Results", the class of the default scenario.

**Findings.**

1. **Today a height-model comparison is not classified as a Sensitivity Analysis.** A run on the low or high scenario
   carries exactly the label of a run on the primary (baseline) scenario; only `area.variant` in its manifest tells
   them apart.
2. **Treating it as one is consistent with the approved decisions but not with the coded rule.**
   `configs/approvals.yaml`: A2 `missing_heights: report the spread over assumed height models (sensitivity
   analysis)`; `sensitivity_cases` (approved 2026-11-27) names "building-height uncertainty" beside rain, equal power
   per MHz and 50 % load (`docs/approval-record.md` C2-C5); `configs/height_models.yaml` calls the low and high
   scenarios "sensitivity scenarios". The code's `SENSITIVITY_KEYS` is narrower than that approved list (equal power
   per MHz is likewise classified Custom today). So the change is a classification-rule change, which is the owner's.
3. **An inconsistency found on the way: `flat_9m`.** `flat_9m-seed42+fp_3d_globfp` and `osm+fp_3d_globfp` have the
   same 2,521 buildings with identical heights (the model gives every unknown building the 9.0 m placeholder; 0 of
   2,521 differ) and the same scene fingerprint (`7230170d…9263`), so they give the same path gain under the same
   cache key, yet one is "Simulation Results" and the other "Preliminary Simulation": `dataset_class` tests for the
   presence of a height model, not for what it does. CLAUDE.md reserves "Estimated Building Heights" for the
   synthetic dataset class ("never present a placeholder … as an estimate").

**Proposal (minimal; not implemented).**

- *Rule.* A run on a study-district variant whose height model differs from the height model of the area's
  `primary_variant`, on the same footprints and datasets, is a **Sensitivity Analysis** (configuration class), with
  the deviation recorded as `height model = <name> (seed <n>)`; its dataset class stays as it is (Estimated Building
  Heights). Any other deviation still makes it a Custom Experiment. The primary variant itself is unchanged
  (Simulation Results at baseline values).
- *Where.* `bns.analysis.classification`: `configuration_class(overrides, deviations, sensitivity=())` and
  `classify(..., sensitivity=...)`, the sensitivity entries joining `deviations` for the record (not the
  `overrides` dict, which is re-applied to the radio system on re-evaluation); the callers
  `bns.simulation.experiment.load` and `bns.app.workspace.classify` derive the entry from the two quality reports.
  Tests first in `tests/unit/test_classification.py` (low/high → Sensitivity Analysis; primary → unchanged; low/high
  plus GPU → Custom; old manifests read as recorded, never re-classified).
- *Which models.* Owner's choice: (i) the Synthetic Urban Model scenarios only (`synthetic_urban_low`, `_high`: named
  as sensitivity scenarios in `configs/height_models.yaml`), or (ii) every height model of `configs/height_models.yaml`.
- *flat_9m.* Either `dataset_class` returns Estimated only for a synthetic height model (`height_model.synthetic`),
  making `flat_9m` Incomplete like its identical twin (this changes the pinned test case `{"name": "mixed"}`), or the
  present rule is kept and the equivalence is documented.
- *Records.* A new section in `docs/assumptions.md` ("height-model variants in the classification", *provisional*),
  `docs/synthetic-urban-model.md` (the paragraph on classes), and the Studio's sensitivity templates (A13) could then
  offer the low/high scenarios, classified by bns.

**Decision needed.** Owner: adopt the rule or not; (i) or (ii); the `flat_9m` option. No supervisor approval is
needed: "building-height uncertainty" is already an approved sensitivity case; the proposal only makes the label say so.

---

## 3. The P2 fieldwork list, regenerated non-destructively

**Asked.** "Regenerate the P2 fieldwork list non-destructively, preserving existing observations and providing a
difference report." Background: the shadowing-count defect fix `db9b92d` (2026-11-28,
`docs/implementation-plan.md` "Defect fix: shadowing count") changes which worklist buildings cast 90 % of the shadow
around the candidate sites (P2); the approved package was left as it was.

**Why a new tool.** `scripts/fieldwork_package.py --help` has no output option; it always writes
`outputs/datasets/<area>/fieldwork/`, which is the configured worklist (`configs/study_area.yaml`
`observations.worklist`). The new `backend/tools/fieldwork_regenerate.py` (new file only) copies the script
**unchanged**, the configuration files, the area's `height_worklist.csv` and the dataset variant into a temporary
root outside the repository, runs it there and copies the package into a new folder it refuses to create twice. With
`--reference-rev` it runs the same script again with `shadowing_buildings` read from that revision (`git show`, no
checkout) on the same current data, to attribute every difference. It carries every filled observation row (the old
template and any `data/raw/heights/<area>/*.csv`) into the new template unchanged, and writes the difference report
(`fieldwork_diff.md`, `fieldwork_diff.csv`) and the provenance (`regeneration.json`: inputs' SHA-256, commit, command).

**Command** (2026-11-29; run twice, the second time after lint fixes to the tool, with identical priorities, template and
difference rows; the first output folder was moved to the scratch folder):

```
uv run python backend/tools/fieldwork_regenerate.py --area tahrir_bab_al_sharqi_study --variant osm+fp_3d_globfp \
    --out outputs/datasets/tahrir_bab_al_sharqi_study/fieldwork-regenerated-20261129 --reference-rev "db9b92d^" \
    --work <scratch folder>
```

Variant `osm+fp_3d_globfp`: the dataset the approved package was made from (its README), so only the rule differs.

**Output folder.** `outputs/datasets/tahrir_bab_al_sharqi_study/fieldwork-regenerated-20261129/`:
`observation_priorities.csv`, `observation_template.csv`, `fieldwork_map.pdf` (and `.png`, git-ignored),
`fieldwork_diff.md`, `fieldwork_diff.csv`, `regeneration.json`.

**Difference summary.**

| Priority | Approved package | Regenerated |
|---|---:|---:|
| P0 | 3 | 3 |
| P1 | 1 | 1 |
| P2 | 34 | 25 |
| P3 | 152 | 161 |
| S | 43 | 43 |
| required (P0, P1, P2, S) | 81 | 72 |

- 233 rows in both; no building added to or removed from the list; 15 priority changes, all P2 ↔ P3: 3 buildings
  become P2 (`way/1537439405`, `way/763390922`, `way/901843554`), 12 leave P2 for P3 (covered by the height sensitivity
  analysis): `3d_globfp/rec/698820`, `3d_globfp/rec/698836`, `way/1176968508`, `way/1176968512`, `way/1176968520`,
  `way/1177380411`, `way/1537432793`, `way/1537439358`, `way/1537439364`, `way/1537439385`, `way/1537439407`,
  `way/901843539`. 22 buildings are P2 in both. This is the effect recorded on 2026-11-28 (34 → 25; 22, 12, 3), now
  reproduced by the unmodified script.
- **Why: the priority rule, not the data.** Blocked antenna–receiver lines 895 → 1,837 (P2 covers 625 of the 691
  lines blocked by worklist buildings). The script with the pre-fix function (`db9b92d^`) on today's data reproduces
  the approved package exactly (priority, shadow lines, map number and data columns of all 233 rows); no listed
  building's height, category, source, footprint or position differs between the package and today's dataset (0 data
  changes).
- Map numbers are renumbered by the script (priority, shadow lines, area, id), so most buildings get a new `map_no`;
  the new template and map belong together and must not be mixed with the approved ones.
- **Observations preserved.** No filled observation row exists in the approved template, and `data/raw/heights/`
  holds no observation file for the study district: 0 rows to carry, 0 lost. Observations recorded only in the
  user's studio database were not read (that database was not opened).
- The approved package was not touched: SHA-256 of its 5 files identical before and after.

**Proposal.** Adopt the regenerated P2 list for the initial stage (25 P2 buildings, 72 required) because the approved
list was computed with a defective shadow count that missed about half of the blocked lines. Adopting means pointing
`observations.worklist` in `configs/study_area.yaml` at the new `observation_priorities.csv` (the approved file stays
as history), updating the hand-written fieldwork README and `docs/approval-record.md` §4 counts, and rebuilding the
datasets that record the worklist's SHA-256 (`dataset_manifest.json` `required_observations`) as new variants. An
alternative is to keep the approved 34 and add the 3 new P2 buildings (37 P2, 84 required): nothing already listed
for observation is dropped.

**Decision needed.** Owner: adopt the regenerated list, keep the approved one, or the union. The initial stage was
approved with 81 buildings (34 P2; `docs/approval-record.md`, report 2). CLAUDE.md says not to ask for further
approvals, so no approval is requested here; the owner decides whether the supervisor should hear of the change. The
union keeps every approved building and only adds three, as the configuration foresees for extensions after stage 1;
the regenerated list drops twelve buildings from the required set and adds three.

---

## 4. Windows worker exit crashes

**Asked.** "Investigate Windows worker exit crashes separately. Identify the root cause before proposing changes to the
scientific engine. Never accept results from crashed workers merely to reduce execution time." Phase 6 measured the
cost (`phase6-backend.md`: in a standard job two of three traces were traced twice after a 0xC0000374 at exit; cold
preview jobs had 7–10 failed attempts). What was known: `docs/architecture.md` §3 and `docs/benchmarks.md` §5 (Dr.Jit
1.5.0 with LLVM ≥ 16 uses LLVM's ORCv2 JIT; first compilations are unstable on Windows; kernel-cached runs were 35 of
35 clean; results only from exit code 0, `bns.runtime.run_isolated`).

**Method.** Scratch scripts only (not in the repository): a harness and an instrumented copy of
`bns.simulation.worker` (same calls: `runtime.init`, `open_scene`, `path_gain_map`, one job). Every attempt had its own
`DRJIT_CACHE_DIR` in the scratch folder (empty = cold, or a pre-warmed copy = warm); `data/cache/drjit` was checked
before and after (660 files, unchanged); outputs went to the scratch folder only. Job: the study district's primary
variant (`synthetic_urban-seed42+fp_3d_globfp`), preview profile (25 m, 1e8 rays), 1.8 GHz, the TR 38.901 sector
element at the area centre, 25 m, 10° downtilt. The production path was exercised exactly: `python -m
bns.simulation.worker` through `bns.runtime.run_isolated(max_attempts=1)`. The instrumented worker writes phase
markers with `os.write` + `fsync` (they survive a native crash), enables `faulthandler`, wraps every `atexit` callback
with begin/end markers and puts a sentinel object in `builtins` whose finaliser marks module teardown. Conditions ran
round-robin. Windows Error Reporting: this shell's processes inherit error mode `0x3` (`SEM_NOGPFAULTERRORBOX`), which
suppresses WER (no python crash event exists after 2026-11-27 23:15 although Phase 6 crashed workers on 2026-11-29);
one series called `SetErrorMode(0)` in the worker, and its 10 crashes were then matched to Event 1000 by process id.
148 worker processes in all. The machine was **not quiet** (CPU load 7.5–76 % before the attempts; other engineers
were building), so **no CPU-cost or timing figure is reported**; only exit codes, phases and outputs.

**Results (counts of attempts).**

| Condition (CPU variant unless stated) | Attempts | Clean exit | Failed before the result was written | Reached the result | Crashed at exit after the result |
|---|---:|---:|---|---:|---:|
| production worker via `run_isolated`, empty kernel cache | 10 | 4 | 3 (0xC0000409) | 7 | 3 (0xC0000374) |
| production worker, warm cache (same job) | 10 | 10 | 0 | 10 | 0 |
| instrumented, normal exit, empty cache | 30 | 6 | 16 (15 × 0xC0000409, 1 × 0xC0000005) | 14 | 8 (0xC0000374) |
| same, WER enabled | 10 | 0 | 6 (5 × 0xC0000409, 1 × 0xC0000374) | 4 | 4 (0xC0000374) |
| instrumented, explicit Dr.Jit teardown before exit (del, `gc.collect`, `dr.sync_thread`, `dr.flush_malloc_cache`, `dr.flush_kernel_cache`), empty cache | 26 | 6 | 13 (9 × 0xC0000409, 3 × 0xC0000005, 1 × 0xC0000374) | 13 | 7 (0xC0000374) |
| instrumented, `os._exit(0)` right after the result (evaluation only), empty cache | 10 | 7 | 3 (0xC0000409) | 7 | 0 |
| instrumented, warm cache (same job) | 10 | 10 | 0 | 10 | 0 |
| warm-up job with 1e6 rays, empty cache | 21 | 10 | 4 (0xC0000409) | 17 | 7 (0xC0000374) |
| the 1e8-ray job after that warm-up (still compiles 2 kernels) | 10 | 3 | 2 (0xC0000409, 0xC0000005) | 8 | 5 (0xC0000374) |
| warm cache, one job value changed (position, orientation, frequency, rays; and the same job) | 5 | 2 | 1 (0xC0000005) | 4 | 2 (0xC0000374) |
| GPU (`cuda_ad_mono_polarized`), empty cache | 4 | 4 | 0 | 4 | 0 |

Kernel reuse (warm cache of the job above, one value changed at a time): the same job compiled 0 new kernel files;
another transmitter position, another frequency (3.5 GHz) and another ray count (2e8) each compiled **2 new kernels**;
the changed sector orientation crashed during compilation before writing any (not determined).

Faulting modules (WER, matched by process id, 10 of 10): every 0xC0000409 is `ucrtbase.dll` at offset `0xa527e`
(`abort`), and all 33 instrumented 0xC0000409 attempts printed `JIT session error: Failed to materialize symbols: {
(main, { __ymm@…, __real@… }) }` first; every 0xC0000374 is `ntdll.dll` at offset `0x112fc5` (the heap manager
reporting corruption). The 105 python crash events of 2026-11-26/27 have the same signatures (52 × ntdll 0xC0000374
at `0x112fc5`, 38 × ucrtbase 0xC0000409 at `0xa527e`) plus 15 × `LLVM-C.dll` 18.1.8 0xC0000005 at `0xa40614`: three
fixed code locations.

Where the failures happen:

- **During compilation** (Python frames from `faulthandler`): `sionna/rt/utils/meshes.py:160`
  (`remove_mesh_duplicate_vertices`, scene loading) for 32 of the 33 aborts and 4 of the 5 access violations;
  `sionna/rt/radio_map_solvers/radio_map_solver.py:522` (the trace) and `mitsuba/python/util.py:227` (a scene
  parameter update) for the rest, including the **two heap-corruption crashes detected mid-run**.
- **At exit** (24 instrumented exit crashes, normal and explicit-teardown exits alike): the worker had written its
  result, `main` had returned, every Python `atexit` callback had begun and ended (Matplotlib, PIL, logging, importlib
  and four nanobind callbacks registered by Dr.Jit/Mitsuba), and the module-teardown sentinel had fired; then the
  process ended with 0xC0000374. `faulthandler` printed nothing for these 24, while it printed a traceback for both
  mid-run heap-corruption crashes, consistent with the crash happening after faulthandler had been shut down, late in
  interpreter finalisation or in the native process exit. The production worker's three exit crashes came after its
  `job_done` line (result staged), and `run_isolated` discarded them as designed.

Outputs (first series): CPU traces are not bit-reproducible between processes (25 kept outputs, no two bit-identical; 17 of them,
including all 4 outputs of processes that later crashed at exit, agree within a median 0.0005 dB; the others form small
clusters about 0.1 dB median away; total path gain within 0.0008 dB), as the Phase 4 re-trace check found. The outputs
of crashed processes were indistinguishable from clean ones, but without a bit-exact reference that cannot prove them
correct.

**Root cause (what the evidence establishes).** The exit crash is not a fault of the exit path. It is the **delayed
detection of heap corruption caused while LLVM's ORCv2 JIT compiles Dr.Jit kernels in that process** on Windows
(Dr.Jit 1.5.0, LLVM 18.1.8, CPU variant):

1. It depends on compilation, not on tracing or exiting: 0 of 21 CPU workers that compiled nothing crashed (with the
   35 of 35 of `docs/benchmarks.md` §5); 36 of the 66 CPU workers that compiled kernels and finished with a normal
   Python exit crashed at exit (55 %), and 48 of 121 compiling attempts failed during compilation (40 %).
2. The same compilation phase produces three failure signatures, each at one fixed code location: the ORC
   materialisation error for COFF constant-pool symbols (`__ymm@…`, `__real@…`) followed by `abort` (0xC0000409), an
   access violation inside `LLVM-C.dll` (0xC0000005), and heap corruption (0xC0000374) that ntdll reports when the
   damaged block is next touched: usually while the interpreter frees memory at shutdown, twice during the run itself.
   Upstream LLVM reports describe the COFF constant-pool materialisation failure in ORC's RuntimeDyld layer (for
   example https://lists.llvm.org/pipermail/llvm-dev/2021-January/147648.html on `__real@` constants, and the COFF
   constant-pool workaround in `RTDyldObjectLinkingLayer`,
   https://llvm.org/doxygen/RTDyldObjectLinkingLayer_8cpp_source.html); none of them names a fix for LLVM 18.
3. Nothing in the exit path removes it: explicitly releasing Dr.Jit's state before returning left the rate unchanged
   (7 of 13 vs 8 of 14 without); skipping interpreter finalisation (`os._exit`) made 7 of 7 exit 0, which shows only
   that the heap check at teardown was skipped.
4. GPU (CUDA variant): 0 of 4 here, none in Phase 6.
5. Why Phase 6 lost so much time: the kernel cache protects only an identical re-run. A new transmitter position,
   frequency or ray count compiles two new kernels (and the sector orientation probably too), so every new trace of a
   job compiles and carries the risk; the retry of a trace that crashed at exit finds its kernels cached (warm workers:
   21 of 21 clean), which is why the lost time is about one extra trace for roughly every second new trace.

Not established: which code damages the heap (LLVM's RuntimeDyld/COFF path or Dr.Jit's ORC memory manager). That
needs a native debugger and symbols: none is installed (no `cdb`, WinDbg or ProcDump), and the LLVM release DLL has
no PDB. The known Dr.Jit exit crash with LLVM 19+ (https://github.com/mitsuba-renderer/drjit/issues/356,
https://github.com/llvm/llvm-project/issues/156052: an rpmalloc TLS clean-up inside a DLL, fixed upstream by commit
`e5fe825` in December 2025) is a different signature (0xC0000005 at exit, with LLVM 19.1.7/20.1.7); its recommended
workaround, LLVM 18 or earlier, is what the project already uses. No `rpmalloc` string was found in the installed
`LLVM-C.dll` 18.1.8 (not conclusive).

**Proposals, ranked by risk (none implemented; the acceptance rule stays: results only from exit code 0).**

1. **No engine change (lowest risk): keep the rule and the current handling; record the cause.** Add this root cause
   to `docs/architecture.md` §3 and `docs/benchmarks.md` §5 and correct the belief that a warm kernel cache makes
   later traces safe (it does so only for identical jobs). Expect about one extra trace for every second new trace on
   the CPU in time estimates. One-job workers for long traces (`workspace_runs.batch_size`) already bound the loss to
   one trace.
2. **Engine change, moderate risk: compile once per configuration.** If the values that are baked into the two kernels
   (transmitter position, frequency, probably orientation; the ray count stays a profile constant) were passed to the
   solver as opaque Dr.Jit values (`dr.make_opaque`) in `bns.propagation.sionna_engine`, every later trace of the same
   profile would load its kernels from the cache and compile nothing, the condition under which 21 of 21 workers here
   (35 of 35 in Phase 0) exited cleanly. Needs, test-first: which Sionna RT inputs can be made opaque without changing
   the solver; a comparison of literal against opaque traces within the CPU run-to-run spread (engine tests, a re-trace
   check like `phase4_retrace_check.py`); a kernel-file count showing no compilation for a new position. Caution: the
   engine fingerprint in the cache key (`bns.propagation.engine_settings.engine_fingerprint`: package versions,
   variant, wedge-table slots) does not see a code change in `sionna_engine`, so unless equivalence is shown the
   change must also add a marker to the fingerprint, or old and new maps would share cache keys.
3. **Environment change, higher effort: another LLVM.** LLVM 15 (Dr.Jit then uses MCJIT instead of ORCv2;
   `docs/architecture.md` §3) or a newer LLVM release with the upstream fixes; a download, a new engine environment and
   repeated Phase 0 checks (E1–E5) and convergence evidence before research use. The LLVM version is **not** part of
   the engine fingerprint (only the library path is recorded in each cache entry's runtime information), so it would
   have to be added to the cache key first, or maps traced with two LLVM versions would be mixed.
4. **Not recommended: an orderly Dr.Jit shutdown before exit** (garbage collection, `dr.sync_thread`,
   `dr.flush_malloc_cache`, `dr.flush_kernel_cache`): measured, no effect on the exit-crash rate.
5. **Rejected: a documented exit path after verified results** (`os._exit(0)` once the result is written and
   checked). It turns crashes into exit code 0 by skipping the heap check, while the same compilation corrupted the
   heap badly enough to be detected mid-run twice and to abort 40 % of attempts. Exit code 0 would no longer mean "no
   corruption detected", and since CPU traces are not bit-reproducible, no check of the result could show that a
   corrupted process produced a correct map. That is accepting results from crashed workers to save time.
6. The GPU backend did not crash, but it is a custom experiment (not the research baseline) and the laptop has no
   NVIDIA GPU: no remedy for the baseline.

A side observation: a worker started from a process with error mode 0 runs Windows Error Reporting (`WerFault`) on
every crash; in the WER series each crashed attempt took visibly longer (seconds, observed under load, not measured
as a cost). Studio workers inherit the mode of the server's console.

**Decision needed.** Owner: whether to pursue proposal 2 (an engine change, test-first, with the comparison evidence
above) and/or 3 (an LLVM version test, which needs a download); otherwise proposal 1 only. No supervisor approval is
requested; an engine or environment change that changes results leaves the scoped validation evidence behind
(`docs/validation.md` §11) and needs the Phase 0 checks again, which the classification already enforces.

---

## Files and commands

- Written: `docs/web-studio/phase7-research-decisions.md` (this record); `backend/tools/fieldwork_regenerate.py` (new);
  `outputs/datasets/tahrir_bab_al_sharqi_study/fieldwork-regenerated-20261129/` (new folder, item 3). Nothing
  committed.
- Item 1: read-only SHA-256 and record lookups on `data/cache/datasets/gba/` and `data/raw/heights/gba/`; a scan of
  the tracked files; the GBA paper and dataset card read on the web (URLs above).
- Item 2: `bns.analysis.classification.classify` and `from_manifest` on the six study-district quality reports and the
  34 recorded manifests (scratch script).
- Item 3: the command in item 3 (and `scripts/fieldwork_package.py --help`).
- Item 4: the scratch harness (production worker through `run_isolated`, instrumented worker, pre-warm and
  kernel-reuse series; 148 worker processes), `Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000}` for
  python, `GetErrorMode`.
