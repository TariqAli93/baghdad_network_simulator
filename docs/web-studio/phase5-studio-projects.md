# Local Web Studio — Phase 5: Studio and Projects (A6 band check, A13 templates)

Record of the Studio and Projects engineer, 2026-11-29, based on `fd88bce`. The integration of the Planning and Data
panels follows the lead's integration notes (a later section).

## A6: the WRC-27 band check in the live validation

- Core: `bns.app.design_actions.spectrum_warnings(root, carriers)`, test-first. It checks only candidate 6G carriers
  (`is_candidate_6g`: the preset prefix `c6g`, so a customised candidate carrier is checked too; no other carrier is
  ever checked) with `bns.app.spectrum.wrc27_check` (`configs/spectrum.yaml`, `ITU-RES256`). A channel (centre ±
  bandwidth/2) not wholly inside one band under study for IMT in Region 1 gives `carrier_outside_wrc27` with the
  channel, the nearest band, the region and the source.
- Backend: `services/design.spectrum_issues` maps them into validation **warnings** (field `carriers`, the carrier, values
  in MHz: the band edges are whole MHz). Never an error: `valid`, Save and Simulate are unaffected (tested: the moved
  configuration validates and saves).
- Studio: the warning appears beside the carrier (Carriers tab) and in the inspector's checks, worded in Arabic and
  English (`studio.issues.carrier_outside_wrc27`).
- The two candidate presets (8 GHz and 15 GHz, 400 MHz) lie inside their bands; 8.45 GHz / 200 MHz (8350–8550 MHz)
  is outside 7750–8400 MHz and is warned.

## A13: templates

- Core: `design_actions.sensitivity_templates(root)` lists the sensitivity cases the core records values for: the rain
  cases of `configs/atmosphere.yaml` (`bns.propagation.atmosphere.load_conditions`), each with its label, approval state
  (18.6 mm/h approved as a sensitivity case only; 4.1 and 55.1 mm/h not approved) and source.
  `design_actions.sensitivity_experiment` changes exactly that one value and records `origin.template`. Any other
  parameter is refused.
- Not offered, and why:
  - **Threshold, target and load:** no recorded case values. The 50 % load exists only as prose in
    `configs/radio_system.yaml` and `configs/approvals.yaml`, and as a constant of `scripts/run_sensitivity.py`.
  - **Height-model variants** (`synthetic_urban_low` and `_high`): these are datasets. They are chosen in the Studio's
    dataset section, and bns classifies them by their dataset, not as a Sensitivity Analysis. Whether they should count
    as a sensitivity case is the core owner's decision.
- Templates start from the research baseline's profile (standard, CPU), so bns classifies them:
  - the research-baseline template: Research Baseline;
  - each rain template: Sensitivity Analysis, with the single deviation `rain_rate_mm_h = <value>` (`ws.classify`).
  A plain "New experiment" keeps the preview profile (a custom experiment), as before.
- Backend:
  - `GET /api/v1/experiments/templates?area` lists every template with its bns classification.
  - `POST /api/v1/experiments` accepts `template` (`research_baseline` or a sensitivity id). It refuses a template
    together with `duplicate_of` (422) and answers 404 for an unknown template. Creation is exclusive (`save_new`).
- Studio: the experiment menu has **New ▸ From template**: the research baseline, each rain case with its approval state
  and the label bns gives it, and "Duplicate as candidate 6G" (moved into this submenu). The name dialog proposes the
  template's name and shows its classification and source.

## Tests (2026-11-29)

- Core: `tests/unit/test_design_actions.py` (+3: only candidate 6G carriers outside the bands are warned; the templates
  are the recorded rain cases; a template changes one value and is a Sensitivity Analysis).
- Backend: `backend/tests/test_phase5_studio_templates.py` (4: the issue mapping; a warning that never blocks, through
  validation and Save; the templates with their bns classification; creation from a template, one value changed).
- Frontend unit: `tests/unit/studio-templates.spec.ts` (2: the warning worded in both languages with band, nearest band
  and source; template titles and names).
- Playwright on an own server (port 8657, temporary `BNS_STUDIO_DATA` and `BNS_EXPERIMENTS_DIR` under a `p5-e2e`
  scratch folder, `BNS_STUDIO_AUTO_IMPORT=0`): `phase5-studio-templates.spec.ts` (2) and the Phase 4 Studio and Projects
  specs (9) passed. `phase4-studio-parity` now opens New ▸ From template for the candidate-6G duplicate.

## Integration, first part: station import in the Studio (A4)

- The Data engineer's `features/data/StationImportPanel.vue` is mounted in `StationImportDialog.vue`. It opens from
  "Import stations from a file…" in the Network tab (Stations section).
