/**
 * A quantity, identifier or file name inside an interface sentence as its own left-to-right isolate (U+2066 … U+2069,
 * design-system.md §7), so "القرص: ‎4.2 GiB فارغ من ‎512 GiB" keeps its Arabic order and its numbers whole. Display only.
 */
export const ltr = (s: string | number): string => `⁦${s}⁩`
