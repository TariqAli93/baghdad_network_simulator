/**
 * Phase 7 gate B, 6G Roadmap: the stage as a document (items in runs of one kind, never reordered, each keeping its
 * recorded index for its translation), the counts of the stage index, its keyboard in both reading directions, and
 * the left-to-right isolation of Latin and numeric runs inside Arabic texts (design-system.md §7).
 */
import { readFileSync } from 'node:fs'

import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import type { RoadmapItem, RoadmapStage } from '@/api/generated/model'
import StageIndex from '@/features/roadmap/StageIndex.vue'
import ar from '@/features/roadmap/content/ar.json'
import en from '@/features/roadmap/content/en.json'
import arUi from '@/features/roadmap/locales/ar.json'
import enUi from '@/features/roadmap/locales/en.json'
import { kindCount, kindGroups, stepTarget } from '@/features/roadmap/stages'
import { isolateRuns, itemText, stageText } from '@/features/roadmap/text'
import { i18n } from '@/i18n'
import { useUiStore } from '@/stores/ui'

const LRI = String.fromCharCode(0x2066)
const PDI = String.fromCharCode(0x2069)
const NB = String.fromCharCode(0x00a0)
const item = (kind: RoadmapItem['kind'], text = kind): RoadmapItem => ({ kind, text })

describe('a roadmap stage as a document', () => {
  it('groups the items in runs of one kind, in their recorded order, with their recorded index', () => {
    const groups = kindGroups([item('verified'), item('verified'), item('result'), item('question')])
    expect(groups.map((g) => [g.kind, g.items.map((i) => i.index)])).toEqual([
      ['verified', [0, 1]],
      ['result', [2]],
      ['question', [3]],
    ])
  })

  it('never reorders an interleaved stage: one group per run', () => {
    const groups = kindGroups([item('verified'), item('question'), item('verified')])
    expect(groups.map((g) => g.kind)).toEqual(['verified', 'question', 'verified'])
    expect(groups.flatMap((g) => g.items.map((i) => i.index))).toEqual([0, 1, 2])
    expect(kindGroups(undefined)).toEqual([])
  })

  it('counts the items of each kind', () => {
    const items = [item('verified'), item('result'), item('verified')]
    expect(kindCount(items, 'verified')).toBe(2)
    expect(kindCount(items, 'question')).toBe(0)
    expect(kindCount(undefined, 'result')).toBe(0)
  })
})

describe('the stage list keyboard (a vertical tablist)', () => {
  it('moves down and up, and along the reading direction, stopping at the ends', () => {
    expect(stepTarget('ArrowDown', 0, 4, true)).toBe(1)
    expect(stepTarget('ArrowUp', 0, 4, true)).toBe(0)
    expect(stepTarget('ArrowLeft', 1, 4, true)).toBe(2) // Arabic: the next stage lies to the left
    expect(stepTarget('ArrowRight', 1, 4, true)).toBe(0)
    expect(stepTarget('ArrowRight', 1, 4, false)).toBe(2) // English: to the right
    expect(stepTarget('ArrowDown', 3, 4, false)).toBe(3)
    expect(stepTarget('Home', 2, 4, false)).toBe(0)
    expect(stepTarget('End', 0, 4, false)).toBe(3)
    expect(stepTarget('Enter', 0, 4, false)).toBeNull()
    expect(stepTarget('ArrowDown', 0, 0, false)).toBeNull()
  })

  it('renders one tab per stage, the chosen one selected and the only tab stop, with its counts', async () => {
    setActivePinia(createPinia())
    useUiStore().lang = 'en'
    i18n.global.locale.value = 'en'
    const stages: RoadmapStage[] = [
      { id: 'preparation', title: en.stages.preparation.title, purpose: '', items: [item('verified'), item('question')] },
      { id: 'spectrum', title: en.stages.spectrum.title, purpose: '', items: [item('result')] },
    ]
    const w = mount(StageIndex, { props: { stages, panel: 'p', recorded: null, modelValue: 'spectrum' }, global: { plugins: [i18n] } })
    const tabs = w.findAll('[role="tab"]')
    expect(tabs).toHaveLength(2)
    expect(tabs.map((t) => t.attributes('aria-selected'))).toEqual(['false', 'true'])
    expect(tabs.map((t) => t.attributes('tabindex'))).toEqual(['-1', '0'])
    expect(tabs[0]!.text()).toContain('verified: 1')
    expect(w.text()).toContain(enUi.candidateNote)
    await tabs[0]!.trigger('click')
    expect(w.emitted('update:modelValue')?.[0]).toEqual(['preparation'])
  })
})

