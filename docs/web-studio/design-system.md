# Local Web Studio — design system "Atlas"

Approved at visual approval gate A on 2026-11-29 (Direction B, `phase7-prototypes.md`; decisions and the gate A review
in `phase7-direction-b.md`). This document is the production system the seven screens are rebuilt on at gate B. The
reference until the Studio is rebuilt stays the prototype at `/prototype/b` (`/prototype/b/system`: its specimen page).

**The person:** a student engineer (and the supervisor reviewing) working through a radio-planning study for hours, in
Arabic, on a 1366–1920 px laptop screen. **The task:** place stations on a real city, choose carriers, simulate, read
scientific results honestly. **The feel:** an annotated city atlas — a printed map in limestone and ink; the thematic
layers carry the colour, the margins carry the notes.

- Map-first: the map runs edge to edge in the content layer; panels are floating **sheets** 12 px off its edges that fold
  into **pills**. Content screens that are not map-first (Projects, Reports, Roadmap) lay sheets on the limestone ground
  (**Folio**), never a grid of cards.
- Ink on limestone: the interface has no hue of its own. Primary actions, selection, focus and the current item are the
  ink (near-black in light, near-white in dark), so the backend's scenario colours and result ramps are the only strong
  colour on screen. Semantic colours (success, warning/stale, error, info) and the five classification colours mean
  one thing each.
- Two soft elevation levels, never glass or blur; no gradients except a legend's ramp; no decoration.
- Arabic right-to-left by default, English left-to-right; every quantity is a left-to-right run with tabular figures;
  map orientation, coordinates and chart axes are never mirrored.

## 1. Tokens (`frontend/src/styles/tokens.ts`, one source)

`tokens.ts` holds the two palettes, Vuetify's theme variables, fonts, the type scale, spacing, radii, the two elevation
levels and the sheet and panel sizes, plus `CONTRAST`: every colour pair the interface draws, by kind.
`tests/unit/design-tokens.spec.ts` computes each pair's WCAG 2 ratio from the token values in both themes and fails
below 4.5:1 (text) or 3:1 (field outlines, focus rings, map marks); it also checks that `main.css` and
`vuetify-settings.scss` carry the tokens' fonts, radii, elevations and the measured field-outline opacity.

Colours become Vuetify theme colours (`--v-theme-<name>`, comma RGB triplets switched by the theme). Tailwind's
`@theme inline` block in `main.css` maps its utilities onto the same variables, so one theme switch recolours Vuetify
components, Tailwind layouts, map paint properties and chart themes together.

| Group | Tokens (Tailwind utility) | Used for |
|---|---|---|
| Ground | `background` (`tw:bg-bg`), `map-background` (`tw:bg-map`) | the shell's frame and a Folio's ground; the map's ground and the content layer under a map |
| Surfaces | `surface` (level 1, `tw:bg-surface`), `surface-bright` (level 2, `tw:bg-surface-bright`), `surface-variant` (heads, wells), `surface-sunken` (inputs, tracks, segmented controls), `selected-bg` (`tw:bg-selected`) | sheets; menus, dialogs, the selection card; section and table heads; fields; selected rows and toggled tools |
| Text | `ink`, `ink-2`, `ink-3` (`tw:text-ink…`) | primary text; labels and secondary text; units, captions, metadata |
| Lines | `border` (`tw:border-line`), `border-strong` (`tw:border-line-strong`), `field-border` (`tw:border-field`) | hairlines; table heads and disabled boundaries; the 3:1 boundary of a studio-drawn field, track or switch |
| Action | `primary` = ink (`tw:bg-accent`), `on-primary` (`tw:text-on-accent`), `focus` = ink | primary buttons, toggled tools, the current screen or step; keyboard focus |
| Semantics | `success` (`tw:text-ok`), `warning` (`tw:text-warn`), `error` (`tw:text-bad`), `info` (`tw:text-note`), `stale` (`tw:text-stale`) | done; caution and "not current"; refusals and failures; a running job, informative notes; a stale result |
| Classification | `class-preliminary`, `class-custom`, `class-sensitivity`, `class-baseline`, `class-validated` | the result's scientific classification (§4, ClassificationBadge) |
| Map | `map-building`, `map-building-line`, `map-area`, `map-building-plate`, `map-building-plate-line`, `map-halo` | footprints; the receiver and clip boxes; buildings while a result is shown (the plate); the halo around marks and labels |

