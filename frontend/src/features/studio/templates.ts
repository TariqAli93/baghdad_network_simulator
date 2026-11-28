/**
 * Texts of the new-experiment templates (A13), from what the backend answers (GET /experiments/templates: the research
 * baseline and the recorded sensitivity cases, each classified by bns). Formatting only: every value is recorded.
 */
import type { ExperimentTemplate } from '@/api/generated/model'

type T = (key: string, values?: Record<string, unknown>) => string

/** the menu entry of a template */
export function templateTitle(t: T, tpl: Pick<ExperimentTemplate, 'kind' | 'parameter' | 'value' | 'approved'>): string {
  if (tpl.kind === 'baseline') return t('studio.templates.baseline')
  if (tpl.parameter === 'rain_rate_mm_h' && tpl.value != null) {
    return `${t('studio.templates.rain', { value: tpl.value })} · ${tpl.approved ? t('studio.templates.approved') : t('studio.templates.notApproved')}`
  }
  return t('studio.templates.other', { parameter: tpl.parameter ?? '', value: tpl.value ?? '' })
}

/** the name a new experiment from it is offered */
export function templateName(t: T, tpl: Pick<ExperimentTemplate, 'kind' | 'parameter' | 'value'>): string {
  if (tpl.kind === 'baseline') return t('studio.templates.baselineName')
  if (tpl.parameter === 'rain_rate_mm_h' && tpl.value != null) return t('studio.templates.rainName', { value: tpl.value })
  return t('studio.templates.otherName', { parameter: tpl.parameter ?? '', value: tpl.value ?? '' })
}
