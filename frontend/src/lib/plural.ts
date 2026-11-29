/**
 * Counted nouns in both interface languages. Arabic has six plural forms (zero, one, two, few, many, other), English
 * two; the rule is the CLDR one bns.i18n.plural_form uses for the server's texts, so a count reads the same in both
 * places. A counted text is an object of the six forms in the catalogue (both languages hold all six keys, the
 * catalogue test requires identical keys; English uses one and other), with {n} for the number where the form
 * shows it ("ملفان" and "two files" do not).
 */
export type PluralForm = 'zero' | 'one' | 'two' | 'few' | 'many' | 'other'

/** CLDR plural category (bns.i18n.plural_form) */
export function pluralForm(lang: string, n: number): PluralForm {
  if (lang === 'ar') {
    if (!Number.isInteger(n)) return 'other'
    const a = Math.abs(n)
    if (a === 0) return 'zero'
    if (a === 1) return 'one'
    if (a === 2) return 'two'
    if (a % 100 >= 3 && a % 100 <= 10) return 'few'
    if (a % 100 >= 11 && a % 100 <= 99) return 'many'
    return 'other'
  }
  return n === 1 ? 'one' : 'other'
}

type T = (key: string, values?: Record<string, unknown>) => string

/** "3 ملفات", "ملفان", "11 ملفًا", "one file", "4 files": the form of `key` for `n` in `lang` */
export function counted(t: T, lang: string, key: string, n: number): string {
  return t(`${key}.${pluralForm(lang, n)}`, { n })
}
