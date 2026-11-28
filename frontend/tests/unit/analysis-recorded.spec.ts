import { describe, expect, it } from 'vitest'

import { curvePoints, curvesAt, rmseSeries } from '@/features/analysis/recorded'

describe('recorded analyses', () => {
  it('give the RMSE per band for one model and LOS class, null where nothing is recorded', () => {
    const rows = [
      { model: 'UMa', scenario_id: 'nr_3500', class: 'LOS', rmse_db: 5.1 },
      { model: 'UMa', scenario_id: 'nr_28000', class: 'LOS', rmse_db: 6.3 },
      { model: 'UMi', scenario_id: 'nr_3500', class: 'LOS', rmse_db: 4.0 },
    ]
    expect(rmseSeries(rows, 'UMa', 'LOS', ['nr_3500', 'nr_28000', 'lte_1800'])).toEqual([5.1, 6.3, null])
    expect(rmseSeries(rows, 'UMa', 'NLOS', ['nr_3500'])).toEqual([null])
  })

  it('draw coverage against the threshold in percent, at the recorded load (the reference threshold is the record’s)', () => {
    const curves = [
      { load: 1, reference_thresholds_db: [-10], scenarios: [{ scenario: 'nr_3500', thresholds_db: [-10, 0], all_sites: [0.9, 0.7], site_1_alone: [0.5, 0.25] }] },
      { load: 0.5, reference_thresholds_db: [-10], scenarios: [] },
    ]
    expect(curvesAt(curves, 0.5)!.load).toBe(0.5)
    expect(curvesAt(curves, 0.2)!.load).toBe(1)
    expect(curvesAt([], 1)).toBeNull()
    expect(curvePoints(curves[0]!.scenarios[0]!, 'all')).toEqual([[-10, 90], [0, 70]])
    expect(curvePoints(curves[0]!.scenarios[0]!, 'site1')).toEqual([[-10, 50], [0, 25]])
  })
})
