/**
 * Roadmap texts. configs/roadmap.yaml is the English source; content/ar.json translates it item by item
 * (`items.<stage>.i<n>`, the legacy page's translations), with the stages' titles and purposes and the backend's
 * roadmap note. A translation is shown only while content/en.json still holds exactly the text the backend sends: an
 * edited item is never shown with a stale translation, it falls back to its recorded English text (marked lang="en").
 * These translations of recorded content are not interface texts (no t() key reads them), so they load with the
 * Roadmap screen, not with the eager interface catalogue of src/i18n (Phase 7 gate B: no addition to the eager JS).
 *
 * Arabic texts carry Latin and numeric runs ("1800 MHz", "4 400-4 800 MHz", "WRC-27", "3GPP Release 21"); each run is
 * shown as its own left-to-right isolate (U+2066 … U+2069) with no line break inside it (design-system.md §7), as
 * bns.i18n.isolate_quantities does for the backend's texts. Only the display changes: the words are the catalogue's.
 */
import en from './content/en.json'
import ar from './content/ar.json'
import { isolateRuns } from './isolate'

type Catalogue = Record<string, Record<string, string>>

export { display, isolateRuns } from './isolate'

const EN_ITEMS = en.items as Catalogue
const AR_ITEMS = ar.items as Catalogue

function norm(s: string): string {
  return s.replace(/\s+/g, ' ').trim()
}

export interface Localized {
  text: string
  /** language of the returned text */
  lang: 'ar' | 'en'
}

const arabic = (text: string): Localized => ({ text: isolateRuns(text), lang: 'ar' })

/** Text of a roadmap item in the interface language, or the recorded English text when no current translation exists. */
export function itemText(stage: string, index: number, recorded: string, lang: 'ar' | 'en'): Localized {
  if (lang === 'en') return { text: recorded, lang: 'en' }
  const key = `i${index}`
  const source = EN_ITEMS[stage]?.[key]
  const translated = AR_ITEMS[stage]?.[key]
  return source && translated && norm(source) === norm(recorded) ? arabic(translated) : { text: recorded, lang: 'en' }
}

/** Stage title or purpose: translated when the English catalogue matches the recorded text, else as recorded. */
export function stageText(stage: string, field: 'title' | 'purpose', recorded: string, lang: 'ar' | 'en'): Localized {
  if (lang === 'en') return { text: recorded, lang: 'en' }
  const stages = en.stages as Record<string, Record<string, string>>
  const arStages = ar.stages as Record<string, Record<string, string>>
  const source = stages[stage]?.[field]
  const translated = arStages[stage]?.[field]
  return source && translated && norm(source) === norm(recorded) ? arabic(translated) : { text: recorded, lang: 'en' }
}

/** The backend's roadmap note, translated when it is the known sentence. */
export function noteText(recorded: string, lang: 'ar' | 'en'): Localized {
  if (lang === 'en' || norm(recorded) !== norm(en.recordedNote)) return { text: recorded, lang: 'en' }
  return arabic(ar.recordedNote)
}
