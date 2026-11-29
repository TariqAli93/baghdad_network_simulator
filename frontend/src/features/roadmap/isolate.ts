/**
 * Latin and numeric runs inside Arabic text ("1800 MHz", "4 400-4 800 MHz", "WRC-27", "3GPP Release 21", file paths): each
 * run is shown as its own left-to-right isolate (U+2066 … U+2069) with no line break inside it (design-system.md §7), as
 * bns.i18n.isolate_quantities does for the backend's texts. Only the display changes: the words stay as written. Kept
 * apart from text.ts so the Reports screen uses it without loading the roadmap's content translations.
 */
const LRI = String.fromCharCode(0x2066)
const PDI = String.fromCharCode(0x2069)
const NBSP = String.fromCharCode(0x00a0)
/** a sign that belongs to the number after it ("−10 dB") */
const SIGN = String.raw`(?:[−+\-](?=\d))?`
/**
 * a Latin or numeric word ("−10", "14:15", "900/1800", "student_recommendations.json"): starts with a letter, a digit
 * or %, ends with a letter, a digit, % or ², so a sentence's own full stop or comma stays outside the run
 */
const WORD = String.raw`${SIGN}[A-Za-z0-9%][A-Za-z0-9.,:_/%²×+\-−–]*[A-Za-z0-9%²]|${SIGN}[A-Za-z0-9%]`
/** words joined by single spaces form one run ("2100 MHz", "TR 38.901"); text already isolated is left alone */
const RUN = new RegExp(`${LRI}[^${PDI}]*${PDI}|(?:${WORD})(?: (?:${WORD}))*`, 'g')

/** Latin and numeric runs inside Arabic text as left-to-right isolates, their spaces unbreakable. */
export function isolateRuns(text: string): string {
  return text.replace(RUN, (m) => (m.startsWith(LRI) ? m : `${LRI}${m.replace(/ /g, NBSP)}${PDI}`))
}

/** An interface text of the roadmap in the interface language, with its Latin and numeric runs isolated in Arabic. */
export function display(text: string, lang: 'ar' | 'en'): string {
  return lang === 'ar' ? isolateRuns(text) : text
}
