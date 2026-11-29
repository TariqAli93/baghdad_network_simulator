/**
 * The studio's design tokens — Atlas (Phase 7, approved at gate A on 2026-11-29; docs/web-studio/design-system.md):
 * the single source of colour, type, radius, elevation, spacing and panel sizes.
 *
 * The map is the subject and carries the colour (scenario colours and result ramps come from the backend, never
 * from here); the interface is printed in ink on limestone. Light is designed first: warm limestone ground, white
 * sheets on two soft elevation levels. Dark is a deep-slate variant with the same hierarchy (a lighter level-2
 * surface and a hairline ring; shadows only deepen).
 *
 * Colours become Vuetify theme colours (`--v-theme-<name>`, RGB triplets switched by the theme); Tailwind's
 * `@theme inline` block in main.css maps its semantic colour utilities onto the same variables, so one theme switch
 * recolours Vuetify components, Tailwind layouts, map paint properties and chart themes together. The contrast of
 * every pair listed in `CONTRAST` is measured by tests/unit/design-tokens.spec.ts (WCAG 2): text ≥ 4.5:1, field
 * outlines, focus and map marks ≥ 3:1, in both themes.
 */

export type ThemeName = 'light' | 'dark'

/** Semantic colours. Names say what the colour is for, never what it looks like. */
export interface Palette {
  background: string // the ground behind sheets and the shell (limestone / deep slate)
  surface: string // sheets, panels, level 1
  'surface-bright': string // level 2: menus, dialogs, popovers, the selection card
  'surface-variant': string // section heads, table heads, quiet wells
  'surface-sunken': string // inputs, tracks, segmented controls
  'on-surface': string
  'on-surface-variant': string
  'on-background': string
  ink: string // primary text
  'ink-2': string // secondary text, labels
  'ink-3': string // tertiary text, units, captions
  border: string // hairlines between sections
  'border-strong': string // table heads, disabled boundaries
  primary: string // the ink: primary actions, selection, current step (Atlas has no interface hue)
  'on-primary': string
  secondary: string
  success: string
  warning: string
  error: string
  info: string // running jobs, informative notes
  focus: string // keyboard focus ring
  'map-background': string // the map's ground (also the shell's ground under a map)
  'map-building': string
  'map-building-line': string
  'map-area': string // receiver and clip box outlines
  // the scientific classification of a result (bns.analysis.classification)
  'class-preliminary': string
  'class-custom': string
  'class-sensitivity': string
  'class-baseline': string
  'class-validated': string
  // result freshness ("not current")
  stale: string
  /** buildings while a result layer is shown: a mid tone apart from both ends of the backend's result ramp (issue 1) */
  'map-building-plate': string
  'map-building-plate-line': string
  /** the halo around map marks (station dots, labels, handles), so wedges and rasters never cover them */
  'map-halo': string
  /** selected rows, chips and toggled tools: ink at a low share, as a solid colour (text on it is measured) */
  'selected-bg': string
  /** the boundary of a studio-drawn field, track or switch: 3:1 against its surface (WCAG 1.4.11) */
  'field-border': string
}

export const palettes: Record<ThemeName, Palette> = {
  light: {
    background: '#e9e7e2',
    surface: '#ffffff',
    'surface-bright': '#ffffff',
    'surface-variant': '#f6f5f2',
    'surface-sunken': '#f1f0ec',
    'on-surface': '#1a1e23',
    'on-surface-variant': '#4a515b',
    'on-background': '#1a1e23',
    ink: '#1a1e23',
    'ink-2': '#4a515b',
    'ink-3': '#5f6670',
    border: '#e3e1dc',
    'border-strong': '#c9c6be',
    primary: '#1a1e23',
    'on-primary': '#ffffff',
    secondary: '#4a515b',
    success: '#1b6a42',
    warning: '#875200',
    error: '#b3302c',
    info: '#275e9c',
    focus: '#1a1e23',
    'map-background': '#e8e5de',
    'map-building': '#d4d0c7',
    'map-building-line': '#aaa497',
    'map-area': '#1a1e23',
    'class-preliminary': '#5c636d',
    'class-custom': '#6a42b6',
    'class-sensitivity': '#9a3466',
    'class-baseline': '#0b6a70',
    'class-validated': '#1b6a42',
    stale: '#875200',
    'map-building-plate': '#aaa59a',
    'map-building-plate-line': '#7c766b',
    'map-halo': '#ffffff',
    'selected-bg': '#ebebe8',
    'field-border': '#80848c',
  },
  dark: {
    background: '#0d1116',
    surface: '#151a21',
    'surface-bright': '#1c222a',
    'surface-variant': '#1a2028',
    'surface-sunken': '#10141a',
    'on-surface': '#e6e9ee',
    'on-surface-variant': '#adb5c0',
    'on-background': '#e6e9ee',
    ink: '#e6e9ee',
    'ink-2': '#adb5c0',
    'ink-3': '#8e97a3',
    border: '#29303a',
    'border-strong': '#3a424e',
    primary: '#e6e9ee',
    'on-primary': '#11151a',
    secondary: '#adb5c0',
    success: '#5cc08d',
    warning: '#dfa448',
    error: '#ef7a72',
    info: '#7db0ef',
    focus: '#e6e9ee',
    'map-background': '#10141a',
    'map-building': '#262d37',
    'map-building-line': '#3d4654',
    'map-area': '#e6e9ee',
    'class-preliminary': '#a0a8b3',
    'class-custom': '#b597f4',
    'class-sensitivity': '#ee8dbb',
    'class-baseline': '#58c3cb',
    'class-validated': '#5cc08d',
    stale: '#dfa448',
    'map-building-plate': '#1f252e',
    'map-building-plate-line': '#7b8592',
    'map-halo': '#11151a',
    'selected-bg': '#262c35',
    'field-border': '#646d7a',
  },
}

