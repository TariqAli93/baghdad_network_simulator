/**
 * The Projects screen's history actions (legacy History page): an experiment's state, run again (the job API with the
 * run's coverage target), rename, duplicate, delete to .deleted/, a saved run opened as an experiment, viewed in the
 * Studio, its report, and two or more runs compared in Analysis. Every write goes through the existing endpoints
 * (bns.app.experiments, bns.app.reopen, the job API); nothing is computed here. The pure helpers are unit-tested.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter, type RouteLocationRaw } from 'vue-router'

import { createExperiment, createFromRun, deleteExperiment, getExperiment, getListExperimentsQueryKey, renameExperiment } from '@/api/generated/experiments/experiments'
import { createJob, getListJobsQueryKey } from '@/api/generated/jobs/jobs'
import type { ExperimentSummary, Job, RunListItem } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { jobRequest, refusalText } from '@/features/studio/actions'
import { useStudioStore, type ExperimentConfig } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

export type ExperimentState = 'running' | 'queued' | 'completed' | 'ready'
const ACTIVE = new Set(['running', 'cancelling'])

/** the legacy History's state of an experiment: its job running (or queued), else completed when it has runs, else ready */
export function experimentState(e: Pick<ExperimentSummary, 'experiment_id' | 'runs'>, jobs: readonly Job[]): ExperimentState {
  const mine = jobs.filter((j) => (j.experiment as { id?: string } | null)?.id === e.experiment_id)
  if (mine.some((j) => ACTIVE.has(j.state))) return 'running'
  if (mine.some((j) => j.state === 'queued')) return 'queued'
  return e.runs > 0 ? 'completed' : 'ready'
}

/** the selected carriers of an experiment summary (what Run again simulates, as the legacy History) */
export function selectedCarriers(e: Pick<ExperimentSummary, 'carriers'>): string[] {
  return e.carriers.filter((c) => c.selected).map((c) => c.id)
}

/** Analysis with the chosen runs in the route query (the Analysis screen reads ?runs=); null below two runs */
export function compareRoute(runIds: readonly string[]): RouteLocationRaw | null {
  const ids = [...new Set(runIds)]
  return ids.length >= 2 ? { path: '/analysis', query: { runs: ids.join(',') } } : null
}

/** the printable report of a run (GET /runs/{id}/report) in the interface language */
export function reportUrl(runId: string, lang: string): string {
  return `/api/v1/runs/${encodeURIComponent(runId)}/report?lang=${lang === 'en' ? 'en' : 'ar'}`
}

/** network runs can be opened as experiments (the backend decides; other kinds are refused by the core) */
export function reopenable(r: Pick<RunListItem, 'kind'>): boolean {
  return r.kind === 'multi_site' || r.kind === 'site_plan'
}

export function useHistoryActions() {
  const client = useQueryClient()
  const router = useRouter()
  const studio = useStudioStore()
  const ui = useUiStore()
  const { t } = useI18n()
  const busy = ref<string | null>(null)
  const message = ref<{ text: string; error?: boolean } | null>(null)

  function fail(e: unknown): void {
    if (e instanceof ApiError && e.code === 'reopen_refused') {
      const r = refusalText(e.details.code as string, e.details)
      message.value = { text: t(r.key, r.values), error: true }
    } else message.value = { text: e instanceof Error ? e.message : String(e), error: true }
  }

  async function act<T>(key: string, fn: () => Promise<T>): Promise<T | null> {
    if (busy.value) return null
    busy.value = key
    try {
      return await fn()
    } catch (e) {
      fail(e)
      return null
    } finally {
      busy.value = null
    }
  }

  function refresh(): void {
    void client.invalidateQueries({ queryKey: getListExperimentsQueryKey() })
    void client.invalidateQueries({ queryKey: getListJobsQueryKey() })
  }

  function openStudio(area: string, experimentId?: string, runId?: string | null): void {
    ui.activeArea = area
    if (experimentId && studio.experimentId !== experimentId) {
      studio.experimentId = experimentId
      studio.saved = null
      studio.config = null
    }
    void router.push(runId ? { path: '/studio', query: { run: runId } } : '/studio')
  }

  /** Run again: the saved experiment with its selected carriers and the run's coverage target (job API) */
  async function runAgain(e: ExperimentSummary): Promise<Job | null> {
    const job = await act(`run:${e.experiment_id}`, () => createJob(jobRequest(e.experiment_id, selectedCarriers(e), e.coverage_target)))
    if (job) {
      refresh()
      message.value = { text: t('projects.history.queued', { name: e.name }) }
    }
    return job
  }

  async function rename(e: ExperimentSummary, name: string): Promise<boolean> {
    const ok = await act(`rename:${e.experiment_id}`, async () => {
      const d = await getExperiment(e.experiment_id)
      const cfg = d.config as unknown as ExperimentConfig
      return renameExperiment(e.experiment_id, { name, base_modified_utc: cfg.modified_utc, base_sha256: d.sha256 })
    })
    if (ok) refresh()
    return !!ok
  }

  async function duplicate(e: ExperimentSummary, name: string): Promise<boolean> {
    const ok = await act(`duplicate:${e.experiment_id}`, () => createExperiment({ name, duplicate_of: e.experiment_id, project_id: ui.projectId }))
    if (ok) refresh()
    return !!ok
  }

  /** delete to outputs/experiments/.deleted/ (recoverable), refused when it changed since it was read */
  async function remove(e: ExperimentSummary): Promise<boolean> {
    const ok = await act(`delete:${e.experiment_id}`, async () => {
      const d = await getExperiment(e.experiment_id)
      const cfg = d.config as unknown as ExperimentConfig
      return deleteExperiment(e.experiment_id, { base_modified_utc: cfg.modified_utc, base_sha256: d.sha256 })
    })
    if (ok) {
      if (studio.experimentId === e.experiment_id) {
        studio.experimentId = null
        studio.saved = null
        studio.config = null
      }
      refresh()
      message.value = { text: t('projects.history.deleted', { name: e.name }) }
    }
    return !!ok
  }

  /** a saved run as a new experiment, then the Studio on it */
  async function openAsExperiment(r: RunListItem, area: string): Promise<boolean> {
    const w = await act(`reopen:${r.run_id}`, () => createFromRun({ run_id: r.run_id, name: t('studio.reopen.name', { run: r.run_id.slice(-16) }) }))
    if (!w) return false
    refresh()
    ui.activeArea = area
    studio.experimentId = w.experiment_id
    studio.load({ config: w.config as unknown as ExperimentConfig, sha256: w.sha256 })
    void router.push('/studio')
    return true
  }

  /** a run in the Studio: on its experiment when that is saved, else on its own (its stations, its arrays) */
  function viewRun(r: RunListItem, area: string, experiments: readonly ExperimentSummary[]): void {
    const own = r.experiment_id && experiments.some((e) => e.experiment_id === r.experiment_id) ? r.experiment_id : undefined
    openStudio(area, own, r.run_id)
  }

  function compare(runIds: readonly string[]): void {
    const to = compareRoute(runIds)
    if (to) void router.push(to)
  }

  return { busy, message, openStudio, runAgain, rename, duplicate, remove, openAsExperiment, viewRun, compare }
}
