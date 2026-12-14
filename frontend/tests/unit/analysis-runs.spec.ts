import { describe, expect, it } from 'vitest'

import type { RunDetail, RunListItem } from '@/api/generated/model'
import { classKind, configRows, coverageShare, criterion, defaultBandRun, networkRuns, reportableRuns } from '@/features/analysis/runs'
import { ghz, stamp } from '@/lib/format'

function item(over: Partial<RunListItem>): RunListItem {
  return {
    run_id: 'r',
    kind: 'multi_site',
    source: 'workspace',
    manifest_generation: 'workspace',
    mode_folder: 'development',
    created_utc: '2026-11-27T10:00:00+00:00',
    area: 'a',
    variant: 'v',
    profile: 'preview',
    backend: 'cpu',
    experiment_id: null,
    experiment_name: null,
    carriers: [],
    stations: 1,
    sites: 1,
    classification: { configuration: '', dataset: '', details: '', deviations: [], label: '', placement: '', result: 'Custom Experiment', validation: '', validation_scope: '' },
    recorded_label: '',
    invalid: false,
    invalid_reason: null,
    ...over,
  }
}

const carrier = { id: 'c', frequency_hz: 3.5e9, bandwidth_hz: 1e8 }

describe('run lists', () => {
  it('offer valid multi-site runs newest first', () => {
    const list = [
      item({ run_id: 'old', created_utc: '2026-11-26T10:00:00+00:00' }),
      item({ run_id: 'plan', kind: 'site_plan' }),
      item({ run_id: 'bad', invalid: true, created_utc: '2026-11-28T10:00:00+00:00' }),
      item({ run_id: 'new', created_utc: '2026-11-27T12:00:00+00:00' }),
    ]
    expect(networkRuns(list).map((r) => r.run_id)).toEqual(['new', 'old'])
  })

  it('list reportable runs with invalidated runs last', () => {
    const list = [item({ run_id: 'bad', invalid: true, created_utc: '2026-11-28T10:00:00+00:00' }), item({ run_id: 'ok' }), item({ run_id: 'x', kind: 'tr38901' })]
    expect(reportableRuns(list).map((r) => r.run_id)).toEqual(['ok', 'bad'])
  })

  it('default a band comparison to the newest run with several carriers', () => {
    const list = [item({ run_id: 'one', carriers: [carrier] }), item({ run_id: 'five', carriers: [carrier, carrier] })]
    expect(defaultBandRun(list)?.run_id).toBe('five')
    expect(defaultBandRun([list[0]!])?.run_id).toBe('one')
  })
})

describe('formatting', () => {
  it('shows the recorded SINR criterion', () => {
    expect(criterion({ coverage_definition: 'snr_db', coverage_threshold: -10 })).toBe('SINR ≥ −10 dB')
    expect(criterion({ coverage_definition: null })).toBeNull()
  })

  it('shows the received-power and combined criteria', () => {
    expect(criterion({ coverage_definition: 'rx_power_dbm', rx_power_threshold_dbm: -100 })).toBe('Rx ≥ −100 dBm')
    expect(criterion({ coverage_definition: 'rx_power_dbm', coverage_threshold: -95 })).toBe('Rx ≥ −95 dBm')
    expect(criterion({ coverage_definition: 'combined', sinr_threshold_db: -6, rx_power_threshold_dbm: -100 })).toBe('SINR ≥ −6 dB & Rx ≥ −100 dBm')
    expect(criterion({ coverage_definition: 'combined', sinr_threshold_db: -6 })).toBeNull()
  })

  it('tells a coverage share that was not set from one an older run did not record', () => {
    expect(coverageShare({ coverage_sinr_fraction: 0.5 }, 'coverage_sinr_fraction')).toEqual({ kind: 'value', value: 0.5 })
    expect(coverageShare({ coverage_rx_power_fraction: null }, 'coverage_rx_power_fraction')).toEqual({ kind: 'notSet' })
    expect(coverageShare({}, 'coverage_combined_fraction')).toEqual({ kind: 'notRecorded' })
  })

  it('formats carriers and timestamps', () => {
    expect(ghz(3.5e9)).toBe('3.5')
    expect(ghz(3.55e9)).toBe('3.55')
    expect(stamp('2026-11-27T16:28:21+00:00')).toBe('2026-11-27 16:28')
  })

  it('maps the recorded classification like the badge', () => {
    expect(classKind('Custom Experiment')).toBe('custom')
    expect(classKind('Research Baseline · Validation Pending')).toBe('baseline')
    expect(classKind('Validated Research Results')).toBe('validated')
    expect(classKind('Simulation Results')).toBe('preliminary')
  })
})

describe('configRows', () => {
  const run = (over: Partial<RunDetail>): RunDetail =>
    ({
      area: { name: 'study', variant: 'synthetic', scene_fingerprint: 'abcdef0123456789', role: null, approved: null, fit_for_research: null, center_lat: null, center_lon: null, center_source: '' },
      grid: { center_xy: [0, 0], size_xy: [1000, 1000], cell_size_m: 25, height_m: 1.5, shape: [40, 40] },
      profile: { name: 'preview', cell_size_m: 25, rays_per_site: 1e8 },
      backend: { name: 'cpu', variant: 'llvm' },
      mode: 'development',
      stations: [],
      ...over,
    }) as unknown as RunDetail

  it('marks only the fields that differ', () => {
    const rows = configRows(run({}), run({ profile: { name: 'standard', cell_size_m: 10, rays_per_site: 1e9 } }))
    expect(rows.filter((r) => !r.same).map((r) => r.key)).toEqual(['profile'])
    expect(rows.find((r) => r.key === 'profile')?.b).toBe('standard · 10 m · 1e9')
  })
})
