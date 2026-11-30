/**
 * How the run pickers of Reports and the 6G Roadmap name a run: when, what, with which profile, and its scientific
 * classification matched by the exact result codes of bns.analysis.classification (components/classification.ts,
 * issue 13), never from words in the text; a result the codes do not name is shown as recorded.
 */
import type { RunListItem } from '@/api/generated/model'
import { classKind } from '@/components/classification'
import { stamp } from '@/lib/format'

type T = (key: string, values?: Record<string, unknown>) => string

/** the classification in the interface language, or the recorded text when the codes do not name it */
export function classText(result: string | null | undefined, t: T): string {
  const kind = classKind(result)
  return kind === 'notRecorded' && result ? result : t(`classification.${kind}`)
}

export interface RunOption {
  value: string
  title: string
  subtitle: string
  ltr: true
}

/** a run of the Reports picker: time, kind and profile; classification (or "invalidated") and dataset variant */
export function reportRunOption(r: RunListItem, t: T): RunOption {
  return {
    value: r.run_id,
    title: `${stamp(r.created_utc)} · ${r.kind} · ${r.profile ?? '—'}`,
    subtitle: [r.invalid ? t('reports.invalidated') : classText(r.classification.result, t), r.variant ?? '—'].join(' · '),
    ltr: true,
  }
}

/** a run of the Roadmap's evidence picker: time and profile; classification, dataset variant, carriers */
export function evidenceRunOption(r: RunListItem, t: T): RunOption {
  return {
    value: r.run_id,
    title: `${stamp(r.created_utc)} · ${r.profile ?? '—'}`,
    subtitle: [classText(r.classification.result, t), r.variant ?? '—', t('roadmap.carriersN', { n: r.carriers.length })].join(' · '),
    ltr: true,
  }
}

/** an identifier ("tahrir_bab_al_sharqi_study") in parts that may break only after _, - or +, never inside a word */
export function identParts(id: string | null | undefined): string[] {
  return (id ?? '—').split(/(?<=[_+-])/)
}
