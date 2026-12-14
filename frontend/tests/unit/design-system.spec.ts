/**
 * Phase 7 gate B: Atlas's shared components and the pure helpers behind them (docs/web-studio/design-system.md):
 * the classification badge by exact codes, the engineering field's parsing and commits, the segmented control's keys
 * in both reading directions, the sheet's resize arithmetic, the label collision pass, the chart theme, and the screen
 * index's names (the visible short name is part of the accessible name, WCAG 2.5.3).
 */
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import { CLASS_CODES, classKind, classTone } from '@/components/classification'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import EngField from '@/components/EngField.vue'
import Segmented from '@/components/Segmented.vue'
import { clampSize, keyDelta, resizeDelta } from '@/components/sheets'
import StateBlock from '@/components/StateBlock.vue'
import Toggle from '@/components/Toggle.vue'
import { labelBoxes, placeLabels } from '@/features/map/labels'
import { catalogue, i18n } from '@/i18n'
import { axisStyle, themedOption } from '@/lib/chartTheme'
import { SCREENS } from '@/app/screens'
import { fonts, palettes } from '@/styles/tokens'

const global = { plugins: [i18n] }

describe('classification badge: exact result codes (issue 13)', () => {
  it('maps the six result codes of bns.analysis.classification and nothing else', () => {
    expect(Object.keys(CLASS_CODES).sort()).toEqual(
      ['Custom Experiment', 'Preliminary Simulation', 'Research Baseline · Validation Pending', 'Sensitivity Analysis', 'Simulation Results', 'Validated Research Results'].sort(),
    )
    expect(classKind('Validated Research Results')).toBe('validated')
    expect(classKind('Research Baseline · Validation Pending')).toBe('baseline')
    // text that merely contains a code word is not that class (the old badge searched the text)
    expect(classKind('Custom Experiment · Validation Pending')).toBe('notRecorded')
    expect(classKind('validated research results')).toBe('notRecorded')
    expect(classKind(null)).toBe('notRecorded')
    expect(classTone('simulation')).toBe('preliminary')
  })

  it('shows the class in the interface language, an unknown text as recorded, with a glyph', async () => {
    i18n.global.locale.value = 'en'
    const known = mount(ClassificationBadge, { props: { result: 'Sensitivity Analysis', label: 'Sensitivity Analysis · x' }, global })
    expect(known.text()).toBe('Sensitivity analysis')
    expect(known.attributes('data-class')).toBe('sensitivity')
    expect(known.attributes('title')).toBe('Sensitivity Analysis · x')
    expect(known.find('svg').exists()).toBe(true)
    const unknown = mount(ClassificationBadge, { props: { result: 'DEVELOPMENT run' }, global })
    expect(unknown.text()).toBe('DEVELOPMENT run')
    expect(unknown.classes()).toContain('cls--preliminary')
  })
})

describe('EngField', () => {
  it('commits a typed number on Enter (minus sign and decimal comma accepted), refuses text, never sends empty', async () => {
    i18n.global.locale.value = 'en'
    const w = mount(EngField, { props: { modelValue: 30, label: 'Power', unit: 'dBm' }, global })
    const input = w.find('input')
    expect(w.find('label').attributes('for')).toBe(input.attributes('id'))
    await input.setValue('−3,5')
    await input.trigger('keydown', { key: 'Enter' })
    expect(w.emitted('commit')?.[0]).toEqual([-3.5])
    expect(w.emitted('update:modelValue')?.[0]).toEqual([-3.5])

    await input.setValue('abc')
    await input.trigger('keydown', { key: 'Enter' })
    expect(w.emitted('commit')).toHaveLength(1)
    expect(input.attributes('aria-invalid')).toBe('true')
    expect(w.find('[role="alert"]').text()).toBe('Not a number: nothing was changed')

    await input.setValue('')
    await input.trigger('blur')
    expect(w.emitted('commit')).toHaveLength(1)
    expect((input.element as HTMLInputElement).value).toBe('30')
  })

  it('steps with the arrow keys (Shift: ten steps), refuses a fraction for whole numbers, shows why it is disabled', async () => {
    i18n.global.locale.value = 'en'
    const w = mount(EngField, { props: { modelValue: 10, label: 'Sectors', step: 1, integer: true }, global })
    const input = w.find('input')
    await input.trigger('keydown', { key: 'ArrowUp', shiftKey: true })
    expect(w.emitted('commit')?.[0]).toEqual([20])
    await input.setValue('2.5')
    await input.trigger('keydown', { key: 'Enter' })
    expect(w.find('[role="alert"]').text()).toBe('A whole number is needed')

    const off = mount(EngField, { props: { modelValue: 1, label: 'Tilt', disabled: true, disabledReason: 'Set by the profile' }, global })
    expect(off.find('input').attributes('disabled')).toBeDefined()
    expect(off.text()).toContain('Set by the profile')
    expect(off.find('input').attributes('aria-describedby')).toBeTruthy()
  })

  it('shows "different values" for a multi-selection and sends a typed value for all of them', async () => {
    i18n.global.locale.value = 'en'
    const w = mount(EngField, { props: { modelValue: 5, label: 'Height', mixed: true }, global })
    const input = w.find('input')
    expect(input.attributes('placeholder')).toBe('different values')
    expect((input.element as HTMLInputElement).value).toBe('')
    await input.setValue('5')
    await input.trigger('keydown', { key: 'Enter' })
    expect(w.emitted('commit')?.[0]).toEqual([5])
  })
})

