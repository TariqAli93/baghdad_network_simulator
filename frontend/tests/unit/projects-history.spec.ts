import { describe, expect, it } from 'vitest'

import type { ExperimentSummary, Job } from '@/api/generated/model'
import { compareRoute, experimentState, reopenable, reportUrl, selectedCarriers } from '@/features/projects/history'

const job = (id: string, state: string) => ({ job_id: `${id}-${state}`, state, experiment: { id, name: id } }) as unknown as Job
const exp = (id: string, runs: number) => ({ experiment_id: id, runs, carriers: [] }) as unknown as ExperimentSummary

describe('projects history', () => {
  it('gives the legacy History state of an experiment', () => {
    const jobs = [job('a', 'running'), job('b', 'queued'), job('c', 'completed'), job('d', 'cancelling')]
    expect(experimentState(exp('a', 0), jobs)).toBe('running')
    expect(experimentState(exp('d', 2), jobs)).toBe('running')
    expect(experimentState(exp('b', 3), jobs)).toBe('queued')
    expect(experimentState(exp('c', 1), jobs)).toBe('completed')
    expect(experimentState(exp('e', 0), jobs)).toBe('ready')
  })

  it('runs again the selected carriers of the saved experiment', () => {
    const e = { carriers: [{ id: 'lte_1800', selected: true }, { id: 'nr_3500', selected: false }, { id: 'c6g_8000', selected: true }] } as unknown as ExperimentSummary
    expect(selectedCarriers(e)).toEqual(['lte_1800', 'c6g_8000'])
  })

  it('opens Analysis with two or more runs in the route query', () => {
    expect(compareRoute(['r1'])).toBeNull()
    expect(compareRoute(['r1', 'r1'])).toBeNull()
    expect(compareRoute(['r1', 'r2', 'r1', 'r3'])).toEqual({ path: '/analysis', query: { runs: 'r1,r2,r3' } })
  })

  it('links the printable report in the interface language', () => {
    expect(reportUrl('multi_site-x+y', 'en')).toBe('/api/v1/runs/multi_site-x%2By/report?lang=en')
    expect(reportUrl('r', 'ar')).toBe('/api/v1/runs/r/report?lang=ar')
    expect(reportUrl('r', 'fr')).toBe('/api/v1/runs/r/report?lang=ar')
  })

  it('offers "open as experiment" for network runs only (the core decides the rest)', () => {
    expect(reopenable({ kind: 'multi_site' })).toBe(true)
    expect(reopenable({ kind: 'site_plan' })).toBe(true)
    expect(reopenable({ kind: 'single_site' })).toBe(false)
  })
})