Scenario colours and result ramps are **not** tokens: they come from the backend (`bns.reporting.plotstyle` through
`GET /api/v1/presentation`), so a scenario has one colour in every chart, map and report. The ramp is unchanged at gate
B (the owner did not decide the ramp change proposed in `phase7-direction-b.md` §4.4).

### 1.1 Measured text contrast (WCAG 2; computed from the tokens, guarded by the unit test)

Light:

| text token | value | surface | surface-bright | surface-variant | surface-sunken | selected-bg | background | map-background |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| ink | `#1a1e23` | 16.75 | 16.75 | 15.36 | 14.69 | 14.02 | 13.55 | 13.31 |
| ink-2 | `#4a515b` | 8.02 | 8.02 | 7.35 | 7.03 | 6.71 | 6.49 | 6.37 |
| ink-3 | `#5f6670` | 5.80 | 5.80 | 5.32 | 5.09 | 4.86 | 4.69 | 4.61 |
| success | `#1b6a42` | 6.59 | 6.59 | 6.04 | 5.78 | 5.52 | 5.33 | — |
| warning / stale | `#875200` | 6.49 | 6.49 | 5.95 | 5.69 | 5.43 | 5.25 | — |
| error | `#b3302c` | 6.22 | 6.22 | 5.71 | 5.45 | 5.21 | 5.03 | — |
| info | `#275e9c` | 6.63 | 6.63 | 6.08 | 5.81 | 5.55 | 5.37 | — |
| class-preliminary | `#5c636d` | 6.07 | 6.07 | 5.57 | 5.32 | 5.08 | 4.91 | — |
| class-custom | `#6a42b6` | 6.85 | 6.85 | 6.28 | 6.00 | 5.73 | 5.54 | — |
| class-sensitivity | `#9a3466` | 6.87 | 6.87 | 6.30 | 6.02 | 5.75 | 5.56 | — |
| class-baseline | `#0b6a70` | 6.34 | 6.34 | 5.82 | 5.56 | 5.31 | 5.13 | — |
| class-validated | `#1b6a42` | 6.59 | 6.59 | 6.04 | 5.78 | 5.52 | 5.33 | — |

Dark:

| text token | value | surface | surface-bright | surface-variant | surface-sunken | selected-bg | background | map-background |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| ink | `#e6e9ee` | 14.36 | 13.16 | 13.47 | 15.18 | 11.55 | 15.56 | 15.18 |
| ink-2 | `#adb5c0` | 8.44 | 7.74 | 7.92 | 8.92 | 6.79 | 9.15 | 8.92 |
| ink-3 | `#8e97a3` | 5.91 | 5.42 | 5.55 | 6.25 | 4.76 | 6.41 | 6.25 |
| success | `#5cc08d` | 7.81 | 7.15 | 7.32 | 8.25 | 6.28 | 8.46 | — |
| warning / stale | `#dfa448` | 7.94 | 7.27 | 7.45 | 8.39 | 6.39 | 8.60 | — |
| error | `#ef7a72` | 6.41 | 5.87 | 6.01 | 6.77 | 5.15 | 6.94 | — |
| info | `#7db0ef` | 7.76 | 7.11 | 7.28 | 8.20 | 6.24 | 8.41 | — |
| class-preliminary | `#a0a8b3` | 7.28 | 6.67 | 6.83 | 7.69 | 5.85 | 7.89 | — |
| class-custom | `#b597f4` | 7.24 | 6.63 | 6.79 | 7.65 | 5.82 | 7.84 | — |
| class-sensitivity | `#ee8dbb` | 7.63 | 6.99 | 7.15 | 8.06 | 6.13 | 8.26 | — |
| class-baseline | `#58c3cb` | 8.39 | 7.69 | 7.87 | 8.87 | 6.75 | 9.09 | — |
| class-validated | `#5cc08d` | 7.81 | 7.15 | 7.32 | 8.25 | 6.28 | 8.46 | — |

Lowest text pairs: ink-3 on map-background 4.61 (light), ink-3 on selected-bg 4.76 (dark). Semantic and class colours
are not used as text directly on the map (— above); on the map, text sits on a sheet or a halo.

Text on fills and tints:

| pair | light | dark |
|---|---:|---:|
| on-primary on primary (primary button, toggled tool) | 16.75 | 15.06 |
| on-primary on ink-2 (primary button under the pointer) | 8.02 | 8.85 |
| surface on ink (current screen, tooltip, selected map label, toast) | 16.75 | 14.36 |
| surface on error (issue count) | 6.22 | 6.41 |
| ink on map-halo (station label) / ink-2 on map-halo (switched-off station) | 16.75 / 8.02 | 15.06 / 8.85 |
| Vuetify medium emphasis (ink × 0.74) on surface / on surface-sunken (field labels, hints, subtitles) | 7.13 / 6.59 | 8.32 / 8.66 |
| classification badge text on its 10 % tint over surface (preliminary · custom · sensitivity · baseline · validated) | 5.28 · 5.89 · 5.90 · 5.48 · 5.68 | 6.17 · 6.17 · 6.44 · 7.00 · 6.55 |
| warning · success · error · info on their 8 % tint over surface (tags, the running job) | 5.77 · 5.86 · 5.48 · 5.90 | 6.97 · 6.85 · 5.74 · 6.79 |

### 1.2 Non-text contrast (3:1, WCAG 1.4.11)

| pair | light | dark |
|---|---:|---:|
| field-border on surface-sunken (EngField box, Toggle track) | 3.29 | 3.53 |
| field-border on surface | 3.75 | 3.34 |
| Vuetify field outline (ink × 0.55, `$field-outline-opacity`) on surface-sunken | 3.67 | 5.27 |
| Vuetify field outline on surface | 3.80 | 5.17 |
| focus ring on surface / on selected-bg (lowest sheet pair) / on map-background | 16.75 / 14.02 / 13.31 | 14.36 / 11.55 / 15.18 |
| ink selection ring on map-halo (selected station) | 16.75 | 15.06 |
| ink receiver-box outline on map-background | 13.31 | 15.18 |
| ink on map-building-plate (selected building outline on the plate) | 6.83 | 12.67 |

`border-strong` bounds disabled fields only (exempt under 1.4.11) and is not in the table.

### 1.3 Type

**Fonts** (no font package; nothing is downloaded): `'Segoe UI Variable Text', 'Segoe UI Variable', 'Segoe UI',
system-ui, 'Noto Sans Arabic', 'Geeza Pro', Tahoma, sans-serif`; the Display cut (`--font-display`) for large figures.
Segoe UI Variable has no Arabic glyphs: Arabic falls back glyph by glyph to Segoe UI, which carries Segoe UI Arabic (the
same family design). Other systems reach `system-ui` (San Francisco on macOS, the desktop sans on Linux) and the Arabic
faces they ship (Noto Sans Arabic, Geeza Pro); Tahoma is the last Windows fallback with Arabic. Run logs and stack
traces only: `.code` (`'Cascadia Mono', Consolas, ui-monospace, monospace`). Identifiers and coordinates use the UI
font with tabular figures (`.mono` is kept as the identifier class; Atlas has no monospace in the interface). The IBM
Plex imports were removed from `main.ts` (the `@fontsource` packages stay in `package.json` until the lead decides).

**Root:** 16 px, so Tailwind's spacing lands on the 4 px grid and its text sizes on Atlas's roles; the body reads at
14 px. Every quantity uses tabular figures (`.num`, `<Qty>`). Arabic is never tracked (Vuetify's button, field and
details letter-spacing set to 0 in the Sass settings) and takes a taller line.

| role | size / weight | line height (Latin · Arabic) | Tailwind | where |
|---|---|---|---|---|
| caption | 12 / 400 | 1.45 · 1.6 | `tw:text-caption` (= `tw:text-xs`) | units, notes, metadata, table heads |
| label | 13 / 500 | 1.4 · 1.55 | `tw:text-label` | field labels, toolbar actions, segmented options |
| body | 14 / 400 | 1.5 · 1.6 | `tw:text-body` (= `tw:text-sm`) | running text, values, list rows |
| title | 16 / 600 | 1.35 · 1.5 | `tw:text-title` | sheet titles, a card's subject |
| heading | 20 / 600 | 1.25 · 1.45 | `tw:text-heading` | a Folio page's subject |
| figure-sm / figure | 22 / 30, 600, Display cut | 1.15 / 1.1 | `tw:text-figure-sm`, `tw:text-figure` | key figures of a result (KeyFigure) |

`tw:text-2xs` (11 px) remains for existing small print and tags; nothing goes below it. Weights 400, 500, 600 only.

### 1.4 Space, radius, elevation, sizes