/**
 * Vuetify's theme variables (opacities Vuetify applies to `on-surface` for its own components). High emphasis is the
 * full ink; medium emphasis (field labels, list subtitles, hints) is measured as ink at this share over every
 * surface in CONTRAST.vuetifyText. `fieldOutline` is `$field-outline-opacity` in vuetify-settings.scss (the outline
 * of a Vuetify field is the ink at that share; the test reads the Sass file and checks the two agree).
 */
export const vuetifyVariables: Record<ThemeName, Record<string, string | number>> = {
  light: { 'border-color': '#1a1e23', 'border-opacity': 0.14, 'shadow-color': '#1a1e23', 'high-emphasis-opacity': 1, 'medium-emphasis-opacity': 0.74, 'hover-opacity': 0.06, 'focus-opacity': 0.1, 'selected-opacity': 0.08 },
  dark: { 'border-color': '#e6e9ee', 'border-opacity': 0.14, 'shadow-color': '#000000', 'high-emphasis-opacity': 1, 'medium-emphasis-opacity': 0.74, 'hover-opacity': 0.06, 'focus-opacity': 0.12, 'selected-opacity': 0.1 },
}
export const FIELD_OUTLINE_OPACITY = 0.55

/**
 * The Windows UI fonts (no font package, nothing downloaded): Segoe UI Variable's Text cut for running text and its
 * Display cut for large figures. Segoe UI Variable has no Arabic glyphs; the browser falls back glyph by glyph to
 * Segoe UI, which carries Segoe UI Arabic (the same family design). On other systems the stack reaches system-ui
 * (San Francisco on macOS, the desktop sans on Linux) and then the Arabic faces those systems ship (Noto Sans Arabic,
 * Geeza Pro); Tahoma is the last Windows fallback with Arabic. The layout never depends on one font's metrics.
 */
export const fonts = {
  text: "'Segoe UI Variable Text', 'Segoe UI Variable', 'Segoe UI', system-ui, 'Noto Sans Arabic', 'Geeza Pro', Tahoma, sans-serif",
  display: "'Segoe UI Variable Display', 'Segoe UI Variable', 'Segoe UI', system-ui, 'Noto Sans Arabic', 'Geeza Pro', Tahoma, sans-serif",
  /** run logs and stack traces only (identifiers and coordinates use the UI font with tabular figures) */
  code: "'Cascadia Mono', Consolas, ui-monospace, monospace",
} as const

/**
 * Type scale (px; ≈ 1.2 from a 14 px body). Role → size / unitless line height / weight. Every quantity uses tabular
 * figures (`.num`, <Qty>); Arabic is never tracked and takes the taller `lineAr` (its dots and ascenders).
 */
export const type = {
  caption: { size: 12, line: 1.45, lineAr: 1.6, weight: 400 },
  label: { size: 13, line: 1.4, lineAr: 1.55, weight: 500 },
  body: { size: 14, line: 1.5, lineAr: 1.6, weight: 400 },
  title: { size: 16, line: 1.35, lineAr: 1.5, weight: 600 },
  heading: { size: 20, line: 1.25, lineAr: 1.45, weight: 600 },
  figureSm: { size: 22, line: 1.15, lineAr: 1.15, weight: 600 },
  figure: { size: 30, line: 1.1, lineAr: 1.1, weight: 600 },
} as const

/** 4 px grid; sheets breathe at 16, rows at 8–12, the gap between a sheet and the map's edge is 12 */
export const space = [4, 8, 12, 16, 20, 24, 32] as const

/** radii (px): small controls 6, controls and fields 8, cards 10, sheets and menus 12, dialogs 14, pills */
export const radius = { tag: 6, control: 8, card: 10, sheet: 12, dialog: 14, pill: 999 } as const

/**
 * Two elevation levels: sheets on the map (1) and what floats above a sheet or at a selection (2: menus, dialogs,
 * popovers, the selection card). Dark keeps the structure with a light hairline ring; its shadows only deepen.
 */
