/**
 * Phase 7 gate B, Reports & Export: the report preview's Atlas stylesheet (issue 9: only the look changes; colours
 * come from the tokens, the classification colour by the exact code, print in the light palette; the report's own
 * content and stylesheet stay), the reasons of unavailable exports, the run pickers' classification by exact codes
 * (issue 13), and the sections list without inputs (functional audit F12).
 */
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import type { RunListItem } from '@/api/generated/model'
import ReportContents from '@/features/reports/ReportContents.vue'
import { busyReason, dpiReason, figureReason, geotiffReason } from '@/features/reports/reasons'
import { applyReportCss, reportCss, STYLE_ID, triplet } from '@/features/reports/reportTheme'
import { classText, evidenceRunOption, reportRunOption } from '@/features/reports/runText'
import { REPORT_SECTIONS } from '@/features/reports/sections'
import { i18n } from '@/i18n'
import { fonts, palettes } from '@/styles/tokens'

const t = i18n.global.t as unknown as (key: string, values?: Record<string, unknown>) => string

describe('the report preview as an Atlas document (issue 9)', () => {
  it('writes token colours as triplets', () => {
    expect(triplet('#1a1e23')).toBe('26, 30, 35')
    expect(triplet('#fff')).toBe('255, 255, 255')
  })

  it('takes every colour from the theme palette, the print palette and the run class; no other colour', () => {
    const css = reportCss('dark', palettes.dark, palettes.light, 'custom')
    expect(css).toContain(`--a-ink: ${triplet(palettes.dark.ink)};`)
    expect(css).toContain(`--a-cls: ${triplet(palettes.dark['class-custom'])};`)
    expect(css).toMatch(new RegExp(`@media print \\{ :root \\{ color-scheme: light; [^}]*--a-ink: ${triplet(palettes.light.ink)};`))
    expect(css).toContain(fonts.text)
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b/i) // no literal colour
    expect(css).not.toMatch(/rgb\(var\(--[a-z0-9-]+\) *\//) // never rgb(var(--x) / a)
    expect(css).not.toContain('!important')
  })

  it('colours the classification banner by the exact class (Simulation Results in the preliminary tone)', () => {
    expect(reportCss('light', palettes.light, palettes.light, 'simulation')).toContain(`--a-cls: ${triplet(palettes.light['class-preliminary'])};`)
    expect(reportCss('light', palettes.light, palettes.light, 'baseline')).toContain(`--a-cls: ${triplet(palettes.light['class-baseline'])};`)
  })

  it('adds one stylesheet after the report’s own, and leaves the report’s content alone', () => {
    const html = `<!doctype html><html lang="ar" dir="rtl"><head><style>body{color:#1b1b19}</style></head><body>
      <div class='label'>Custom Experiment<span>details</span></div><h1>t</h1><table><tr><td class='num ltr' data-value='0.5'>50.0 %</td></tr></table></body></html>`
    const doc = new DOMParser().parseFromString(html, 'text/html')
    const before = doc.body.innerHTML
    applyReportCss(doc, 'a{}')
    applyReportCss(doc, 'b{}')
    const styles = doc.head.querySelectorAll('style')
    expect(styles).toHaveLength(2)
    expect(styles[0]!.textContent).toBe('body{color:#1b1b19}')
    expect(doc.getElementById(STYLE_ID)?.textContent).toBe('b{}')
    expect(doc.body.innerHTML).toBe(before)
  })
})

describe('why an export is unavailable', () => {
  it('one export at a time: the others say so; the running one shows its own progress', () => {
    expect(busyReason(null, 'zip', t)).toBeNull()
    expect(busyReason('zip', 'zip', t)).toBeNull()
    expect(busyReason('zip', 'csv', t)).toBe(t('reports.reasons.busy'))
  })

  it('a GeoTIFF needs a recorded grid, a figure a figure the backend can redraw', () => {
    expect(geotiffReason(null, null, 0, t)).toBe(t('reports.reasons.noGrid'))
    expect(geotiffReason(null, null, 3, t)).toBe(t('reports.reasons.pickGrid'))
    expect(geotiffReason(null, 'nr_3500/sinr_db', 3, t)).toBeNull()
    expect(figureReason(null, null, 0, t)).toBe(t('reports.reasons.noFigure'))
    expect(figureReason('report', 'map-sinr_db', 2, t)).toBe(t('reports.reasons.busy'))
    expect(dpiReason('svg', t)).toBe(t('reports.reasons.svgDpi'))
    expect(dpiReason('png', t)).toBeNull()
  })
})

describe('run pickers name the classification by its exact code (issue 13)', () => {
  const run = (result: string, invalid = false): RunListItem =>
    ({
      run_id: 'r1',
      kind: 'multi_site',
      created_utc: '2026-11-29T02:49:24+00:00',
      profile: 'standard',
      variant: 'synthetic_urban-seed42',
      invalid,
      carriers: [{}, {}],
      classification: { result },
    }) as unknown as RunListItem

  it('translates the six codes and shows any other text as recorded', () => {
    i18n.global.locale.value = 'en'
    expect(classText('Simulation Results', t)).toBe(t('classification.simulation'))
    expect(classText('Research Baseline · Validation Pending', t)).toBe(t('classification.baseline'))
    // a text that merely contains a word of a code is not that class
    expect(classText('not validated yet', t)).toBe('not validated yet')
  })

  it('builds the Reports and the Roadmap options', () => {
    i18n.global.locale.value = 'en'
    expect(reportRunOption(run('Custom Experiment'), t)).toMatchObject({ value: 'r1', title: '2026-11-29 02:49 · multi_site · standard', ltr: true })
    expect(reportRunOption(run('Custom Experiment'), t).subtitle).toBe(`${t('classification.custom')} · synthetic_urban-seed42`)
    expect(reportRunOption(run('Custom Experiment', true), t).subtitle).toBe(`${t('reports.invalidated')} · synthetic_urban-seed42`)
    expect(evidenceRunOption(run('Simulation Results'), t).subtitle).toBe(`${t('classification.simulation')} · synthetic_urban-seed42 · carriers: 2`)
  })
})

describe('the sections every report holds (F12)', () => {
  it('are a list with check marks, never inputs', () => {
    i18n.global.locale.value = 'ar'
    const w = mount(ReportContents, { props: { outline: null, active: -1, loading: false }, global: { plugins: [i18n] } })
    const list = w.get('[data-testid="report-sections"]')
    expect(list.findAll('li')).toHaveLength(REPORT_SECTIONS.length)
    expect(REPORT_SECTIONS).toHaveLength(11)
    expect(list.findAll('input')).toHaveLength(0)
  })

  it('lists the rendered report’s headings as jumps, the one in view marked', async () => {
    i18n.global.locale.value = 'en'
    const outline = { sections: [{ index: 0, title: 'Configuration', lang: 'en' }, { index: 1, title: 'Scientific limitations', lang: 'en' }], limitations: [], label: null, lang: 'en' }
    const w = mount(ReportContents, { props: { outline, active: 1, loading: false }, global: { plugins: [i18n] } })
    const links = w.findAll('[data-testid="report-contents"] button')
    expect(links.map((b) => b.attributes('aria-current'))).toEqual([undefined, 'location'])
    await links[0]!.trigger('click')
    expect(w.emitted('go')?.[0]).toEqual([0])
  })
})

describe('identifiers in the Reports side panel', () => {
  it('break only after an underscore, a hyphen or a plus, never inside a word', async () => {
    const { identParts } = await import('@/features/reports/runText')
    expect(identParts('tahrir_bab_al_sharqi_study')).toEqual(['tahrir_', 'bab_', 'al_', 'sharqi_', 'study'])
    expect(identParts('synthetic_urban_low-seed42+fp_3d_globfp').join('')).toBe('synthetic_urban_low-seed42+fp_3d_globfp')
    expect(identParts('synthetic_urban_low-seed42+fp_3d_globfp')).toContain('seed42+')
    expect(identParts('osm')).toEqual(['osm'])
  })
})
