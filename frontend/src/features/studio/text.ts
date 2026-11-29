/**
 * Small text helpers of the Studio (design-system.md §7): a quantity, identifier or time inside a plain-text string is
 * its own left-to-right isolate (U+2066 … U+2069), as <bdi dir="ltr"> would be in markup, so an Arabic sentence never
 * reorders it; recorded UTC times are shown as recorded (minutes, no time-zone conversion).
 */

/** a left-to-right isolate around a value inside a translated sentence */
export function ltr(v: string | number | null | undefined): string {
  return `⁦${v ?? ''}⁩`
}

/** a recorded ISO time as "YYYY-MM-DD HH:MM" (as recorded: never converted) */
export function minutes(iso: string | null | undefined): string {
  return (iso ?? '').slice(0, 16).replace('T', ' ')
}

/** a negative number with the typographic minus (a value already formatted, or a dash for none) */
export function minus(v: string | null | undefined): string {
  return (v ?? '—').replace('-', '−')
}
