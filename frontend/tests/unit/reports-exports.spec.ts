import { describe, expect, it, vi } from 'vitest'

import type { ParameterSourceOut } from '@/api/generated/model'
import { downloadArtifact, formatBytes, gridChoices, sourceGroups, splitGrid, valueText } from '@/features/reports/exports'

describe('reports exports helpers', () => {
  it('formats byte counts with binary prefixes', () => {
    expect(formatBytes(512)).toBe('512 B')
    expect(formatBytes(2048)).toBe('2.0 KiB')
    expect(formatBytes(7 * 1024 * 1024 + 1)).toBe('7.0 MiB')
    expect(formatBytes(null)).toBe('—')
  })

  it('lists carrier grids before generation grids and splits a choice back', () => {
    const g = gridChoices([
      { carrier: 'generation_5g', layer: 'sinr_db' },
      { carrier: 'nr_3500', layer: 'sinr_db' },
      { carrier: 'nr_3500.f3550b100', layer: 'rate_bps' },
    ])
    expect(g.map((x) => x.value)).toEqual(['nr_3500/sinr_db', 'nr_3500.f3550b100/rate_bps', 'generation_5g/sinr_db'])
    expect(g[2]!.generation).toBe(true)
    expect(splitGrid('nr_3500.f3550b100/rate_bps')).toEqual({ carrier: 'nr_3500.f3550b100', layer: 'rate_bps' })
  })

  it('downloads an artifact through an anchor with its file name', () => {
    const spy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    downloadArtifact({ url: '/api/v1/artifacts/export-abc', filename: 'run.zip' })
    const clicked = spy.mock.contexts[0] as HTMLAnchorElement
    spy.mockRestore()
    expect(clicked.getAttribute('href')).toBe('/api/v1/artifacts/export-abc')
    expect(clicked.download).toBe('run.zip')
    expect(document.body.contains(clicked)).toBe(false)
  })

  it('groups parameter rows by entity in the backend order and prints values as configured', () => {
    const row = (entity: ParameterSourceOut['entity'], field: string) => ({ entity, field }) as ParameterSourceOut
    const groups = sourceGroups([row('radio_system', 'a'), row('scenario', 'x'), row('radio_system', 'b')])
    expect(groups.map((g) => [g.entity, g.rows.map((r) => r.field)])).toEqual([
      ['radio_system', ['a', 'b']],
      ['scenario', ['x']],
    ])
    expect(valueText(46)).toBe('46')
    expect(valueText({ lte_1800: 1 })).toBe('{"lte_1800":1}')
    expect(valueText(null)).toBe('—')
  })
})
