/**
 * Phase 7 gate B: the Study Area's live field (LiveField.vue) keeps the new-area proposal live while typing (A6) without
 * ever sending a value the user did not type: text that is not a number is refused and sends null (never 0), a cleared
 * field sends null, what is being typed is never reformatted, and a value set elsewhere (a copied boundary) is shown.
 * The Projects page's address (?view=) names one of its studio-wide pages or the project.
 */
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import { activeJobs, viewOf } from '@/features/projects/util'
import LiveField from '@/features/study-area/LiveField.vue'
import { i18n } from '@/i18n'

function field(modelValue: number | string | null, kind: 'number' | 'integer' | 'text' = 'number') {
  const sent: unknown[] = []
  const w = mount(LiveField, {
    props: { modelValue, label: 'Width', unit: 'm', kind, testid: 'num-width', 'onUpdate:modelValue': (v: unknown) => sent.push(v) },
    global: { plugins: [i18n] },
  })
  return { w, sent, input: () => w.get('[data-testid="num-width"] input') }
}

describe('LiveField (the new-area form, the observation editor)', () => {
  it('sends each typed number at once, as a number', async () => {
    const { input, sent } = field(1000)
    await input().setValue('640')
    expect(sent).toEqual([640])
  })

  it('keeps what is being typed (a trailing point) instead of reformatting it', async () => {
    const { w, input, sent } = field(33)
    await input().setValue('33.')
    expect(sent).toEqual([33])
    await w.setProps({ modelValue: 33 })
    await nextTick()
    expect((input().element as HTMLInputElement).value).toBe('33.')
  })

  it('refuses text that is not a number: nothing numeric is sent, the field says why', async () => {
    i18n.global.locale.value = 'en'
    const { w, input, sent } = field(150)
    await input().setValue('12a')
    expect(sent).toEqual([null])
    expect(w.get('[role="alert"]').text()).toBe('Not a number: nothing was changed')
    expect(input().attributes('aria-invalid')).toBe('true')
    await w.setProps({ modelValue: null })
    expect((input().element as HTMLInputElement).value).toBe('12a')
  })

  it('sends null for a cleared field, never 0', async () => {
    const { input, sent } = field(150)
    await input().setValue('')
    expect(sent).toEqual([null])
  })

  it('accepts a decimal comma and the minus sign; an integer field refuses a fraction', async () => {
    const a = field(0)
    await a.input().setValue('−1,5')
    expect(a.sent).toEqual([-1.5])
    const b = field(2, 'integer')
    await b.input().setValue('2.5')
    expect(b.sent).toEqual([null])
    expect(b.w.get('[role="alert"]').text()).toBe('A whole number is needed')
  })

  it('shows a value set elsewhere (the copied boundary of another area)', async () => {
    const { w, input } = field(1000)
    await w.setProps({ modelValue: 480 })
    expect((input().element as HTMLInputElement).value).toBe('480')
  })

  it('sends text as typed in a text field', async () => {
    const { input, sent } = field('', 'text')
    await input().setValue('karrada_north')
    expect(sent).toEqual(['karrada_north'])
  })
})

describe('the Projects page address', () => {
  it('names a studio-wide page or the project', () => {
    expect(viewOf('processes')).toBe('processes')
    expect(viewOf(['status'])).toBe('status')
    expect(viewOf('import')).toBe('import')
    expect(viewOf('incomplete')).toBe('incomplete')
    expect(viewOf('anything')).toBe('project')
    expect(viewOf(undefined)).toBe('project')
  })

  it('counts the jobs still to finish for the index', () => {
    expect(activeJobs([{ state: 'running' }, { state: 'queued' }, { state: 'cancelling' }, { state: 'completed' }, { state: 'failed' }])).toBe(3)
  })
})
