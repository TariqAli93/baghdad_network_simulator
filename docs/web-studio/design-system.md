# Local Web Studio — design system

Mode: an engineering workspace for long sessions (map-first, dense, precise). The visual language is quiet:
neutral surfaces, one interactive accent, colour reserved for data (scenario colours, result ramps) and for
scientific state (classification, stale results). Arabic (right-to-left) is the default; English is complete.

## Tokens (one source)

`frontend/src/styles/tokens.ts` defines every colour for the light and dark themes, plus fonts, radii and panel
sizes. Colours become Vuetify theme colours (`--v-theme-<name>`, RGB triplets switched by the theme); Tailwind's
`@theme inline` block in `main.css` maps its semantic utilities onto those same variables
(`tw:bg-surface`, `tw:text-ink-2`, `tw:border-line`, `tw:text-accent`, `tw:text-class-custom` …). One theme
switch recolours Vuetify components, Tailwind layouts, map paint properties and chart themes together.

| Group | Tokens |
|---|---|
| Surfaces | background, surface, surface-variant (panel heads, table heads), surface-sunken (wells, logs) |
| Text | ink, ink-2, ink-3 (units, captions) |
| Lines | border, border-strong |
| Interaction | primary (indigo: selection, focus, primary actions), focus |
| Semantics | success, warning, error, info, stale |
| Classification | class-preliminary, class-custom, class-sensitivity, class-baseline, class-validated |
| Map | map-background, map-building, map-building-line, map-area |

Scenario colours are not tokens: they come from the backend (`bns.reporting.plotstyle.SCENARIO_COLORS` through
`GET /api/v1/presentation`), so a scenario has one colour in every chart, map and report of the project. The
same endpoint supplies the result colour ramps (256 samples of the project's sequential and diverging maps) and
the height-category colours.

Type: IBM Plex Sans + IBM Plex Sans Arabic (one family across both scripts), IBM Plex Mono for identifiers,
coordinates and logs only; 13 px base, tabular digits for every quantity. Radii 4 px (controls) and 6 px
(panels). Depth by borders, not shadows (menus and dialogs only).

## Vuetify + Tailwind CSS v4

| Rule | How |
|---|---|
| Responsibilities | Vuetify: interactive components (buttons, fields, selects, menus, dialogs, tabs, tooltips, switches, sliders, snackbars) with their accessibility. Tailwind: application shell, workspace layouts, panels, overlays, typography of studio-drawn elements |
| No Preflight | `main.css` imports only `tailwindcss/theme.css` and `tailwindcss/utilities.css`; Vuetify's reset is the only reset |
| No class collisions | Tailwind utilities carry the prefix `tw:` (`tw:flex tw:gap-2`); Vuetify utility classes are not used in studio templates |
| Cascade layers | `vuetify-core, studio-base, vendor, vuetify-components, vuetify-overrides, vuetify-utilities, theme, utilities, vuetify-final` — declared inline in `index.html` **before any stylesheet** (production chunks load Vuetify's CSS first; a later declaration cannot reorder layers Vuetify already created) and repeated at the top of `main.css` |
| studio-base | normalises native elements the studio draws itself (plain `<button>`), selection colour and scrollbars, below Vuetify's component layer so it never touches a Vuetify component |
| vendor | third-party stylesheets (MapLibre) are imported into this layer; an unlayered library rule would beat every layered utility (it did: MapLibre's `position: relative` collapsed the map to 0 px) |
| Vuetify customisation | theme colours (tokens.ts), component defaults (`plugins/vuetify.ts`: compact density, outlined fields, flat buttons, no ripple) and Vuetify's Sass settings (`styles/vuetify-settings.scss`: 13 px field text, 48 px control height before density, compiled by `vite-plugin-vuetify`). No `!important`, no selectors on Vuetify's internal markup |
| Icons | Lucide only: Vuetify's internal aliases (`$close`, `$dropdown`, `$sortAsc` …) map to Lucide components (`plugins/icons.ts`); templates import Lucide components directly |
| Assets | fonts from `@fontsource` (Latin and Arabic subsets), icons and styles bundled; no CDN, no runtime network access |

## Layout

Shell: navigation rail (56 px, the seven screens in workflow order, Alt+1–7), top bar (44 px: screen title, the
screen's context toolbar teleported into `#screen-toolbar`, global job status, command palette, language, theme),
status bar (24 px: server, engine, screen facts in `#status-slot`, prototype marker).

Workspace screens use `WorkspaceLayout`: start panel, central viewport, end panel (inspector) and bottom drawer;
splitters drag with the pointer or move with the arrow keys (Shift = larger steps, Enter collapses), double-click
collapses; sizes persist per screen. "Start" and "end" follow the reading direction: in Arabic the network panel
is on the right and the inspector on the left. Toolbars use `ToolbarSelect` (28 px menu button) instead of
full-height fields.

## Right-to-left

- Logical properties only (`tw:ps-*`, `tw:me-*`, `tw:start-*`, `tw:border-e`); no physical left/right in studio code.
- Quantities (`Qty`), identifiers, coordinates and file names are wrapped in `<bdi dir="ltr">`; digits stay Latin.
- Maps and chart axes are never mirrored. Map controls sit on the reading direction's end side, the legend on the
  start side; MapLibre's own scale and attribution are re-placed when the language changes.

## Data display

- Results come from the run's recorded artifacts; the browser only colours them (Web Worker) and arranges them.
  Every result shows its run and its scientific classification (`ClassificationBadge`, from the backend).
- Result legends name the layer, the unit, the range, the "no path" colour, transparent indoor cells, and say when
  values are clamped. Edited-but-not-simulated designs are marked stale ("results of the saved experiment").
- Charts (`Chart.vue`, ECharts with the SVG renderer) export SVG and 4× PNG.

## States, keyboard, accessibility

Loading, empty and error states say what is missing and why. Shortcuts never fire while typing and never take
browser keys (`?` lists them). Focus is always visible (2 px accent outline). Text contrast follows the token
pairs (ink on surface ≥ 4.5:1 in both themes).

## Production details learned in Phase 1

- Cascade-layer order must be declared before the first stylesheet (see above).
- `.mjs` must be served as JavaScript: the backend registers the MIME type (Windows often lacks it), otherwise
  MapLibre's module worker is refused.
- MapLibre loads result images from `blob:` URLs with `fetch`; the content security policy allows `blob:` in
  `connect-src` (and `img-src`, `worker-src`) and nothing else beyond the studio's own origin.
