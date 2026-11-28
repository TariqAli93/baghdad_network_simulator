import { describe, expect, it } from 'vitest'

import { evaluationRows, progress } from '@/features/study-area/statistics'

describe('study area statistics helpers', () => {
  it('turns aggregate evaluation values into rows', () => {
    expect(evaluationRows({ buildings: 1194, share: 0.7922333436, match_kinds: { merged: 568, split: 101 } })).toEqual([
      { key: 'buildings', value: '1194' },
      { key: 'share', value: '0.7922' },
      { key: 'match_kinds', value: 'merged 568, split 101' },
    ])
    expect(evaluationRows(null)).toEqual([])
  })

  it('keeps observation progress within 0..1', () => {
    expect(progress(2, 4)).toBe(0.5)
    expect(progress(5, 4)).toBe(1)
    expect(progress(0, 0)).toBe(0)
  })
})