describe('Segmented', () => {
  const options = [
    { value: 'a', label: 'A' },
    { value: 'b', label: 'B', disabled: true },
    { value: 'c', label: 'C' },
  ]

  it('is one radio group with one tab stop; a disabled choice is skipped', () => {
    const w = mount(Segmented, { props: { modelValue: 'a', options, label: 'View' } })
    expect(w.attributes('role')).toBe('radiogroup')
    expect(w.attributes('aria-label')).toBe('View')
    const radios = w.findAll('[role="radio"]')
    expect(radios.map((r) => r.attributes('tabindex'))).toEqual(['0', '-1', '-1'])
    expect(radios[1]!.attributes('disabled')).toBeDefined()
  })

  it('moves with the arrow keys in the reading direction', async () => {
    const ltr = mount(Segmented, { props: { modelValue: 'a', options, label: 'View' }, attachTo: document.body })
    await ltr.trigger('keydown', { key: 'ArrowRight' })
    expect(ltr.emitted('update:modelValue')?.[0]).toEqual(['c'])
    ltr.unmount()

    document.documentElement.dir = 'rtl'
    const rtl = mount(Segmented, { props: { modelValue: 'a', options, label: 'View' }, attachTo: document.body })
    await rtl.trigger('keydown', { key: 'ArrowLeft' })
    expect(rtl.emitted('update:modelValue')?.[0]).toEqual(['c'])
    await rtl.trigger('keydown', { key: 'End' })
    expect(rtl.emitted('update:modelValue')?.[1]).toEqual(['c'])
    rtl.unmount()
    document.documentElement.dir = 'ltr'
  })
})

describe('Toggle and StateBlock', () => {
  it('a switch announces its state and toggles on click', async () => {
    const w = mount(Toggle, { props: { modelValue: false, label: 'Sectors', 'onUpdate:modelValue': (v: boolean) => w.setProps({ modelValue: v }) } })
    expect(w.attributes('role')).toBe('switch')
    expect(w.attributes('aria-checked')).toBe('false')
    expect(w.attributes('aria-label')).toBe('Sectors')
    await w.trigger('click')
    await nextTick()
    expect(w.attributes('aria-checked')).toBe('true')
  })

  it('an error state is announced as an alert, the others politely', () => {
    expect(mount(StateBlock, { props: { kind: 'error', title: 'Failed' } }).attributes('role')).toBe('alert')
    const loading = mount(StateBlock, { props: { kind: 'loading', title: 'Loading' } })
    expect(loading.attributes('role')).toBe('status')
    expect(loading.attributes('aria-busy')).toBe('true')
  })
})

describe('sheet resizing in both reading directions', () => {
  it('grows towards its grip edge with the pointer', () => {
    expect(resizeDelta('inline-end', false, 30, 0)).toBe(30)
    expect(resizeDelta('inline-end', true, 30, 0)).toBe(-30) // in Arabic the end edge is on the left
    expect(resizeDelta('inline-start', false, -30, 0)).toBe(30)
    expect(resizeDelta('block-start', false, 0, -40)).toBe(40) // a bottom sheet grows upwards
    expect(resizeDelta('block-end', false, 0, 40)).toBe(40)
  })

  it('grows with the arrow towards the edge, shrinks with the opposite one, Shift for larger steps', () => {
    expect(keyDelta('inline-end', false, 'ArrowRight', false)).toBe(16)
    expect(keyDelta('inline-end', false, 'ArrowLeft', true)).toBe(-48)
    expect(keyDelta('inline-end', true, 'ArrowLeft', false)).toBe(16)
    expect(keyDelta('block-start', false, 'ArrowUp', false)).toBe(16)
    expect(keyDelta('block-start', false, 'ArrowDown', false)).toBe(-16)
    expect(keyDelta('block-start', false, 'ArrowLeft', false)).toBeNull()
    expect(clampSize(9999, 200, 620)).toBe(620)
    expect(clampSize(10.4, 0, 100)).toBe(10)
  })
})

