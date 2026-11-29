/**
 * The Phase 5 planning components: DistributePanel (the Studio mounts it: suggests stations, emits them to add as one
 * edit, ignores an answer for an older design), LosProfile (the Studio and the planning drawer mount it: asks the
 * backend for the profile of a station and a point, shows the verdict and the buildings crossed) and GeneticPanel
 * (the planning drawer: both arms on the same candidates, the heuristic note, settings checked before running).
 */
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { computed, defineComponent, h } from 'vue'

vi.mock('@/api/generated/analysis/analysis', () => ({ distributeStations: vi.fn(), candidatePool: vi.fn(), losProfile: vi.fn(), geneticPlan: vi.fn() }))
vi.mock('vuetify', () => ({ useTheme: () => ({ current: { value: { colors: { primary: '#123456', 'ink-2': '#444', 'ink-3': '#888', warning: '#c90' } } } }) }))
vi.mock('vuetify/components/VBtn', async () => {
  const { defineComponent: dc, h: hh } = await import('vue')
  return {
    VBtn: dc({
      inheritAttrs: false,
      props: { disabled: Boolean, loading: Boolean },
      emits: ['click'],
      setup(props, { attrs, slots, emit }) {
        return () => hh('button', { ...attrs, disabled: props.disabled, onClick: () => emit('click') }, slots.default?.())
      },
    }),
  }
})
// DistributePanel explains a disabled Suggest button with ExplainedAction (a tooltip only while there is a reason)
vi.mock('vuetify/components/VTooltip', async () => {
  const { defineComponent: dc, h: hh } = await import('vue')
  return { VTooltip: dc({ props: { text: { type: String, default: '' } }, setup: (p) => () => hh('span', { 'data-tooltip': p.text }) }) }
})
vi.mock('vuetify/components/VTextField', async () => {
  const { defineComponent: dc, h: hh } = await import('vue')
  return {
    VTextField: dc({
      inheritAttrs: false,
      props: { modelValue: { type: [Number, String], default: null } },
      emits: ['update:modelValue'],
      setup(props, { attrs, emit }) {
        return () => hh('input', { 'data-testid': attrs['data-testid'], value: props.modelValue, onInput: (e: Event) => emit('update:modelValue', Number((e.target as HTMLInputElement).value)) })
      },
    }),
  }
})
vi.mock('@/components/Chart.vue', () => ({ default: defineComponent({ props: { option: { type: Object, default: null } }, setup: (p) => () => h('div', { 'data-testid': 'chart', 'data-series': JSON.stringify((p.option as { series?: unknown[] })?.series?.length ?? 0) }) }) }))
const planData = { runId: 'plan-run', band: { scenario_id: 'nr_28000', target: 0.95, frequency_hz: 28e9 } }
vi.mock('@/features/planning/data', () => ({ usePlanningData: () => ({ runId: computed(() => planData.runId), band: computed(() => planData.band) }) }))

import * as api from '@/api/generated/analysis/analysis'
import DistributePanel from '@/features/planning/DistributePanel.vue'
import GeneticPanel from '@/features/planning/GeneticPanel.vue'
import LosProfile from '@/features/planning/LosProfile.vue'
import { i18n } from '@/i18n'

const mocked = vi.mocked(api)
const plugins = () => [[VueQueryPlugin, { queryClient: new QueryClient() }], i18n] as never

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
  i18n.global.locale.value = 'en'
})

const DIST = {
  carrier: 'nr_28000',
  radius: { model: 'UMa', los: false, h_bs_m: 25, max_path_loss_db: 143, limited: null },
  radius_m: 370.7,
  spacing_m: 642.1,
  max_snap_m: 321,
  points: [
    { station_id: 'S1', lon: 44.4, lat: 33.3, inside_area: true },
    { station_id: null, lon: 44.41, lat: 33.31, inside_area: true, reason: 'no eligible roof within reach' },
  ],
  stations: [{ station_id: 'S1', building_id: 'way/9', mount: 'rooftop', origin: 'plan' }],
  positions: [{ station_id: 'S1', lon: 44.4, lat: 33.3, building_id: 'way/9' }],
  added: 1,
  unplaced: 1,
  eligible_roofs: 270,
  note: 'a suggestion to edit',
  rule: 'hexagonal',
}

