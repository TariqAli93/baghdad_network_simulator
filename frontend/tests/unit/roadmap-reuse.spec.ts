import { describe, expect, it } from 'vitest'

import type { SiteReuseRow } from '@/api/generated/model'
import { pointsText, reuseView } from '@/features/roadmap/reuse'

const row = (run: string, c6: string) => ({ run, carrier_6g: { id: c6 } }) as unknown as SiteReuseRow

describe('5G site reuse view', () => {
  const rows = [row('best', 'c6g_8000'), row('best', 'c6g_15000'), row('other', 'c6g_8000')]

  it('shows the evidence run when it qualifies', () => {
    const v = reuseView(rows, 'other')
    expect(v.rows.map((r) => r.run)).toEqual(['other'])
    expect(v.fromEvidenceRun).toBe(true)
    expect(v.otherRuns).toBe(1)
  })

  it('falls back to the backend order (best class, newest) otherwise', () => {
    const v = reuseView(rows, 'not-qualifying')
    expect(v.rows.map((r) => r.carrier_6g.id)).toEqual(['c6g_8000', 'c6g_15000'])
    expect(v.fromEvidenceRun).toBe(false)
  })

  it('is empty without a qualifying run (never a value of its own)', () => {
    expect(reuseView([], 'x')).toEqual({ rows: [], fromEvidenceRun: false, otherRuns: 0 })
    expect(reuseView(undefined, null).rows).toEqual([])
  })

  it('prints coverage changes in percentage points', () => {
    expect(pointsText(-0.0105)).toBe('−1.1')
    expect(pointsText(0.005)).toBe('+0.5')
    expect(pointsText(0)).toBe('0.0')
    expect(pointsText(null)).toBeNull()
  })
})
