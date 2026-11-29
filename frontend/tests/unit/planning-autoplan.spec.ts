/**
 * AutoPlan.vue, the automatic planning of a design that the Studio mounts: it asks the backend whether the design can
 * be planned from the cache, refuses with the count of missing traces (never tracing), runs the greedy with the
 * research-baseline target and emits the plan to keep (the stations as the core switched them).
 */
/* eslint-disable vue/one-component-per-file -- two stand-ins for Vuetify controls */
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api/generated/analysis/analysis', () => ({ getAutoPlanStatus: vi.fn(), autoPlanDesign: vi.fn() }))
// Vuetify's two controls (auto-imported by the SFC) as plain elements: the component's behaviour is under test, and
// Vuetify's style modules cannot load in the unit-test runner
vi.mock('vuetify/components/VBtn', async () => {
  const { defineComponent, h } = await import('vue')
  return {
    VBtn: defineComponent({
      inheritAttrs: false,
      props: { disabled: Boolean, loading: Boolean },
      emits: ['click'],
      setup(props, { attrs, slots, emit }) {
        return () => h('button', { ...attrs, disabled: props.disabled, onClick: () => emit('click') }, slots.default?.())
      },
    }),
  }
})
// AutoPlan explains an unavailable action with ExplainedAction (a Vuetify tooltip only while there is a reason)
vi.mock('vuetify/components/VTooltip', async () => {
  const { defineComponent, h } = await import('vue')
  return { VTooltip: defineComponent({ props: { text: { type: String, default: '' } }, setup: (p) => () => h('span', { 'data-tooltip': p.text }) }) }
})
vi.mock('vuetify/components/VTextField', async () => {
  const { defineComponent, h } = await import('vue')
  return {
    VTextField: defineComponent({
      inheritAttrs: false,
      props: { modelValue: { type: [Number, String], default: null } },
      setup(props, { attrs }) {
        return () => h('input', { 'data-testid': attrs['data-testid'], value: props.modelValue })
      },
    }),
  }
})

import * as api from '@/api/generated/analysis/analysis'
import type { AutoPlan as Plan, AutoPlanStatus } from '@/api/generated/model'
import AutoPlan from '@/features/planning/AutoPlan.vue'
import type { KeptPlan } from '@/features/planning/reevaluate'
import { i18n } from '@/i18n'

const mocked = vi.mocked(api)
const STATUS: AutoPlanStatus = { carrier: 'nr_3500', available: true, candidates: ['S1', 'S2', 'S3'], jobs: 9, cached: 9, missing: 0, complete: true, baseline_target: 0.95, ranges: { coverage_target: [0.5, 1] }, method: 'greedy' }
const PLAN = {
  carrier_id: 'nr_3500',
  candidates: ['S1', 'S2', 'S3'],
  selected: ['S2', 'S3'],
  coverage_after: [0.8, 0.96],
  target: 0.95,
  target_reached: true,
  stopped_because: 'target reached',
  stopped_because_ar: 'target reached',
  steps: [{ step: 1, before: 0, coverage_with: { S1: 0.5, S2: 0.8, S3: 0.7 } }],
  degrading_additions: [],
  traces: 9,
  method: 'greedy',
  label: 'evaluated from the cache (not a saved run)',
  radio: {},
  patch: { S1: { nr_3500: false }, S2: { nr_3500: true }, S3: { nr_3500: true } },
  kept_stations: [{ station_id: 'S1', enabled: false }, { station_id: 'S2', enabled: true }, { station_id: 'S3', enabled: true }],
  note: '',
} as unknown as Plan

function render(config: Record<string, unknown> | null = { name: 'x', stations: [] }) {
  i18n.global.locale.value = 'en'
  return mount(AutoPlan, {
    props: { config, carrier: 'nr_3500' },
    global: { plugins: [[VueQueryPlugin, { queryClient: new QueryClient() }], i18n] },
  })
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
})

describe('AutoPlan.vue', () => {
  it('refuses with the count of missing traces and offers no planning', async () => {
    mocked.getAutoPlanStatus.mockResolvedValue({ ...STATUS, complete: false, cached: 6, missing: 3 } as never)
    const w = render()
    await flushPromises()
    expect(w.get('[data-testid="auto-plan"]').attributes('data-state')).toBe('missing')
    expect(w.get('[data-testid="auto-plan-missing"]').text()).toContain('3 of 9')
    expect(w.find('[data-testid="auto-plan-run"]').exists()).toBe(false)
    expect(mocked.autoPlanDesign).not.toHaveBeenCalled()
  })

  it('needs more than one transmitter', async () => {
    mocked.getAutoPlanStatus.mockResolvedValue({ ...STATUS, available: false } as never)
    const w = render()
    await flushPromises()
    expect(w.find('[data-testid="auto-plan-unavailable"]').exists()).toBe(true)
  })

  it('plans with the baseline target and emits the stations the core switched on', async () => {
    mocked.getAutoPlanStatus.mockResolvedValue(STATUS as never)
    mocked.autoPlanDesign.mockResolvedValue(PLAN as never)
    const w = render()
    await flushPromises()
    await w.get('[data-testid="auto-plan-run"]').trigger('click')
    await flushPromises()
    expect(mocked.autoPlanDesign).toHaveBeenCalledWith({ config: { name: 'x', stations: [] }, carrier: 'nr_3500', target: 0.95 })
    expect(w.get('[data-testid="auto-plan-selected"]').text()).toBe('S2, S3')
    await w.get('[data-testid="auto-plan-keep"]').trigger('click')
    const kept = w.emitted('keep')![0]![0] as KeptPlan
    expect(kept.selected).toEqual(['S2', 'S3'])
    expect(kept.patch).toEqual({ S1: { nr_3500: false }, S2: { nr_3500: true }, S3: { nr_3500: true } })
  })

  it('ignores a plan that arrives after the design changed', async () => {
    mocked.getAutoPlanStatus.mockResolvedValue(STATUS as never)
    let answer: (v: unknown) => void = () => undefined
    mocked.autoPlanDesign.mockReturnValue(new Promise((resolve) => (answer = resolve)) as never)
    const w = render()
    await flushPromises()
    await w.get('[data-testid="auto-plan-run"]').trigger('click')
    await w.setProps({ config: { name: 'x', stations: [{ station_id: 'S9' }] } })      // an edit meanwhile
    answer(PLAN)
    await flushPromises()
    expect(w.find('[data-testid="auto-plan-result"]').exists()).toBe(false)
    expect(w.emitted('keep')).toBeUndefined()
  })

  it('shows nothing to plan without a design', async () => {
    const w = render(null)
    await flushPromises()
    expect(mocked.getAutoPlanStatus).not.toHaveBeenCalled()
    expect(w.text()).toContain('No design or carrier')
  })
})
