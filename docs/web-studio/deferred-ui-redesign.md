# Deferred UI/UX redesign (Phase 7) — requirements

Decision of 2026-11-28 ("Execution Decision — Proceed to Phase 2"): the Phase 1 interface is accepted as a
functional prototype only; its visual design is **not** the production direction. The complete redesign is
Phase 7 and needs explicit visual approval before Phase 8 (final QA and release). Until then the interface must
stay functional, readable and accessible; usability problems that affect workflows or the scientific reading of
results are fixed when found.

## 1. The Phase 1.1 brief ("Modern Engineering Workspace")

The decision asks for "the complete Phase 1.1 — Modern Engineering Workspace redesign brief" to be preserved here.
**Its text is not in the repository and was not provided in the working session that implemented Phase 2**
(searched: repository, Desktop, Documents, Downloads, the session transcript). It must be pasted into this section
verbatim; nothing here reconstructs or paraphrases it. Until then, sections 2–4 hold every UI requirement that is on
record.

> *(paste the Phase 1.1 brief here, unchanged)*

## 2. Requirements on record (migration brief of 2026-11-28 and specification v2.1 §8.1)

**Direction.** A professional RF Network Planning Studio (references for interaction and information
architecture, not to copy: Forsk Atoll, QGIS, ArcGIS Pro, COMSOL): map-first, desktop-first, compact, technically
precise, fast, predictable, easy to learn, suitable for long engineering sessions. Every visible element has a
purpose.

**Prohibited.** Generic SaaS dashboards; marketing layouts; decorative hero sections; excessive cards; oversized
headings; excessive whitespace in dense workspaces; unnecessary badges; redundant labels; random gradients;
glassmorphism that reduces readability; decorative animation; default-looking Vuetify templates; controls without
a clear function; AI-generated dashboard aesthetics; fake scientific visualisations.

**Shell.** Persistent compact navigation; project context; current workflow stage (done / current / stale / not
started, stale computed from input fingerprints); global job status; context-aware toolbar; resizable panels;
collapsible inspectors; bottom results drawer; command palette; context menus; keyboard shortcuts;
multi-selection; bulk editing; persistent workspace preferences. The map gets the largest usable area. Minimum
1366×768; larger displays, browser zoom and constrained windows tested.

**Simulation workspace.** Top toolbar (experiment, simulation controls, view controls, job status); navigation
rail; network panel (stations, carriers, layer hierarchy); central 2D/3D map; inspector (station, building,
carrier, grid cell); bottom panel (metrics, charts, logs, results); independently resizable and collapsible
panels; map position, zoom, selection and tools kept across unrelated data updates.

**Design system.** Vuetify for accessible interactive components, Tailwind for shell, layouts, panels, overlays and
typography; Preflight disabled; documented conflict strategy; no global `!important`; no selectors on Vuetify
internals; customisation through central theme and component defaults; one token system synchronised between
Vuetify and Tailwind (surfaces, text, semantic statuses, borders, accents, spacing, typography, density, focus,
radii, elevation, panel sizes); Lucide everywhere; fonts, icons and styles local (no CDN).

**Language and accessibility.** Arabic RTL default, English LTR; light and dark; keyboard navigation; accessible
contrast; visible focus; technical numbers and units displayed consistently (LTR runs where needed); geographic
coordinates, map orientation and chart axes never mirrored.

**Maps (spec v2.1 §8.1).** Real data only; legends with units and scale; NoData and outdoor mask shown; a common
colour range when comparing; per-cell inspection; an approximate map never shown as ray-traced. Loading, empty and
error states that help; real progress, never a fake counter; autosave and conflict explanations; cancel or resume
from any screen; flows tested end to end (area → scene → stations → run → compare → report) with keyboard, engine
failure, lost local connection, bad import and browser refresh during a run.

**Coverage.** All seven screens, every implemented feature, Arabic RTL and English LTR, light and dark, maps,
charts, inspectors, tables, dialogs and every interaction state (hover, focus, active, disabled, loading, error,
empty, stale, selected).

## 3. Visual and usability issues identified so far (all mandatory for Phase 7)

From the Phase 1 build, the screenshots in `prototype/` and the independent review (`phase1-prototype.md`):

1. Result colour ramp: low values (light blue) almost vanish on the light map, and high values (dark navy) merge
   into the dark-theme map; a display-only "run range" option exists as a stop-gap. Needs a map/raster palette
   designed for both themes (keeping one colour per scenario and the project's sequential/diverging semantics).
2. No basemap: only footprints, boxes and results; streets, water and labels are missing for orientation (offline
   PMTiles arrive in Phase 2, the cartographic style in Phase 7).
3. Toolbar density at 1366×768: experiment, tools, carriers 1–5, layer, view and run share one row; needs a
   structured toolbar (grouping, overflow, priorities).
4. Vuetify outlined fields with floating labels and large switches look heavy in dense inspectors; a compact
   engineering field style (label above, unit suffix, inline validation) is needed across all forms.
5. Station markers and labels are partly covered by sector wedges; marker, label and wedge styling for many
   stations (collision, selection, disabled, hypothetical) is unresolved.
6. The map legend covers results at smaller sizes; legend placement, collapse and size rules are needed.
7. Screens built by different engineers use different table, tab and section styles (Analysis `sheet.css`,
   Projects tables, Studio metrics table, `ScreenTabs` vs Vuetify tabs); one table, tab and section system.
8. Network panel lists are sparse with one or few stations and lack grouping, filtering and multi-selection.
9. The printable report preview uses the legacy report's own styling inside the studio.
10. Chart styling is only partly themed (ECharts defaults remain for tooltips, legends, axes).
11. Status bar and top bar repeat information (run id, engine) and the prototype marker; information hierarchy.
12. Study-area drawing needs a pointer; a keyboard and numeric entry alternative is required.
13. Classification badges are matched from recorded text; their visual language must follow exact codes (Phase 2
    contract) and stay readable in both themes.
14. Arabic typography (weights, line height, mixed Arabic/Latin runs in tables) has not been reviewed as a whole.
15. Empty, loading and error states are functional but plain and inconsistent between screens.
16. Contrast was raised token by token (every text token ≥ 4.5:1); a holistic colour review of both themes is due.

## 4. Rules for the interim (Phases 2–6)

Keep components modular and reusable; business logic out of components (composables, stores, the backend);
design tokens only in `frontend/src/styles/tokens.ts` and `main.css`; API contracts independent of visual
components; no hard-coded layout assumptions (sizes from tokens, panels resizable); continue with Vuetify and
Tailwind; do not add technical debt because the redesign is postponed. New screens and panels reuse
`WorkspaceLayout`, `ToolbarSelect`, `Qty`, `ClassificationBadge`, `Chart` and the shared states so Phase 7 can
restyle them in one place.