describe('Latin and numeric runs inside Arabic text', () => {
  it('isolates quantities, ranges, identifiers and paths, their spaces unbreakable', () => {
    const out = isolateRuns('يدرس البند 1.7 من جدول أعمال WRC-27 النطاقات 4 400-4 800 MHz، والهدف 95 %.')
    expect(out).toContain(`${LRI}1.7${PDI}`)
    expect(out).toContain(`${LRI}WRC-27${PDI}`)
    expect(out).toContain(`${LRI}4${NB}400-4${NB}800${NB}MHz${PDI}،`)
    expect(out).toContain(`${LRI}95${NB}%${PDI}.`) // the sentence's own full stop stays outside
    expect(isolateRuns('العتبة −10 dB')).toContain(`${LRI}−10${NB}dB${PDI}`)
    expect(isolateRuns('في outputs/roadmap/student_recommendations.json (كما)')).toContain(`${LRI}outputs/roadmap/student_recommendations.json${PDI}`)
    expect(isolateRuns('آخر حفظ 2026-11-26 14:15 UTC')).toContain(`${LRI}2026-11-26${NB}14:15${NB}UTC${PDI}`)
  })

  it('leaves Arabic words and already isolated runs as they are', () => {
    expect(isolateRuns('لا يمثّل أي تاريخ')).toBe('لا يمثّل أي تاريخ')
    const once = isolateRuns('نطاق 3.5 GHz')
    expect(isolateRuns(once)).toBe(once)
  })

  it('applies to the Arabic translations only; English and recorded texts are unchanged', () => {
    const recorded = en.items.spectrum.i4
    expect(itemText('spectrum', 4, recorded, 'ar').text).toContain(`${LRI}WRC-27${PDI}`)
    expect(itemText('spectrum', 4, recorded, 'en').text).toBe(recorded)
    expect(itemText('spectrum', 4, 'WRC-27 moved.', 'ar')).toEqual({ text: 'WRC-27 moved.', lang: 'en' })
    expect(stageText('trials', 'title', en.stages.trials.title, 'ar').text).toBe(ar.stages.trials.title)
  })
})

describe('the roadmap content translations (content/{ar,en}.json, loaded with the screen)', () => {
  const paths = (o: unknown, p = ''): string[] =>
    o !== null && typeof o === 'object' ? Object.entries(o as Record<string, unknown>).flatMap(([k, v]) => paths(v, p ? `${p}.${k}` : k)) : [p]
  const at = (o: unknown, path: string) => path.split('.').reduce<unknown>((x, k) => (x as Record<string, unknown> | undefined)?.[k], o)

  it('hold the same keys in both languages, no empty Arabic text, the same placeholders', () => {
    expect(paths(ar).sort()).toEqual(paths(en).sort())
    expect(paths(ar).filter((k) => !String(at(ar, k)).trim())).toEqual([])
    const ph = (s: unknown) => JSON.stringify((String(s).match(/\{\w+\}/g) ?? []).sort())
    expect(paths(en).filter((k) => ph(at(ar, k)) !== ph(at(en, k)))).toEqual([])
  })

  it('are not part of the interface catalogue (no t() key reads them) and name no availability phase', () => {
    expect(Object.keys(enUi)).not.toContain('items')
    expect(Object.keys(arUi)).not.toContain('stages')
    const all = [...paths(en).map((k) => String(at(en, k))), ...paths(ar).map((k) => String(at(ar, k)))]
    expect(all.filter((s) => /\bprototype\b|coming soon|in phase \d|نموذج أولي|متاح في المرحلة/i.test(s))).toEqual([])
  })
})

const here = import.meta.url // a variable: Vite rewrites a literal new URL(…, import.meta.url) into an asset URL

describe('the Atlas Roadmap texts (loaded with the Roadmap chunk)', () => {
  const paths = (o: unknown, p = ''): string[] =>
    o !== null && typeof o === 'object' ? Object.entries(o as Record<string, unknown>).flatMap(([k, v]) => paths(v, p ? `${p}.${k}` : k)) : [p]
  const at = (o: unknown, path: string) => path.split('.').reduce<unknown>((x, k) => (x as Record<string, unknown> | undefined)?.[k], o)
  it('have the same keys in both languages, none empty, none redefining an eager text, merged under roadmap.*', async () => {
    const { atlasTexts } = await import('@/features/roadmap/atlasTexts')
    expect(paths(atlasTexts.ar).sort()).toEqual(paths(atlasTexts.en).sort())
    for (const lang of ['ar', 'en'] as const) {
      const texts = atlasTexts[lang]
      expect(paths(texts).filter((k) => !String(at(texts, k)).trim())).toEqual([])
      // the eager catalogue as stored (the loaded one has the Atlas texts merged into it by now)
      const eager = new Set(paths(JSON.parse(readFileSync(new URL(`../../src/features/roadmap/locales/${lang}.json`, here), 'utf8'))))
      expect(eager.size).toBeGreaterThan(50)
      expect(paths(texts).filter((k) => eager.has(k))).toEqual([])
    }
    i18n.global.locale.value = 'en'
    expect(i18n.global.t('roadmap.result.mappedP5')).toBe('Mapped rate p5')
    expect(i18n.global.t('roadmap.result.shannonNote')).toBe('Shannon rates are upper bounds, not throughput.') // eager texts stay
  })
})
