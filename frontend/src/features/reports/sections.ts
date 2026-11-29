/**
 * The sections every printable report holds (bns.reporting.report.build_html), in the order the report writes them.
 * Every report holds each one the run has data for, and always the fixed scientific limitations; the studio lists
 * them, never offers a choice (functional audit F12).
 */
export const REPORT_SECTIONS = [
  'configuration',
  'provenance',
  'radio',
  'statistics',
  'generations',
  'plans',
  'validation',
  'notes',
  'figures',
  'sources',
  'limitations',
] as const

export type ReportSection = (typeof REPORT_SECTIONS)[number]
