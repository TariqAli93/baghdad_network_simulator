import { describe, expect, it } from 'vitest'

import en from '@/features/roadmap/content/en.json'
import { itemText, noteText, stageText } from '@/features/roadmap/text'

describe('roadmap item texts', () => {
  const recorded = en.items.spectrum.i4

  it('show the Arabic translation while the recorded English text is unchanged', () => {
    const r = itemText('spectrum', 4, recorded, 'ar')
    expect(r.lang).toBe('ar')
    expect(r.text).not.toBe(recorded)
  })

  it('ignore differences in white space (YAML folding)', () => {
    expect(itemText('spectrum', 4, `  ${recorded.replace(/ /g, '\n ')} `, 'ar').lang).toBe('ar')
  })

  it('fall back to the recorded English text when the source changed or has no translation', () => {
    expect(itemText('spectrum', 4, 'WRC-27 moved to 2028.', 'ar')).toEqual({ text: 'WRC-27 moved to 2028.', lang: 'en' })
    expect(itemText('spectrum', 99, recorded, 'ar').lang).toBe('en')
    expect(itemText('unknown', 0, recorded, 'ar').lang).toBe('en')
  })

  it('return the recorded text in English', () => {
    expect(itemText('spectrum', 4, recorded, 'en')).toEqual({ text: recorded, lang: 'en' })
  })

  it('translate stage titles and the roadmap note only when they match', () => {
    expect(stageText('trials', 'title', en.stages.trials.title, 'ar').lang).toBe('ar')
    expect(stageText('trials', 'title', 'Field trials', 'ar').lang).toBe('en')
    expect(noteText(en.recordedNote, 'ar').lang).toBe('ar')
    expect(noteText('Something else.', 'ar').lang).toBe('en')
  })
})
