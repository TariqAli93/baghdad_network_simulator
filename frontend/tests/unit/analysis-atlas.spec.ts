/**
 * Phase 7 gate B, Analysis and Network Planning in Atlas: the shared chart helpers keep Atlas's tooltip when a chart
 * sets its own trigger and give a series that is not a scenario the backend's categorical palette in a fixed order;
 * the run index chooses one run (a listbox) or ticks several in the order chosen, the first being the reference of the
 * comparability check; and neither screen loads the old analysis sheet stylesheet any more (issue 7: one table, tab
 * and section style).
 */
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import type { RunListItem } from '@/api/generated/model'
import { seriesColor, tooltip } from '@/features/analysis/chart'
import RunIndex from '@/features/analysis/RunIndex.vue'
import { i18n } from '@/i18n'
import { baseOption } from '@/lib/chartTheme'

const colors = { ink: '#111111', 'ink-2': '#222222', 'ink-3': '#333333', surface: '#ffffff', 'surface-bright': '#fefefe', border: '#dddddd', 'border-strong': '#cccccc' }

describe('chart helpers', () => {
  it('restate the Atlas tooltip under a chart’s own trigger and formatter', () => {
    const fmt = (v: unknown) => String(v)
    const t = tooltip(colors, { trigger: 'item', valueFormatter: fmt })
    const base = baseOption(colors).tooltip as Record<string, unknown>
    expect(t.trigger).toBe('item')
    expect(t.valueFormatter).toBe(fmt)
    expect(t.backgroundColor).toBe(base.backgroundColor)
    expect(t.extraCssText).toBe(base.extraCssText)
  })

  it('colour runs and plans from the backend palette in a fixed order, never a status colour', () => {
    const palette = ['#a', '#b', '#c']
    expect([0, 1, 2, 3].map((i) => seriesColor(palette, i, '#x'))).toEqual(['#a', '#b', '#c', '#a'])
    expect(seriesColor(undefined, 2, '#x')).toBe('#x')
  })
})

function run(id: string, created: string): RunListItem {
  return {
    run_id: id,
    kind: 'multi_site',
    source: 'workspace',
    manifest_generation: 'workspace',
    mode_folder: 'development',
    created_utc: created,
    area: 'a',
    variant: 'synthetic_urban-seed42',
    profile: 'preview',
    backend: 'cpu',
    experiment_id: null,
    experiment_name: null,
    carriers: [{ id: 'nr_3500', frequency_hz: 3.5e9, bandwidth_hz: 1e8 }] as RunListItem['carriers'],
    stations: 2,
    sites: 2,
    classification: { configuration: '', dataset: '', details: '', deviations: [], label: '', placement: '', result: 'Custom Experiment', validation: '', validation_scope: '' },
    recorded_label: '',
    invalid: false,
    invalid_reason: null,
  }
}
const RUNS = [run('r1', '2026-11-28T05:40:00+00:00'), run('r2', '2026-11-27T16:28:00+00:00'), run('r3', '2026-11-26T10:00:00+00:00')]

describe('RunIndex.vue', () => {
  it('chooses one run from a listbox, with the arrow keys too', async () => {
    i18n.global.locale.value = 'en'
    const w = mount(RunIndex, { props: { runs: RUNS, mode: 'one', selected: ['r1'], title: 'Saved network runs' }, global: { plugins: [i18n] } })
    const options = w.findAll('[role="option"]')
    expect(options.map((o) => o.attributes('aria-selected'))).toEqual(['true', 'false', 'false'])
    expect(options[0]!.attributes('tabindex')).toBe('0')
    await options[2]!.trigger('click')
    expect(w.emitted('choose')![0]).toEqual(['r3'])
    await options[0]!.trigger('keydown', { key: 'ArrowDown' })
    expect(w.emitted('choose')![1]).toEqual(['r2'])
  })

  it('ticks several runs in the order chosen; the first is the reference', async () => {
    i18n.global.locale.value = 'en'
    const w = mount(RunIndex, { props: { runs: RUNS, mode: 'many', selected: ['r2', 'r1'], title: 'Saved runs' }, global: { plugins: [i18n] } })
    const rows = w.findAll('[data-run]')
    expect(rows[1]!.text()).toContain('reference')                  // r2, chosen first
    expect(rows[0]!.find('.ri__ord').text()).toBe('2')               // r1, chosen second
    await rows[2]!.find('input').setValue(true)
    expect(w.emitted('toggle')![0]).toEqual(['r3', true])
  })

  it('narrows the list with the filter', async () => {
    i18n.global.locale.value = 'en'
    const w = mount(RunIndex, { props: { runs: RUNS, mode: 'one', selected: [], title: 'Runs' }, global: { plugins: [i18n] } })
    await w.find('input[type="search"]').setValue('2026-11-26')
    expect(w.findAll('[role="option"]').map((o) => o.attributes('data-run'))).toEqual(['r3'])
  })
})

describe('one style system', () => {
  it('Analysis and Network Planning no longer import the old analysis sheet stylesheet', () => {
    const sources = import.meta.glob<string>(['../../src/features/analysis/*.{vue,ts}', '../../src/features/planning/*.{vue,ts}'], { eager: true, query: '?raw', import: 'default' })
    expect(Object.keys(sources).length).toBeGreaterThan(20)
    for (const [file, src] of Object.entries(sources)) {
      expect(src.includes('analysis/sheet.css'), file).toBe(false)
      expect(/(?<![\w-])an-(table|sect|kv|tag|swatch|facts)\b/.test(src), file).toBe(false)
    }
  })
})
