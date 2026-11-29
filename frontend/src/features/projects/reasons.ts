/**
 * Why a Projects action is unavailable, as the prerequisite the user can act on (shown by ExplainedAction). Each
 * function returns null when the action is available. Pure: tested in tests/unit/projects-reasons.spec.ts.
 */
import type { ExperimentSummary, RunListItem } from '@/api/generated/model'
import type { ExperimentState } from '@/features/projects/history'
import { reopenable } from '@/features/projects/history'

type T = (key: string, values?: Record<string, unknown>) => string

/** Run again queues the saved experiment's selected carriers: it needs one, an enabled station and no run of it active */
export function runAgainReason(e: Pick<ExperimentSummary, 'carriers' | 'enabled_stations'>, state: ExperimentState, t: T): string | null {
  if (state === 'running') return t('projects.reasons.running')
  if (state === 'queued') return t('projects.reasons.queued')
  if (!e.carriers.some((c) => c.selected)) return t('projects.reasons.noCarrier')
  if (!e.enabled_stations) return t('projects.reasons.noStation')
  return null
}

/** Analysis compares two or more runs */
export function compareReason(selected: number, t: T): string | null {
  return selected < 2 ? t('projects.runs.compareHint') : null
}

/** an antenna-placement experiment records tables, not a result map the Studio can show */
export function viewReason(r: Pick<RunListItem, 'kind'>, t: T): string | null {
  return r.kind === 'antenna_placement' ? t('projects.reasons.noMap') : null
}

/** only network runs (multi-site runs and site plans) rebuild into an experiment */
export function reopenReason(r: Pick<RunListItem, 'kind'>, t: T): string | null {
  return reopenable(r) ? null : t('projects.reasons.notNetwork', { kind: t(`projects.runs.kinds.${r.kind}`) })
}

/** the selected project's archive export and boundary copy need its study area configured here */
export function areaReason(configured: boolean, t: T): string | null {
  return configured ? null : t('projects.reasons.areaMissing')
}