- Space: 4 px grid (`space`: 4, 8, 12, 16, 20, 24, 32). Sheets breathe at 16; rows at 8–12; a sheet is 12 px
  (`--bns-gap`) off the map's or the page's edge.
- Radius (`radius`): tag 6, control and field 8 (`tw:rounded-control`), card 10 (`tw:rounded-card`, also
  `tw:rounded-panel`), sheet and menu 12 (`tw:rounded-sheet`), dialog 14 (`tw:rounded-dialog`), pill 999.
- Elevation (`elevation`, CSS `--bns-elev-1|2`, Tailwind `tw:shadow-elev-1|2`): level 1 for sheets on the map or the
  page; level 2 for what floats above a sheet or at a selection (menus, dialogs, popovers, the selection card). Dark:
  the same structure with a light hairline ring; shadows only deepen.
- Sizes (`sheets`, `tokens.panel`): shell index 76, top bar 48, status line 26; stage sheet 372 (320–520), results
  sheet 300 (200–620), selection card 340, legend 292; Folio index 264, aside 340, reading measure 1120.

## 2. Vuetify + Tailwind CSS v4

| Rule | How |
|---|---|
| Responsibilities | Vuetify: interactive components that need its accessibility (buttons, fields, selects, menus, dialogs, tabs, tooltips, sliders, snackbars). Tailwind: the shell, layouts, sheets, overlays and the typography of studio-drawn elements. Atlas's own components (§4) for fields in dense sheets, segmented controls, switches, sheets, states |
| No Preflight | `main.css` imports only `tailwindcss/theme.css` and `tailwindcss/utilities.css`; Vuetify's reset is the only reset |
| No class collisions | Tailwind utilities carry the prefix `tw:`; Vuetify's own utility classes are not used in studio templates |
| Cascade layers | `vuetify-core, studio-base, vendor, vuetify-components, vuetify-overrides, vuetify-utilities, theme, utilities, vuetify-final`, declared inline in `index.html` **before any stylesheet** and repeated at the top of `main.css`. A layer not in that statement would land after `vuetify-final`: add no new layer without changing both |
| studio-base | native elements the studio draws itself, the root type settings, `.num` / `.mono` / `.code`, Atlas's shared classes (`styles/atlas.css`) and the map marks — below Vuetify's component layer, so they never touch a Vuetify component, and below `vendor`, so a library's own positioning always wins |
| vendor | MapLibre's stylesheet and the studio's adjustments of it (`@layer vendor { … }` in `main.css` and `StudioMap.vue`: control surfaces, the scale bar's place above sheets) |
| Unlayered | exactly one rule: the keyboard focus ring (`:focus-visible:not([tabindex='-1'])`, an outline, nothing that moves anything), so it shows on Vuetify controls too. **Never** an unlayered rule over a vendor layer: review finding M1 (an unlayered `position: relative` on the station marks beat MapLibre's `position: absolute` and stacked every mark 16 px lower) |
| Colours with alpha | `rgba(var(--v-theme-x), a)` or `color-mix()`; never `rgb(var(--x) / a)` (invalid with Vuetify's comma triplets; the browser drops the declaration; a source-scan unit test enforces it) |
| Vuetify customisation | theme colours and variables (`tokens.ts`: high emphasis 1, medium 0.74, the ink as border colour), the component defaults (`plugins/vuetify.ts`), and Vuetify's Sass settings (`styles/vuetify-settings.scss`). No `!important`, no selectors on Vuetify's internal markup |
| Icons | Lucide only (`plugins/icons.ts` maps Vuetify's internal aliases); templates import Lucide components directly |
| Assets | icons and styles bundled; system fonts; no CDN, no runtime network access |

**Vuetify in Atlas's measures** (`vuetify-settings.scss` + `plugins/vuetify.ts`):

| Component | Default | Result |
|---|---|---|
| VBtn | flat, density comfortable, size small, natural case, no ripple; named sizes in px | text buttons 24 / **28** / 34 / 40 / 48 px (x-small … x-large), 12–16 px at weight 600, radius 6–12; icon buttons squares of the same height, radius 8. Primary: `color="primary"` (the ink). Secondary: `variant="outlined"`. Quiet: `variant="text"`. Destructive: `color="error" variant="text"` |
| VTextField, VNumberInput, VSelect, VAutocomplete, VTextarea | outlined, compact, on `surface-sunken`, details only when needed | 34 px, 14 px text, radius 8, the outline the ink at 0.55 (≥ 3:1), focus = 2 px ink. Dense sheets use **EngField** (label above, unit suffix) instead |
| VSwitch, VCheckbox, VSlider | compact, inset switch, thin slider (track 4, thumb 14), the ink | Windows-like switches; studio-drawn switches use **Toggle** |
| VBtnToggle | outlined, divided, compact, the ink when chosen | for existing screens; new switches of views or values use **Segmented** |
| VTabs / VTab | compact, 36 px, ink indicator, natural case | for existing screens; new view switches use Segmented |
| VList / VListItem | compact, transparent, rows 36 px with radius 8, active in ink | menus wrap their list in `.at-pop` (level 2) |
| VMenu / VTooltip / VDialog | 6 px off the trigger; tooltips above after 300 ms, ink with surface text (16.75:1), radius 8; a light scrim (`rgba(10,12,16,.38)`) | dialogs contain `.at-dialog` (level 2, radius 14) |
| VCard, VChip | flat, radius 12; chips small, tonal pills | |

## 3. Interaction states (every interactive element)

| State | Look | Rule |
|---|---|---|
| hover | ink at 6 % over the surface (`rgba(var(--v-theme-ink), .06)`), or the outline darkens to ink-2 for fields and selects | pointer only; never the only cue |
| focus | 2 px ink outline, 2 px offset (the global `:focus-visible` rule); inside a field the box draws it (ink border + 1 px ring); on the map a halo ring around the mark | keyboard only, never on pointer clicks; never removed without a replacement |
| active (pressed) | `scale: .97` on buttons and pills (none under reduced motion) | 120 ms, no other motion |
| selected / current | solid `selected-bg` for rows and chips (with a 3 px ink edge at the row's reading start); ink fill with surface text for the current screen, step, tool or segmented choice | `aria-current`, `aria-pressed`, `aria-checked` or `aria-selected` says the same |
| disabled | ink-3 text, dashed or `border-strong` boundary, `not-allowed` cursor, **with its reason** (`ExplainedAction`, a field's `disabledReason`, a switch's `reason`) | never only greyed out |
| loading | `StateBlock kind="loading"` (a spinner and what is loading) or the control's own spinner; progress only as the server reports it | never a fake counter or percentage |
| error | `error` text with a glyph; fields: red box + message under it (`role="alert"`, `aria-invalid`, `aria-describedby`); blocks: `StateBlock kind="error"` with the next step | the backend's message, translated |
| empty | `StateBlock kind="empty"`: what is missing and the action that adds it | |
| stale | `stale` (amber) glyph and note, dimmed figures and legend ("the result of the configuration before the last edit") | stale exactly when the studio's freshness rule says so (`features/studio/design.ts`) |
| blocked | `StateBlock kind="blocked"`: what prevents the action and how to resolve it | |

Motion: 120–160 ms ease-out on colour and position changes, 900 ms linear spinners; everything honours
`prefers-reduced-motion`. The command palette has no animation (it is opened many times a day).

## 4. Components (`frontend/src/components`; use these, do not restyle Vuetify)

| Component | API | Notes |
|---|---|---|
| `EngField` | `modelValue`, `label`, `unit`, `step`, `error`, `hint`, `disabled`, `disabledReason`, `mixed`, `numeric`, `integer`, `ltr`, `placeholder`, `testid`; emits `commit` and `update:modelValue` | label above, value and unit in one LTR run, 34 px; Enter / blur / arrows commit (Shift ×10), Escape restores; text that is not a number is refused locally ("Not a number: nothing was changed") and never sent; ranges are the backend's (`error`); "different values" for multi-selections |
| `Segmented` | `modelValue`, `options: { value, label, title?, disabled?, swatch?, ltr? }[]`, `label`, `size` sm/md, `block`, `testid` | a radiogroup with one tab stop; arrows follow the reading direction, Home/End; a disabled choice is struck through and says why in its title; swatches for scenario colours |
| `Toggle` | `v-model`, `label`, `showLabel`, `disabled`, `reason`, `testid` | 40 × 20 switch, `role="switch"`; state shown by knob and fill, never colour alone |
| `KeyFigure` | `label`, `value`, `unit`, `note` (slot `note`), `size` lg/md, `dim`, `approx`, `approxTitle` | large tabular figure (Display cut), unit quieter, a dash for a missing value, never a zero |
| `StateBlock` | `kind` loading/empty/error/stale/blocked, `title`, `text`, `compact`, `plain`; default slot = the next step | errors `role="alert"`, the others `role="status"` |
| `Issues` | `items: { level: 'error' \| 'warning', text, code? }[]`, `label` | errors first, each with its glyph; `data-testid` issue-error / issue-warning and `data-code` |
| `ClassificationBadge` | `result`, `label`, `compact` (API unchanged) | matched by the **exact** result codes (`components/classification.ts`: Validated Research Results, Research Baseline · Validation Pending, Sensitivity Analysis, Custom Experiment, Simulation Results, Preliminary Simulation); a text the codes do not name is shown as recorded in the neutral tone; a glyph per class; the recorded label is the tooltip |
| `Chart` | `option`, `height`, `exportName`, `label` (API unchanged + `label`) | ECharts (SVG) in Atlas's chart theme (`lib/chartTheme.ts`): UI font, ink-2 axis labels, recessive grid, axes at the plot's edges (`onZero: false`), ink crosshair, tooltip on `surface-bright` with LTR tabular numbers, legend top-end; series colours are the caller's (the backend's); SVG and 4× PNG export on the theme's surface |
| `ExplainedAction` | `reason`, `block`; slot gets `disabled` (unchanged) | the reason as tooltip on hover and focus and as `aria-describedby` |
| `Qty` | `value`, `unit`, `digits`, `signed` (unchanged) | one LTR run, tabular figures, the unit in ink-3 |
| `ToolbarSelect` | `modelValue`, `options`, `label`, `placeholder`, `mono`, `maxWidth`, `compact` (unchanged) | 28 px, label then value, its menu a level-2 `.at-pop` |
| `Sheet` | `title`, `icon`, `meta` (slot `meta`), `resize` inline-start/inline-end/block-start/block-end, `size`/`collapsed` (v-model), `defaultSize`, `min`, `max`, `persist`, `closable`, `fixed`, `elevation` 1/2, `testid`; slots default, `actions`, `toolbar`, `footer` | the floating sheet: head, scrolling body, foot; folds to a pill naming what it holds; resizes along one edge (pointer, arrows towards the edge grow, Shift ×3, Home/End, Enter folds, double-click folds; `role="separator"` with its value); `persist` keeps size and fold state in this browser (`bns-studio.sheets.v1`, guarded). The parent anchors it (absolute, 12 px off the edges) |
| `Folio` | `title`, `kicker`, `description`, `index`, `aside`, `measure`, `testid`; slots `index`, default, `aside`, `head`, `actions`, `meta` | the content screens' layout: an index sheet at the reading start, the page sheet (head: kicker, the subject as h2, one line of description, actions, meta; a reading column capped at the measure), an aside sheet at the end; below 1200 px the aside moves under the page |
| `WorkspaceLayout` | unchanged | the docked layout of the screens not yet rebuilt; splitters show in ink. New map screens use `Sheet`s on `StudioMap` instead |

Atlas's shared classes (`styles/atlas.css`, studio-drawn elements only): `.at-btn` (`--primary`, `--secondary`,
`--quiet`, `--danger`, `--sm`), `.at-icon` (`--sm`), `.at-tool` (pressed = ink), `.at-link`, `.at-pop` (+ `__head`,
`__sep`), `.at-dialog` (+ `__head`, `__title`, `__text`, `__actions`), `.at-sec` (+ `__title`), `.at-eyebrow`,
`.at-note` (`--warn`, `--bad`), `.at-callout` (`--warn`, `--custom`, `--bad`), `.at-tag` (`--warn`, `--stale`, `--ok`,
`--bad`, `--info`, `--custom`), `.at-kbd`, `.at-rows` (label/value facts), `.at-table` (the one table style: sticky
caption-size heads on `border-strong`, 8 × 10 cells on hairlines, numeric columns `.num` at the end, hover, selected rows
`aria-selected` or `.on` with the ink edge at the reading start, `--compact`, `--stale`), `.at-spin`.

## 5. The shell (`frontend/src/app`)

- **Frame** on the limestone ground: the screen **index** at the reading start (76 px; the seven screens in workflow
  order, each an icon with its short name under it — the visible name is part of the accessible name — the current one
  an ink pill, Alt+1–7 in the tooltip; the keyboard shortcuts and the settings at its foot), the **top bar** (48 px)
  and the **status line** (26 px). The content layer is a plate set into the frame (its corner at the index and the top
  bar rounded, a hairline above the content): a map runs edge to edge in it; a Folio lays its sheets on it. The Studio's
  stage rail is the Studio's own workflow, not the application's navigation.
- **Top bar**: where you are — the screen (h1) and the project it works on (the active project, else the study district,
  the same rule as the screens; a link to the project register) — then `#screen-toolbar` (screens teleport their
  context toolbar into it), then the one job status of the studio (idle ring; a running job in the info colour with its
  real progress and the menu of recent jobs with cancel and resume), the command palette (Ctrl+K), the interface
  language (segmented ع / EN) and the theme.
- **Status line**: the local server (or that it does not answer), lost live updates (`events-lost`), the engine and its
  versions, then `#status-slot` (screens teleport cursor coordinates and map facts), and the design-review note
  (`design-review`, the honest statement that the visual design awaits final approval). Nothing appears twice.
- **Command palette**, **settings**, **shortcuts**: level-2 dialogs (`.at-dialog`). The palette is a combobox over a
  listbox (focus stays in the field, `aria-activedescendant`, ↑ ↓ Enter Esc). The shortcut list follows the registered
  shortcuts (a unit test compares them).

## 6. Maps (`frontend/src/features/map`)

`StudioMap.vue` (Studio, Study Area, Planning, Analysis) keeps its API and behaviour and draws Atlas's map:

- **Result plate** (issue 1): while a result raster is shown (`plate` null = automatic; `true`/`false` forces it),
  plain buildings take `map-building-plate` with `map-building-plate-line`, and the world outside the receiver box is
  veiled (light: ink at 14 %; dark: black at 38 %), so "no path" cells never pass for the plain ground. The ramp is the
  backend's, unchanged. Height and category fills are never replaced.
- **Station marks** (issue 5): a dot in the scenario colour with a halo, above every wedge; switched off = hollow,
  hypothetical = dashed, selected = an ink ring and an ink label; labels placed by the collision pass
  (`features/map/labels.ts`: east, west, north, south, or hidden; the selection always labelled; compass sides, never
  mirrored). Wedges are faint on a result, the selection's outlined in ink. Marks stay `.stn` with `role="button"`,
  `aria-pressed` and the station's name.
- **Sheet-aware** (`insets`: px covered by sheets): fitting the area, the zoom/north/fit controls and the scale bar keep
  to the free map; `controls` hides the built-in controls when a screen draws its own.
- **Bearing handle** (`handle`, emits `bearing`): the selected station's sector-1 bearing as a `role="slider"` knob
  past its wedge (drag; arrows ±1°, Shift ±15°). `project(lon, lat)` and the `view` event place a card beside a station.
- **Legend** (`RampLegend.vue`, issue 6): the layer and unit, the backend's ramp with ticks (never mirrored), "no
  path" and transparent indoor cells, clamped / run range / approximate (not ray-traced) / stale notes; folds into a
  pill; slots for the screen's layer and carrier choice. The screen places it at the free map's corner, never over a
  sheet.
- Basemap (`basemap.ts`): the offline PMTiles drawn from the palette (limestone ground, white roads, muted water and
  green); no street labels (they need a local glyph set; not decided).

## 7. Right-to-left and number runs

- Logical properties only (`tw:ps-*`, `tw:me-*`, `tw:start-*`, `inset-inline-*`, `border-inline-*`); no physical
  left/right in studio code except on the map (compass sides) and for MapLibre's physical controls.
- Quantities (`Qty`, `KeyFigure`), identifiers, coordinates, file names and keyboard keys are left-to-right runs
  (`<bdi dir="ltr">`, or U+2066…U+2069 inside a plain-text string); digits stay Latin. A sentence that embeds a quantity
  isolates the quantity (`phase7-direction-b.md` §6 lists the production strings that still need it).
- Maps and chart axes are never mirrored. Map controls and the scale bar sit at the reading direction's end side, the
  legend at the start side.
- Arabic is never tracked (`letter-spacing: 0` everywhere); lines are taller (1.55–1.6).

## 8. What the screen engineers use (gate B rules)

1. Colours only from the tokens (Tailwind `tw:*` utilities or `rgb(var(--v-theme-x))`); no literal colours except the
   backend's scenario colours and ramps.
2. Map-first screens: `StudioMap` edge to edge in the content layer, every panel a `Sheet` anchored 12 px off the edges
   (pass the covered px as `insets`), the legend `RampLegend`, the map's own controls or `controls=false` and your own.
3. Content screens: `Folio`; tables with `.at-table`; sections `.at-sec`; facts `.at-rows`; notes `.at-note`; no card
   grids.
4. Fields in sheets: `EngField`; switches of views or values: `Segmented`; on/off: `Toggle`; results: `KeyFigure` first,
   details after; every empty / loading / error / stale / blocked state: `StateBlock`; classification:
   `ClassificationBadge` with the recorded `result` code; charts: `Chart` (never set axis or tooltip styles).
5. Every disabled control says why (`ExplainedAction`, `disabledReason`, `reason`).
6. New texts in the feature's own locale files, both languages; quantities as LTR runs.
7. No new cascade layer, no unlayered rule (except the one focus rule), no selector on Vuetify's internals, no
   `!important`, no `rgb(var(--x) / a)`.
8. Keep teleports to `#screen-toolbar` and `#status-slot` short: the top bar has about 700 px for the toolbar at
   1366 px; say a fact once (the project is in the top bar, the engine in the status line).

## 9. Performance

Fonts are the operating system's: the IBM Plex imports are gone (the Phase 6 build fetched seven Plex woff2 files,
about 220 kB, on the first paint). The eager payload (JS + CSS that `index.html` loads, gzip −6) was 378.0 kB before
gate B's design-system work and is reported with each build in `phase7-gate-b` records. No blur, no animated
gradients; shadows are static; the label collision pass runs once per animation frame while the map moves.

**Measured by the lead (2026-11-29, `frontend/tests/perf` start-up series, N = 7 per series, builds served side by side
from scratch folders, the committed demonstration experiment):**

- The machine alternates between a fast and a slow state (CPU clocking): Phase 6's own build measured 200 ms first
  paint / 68 ms blocking once and 284 ms / 179–183 ms twice later the same afternoon. Only interleaved runs compare;
  there is no regression in the Phase 7 commits before this work (Phase 6 build 284/179–183 vs HEAD `ef437f3`
  276–304/180–197 in the slow state).
- Eager payload: HEAD 377,967 B gzip → this foundation 383,868 B (+5.9 kB), while the seven IBM Plex woff2 files
  (219,564 B) are no longer fetched: about −214 kB transferred at start.
- Interleaved, slow state (HEAD / foundation, medians): Studio cold first paint 304 / 320–328 ms, blocking
  197 / 220–223 ms; Studio warm 256–272 / 296–300 ms, blocking 199–203 / 231–232 ms; Projects cold 288–300 /
  324–332 ms, blocking 114–127 / 150–155 ms; map idle about equal (1,072–1,337 / 1,155–1,263 ms).
- **A measured regression of about 20–40 ms first paint and 25–35 ms blocking.** Cause (CPU profiles): the first forced
  layout costs 65 ms instead of 34 ms (Vuetify's resize-observer helper measures an element on mount and pays for the
  page's initial layout, which is heavier: 50–60 % more CSS rules in the eager stylesheet, about 4 % more elements),
  and Vue renders the new shell (+24 ms). Gate B must bring this back to at most HEAD's level or justify each
  remaining millisecond: scope screen styles to their lazy chunks instead of the eager `atlas.css`, keep the shell's
  first render small, and re-measure interleaved.

**Known defect left to the screen rebuild:** at 1920 × 1080 the production Studio's station-sources panel and results
table overflow their panels (14 px Atlas type in panels sized for the 13 px design: a button and a note clipped at the
inner edge, the last results column cut). The Studio is rebuilt from the Atlas prototype at gate B; any screen still
on its pre-Atlas layout must be checked for the same overflow.

## 10. Production details learned

- Cascade-layer order must be declared before the first stylesheet (see §2); a vendor's positioning must never be
  overridden by an unlayered rule (M1).
- `.mjs` must be served as JavaScript: the backend registers the MIME type (Windows often lacks it), otherwise
  MapLibre's module worker is refused.
- MapLibre loads result images from `blob:` URLs with `fetch`; the content security policy allows `blob:` in
  `connect-src` (and `img-src`, `worker-src`) and nothing else beyond the studio's own origin.
- Vitest hands stylesheet imports over empty (even with `?raw`): tests that read CSS read it from disk.