- The dialog snapshots the working design when it opens and passes it as `config`. The panel's preview places every
  row with the core (`ws.place`) after that design's stations, and lists refused rows with the core's codes.
- "Add" goes through `importedStations` (`actions.ts`), which appends the accepted stations as ONE undoable edit. It
  refuses, and says so, when:
  - the design changed since the preview (the m7 rule: the core's ids and placements belong to the snapshot);
  - nothing was accepted;
  - a station id is already taken.
- The result is stated after the import: the number of stations and their ids, as one undoable edit.
- Tests:
  - unit, `studio-actions.spec.ts`: append, and each of the three refusals;
  - Playwright, `phase5-studio-station-import.spec.ts`: two rule roofs of the demonstration dataset and one point
    outside the area; the preview shows "2 placed, 1 refused" with reason `outside`; Add makes no change until
    clicked; one Ctrl+Z removes both stations. Run on an own server (port 8659, temporary folders, auto import off),
    with the other Studio specs: 8 passed.

## Integration, second part: distribution (U5) and the line-of-sight profile (A11) in the Studio

- **Distribute stations.** The Planning screen's `DistributePanel.vue` is mounted in the Network tab ("Distribute
  stations…"), with the working design and the shown carrier.
  - Its preview points are drawn as a separate map layer (`overlay.ts`), not as stations, on the map instance the
    map component exposes; `features/map` is unchanged. Proposed stations are filled, lattice points without a free
    roof hollow, candidate roofs small rings.
  - A legend chip labels the layer "Distribution preview (not stations)" with its counts.
  - "Add" goes through `applyStations`: one `studio.edit`, refused unless the design is still the one the suggestion
    was computed for (m7). Add or close clears the preview.
- **Line-of-sight profile.** `LosProfile.vue` opens from the station inspector ("Line-of-sight profile…"). The next
  map click picks the point; the station stays selected, and Esc cancels.
  - The profile shows in a "Profile" tab of the results drawer, with the shown carrier's frequency and the design's
    receiver height.
  - The tab states that the ground is flat and the heights are the current ones; on a synthetic dataset it adds that
    synthetic heights are model draws.
- **Tests:**
  - unit, `studio-planning-tools.spec.ts`: one edit and one undo; a stale design is refused and nothing changes;
  - Playwright, `phase5-studio-planning-tools.spec.ts`: distribute for the 28 GHz carrier on the demonstration
    design; a labelled preview with no station added; Add; one undo; the profile from S1 to a clicked point with the
    chart and the clearance verdict.
  - On an own server (port 8661, temporary folders, auto import off), 14 Studio and Projects specs passed together.
  - The station-import spec now waits for the demonstration's stations before counting them (it failed when run
    after the Projects spec).

## Review fix: the height of an antenna above open ground

Finding: a hypothetical station's antenna height had no upper bound. Design validation only checked > 0, so 1e300 was
accepted.

Where a bound could come from:
- The radio system defines no range for an antenna above open ground. `configs/radio_system.yaml` and the override
  ranges of `bns.simulation.experiment` bound only the mast above a roof (`antenna_height_above_roof_m`, 0-30 m, the
  `_range` check of a rooftop station) and the receiver height. No number was invented for it.
- The remaining recorded source is the scene's vertical extent: its tallest building, as heights above the flat
  ground. `bns.app.design_actions.hypothetical_height_limit(ctx)` returns it; it is the scene's `height_min_max_m[1]`,
  60 m for the study district's variants. A scene without buildings has no extent, so nothing is bounded there.

What is refused:
- A non-finite height is refused as `value_invalid` (as before), and zero or below as `value_range`.
- A height above the scene's extent is refused with `hypothetical_height_range` for a station, at
  `stations[i].antenna_height_m`, and with `template_hypothetical_height_range` for the new-station template, at
  `template.hypothetical_height_m`. Both carry `values: {height_m, max_m}`. The extent itself is accepted.
- These issues are part of the 422 `invalid_configuration` answer on save, and of the live validation.
- Placement on open ground with such a template answers the same structured 422 (`template_hypothetical_height_range`),
  and nothing is placed.
- The Studio words both codes in Arabic and English (`studio.issues.*`).

Tests:
- `tests/unit/test_design_actions.py`: the limit is the tallest building, and None without buildings.
- `backend/tests/test_phase5_studio_templates.py`:
  - 1e300 is refused, with the field and values;
  - the extent itself passes;
  - save answers 422;
  - infinity is refused as `value_invalid`;
  - the template is bounded;
  - open-ground placement is refused. Removing the placement check makes this test fail.
- `frontend/tests/unit/studio-templates.spec.ts`: both texts, in both languages.
