import { afterEach, describe, expect, it } from 'vitest'

import { perfEnabled, perfMark } from '@/lib/perf'

const flag = window as { __BNS_PERF__?: boolean }

afterEach(() => {
  delete flag.__BNS_PERF__
  performance.clearMarks()
})

describe('perfMark (User Timing for the on-demand performance suite)', () => {
  it('records nothing unless the suite asked for it', () => {
    expect(perfEnabled()).toBe(false)
    perfMark('grid-start', { layer: 'sinr_db' })
    expect(performance.getEntriesByName('bns:grid-start')).toHaveLength(0)
  })

  it('records a named mark with its detail when the flag is set', () => {
    flag.__BNS_PERF__ = true
    expect(perfEnabled()).toBe(true)
    perfMark('grid-start', { layer: 'sinr_db', cells: 1600 })
    const [entry] = performance.getEntriesByName('bns:grid-start') as PerformanceMark[]
    expect(entry?.entryType).toBe('mark')
    expect(entry?.detail).toEqual({ layer: 'sinr_db', cells: 1600 })
  })

  it('never throws (a detail that cannot be cloned is dropped, the mark stays)', () => {
    flag.__BNS_PERF__ = true
    expect(() => perfMark('raster-set', { fn: () => 1 } as unknown as Record<string, unknown>)).not.toThrow()
    expect(performance.getEntriesByName('bns:raster-set')).toHaveLength(1)
  })
})
