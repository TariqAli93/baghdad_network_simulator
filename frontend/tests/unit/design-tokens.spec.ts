/**
 * Phase 7 gate B (Atlas design system, docs/web-studio/design-system.md): the contrast of every colour pair the
 * interface draws, computed from src/styles/tokens.ts in both themes (WCAG 2): text ≥ 4.5:1 on every surface it is
 * used on, field outlines, focus rings and map marks ≥ 3:1. The CSS mirrors (main.css @theme, vuetify-settings.scss)
 * must name the tokens' values, so a token change cannot leave one side behind.
 */
import { readFileSync } from 'node:fs'

import { describe, expect, it } from 'vitest'

import { contrast, over } from '@/styles/contrast'
import { CONTRAST, elevation, FIELD_OUTLINE_OPACITY, fonts, palettes, radius, type ThemeName, vuetifyVariables } from '@/styles/tokens'

// read from disk: Vitest's CSS handling would hand a stylesheet import over empty
const here = import.meta.url // a variable: Vite rewrites a literal new URL(…, import.meta.url) into an asset URL
const source = (file: string) => readFileSync(new URL(`../../src/styles/${file}`, here), 'utf8')
const css = source('main.css')
const scss = source('vuetify-settings.scss')

const THEMES: ThemeName[] = ['light', 'dark']
type Failure = string

function below(min: number, rows: [string, number][]): Failure[] {
  return rows.filter(([, r]) => r < min).map(([what, r]) => `${what}: ${r.toFixed(2)}`)
}

describe('Atlas tokens: contrast in both themes', () => {
  for (const theme of THEMES) {
    const p = palettes[theme]

    it(`every text token reaches 4.5:1 on every surface it is used on (${theme})`, () => {
      const rows: [string, number][] = CONTRAST.text.flatMap(({ fg, on }) => on.map((bg) => [`${fg} on ${bg}`, contrast(p[fg], p[bg])] as [string, number]))
      expect(rows.length).toBeGreaterThan(80)
      expect(below(4.5, rows)).toEqual([])
    })

    it(`text on filled colours and on tints reaches 4.5:1 (${theme})`, () => {
      const fills: [string, number][] = CONTRAST.onFill.map(({ fg, on }) => [`${fg} on ${on}`, contrast(p[fg], p[on])])
      const tints: [string, number][] = CONTRAST.tint.flatMap(({ fg, alpha, tintOf, over: sheets }) =>
        sheets.map((s) => [`${fg} on ${tintOf ?? fg} ${alpha * 100} % over ${s}`, contrast(p[fg], over(p[tintOf ?? fg], p[s], alpha))] as [string, number]),
      )
      expect(below(4.5, [...fills, ...tints])).toEqual([])
    })

    it(`Vuetify's medium-emphasis text (labels, hints, subtitles) reaches 4.5:1 (${theme})`, () => {
      const medium = Number(vuetifyVariables[theme]['medium-emphasis-opacity'])
      const rows: [string, number][] = (['surface', 'surface-bright', 'surface-variant', 'surface-sunken'] as const).map((bg) => [
        `on-surface × ${medium} on ${bg}`,
        contrast(over(p['on-surface'], p[bg], medium), p[bg]),
      ])
      expect(below(4.5, rows)).toEqual([])
    })

    it(`field outlines, focus rings and map marks reach 3:1 (${theme})`, () => {
      const rows: [string, number][] = CONTRAST.nonText.flatMap(({ fg, on }) => on.map((bg) => [`${fg} on ${bg}`, contrast(p[fg], p[bg])] as [string, number]))
      // a Vuetify field's outline is the ink at FIELD_OUTLINE_OPACITY over the field's fill
      for (const bg of ['surface', 'surface-bright', 'surface-sunken', 'surface-variant'] as const) {
        rows.push([`Vuetify outline on ${bg}`, contrast(over(p.ink, p[bg], FIELD_OUTLINE_OPACITY), p[bg])])
      }
      expect(below(3, rows)).toEqual([])
    })
  }

  it('measures what it claims (WCAG 2 reference values)', () => {
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 5)
    expect(contrast('#767676', '#ffffff')).toBeCloseTo(4.54, 2)
    expect(over('#000000', '#ffffff', 0.5)).toBe('#808080')
  })
})

describe('the CSS mirrors carry the tokens', () => {
  it('vuetify-settings.scss uses the measured field outline opacity and the radius tokens', () => {
    expect(scss).toMatch(new RegExp(`\\$field-outline-opacity:\\s*${FIELD_OUTLINE_OPACITY}\\b`))
    expect(scss).toMatch(new RegExp(`\\$border-radius-root:\\s*${radius.control}px`))
    expect(scss).toMatch(/\$button-text-letter-spacing:\s*0\b/) // Arabic is never tracked
  })

  it("main.css declares the tokens' fonts, radii and both elevation levels for Tailwind", () => {
    expect(css).toContain(`--font-sans: ${fonts.text}`)
    expect(css).toContain(`--font-display: ${fonts.display}`)
    for (const [name, v] of Object.entries({ control: radius.control, card: radius.card, sheet: radius.sheet })) expect(css).toContain(`--radius-${name}: ${v}px`)
    expect(css).toMatch(/--shadow-elev-1:/)
    expect(css).toMatch(/--shadow-elev-2:/)
    for (const theme of THEMES) for (const level of [1, 2] as const) expect(css).toContain(`--bns-elev-${level}: ${elevation[theme][level]};`)
  })

  it('every palette has the same colour names in both themes', () => {
    expect(Object.keys(palettes.dark).sort()).toEqual(Object.keys(palettes.light).sort())
  })
})