describe('station labels without collisions', () => {
  it('takes the first free compass side and hides a label that fits nowhere, except the selection', () => {
    const lone = placeLabels([{ id: 'S1', x: 100, y: 100, width: 30, priority: 1 }])
    expect(lone.get('S1')).toBe('e')

    // S2 sits where S1's east label would be: S1 goes west
    const pair = placeLabels([
      { id: 'S1', x: 100, y: 100, width: 30, priority: 1 },
      { id: 'S2', x: 130, y: 100, width: 30, priority: 1 },
    ])
    expect(pair.get('S1')).not.toBe('e')
    const b1 = labelBoxes(100, 100, 30)[pair.get('S1')!]
    const b2 = labelBoxes(130, 100, 30)[pair.get('S2')!]
    expect(b1.x0 < b2.x1 && b2.x0 < b1.x1 && b1.y0 < b2.y1 && b2.y0 < b1.y1).toBe(false)

    // a ring of stations around one: the centre has no free side; selected, it is labelled anyway
    const ring = [
      { id: 'E', x: 125, y: 100, width: 20, priority: 1 },
      { id: 'W', x: 75, y: 100, width: 20, priority: 1 },
      { id: 'N', x: 100, y: 72, width: 20, priority: 1 },
      { id: 'S', x: 100, y: 128, width: 20, priority: 1 },
    ]
    expect(placeLabels([...ring, { id: 'C', x: 100, y: 100, width: 20, priority: 0 }]).get('C')).toBeNull()
    expect(placeLabels([...ring, { id: 'C', x: 100, y: 100, width: 20, priority: 2, always: true }]).get('C')).toBe('e')
  })
})

describe('the chart theme', () => {
  it('takes axes, tooltip and legend from the tokens in both themes; series colours stay the caller’s', () => {
    for (const theme of ['light', 'dark'] as const) {
      const c = palettes[theme] as unknown as Record<string, string>
      const series = [{ type: 'line', color: '#1f77b4', data: [[0, 0]] }]
      type Styled = { color: string; lineStyle: { color: string }; onZero: boolean; fontFamily: string }
      type Themed = {
        xAxis: { axisLabel: Styled; axisLine: Styled; name: string }
        yAxis: { splitLine: Styled }[]
        tooltip: { backgroundColor: string; textStyle: Styled }
        legend: { textStyle: Styled }
        textStyle: Styled
        series: unknown
      }
      const o = themedOption({ xAxis: { type: 'value', name: 'dB' }, yAxis: [{ type: 'value' }], series }, c) as unknown as Themed
      expect(o.xAxis.axisLabel.color).toBe(c['ink-2'])
      expect(o.xAxis.axisLine.onZero).toBe(false)
      expect(o.xAxis.name).toBe('dB')
      expect(o.yAxis[0]!.splitLine.lineStyle.color).toBe(c.border)
      expect(o.tooltip.backgroundColor).toBe(c['surface-bright'])
      expect(o.tooltip.textStyle.color).toBe(c.ink)
      expect(o.legend.textStyle.color).toBe(c['ink-2'])
      expect(o.textStyle.fontFamily).toBe(fonts.text)
      expect(o.series).toBe(series)
      expect(axisStyle(c).axisPointer).toBeTruthy()
    }
  })
})

describe('the screen index', () => {
  it('follows the workflow order, and the step number is the Alt shortcut', () => {
    expect(SCREENS.map((s) => s.key)).toEqual(['projects', 'studyArea', 'studio', 'analysis', 'planning', 'reports', 'roadmap'])
    expect(SCREENS.map((s) => s.n)).toEqual([1, 2, 3, 4, 5, 6, 7])
  })

  it('each visible short name is part of the screen’s full (accessible) name, in both languages', () => {
    for (const lang of ['ar', 'en'] as const) {
      const cat = catalogue(lang) as { nav: Record<string, string>; shell: { nav: { short: Record<string, string> } } }
      for (const s of SCREENS) {
        const full = cat.nav[s.key]!.toLowerCase()
        const short = cat.shell.nav.short[s.key]!.toLowerCase()
        expect(full, `${lang} ${s.key}`).toContain(short)
      }
    }
  })
})