describe('DistributePanel.vue', () => {
  it('suggests stations with the chosen model and emits them to add as one edit', async () => {
    mocked.distributeStations.mockResolvedValue(DIST as never)
    const config = { name: 'd', stations: [] }
    const w = mount(DistributePanel, { props: { config, carrier: 'nr_28000' }, global: { plugins: plugins() } })
    await w.get('[data-testid="distribute-model"] [data-value="UMi"]').trigger('click')
    await w.get('[data-testid="distribute-model"] [data-value="UMa"]').trigger('click')
    await w.get('[data-testid="distribute-run"]').trigger('click')
    await flushPromises()
    expect(mocked.distributeStations).toHaveBeenCalledWith({ config, carrier: 'nr_28000', model: 'UMa', los: false })
    expect(w.get('[data-testid="distribute-added"]').text()).toContain('1')
    expect(w.text()).toContain('without a free eligible roof in reach: 1')
    const preview = w.emitted('preview')!.at(-1)![0] as { kind: string }[]
    expect(preview.map((p) => p.kind)).toEqual(['station', 'unplaced'])
    await w.get('[data-testid="distribute-add"]').trigger('click')
    expect(w.emitted('add')).toHaveLength(1)
    expect(w.emitted('add')![0]![0]).toEqual(DIST.stations)
    expect(w.find('[data-testid="distribute-result"]').exists()).toBe(false)     // added once, the suggestion closes
  })

  it('ignores a suggestion that arrives after the design changed', async () => {
    let answer: (v: unknown) => void = () => undefined
    mocked.distributeStations.mockReturnValue(new Promise((resolve) => (answer = resolve)) as never)
    const w = mount(DistributePanel, { props: { config: { name: 'a', stations: [] }, carrier: 'nr_28000' }, global: { plugins: plugins() } })
    await w.get('[data-testid="distribute-run"]').trigger('click')
    await w.setProps({ config: { name: 'a', stations: [{ station_id: 'S9' }] } })
    answer(DIST)
    await flushPromises()
    expect(w.find('[data-testid="distribute-result"]').exists()).toBe(false)
    expect(w.emitted('add')).toBeUndefined()
  })

  it('counts the Poisson-disk pool against the target range', async () => {
    mocked.candidatePool.mockResolvedValue({ count: 30, eligible: 270, min_spacing_m: 125, rule_spacing_m: 125, target_range: [20, 40], in_range: true, candidates: [], method: 'x' } as never)
    const w = mount(DistributePanel, { props: { config: { name: 'a', stations: [] }, carrier: 'nr_28000' }, global: { plugins: plugins() } })
    await w.get('[data-testid="distribute-pool"]').trigger('click')
    await flushPromises()
    expect(mocked.candidatePool).toHaveBeenCalledWith({ config: { name: 'a', stations: [] }, min_spacing_m: null })
    expect(w.get('[data-testid="distribute-pool-count"]').attributes('data-in-range')).toBe('true')
    expect(w.text()).toContain('30 candidates of 270 eligible roofs')
  })
})

const PROFILE = {
  station_id: 'S1',
  area: 'a',
  variant: 'v',
  distance_m: 400,
  frequency_hz: 3.5e9,
  wavelength_m: 0.0857,
  tx: [0, 0, 30],
  rx: [400, 0, 1.5],
  point_xy: [400, 0],
  rx_height_m: 1.5,
  los: false,
  fresnel_clear: false,
  min_clearance_m: -22.1,
  obstructions: [{ building_id: 'way/1', start_m: 150, end_m: 170, height_m: 40, height_category: 'observed', blocks: true, station_roof: false }],
  samples: [
    { d_m: 0, surface_m: 0, line_m: 30, fresnel_m: 0 },
    { d_m: 400, surface_m: 0, line_m: 1.5, fresnel_m: 0 },
  ],
  worst: { d_m: 170, clearance_m: -22.1, fresnel_ratio: -4.1, nu: 5.8, knife_edge_loss_db_indicative: 28.2 },
  point_inside: null,
  station_inside: 'way/0',
  assumptions: ['flat ground'],
  method: 'x',
}

