import { describe, expect, it } from 'vitest'

import type { ExperimentTemplate } from '@/api/generated/model'
import { issueText } from '@/features/studio/issues'
import { templateName, templateTitle } from '@/features/studio/templates'
import { i18n } from '@/i18n'

type Loose = { t: (k: string, v?: Record<string, unknown>) => string; te: (k: string) => boolean; locale: { value: string } }

/** the application's translations in one language (the app's own i18n instance) */
function translator(lang: 'ar' | 'en') {
  const g = i18n.global as unknown as Loose
  g.locale.value = lang
  return { t: (k: string, v?: Record<string, unknown>) => g.t(k, v ?? {}), te: (k: string) => g.te(k) }
}

const warning = {
  code: 'carrier_outside_wrc27',
  message: 'core text',
  station: null,
  carrier: 'c6g_8000.f8450b200',
  values: { channel_low_mhz: 8350, channel_high_mhz: 8550, nearest_low_mhz: 7750, nearest_high_mhz: 8400, region: 1, source: 'ITU-RES256' },
}

describe('the WRC-27 band warning (A6)', () => {
  it('is worded from its code and values in both languages, with the band, the nearest band and the source', () => {
    for (const lang of ['en', 'ar'] as const) {
      const { t, te } = translator(lang)
      const text = issueText(t, te, warning)
      expect(text).not.toBe('core text')
      for (const part of ['c6g_8000.f8450b200', '8350', '8550', '7750', '8400', 'ITU-RES256']) expect(text).toContain(part)
    }
  })
})

describe('new-experiment templates (A13)', () => {
  const base = { kind: 'baseline', parameter: null, value: null, approved: null } as unknown as ExperimentTemplate
  const rain = { kind: 'sensitivity', parameter: 'rain_rate_mm_h', value: 18.6, approved: true } as unknown as ExperimentTemplate

  it('names the research baseline and a recorded rain case with its approval state', () => {
    const { t } = translator('en')
    expect(templateTitle(t, base)).toContain('Research baseline')
    expect(templateTitle(t, rain)).toBe('Sensitivity: rain 18.6 mm/h · approved as a sensitivity case')
    expect(templateTitle(t, { ...rain, approved: false })).toContain('not approved')
    expect(templateName(t, rain)).toBe('Sensitivity: rain 18.6 mm/h')
    expect(templateName(t, base)).toBe('Research baseline')
  })
})

describe('the open-ground antenna height bound (Phase 5 review)', () => {
  const station = { code: 'hypothetical_height_range', message: 'core text', station: 'H1', carrier: null, values: { height_m: 1e300, max_m: 60 } }
  const template = { ...station, code: 'template_hypothetical_height_range', station: null, values: { height_m: 75, max_m: 60 } }

  it('is worded from its code and values in both languages, with the station, the height and the scene extent', () => {
    for (const lang of ['en', 'ar'] as const) {
      const { t, te } = translator(lang)
      const text = issueText(t, te, station)
      expect(text).not.toBe('core text')
      for (const part of ['H1', '1e+300', '60']) expect(text).toContain(part)
      const own = issueText(t, te, template)
      expect(own).not.toBe('core text')
      for (const part of ['75', '60']) expect(own).toContain(part)
    }
  })
})
