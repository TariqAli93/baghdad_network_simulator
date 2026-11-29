/**
 * Phase 3 review findings in the Studio's client logic: a result is current only for the design it was computed
 * for; a failed check leaves no current result; an outdated draft keeps its base so its save answers 409; drafts are
 * not written after a save; an experiment deleted elsewhere keeps unsaved edits; generations name missing carriers.
 */
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'

vi.mock('@/api/generated/experiments/experiments', () => ({
  validateDesign: vi.fn(),
  getTraceStatus: vi.fn(),
  evaluateDesign: vi.fn(),
  saveExperiment: vi.fn(),
  getExperimentDraft: vi.fn(),
  putExperimentDraft: vi.fn(),
  deleteExperimentDraft: vi.fn(),
  createExperiment: vi.fn(),
  deleteExperiment: vi.fn(),
  renameExperiment: vi.fn(),
  saveExperimentAs: vi.fn(),
  getListExperimentsQueryKey: () => ['api', 'v1', 'experiments'],
}))

import * as api from '@/api/generated/experiments/experiments'
import { ApiError } from '@/api/http'
import { onMissing } from '@/features/studio/data'
import { DEBOUNCE_MS, isCurrent, missingFromGeneration, provideDesign, type Design } from '@/features/studio/design'
import { DRAFT_MS, draftBase, provideLifecycle, type Lifecycle } from '@/features/studio/lifecycle'
import { useStudioStore, type ExperimentConfig } from '@/features/studio/store'

const mocked = vi.mocked(api)

function config(): ExperimentConfig {
  return {
    experiment_id: 'exp-1',
    name: 'Test',
    area: 'a',
    variant: 'v',
    profile: 'preview',
    cell_size_m: 25,
    rays_per_site: 1e8,
    backend: 'cpu',
    rx_height_m: 1.5,
    radio: { coverage_threshold: -10, interference_activity: 1, noise_figure_db: 9, rain_rate_mm_h: 0 },
    carriers: [{ id: 'lte_1800', preset: 'lte_1800', frequency_hz: 1.8e9, bandwidth_hz: 20e6, selected: true }],
    stations: [
      { station_id: 'S1', x: 0, y: 0, antenna_height_m: 58, mount: 'rooftop', tx_power_dbm: 46, pattern: 'tr38901', sectors: 3, azimuth_deg: 0, downtilt_deg: 10, building_id: 'b', roof_height_m: 55, height_category: 'observed', meets_site_rule: true, enabled: true, origin: 'manual', antenna_position: 'rule', source_run: null, carriers: null },
    ],
    template: {},
    created_utc: 'T0',
    modified_utc: 'T1',
    origin: {},
    notes: '',
    schema: 1,
  }
}

const VALID = { valid: true, errors: [], warnings: [], stations: [], carriers: [], classification: null, classification_note: null, deviations: [], profiles: {}, profile: null, seconds: 0 }
const TRACES = { carriers: [{ carrier_id: 'lte_1800', transmitting: true, stations: ['S1'], jobs: 3, cached: 3, missing: 0, complete: true, estimate_seconds: 0 }], all: { jobs: 3, cached: 3, missing: 0, estimate_seconds: 0 } }

function host<T>(make: () => T): { value: T } {
  const out = {} as { value: T }
  const Host = defineComponent({
    setup() {
      out.value = make()
      return () => h('div')
    },
  })
  mount(Host, { global: { plugins: [[VueQueryPlugin, { queryClient: new QueryClient() }]] } })
  return out
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.useFakeTimers()
  vi.clearAllMocks()
  mocked.validateDesign.mockResolvedValue(VALID as never)
  mocked.getTraceStatus.mockResolvedValue(TRACES as never)
  mocked.evaluateDesign.mockImplementation(async (body) => ({ carrier: (body as { carrier: string }).carrier, evaluation_id: 'e1', generations: [], layers: [] }) as never)
  mocked.getExperimentDraft.mockResolvedValue(null as never)
  mocked.putExperimentDraft.mockResolvedValue({} as never)
  // the generated client returns a promise; a bare vi.fn() returned undefined, so the lifecycle's .catch threw an
  // unhandled rejection after the draft-deletion test (pnpm test exited 1 with every test passing)
  mocked.deleteExperimentDraft.mockResolvedValue(undefined as never)
})
afterEach(() => vi.useRealTimers())

async function settle(ms = DEBOUNCE_MS + 10): Promise<void> {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}

describe('a result is current only for its design', () => {
  it('compares the carrier and the design signature', () => {
    expect(isCurrent({ carrier: 'a' }, 'sig1', 'a', 'sig1')).toBe(true)
    expect(isCurrent({ carrier: 'a' }, 'sig1', 'a', 'sig2')).toBe(false)
    expect(isCurrent({ carrier: 'a' }, 'sig1', 'b', 'sig1')).toBe(false)
    expect(isCurrent(null, 'sig1', 'a', 'sig1')).toBe(false)
  })

  it('becomes stale at the edit (not when the next answer arrives) and after a failed check', async () => {
    const studio = useStudioStore()
    studio.load({ config: config(), sha256: 's1' })
    studio.carrier = 'lte_1800'
    const d = host<Design>(() => provideDesign()).value
    await settle()
    expect(d.current.value?.evaluation_id).toBe('e1')
    expect(d.kind(null)).toBe('current')

    studio.edit((c) => (c.radio.interference_activity = 0.5))
    expect(d.current.value).toBeNull() // at once: the shown result belongs to the previous design
    expect(d.kind(null)).toBe('stale')
    await settle()
    expect(d.kind(null)).toBe('current')

    mocked.validateDesign.mockRejectedValue(new ApiError(500, 'http_error', 'Internal Server Error'))
    studio.edit((c) => (c.radio.interference_activity = 0.4))
    await settle()
    expect(d.current.value).toBeNull()
    expect(d.kind(null)).toBe('stale')
    expect(d.refusal.value?.code).toBe('http_error')

    // a failed re-check of an unchanged design leaves no current result either
    mocked.validateDesign.mockResolvedValue(VALID as never)
    d.refresh()
    await settle()
    expect(d.kind(null)).toBe('current')
    mocked.validateDesign.mockRejectedValue(new ApiError(0, 'offline', 'The local server does not answer'))
    d.refresh()
    await settle()
    expect(d.current.value).toBeNull()
  })
})

