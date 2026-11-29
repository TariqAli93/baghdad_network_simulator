/**
 * Direction A — "Instrument": the design tokens (docs/web-studio/phase7-direction-a.md).
 *
 * Dark is designed first: a graphite instrument panel (hue ~255, near-zero chroma) with one signal accent, trace cyan,
 * used only for selection, focus, the active tool and the one primary action. Light is its paper variant: a warm
 * drafting-paper neutral with petrol-cyan ink. Colour is otherwise reserved for data (the backend's scenario colours and
 * result ramps, never redefined here) and for scientific state (classification, stale results).
 *
 * Every production colour name is given (Palette, src/styles/tokens.ts) so this direction can replace the production
 * tokens one for one; the names after `stale` are this direction's own. Every text token reaches 4.5:1 on every surface
 * of its theme, and `field-line` 3:1 against the field and panel surfaces (measured; the system page recomputes them).
 * Classification colours are also text on their own badge tint (8 % of the colour over the surface beneath): they
 * reach 5.2:1 there on every surface of both themes (BADGE_TINT, badgeContrast below).
 */
import type { Palette, ThemeName } from '@/styles/tokens'

export interface InstrumentPalette extends Palette {
  /** the input well (inset: darker than the panel in both themes) */
  field: string
  /** the rule under an input well: identifies the field (WCAG 1.4.11, 3:1) */
  'field-line': string
  /** halo around map marks (separates them from buildings and rasters) */
  'map-halo': string
}

export const palettes: Record<ThemeName, InstrumentPalette> = {
  dark: {
    background: '#0a0c0f',
    surface: '#101317',
    'surface-bright': '#171b21',
    'surface-variant': '#14181d',
    'surface-sunken': '#0c0e11',
    'on-surface': '#e7eaee',
    'on-surface-variant': '#aab2bd',
    'on-background': '#e7eaee',
    ink: '#e7eaee',
    'ink-2': '#aab2bd',
    'ink-3': '#8a93a2',
    border: '#232932',
    'border-strong': '#343c48',
    primary: '#55c4e4',
    'on-primary': '#061318',
    secondary: '#b9c1cc',
    success: '#57c08e',
    warning: '#e2aa4c',
    error: '#f27c73',
    info: '#55c4e4',
    focus: '#55c4e4',
    'map-background': '#0d1014',
    'map-building': '#232a32',
    'map-building-line': '#3a434f',
    'map-area': '#e7eaee',
    'class-preliminary': '#9da5b1',
    'class-custom': '#bb98f3',
    'class-sensitivity': '#8eaefc',
    'class-baseline': '#4cc7b4',
    'class-validated': '#57c08e',
    stale: '#e2aa4c',
    field: '#0c0e11',
    'field-line': '#626b79',
    'map-halo': '#0d1014',
  },
  light: {
    background: '#e7e6e1',
    surface: '#f9f8f5',
    'surface-bright': '#ffffff',
    'surface-variant': '#f1f0ec',
    'surface-sunken': '#f1f0eb',
    'on-surface': '#15171a',
    'on-surface-variant': '#464a51',
    'on-background': '#15171a',
    ink: '#15171a',
    'ink-2': '#464a51',
    'ink-3': '#5c6169',
    border: '#dad8d1',
    'border-strong': '#b8b5ac',
    primary: '#0b6a8a',
    'on-primary': '#ffffff',
    secondary: '#3d424a',
    success: '#1d6b45',
    warning: '#8a5a0b',
    error: '#b8352f',
    info: '#0b6a8a',
    focus: '#0b6a8a',
    'map-background': '#e6e3db',
    'map-building': '#ccc8bf',
    'map-building-line': '#9f9a90',
    'map-area': '#15171a',
    'class-preliminary': '#50565d',
    'class-custom': '#653aab',
    'class-sensitivity': '#28529c',
    'class-baseline': '#0b605a',
    'class-validated': '#18603d',
    stale: '#8a5a0b',
    field: '#f1f0eb',
    'field-line': '#88847a',
    'map-halo': '#f9f8f5',
  },
}

