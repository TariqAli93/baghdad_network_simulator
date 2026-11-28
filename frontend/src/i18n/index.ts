/**
 * Interface text in Arabic (default, right-to-left) and English.
 *
 * Common and shell texts live in ./locales; every feature keeps its own texts in
 * src/features/<feature>/locales/{ar,en}.json, merged under the feature's name (`studio.*`, `planning.*`), so
 * features never edit each other's catalogues. tests/unit/i18n.spec.ts checks that both languages have the same
 * keys. Texts recorded by runs (classification labels, stop reasons) are translated by the backend (bns.i18n),
 * never re-translated here; identifiers, file names and data fields are never translated.
 */
import { createI18n, type I18nOptions } from 'vue-i18n'

import arCommon from './locales/ar.json'
import enCommon from './locales/en.json'

export type Lang = 'ar' | 'en'
export const LANGS: Lang[] = ['ar', 'en']

type Messages = Record<string, unknown>

const featureFiles = import.meta.glob<{ default: Messages }>('../features/*/locales/*.json', { eager: true })

export function catalogue(lang: Lang): Messages {
  const out: Messages = { ...(lang === 'ar' ? arCommon : enCommon) }
  for (const [path, mod] of Object.entries(featureFiles)) {
    const m = path.match(/features\/([^/]+)\/locales\/(ar|en)\.json$/)
    if (m && m[2] === lang) out[m[1]!.replace(/-([a-z])/g, (_, c: string) => c.toUpperCase())] = mod.default
  }
  return out
}

const options: I18nOptions = {
  locale: 'ar',
  fallbackLocale: 'en',
  missingWarn: import.meta.env.DEV,
  fallbackWarn: false,
  messages: { ar: catalogue('ar'), en: catalogue('en') } as I18nOptions['messages'],
}

export const i18n = createI18n({ ...options, legacy: false })

export function isRtl(lang: Lang): boolean {
  return lang === 'ar'
}
