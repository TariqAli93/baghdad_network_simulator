/**
 * Direction B — "Atlas": the design tokens of the prototype (docs/web-studio/phase7-direction-b.md).
 *
 * The map is the subject and carries the colour (scenario colours and result ramps from the backend, never here);
 * the interface is printed in ink. Every production colour name is given (src/styles/tokens.ts, Palette) so the
 * direction can replace the production tokens one for one; the names below the Palette's are Atlas's own.
 *
 * Light is designed first: warm limestone ground, white sheets on two soft elevation levels. Dark is a deep-slate
 * variant with the same hierarchy (elevation by a hairline ring and a lighter surface, shadows only deepen).
 * Contrast of every text token on every surface is computed on the design-system page (AtlasSystem.vue) and recorded
 * in the direction's document.
 */
import type { Palette, ThemeName } from '@/styles/tokens'

/** Atlas's own colour names, besides the production ones */
export interface AtlasPalette extends Palette {
  /** buildings while a result layer is shown: a mid tone apart from both ends of the result ramp (issue 1) */
  'map-building-plate': string
  'map-building-plate-line': string
  /** the halo around map marks (station dots, labels, handles), so wedges and rasters never cover them */
  'map-halo': string
  /** selected rows and chips: ink at a low share, as a solid colour (text on it is measured) */
  'selected-bg': string
  /** the boundary of a field or a switch track: 3:1 against its surface (WCAG 1.4.11) */
  'field-border': string
}

export const atlasPalettes: Record<ThemeName, AtlasPalette> = {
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
 * The Windows UI fonts (no font package): Segoe UI Variable's Text and Display cuts for Latin, Segoe UI for Arabic
 * (Segoe UI Variable has no Arabic glyphs; the browser falls back per glyph, and both come from the same family
 * design). Elsewhere: system-ui (San Francisco and Geeza Pro on macOS, the desktop's sans and Noto Arabic on Linux).
 */
export const atlasFonts = {
  text: "'Segoe UI Variable Text', 'Segoe UI Variable', 'Segoe UI', Tahoma, system-ui, sans-serif",
  display: "'Segoe UI Variable Display', 'Segoe UI Variable', 'Segoe UI', Tahoma, system-ui, sans-serif",
} as const

/** Type scale (px, ratio ≈ 1.2 from a 14 px body): role → size / line height / weight */
export const atlasType = {
  caption: { size: 12, line: 1.45, weight: 400 },
  label: { size: 13, line: 1.4, weight: 500 },
  body: { size: 14, line: 1.5, weight: 400 },
  title: { size: 16, line: 1.35, weight: 600 },
  heading: { size: 20, line: 1.25, weight: 600 },
  figure: { size: 30, line: 1.1, weight: 600 },
  figureSm: { size: 22, line: 1.15, weight: 600 },
} as const

/** 4 px grid; sheets breathe at 16, rows at 8–12 */
export const atlasSpace = [4, 8, 12, 16, 20, 24, 32] as const

export const atlasRadius = { control: 8, chip: 999, card: 10, sheet: 12 } as const

/** two elevation levels: sheets on the map (1) and what floats above a sheet or at a selection (2) */
export const atlasElevation = {
  light: {
    1: '0 0 0 1px rgb(26 30 35 / 0.06), 0 1px 2px rgb(26 30 35 / 0.06), 0 6px 16px -4px rgb(26 30 35 / 0.10)',
    2: '0 0 0 1px rgb(26 30 35 / 0.07), 0 2px 4px rgb(26 30 35 / 0.06), 0 16px 32px -8px rgb(26 30 35 / 0.20)',
  },
  dark: {
    1: '0 0 0 1px rgb(255 255 255 / 0.07), 0 2px 4px rgb(0 0 0 / 0.35), 0 8px 20px -4px rgb(0 0 0 / 0.45)',
    2: '0 0 0 1px rgb(255 255 255 / 0.10), 0 4px 8px rgb(0 0 0 / 0.40), 0 20px 40px -8px rgb(0 0 0 / 0.60)',
  },
} as const

/** sheet sizes (px): default, minimum, maximum; the gap that keeps every sheet off the map's edge */
export const atlasSheets = {
  gap: 12,
  topBar: 52,
  toolbar: 44,
  stage: { default: 372, min: 320, max: 520 },
  results: { default: 300, min: 200, max: 620 },
  card: { width: 340 },
} as const

/** WCAG 2 contrast ratio of two #rrggbb colours (display of the token tables; nothing scientific) */
export function contrast(a: string, b: string): number {
  const lum = (hex: string) => {
    const h = hex.replace('#', '')
    const [r, g, bl] = [0, 2, 4].map((i) => {
      const c = parseInt(h.slice(i, i + 2), 16) / 255
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
    }) as [number, number, number]
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl
  }
  const [x, y] = [lum(a), lum(b)]
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
}

/** a colour over another at an alpha (the rendered colour of a tint, for measuring text on it) */
export function over(fg: string, bg: string, alpha: number): string {
  const p = (h: string) => [0, 2, 4].map((i) => parseInt(h.replace('#', '').slice(i, i + 2), 16))
  const [f, b] = [p(fg), p(bg)]
  return `#${f.map((c, i) => Math.round(c * alpha + b[i]! * (1 - alpha)).toString(16).padStart(2, '0')).join('')}`
}