describe('drafts', () => {
  const saved = { config: config(), sha256: 's1' }

  it('an outdated draft keeps its own base', () => {
    expect(draftBase({ base_modified_utc: 'T1', base_sha256: 's1' }, saved)).toBeNull()
    expect(draftBase({ base_modified_utc: 'T0', base_sha256: 's0' }, saved)).toEqual({ modified_utc: 'T0', sha256: 's0' })
    expect(draftBase({ base_modified_utc: 'T1', base_sha256: 's0' }, saved)).toEqual({ modified_utc: 'T1', sha256: 's0' }) // same second
    expect(draftBase({ base_modified_utc: 'T1', base_sha256: null }, saved)).toBeNull() // an older draft: by its time
  })

  it('restoring an outdated draft saves against its base, so the server answers 409', async () => {
    const studio = useStudioStore()
    studio.load(saved)
    mocked.getExperimentDraft.mockResolvedValue({ experiment_id: 'exp-1', base_modified_utc: 'T0', base_sha256: 's0', config: { ...config(), notes: 'from the draft' }, updated_at: 'u', revision: 1 } as never)
    const life = host<Lifecycle>(() => provideLifecycle()).value
    await settle(10)
    expect(life.draft.value).not.toBeNull()
    expect(life.draftOutdated.value).toBe(true)
    life.restoreDraft()
    expect(studio.config!.notes).toBe('from the draft')
    expect(studio.writeBase).toEqual({ modified_utc: 'T0', sha256: 's0' })
    mocked.saveExperiment.mockRejectedValue(new ApiError(409, 'experiment_conflict', 'changed', { current: config(), modified_utc: 'T1', sha256: 's1', difference: null }))
    expect(await life.save()).toBe(false)
    const sent = mocked.saveExperiment.mock.calls[0]![1] as { base_modified_utc: string; base_sha256: string }
    expect(sent.base_modified_utc).toBe('T0')
    expect(sent.base_sha256).toBe('s0')
    expect(life.conflict.value?.modifiedUtc).toBe('T1')
    // the autosave names the same old base (the server refuses it: a stale draft is never recreated)
    await settle(DRAFT_MS + 10)
    const draftCall = mocked.putExperimentDraft.mock.calls.at(-1)![1] as { base_modified_utc: string }
    expect(draftCall.base_modified_utc).toBe('T0')
  })

  // Phase 7 audit: undoing every edit left the draft on the server, and the next opening offered to restore edits the
  // user had taken back
  it('a draft written for edits that were all undone is deleted; a clean copy that wrote none deletes nothing', async () => {
    const studio = useStudioStore()
    studio.load(saved)
    host<Lifecycle>(() => provideLifecycle())
    studio.edit((c) => (c.notes = 'edit'))
    await settle(DRAFT_MS + 10)
    expect(mocked.putExperimentDraft).toHaveBeenCalledTimes(1)
    studio.undo()
    await settle(DRAFT_MS + 10)
    expect(studio.dirty).toBe(false)
    expect(mocked.deleteExperimentDraft).toHaveBeenCalledTimes(1)
    expect(mocked.deleteExperimentDraft.mock.calls[0]![0]).toBe('exp-1')
    // edits undone before the autosave fired: no draft was written, none is deleted
    studio.edit((c) => (c.notes = 'quick'))
    studio.undo()
    await settle(DRAFT_MS + 10)
    expect(mocked.putExperimentDraft).toHaveBeenCalledTimes(1)
    expect(mocked.deleteExperimentDraft).toHaveBeenCalledTimes(1)
  })

  it('a save aborts a draft request still in flight', async () => {
    const studio = useStudioStore()
    studio.load(saved)
    let signal: AbortSignal | undefined
    mocked.putExperimentDraft.mockImplementation((_id, _body, s) => {
      signal = s
      return new Promise(() => {}) as never
    })
    const life = host<Lifecycle>(() => provideLifecycle()).value
    studio.edit((c) => (c.notes = 'edit'))
    await settle(DRAFT_MS + 10)
    expect(signal?.aborted).toBe(false)
    mocked.saveExperiment.mockResolvedValue({ experiment_id: 'exp-1', config: { ...studio.config!, modified_utc: 'T2' }, modified_utc: 'T2', sha256: 's2', difference: null, mirror: {} } as never)
    expect(await life.save()).toBe(true)
    expect(signal?.aborted).toBe(true)
    expect(studio.writeBase).toEqual({ modified_utc: 'T2', sha256: 's2' })
  })
})

describe('other review findings', () => {
  it('an experiment deleted elsewhere keeps edited copies only', () => {
    expect(onMissing(true)).toBe('keep')
    expect(onMissing(false)).toBe('close')
  })

  it('names the carriers a generation has no result for', () => {
    const carriers = [{ id: 'nr_3500', generation: '5g' }, { id: 'nr_28000', generation: '5g' }, { id: 'lte_1800', generation: '4g' }]
    expect(missingFromGeneration('5g', ['nr_3500'], carriers)).toEqual(['nr_28000'])
    expect(missingFromGeneration('4g', ['lte_1800'], carriers)).toEqual([])
  })
})
