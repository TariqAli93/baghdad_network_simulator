/**
 * The studio's design tokens: the single source of colour, type, radius, density and panel sizes.
 *
 * Colours become Vuetify theme colours (Vuetify writes them as `--v-theme-<name>` RGB triplets and switches
 * them with the theme); Tailwind's `@theme inline` block in main.css maps its semantic colour utilities onto the
 * same variables, so one theme switch recolours Vuetify components and Tailwind layouts together.
 *
 * Scenario colours are not tokens: they come from the backend (bns.reporting.plotstyle), so a scenario has one
 * colour in every chart, map and report of the project.
 */

export type ThemeName = 'light' | 'dark'

/**
 * Semantic colours. Names are what the colour is for, never what it looks like. Every text colour reaches
 * 4.5:1 on every surface of its theme (checked 2026-11-28; ink-3, warning/stale, success, class-baseline raised).
 */
export interface Palette {
  background: string // the canvas behind panels
  surface: string // panels, dialogs
  'surface-bright': string
  'surface-variant': string // panel headers, table heads
  'surface-sunken': string // inputs, wells
  'on-surface': string
  'on-surface-variant': string
  'on-background': string
  ink: string // primary text
  'ink-2': string // secondary text
  'ink-3': string // tertiary text, units
  border: string
  'border-strong': string
  primary: string // interactive accent (selection, focus, primary actions)
  'on-primary': string
  secondary: string
  success: string
  warning: string
  error: string
  info: string
  focus: string
  'map-background': string
  'map-building': string
  'map-building-line': string
  'map-area': string
  // scientific classification of a result (bns.analysis.classification)
  'class-preliminary': string
  'class-custom': string
  'class-sensitivity': string
  'class-baseline': string
  'class-validated': string
  // result freshness
  stale: string
}

export const palettes: Record<ThemeName, Palette> = {
  light: {
    background: '#e9ebee',
    surface: '#ffffff',
    'surface-bright': '#ffffff',
    'surface-variant': '#f4f5f7',
    'surface-sunken': '#f7f8f9',
    'on-surface': '#161a21',
    'on-surface-variant': '#4a5261',
    'on-background': '#161a21',
    ink: '#161a21',
    'ink-2': '#4a5261',
    'ink-3': '#5f6676',
    border: '#d8dce2',
    'border-strong': '#b9bfc9',
    primary: '#4146c8',
    'on-primary': '#ffffff',
    secondary: '#3c4554',
    success: '#18703f',
    warning: '#8a560a',
    error: '#bf3434',
    info: '#2a65a8',
    focus: '#4146c8',
    'map-background': '#e4e6e9',
    'map-building': '#c9ccd2',
    'map-building-line': '#9da3ad',
    'map-area': '#161a21',
    'class-preliminary': '#6b7280',
    'class-custom': '#7a4cc2',
    'class-sensitivity': '#8a560a',
    'class-baseline': '#0c6d75',
    'class-validated': '#18703f',
    stale: '#8a560a',
  },
  dark: {
    background: '#0c0f14',
    surface: '#141920',
    'surface-bright': '#1a2029',
    'surface-variant': '#19202a',
    'surface-sunken': '#10141a',
    'on-surface': '#e5e8ed',
    'on-surface-variant': '#a6aebb',
    'on-background': '#e5e8ed',
    ink: '#e5e8ed',
    'ink-2': '#a6aebb',
    'ink-3': '#8b94a3',
    border: '#272e39',
    'border-strong': '#384151',
    primary: '#8f93f5',
    'on-primary': '#0c0f14',
    secondary: '#b7bfcc',
    success: '#4cc283',
    warning: '#e3a646',
    error: '#ef7070',
    info: '#6aa8ec',
    focus: '#8f93f5',
    'map-background': '#0f1318',
    'map-building': '#2b323d',
    'map-building-line': '#465061',
    'map-area': '#e5e8ed',
    'class-preliminary': '#9aa2ae',
    'class-custom': '#b08cf0',
    'class-sensitivity': '#e3a646',
    'class-baseline': '#4cc3cc',
    'class-validated': '#4cc283',
    stale: '#e3a646',
  },
}

/** Non-colour tokens, mirrored in main.css (@theme) for Tailwind. */
export const tokens = {
  font: {
    sans: "'IBM Plex Sans', 'IBM Plex Sans Arabic', system-ui, sans-serif",
    arabic: "'IBM Plex Sans Arabic', 'IBM Plex Sans', system-ui, sans-serif",
    mono: "'IBM Plex Mono', ui-monospace, monospace",
  },
  radius: { control: 4, panel: 6 },
  panel: {
    rail: 56,
    topbar: 44,
    statusbar: 24,
    left: { default: 300, min: 220, max: 520 },
    right: { default: 330, min: 260, max: 560 },
    bottom: { default: 250, min: 120, max: 640 },
  },
} as const