/** the token groups as the design-system page lists them */
export const groups: { id: string; names: (keyof InstrumentPalette)[] }[] = [
  { id: 'surfaces', names: ['background', 'surface', 'surface-bright', 'surface-variant', 'surface-sunken', 'field'] },
  { id: 'text', names: ['ink', 'ink-2', 'ink-3'] },
  { id: 'lines', names: ['border', 'border-strong', 'field-line'] },
  { id: 'interaction', names: ['primary', 'on-primary', 'focus', 'secondary'] },
  { id: 'semantic', names: ['success', 'warning', 'error', 'info', 'stale'] },
  { id: 'classification', names: ['class-preliminary', 'class-custom', 'class-sensitivity', 'class-baseline', 'class-validated'] },
  { id: 'map', names: ['map-background', 'map-building', 'map-building-line', 'map-area', 'map-halo'] },
]

/** text tokens and the surfaces each must read on (4.5:1), lines (3:1 for field-line) */
export const TEXT_TOKENS: (keyof InstrumentPalette)[] = [
  'ink', 'ink-2', 'ink-3', 'primary', 'success', 'warning', 'error', 'stale',
  'class-preliminary', 'class-custom', 'class-sensitivity', 'class-baseline', 'class-validated',
]
export const SURFACE_TOKENS: (keyof InstrumentPalette)[] = ['background', 'surface', 'surface-bright', 'surface-variant', 'surface-sunken']

/** the classification badge's tint: this share of the class colour over the surface beneath (ui/ClassBadge.vue) */
export const BADGE_TINT = 0.08

/** a colour mixed into another in sRGB (what CSS color-mix(in srgb, a t%, b) renders) */
export function mixHex(a: string, b: string, t: number): string {
  const x = parseInt(a.replace('#', '').slice(0, 6), 16)
  const y = parseInt(b.replace('#', '').slice(0, 6), 16)
  const c = (s: number) => Math.round(((x >> s) & 255) * t + ((y >> s) & 255) * (1 - t)).toString(16).padStart(2, '0')
  return '#' + c(16) + c(8) + c(0)
}

/** a class colour as badge text on its own tint over a surface */
export function badgeContrast(cls: string, surface: string): number {
  return contrast(cls, mixHex(cls, surface, BADGE_TINT))
}

function channel(c: number): number {
  const s = c / 255
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
}

/** WCAG 2 relative luminance of "#rrggbb" */
export function luminance(hex: string): number {
  const n = parseInt(hex.replace('#', '').slice(0, 6), 16)
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255)
}

/** WCAG 2 contrast ratio of two opaque colours */
export function contrast(a: string, b: string): number {
  const x = luminance(a)
  const y = luminance(b)
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
}

/** type scale (px): a 1.125 step around a 12 px Latin body; Arabic text runs one step up (its x-height is smaller) */
export const type = {
  sans: "'IBM Plex Sans', 'IBM Plex Sans Arabic', system-ui, sans-serif",
  arabic: "'IBM Plex Sans Arabic', 'IBM Plex Sans', system-ui, sans-serif",
  mono: "'IBM Plex Mono', ui-monospace, monospace",
  scale: [
    { id: 'legend', en: 10.5, ar: 11, weight: 500, line: 1.3, use: 'engraved group legends, axis names' },
    { id: 'caption', en: 11, ar: 12, weight: 400, line: 1.4, use: 'units, notes, secondary facts' },
    { id: 'body', en: 12, ar: 13, weight: 400, line: 1.5, use: 'sheet labels, lists, tables' },
    { id: 'value', en: 12, ar: 12, weight: 400, line: 1.5, use: 'every quantity (Plex Mono, tabular)' },
    { id: 'title', en: 13, ar: 14, weight: 600, line: 1.35, use: 'pane titles, the selected object' },
    { id: 'readout', en: 16, ar: 16, weight: 500, line: 1.2, use: 'key figures (coverage, the shown carrier)' },
  ],
} as const

/** 4 px grid; rows and bars in fixed heights so dense panes line up */
export const metrics = {
  unit: 4,
  radius: { control: 2, panel: 3, max: 4 },
  rows: { strip: 50, notice: 28, paneHead: 30, section: 26, row: 26, table: 26, status: 22, edge: 26 },
  panels: { left: 296, right: 360, bottom: 248 },
} as const