describe('LosProfile.vue', () => {
  const props = { area: 'a', variant: 'v', station: { station_id: 'S1', x: 0, y: 0, antenna_height_m: 30 }, point: { x: 400, y: 0 }, frequencyHz: 3.5e9 }

  it('asks for the profile of the station and the point and shows the verdict and the blocking building', async () => {
    mocked.losProfile.mockResolvedValue(PROFILE as never)
    const w = mount(LosProfile, { props, global: { plugins: plugins() } })
    await flushPromises()
    expect(mocked.losProfile).toHaveBeenCalledWith({ area: 'a', variant: 'v', station: props.station, point: props.point, frequency_hz: 3.5e9, rx_height_m: null }, expect.anything())
    expect(w.get('[data-testid="los-profile"]').attributes('data-verdict')).toBe('blocked')
    expect(w.get('[data-testid="los-profile-obstructions"]').attributes('data-blocking')).toBe('1')
    expect(w.text()).toContain('way/1')
    expect(w.find('[data-testid="los-profile-own-roof"]').exists()).toBe(false)
    expect(w.get('[data-testid="chart"]').attributes('data-series')).toBe('5')    // surface, line, zone twice, 60 %
  })

  it('says when the own roof of the station blocks the path', async () => {
    const own = { ...PROFILE, obstructions: [{ ...PROFILE.obstructions[0], building_id: 'way/0', start_m: 0, end_m: 20, station_roof: true }] }
    mocked.losProfile.mockResolvedValue(own as never)
    const w = mount(LosProfile, { props, global: { plugins: plugins() } })
    await flushPromises()
    expect(w.get('[data-testid="los-profile-own-roof"]').text()).toContain('own roof')
    expect(w.get('[data-testid="los-profile-obstructions"]').text()).toContain('(own roof)')
  })

  it('asks for nothing without a point', async () => {
    const w = mount(LosProfile, { props: { ...props, point: null }, global: { plugins: plugins() } })
    await flushPromises()
    expect(mocked.losProfile).not.toHaveBeenCalled()
    expect(w.get('[data-testid="los-profile-empty"]').text()).toContain('Click a point')
  })
})

describe('GeneticPanel.vue', () => {
  const ANSWER = {
    run_id: 'plan-run',
    scenario: 'nr_28000',
    target: 0.95,
    interference_activity: 1,
    coverage_threshold: -5,
    overrides: {},
    todays_values: {},
    candidates: 20,
    label: 'cache',
    classification: { result: 'Custom Experiment', configuration: 'Custom Experiment', dataset: '', details: '', deviations: [], label: '', placement: '', validation: '', validation_scope: '' },
    greedy: { selected: ['site-001', 'site-004', 'site-002'], sites: 3, coverage: 0.9134, fitness: 39.63, method: 'greedy', seconds: 0.2 },
    genetic: { selected: ['site-001', 'site-002', 'site-004', 'site-007', 'site-009'], sites: 5, coverage: 0.927, fitness: 28.02, method: 'genetic algorithm seeded with the greedy solution: a heuristic, no optimality guarantee', seconds: 2.2, generations: 25, evaluations: 582, history: [39.63, 28.02], stopped_because: 'no improvement', params: { seed: 42 } },
    better: true,
    note: '',
    fitness_rule: '',
  }

  it('runs both arms on the plan and band with the recorded target and shows them side by side', async () => {
    mocked.geneticPlan.mockResolvedValue(ANSWER as never)
    const w = mount(GeneticPanel, { global: { plugins: plugins(), stubs: { ClassificationBadge: true } } })
    expect(w.text()).toContain('no optimality guarantee')
    await w.get('[data-testid="ga-run"]').trigger('click')
    await flushPromises()
    expect(mocked.geneticPlan).toHaveBeenCalledWith({ run_id: 'plan-run', scenario: 'nr_28000', target: 0.95, seed: 42, population: 40, generations: 60, patience: 15, penalty_per_point: 10 })
    expect(w.get('[data-testid="ga-result"]').attributes('data-verdict')).toBe('better')
    expect(w.get('[data-testid="ga-row-greedy"]').text()).toContain('39.63')
    expect(w.get('[data-testid="ga-row-genetic"]').text()).toContain('28.02')
    expect(w.get('[data-testid="ga-selected-greedy"]').text()).toBe('site-001, site-004, site-002')
    expect(w.text()).toContain('Seed 42')
  })

  it('does not run with a setting outside its range', async () => {
    const w = mount(GeneticPanel, { global: { plugins: plugins(), stubs: { ClassificationBadge: true } } })
    await w.get('[data-testid="ga-population"]').setValue('1')
    await w.get('[data-testid="ga-population"]').trigger('blur')        // EngField commits on leaving the field (or Enter)
    expect(w.get('[data-testid="ga-run"]').attributes('disabled')).toBeDefined()
    await w.get('[data-testid="ga-run"]').trigger('click')
    expect(mocked.geneticPlan).not.toHaveBeenCalled()
  })
})