export const elevation: Record<ThemeName, { 1: string; 2: string }> = {
  light: {
    1: '0 0 0 1px rgb(26 30 35 / 0.06), 0 1px 2px rgb(26 30 35 / 0.06), 0 6px 16px -4px rgb(26 30 35 / 0.10)',
    2: '0 0 0 1px rgb(26 30 35 / 0.07), 0 2px 4px rgb(26 30 35 / 0.06), 0 16px 32px -8px rgb(26 30 35 / 0.20)',
  },
  dark: {
    1: '0 0 0 1px rgb(255 255 255 / 0.07), 0 2px 4px rgb(0 0 0 / 0.35), 0 8px 20px -4px rgb(0 0 0 / 0.45)',
    2: '0 0 0 1px rgb(255 255 255 / 0.10), 0 4px 8px rgb(0 0 0 / 0.40), 0 20px 40px -8px rgb(0 0 0 / 0.60)',
  },
}

/** sheet sizes (px): default, minimum, maximum; `gap` keeps every sheet off the map's edge */
export const sheets = {
  gap: 12,
  stage: { default: 372, min: 320, max: 520 },
  results: { default: 300, min: 200, max: 620 },
  card: { width: 340 },
  legend: { width: 292 },
  /** a content screen's reading column and its side index (Projects, Reports, Roadmap) */
  page: { measure: 1120, index: 248 },
} as const

/** Non-colour tokens, mirrored in main.css (@theme) for Tailwind. `panel` sizes the shell and WorkspaceLayout. */
export const tokens = {
  font: { sans: fonts.text, arabic: fonts.text, display: fonts.display, mono: fonts.code },
  radius: { control: radius.control, panel: radius.card, sheet: radius.sheet },
  panel: {
    rail: 76,
    topbar: 48,
    statusbar: 26,
    left: { default: 320, min: 240, max: 560 },
    right: { default: 340, min: 280, max: 600 },
    bottom: { default: 260, min: 140, max: 660 },
  },
} as const

// ------------------------------------------------------------------ measured pairs (tests/unit/design-tokens.spec.ts)
type Key = keyof Palette
const SHEETS: Key[] = ['surface', 'surface-bright', 'surface-variant', 'surface-sunken', 'selected-bg']

/**
 * Every pair the interface draws, by kind. `text`: each text token on each surface it is used on (4.5:1);
 * `onFill`: text on a filled ink or status colour (4.5:1); `tint`: text on its own tint over a sheet (`alpha` share,
 * 4.5:1); `nonText`: field and switch boundaries, focus rings and map marks (3:1, WCAG 1.4.11).
 */
export const CONTRAST = {
  text: [
    ...(['ink', 'ink-2', 'ink-3'] as Key[]).map((fg) => ({ fg, on: [...SHEETS, 'background', 'map-background'] as Key[] })),
    ...(['success', 'warning', 'error', 'info', 'stale', 'class-preliminary', 'class-custom', 'class-sensitivity', 'class-baseline', 'class-validated'] as Key[]).map((fg) => ({
      fg,
      on: [...SHEETS, 'background'] as Key[],
    })),
  ],
  onFill: [
    { fg: 'on-primary', on: 'primary' }, // primary buttons, toggled tools
    { fg: 'on-primary', on: 'ink-2' }, // a primary button under the pointer
    { fg: 'surface', on: 'ink' }, // current navigation item, selected map label, tooltips, toasts
    { fg: 'surface', on: 'error' }, // issue counts
    { fg: 'ink', on: 'map-halo' }, // station labels on their halo
    { fg: 'ink-2', on: 'map-halo' }, // labels of switched-off stations
  ] as { fg: Key; on: Key }[],
  tint: [
    ...(['class-preliminary', 'class-custom', 'class-sensitivity', 'class-baseline', 'class-validated'] as Key[]).map((fg) => ({ fg, alpha: 0.1, over: ['surface', 'surface-bright', 'surface-variant'] as Key[] })),
    ...(['warning', 'success', 'error', 'info', 'class-custom'] as Key[]).map((fg) => ({ fg, alpha: 0.08, over: ['surface', 'surface-bright'] as Key[] })),
    { fg: 'ink' as Key, alpha: 0.14, tintOf: 'warning' as Key, over: ['surface'] as Key[] },
  ] as { fg: Key; alpha: number; tintOf?: Key; over: Key[] }[],
  nonText: [
    { fg: 'field-border', on: ['surface', 'surface-bright', 'surface-sunken', 'surface-variant'] },
    { fg: 'focus', on: [...SHEETS, 'background', 'map-background'] },
    // the selection ring around a station dot (drawn on the dot's halo) and the receiver-box outline on the ground
    { fg: 'ink', on: ['map-halo', 'map-background', 'map-building-plate'] },
  ] as { fg: Key; on: Key[] }[],
} as const
