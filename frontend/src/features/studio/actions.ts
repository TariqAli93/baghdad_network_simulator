/**
 * The Studio's design actions (Phase 4 parity with the legacy workspace). Each one is computed by the backend from the
 * core (bns.app.design_actions, bns.app.reopen) on the working copy and applied as one undoable edit; nothing
 * scientific is computed here:
 *
 *   dataset        another variant of the area: stations re-bound to the same buildings, dropped ones reported
 *   rule roofs     "place on N rule roofs" (the site rule's candidates, with its spacing)
 *   apply to all   the new-station template on every station
 *   reset          the research baseline; the carriers to the five presets
 *   station        one value of one of a station's carriers; own carriers; one set of values
 *   reopen         a saved run as a new experiment (its job keys reproduce the run's, or the core refuses)
 *   candidate 6G   a copy on the two candidate 6G presets
 *
 * The pure helpers below (job request, progress lines, refusal texts) are unit-tested.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  applyTemplate,
  changeDataset,
  createExperiment,
  createFromRun,
  editCarriers,
  editStationCarriers,
  getListExperimentsQueryKey,
  placeRuleStations,
  resetToBaseline,
} from '@/api/generated/experiments/experiments'
import type { ExperimentWritten, Job, JobRequest, StationCarriersInField } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { clone, signature, useStudioStore, type CarrierRecord, type ExperimentConfig, type StationRecord } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

/**
 * An answer computed for a design is applied only to that design: when the working copy changed while the request ran
 * (an edit, an undo, another experiment), the answer is for an older design and is dropped (never undoing the edit).
 */
export function stillCurrent(sent: string, now: ExperimentConfig | null): boolean {
  return !!now && signature(now) === sent
}

export type ImportResult = { ok: true; stations: StationRecord[]; added: string[] } | { ok: false; reason: 'outdated' | 'empty' | 'ids_taken' }

/**
 * The stations an import adds (A4: placed by the core, ws.place, after the stations of the design the preview was
 * computed for): appended to that design, or refused when the design changed since (the core's ids and placement
 * belong to the older design), when nothing was accepted, or when an id is already taken. Nothing is computed here.
 */
export function importedStations(now: ExperimentConfig | null, sent: string, stations: StationRecord[]): ImportResult {
  if (!stillCurrent(sent, now) || !now) return { ok: false, reason: 'outdated' }
  if (!stations.length) return { ok: false, reason: 'empty' }
  const taken = new Set(now.stations.map((s) => s.station_id))
  if (stations.some((s) => taken.has(s.station_id))) return { ok: false, reason: 'ids_taken' }
  return { ok: true, stations: [...now.stations, ...stations], added: stations.map((s) => s.station_id) }
}

/**
 * Stations placed by the core for a design (an import, a distribution) added to the working copy as ONE undoable edit,
 * when the working copy is still the design they were computed for (importedStations); otherwise nothing changes.
 */
export function applyStations(studio: { config: ExperimentConfig | null; edit: (change: (d: ExperimentConfig) => void) => void }, sent: string, stations: StationRecord[]): ImportResult {
  const out = importedStations(studio.config, sent, stations)
  if (out.ok) studio.edit((d) => (d.stations = clone(out.stations)))
  return out
}

/** the job a Simulate or a Run again queues: the selected carriers (or the shown one) and the run's coverage target */
export function jobRequest(experimentId: string, carriers: string[], coverageTarget: number | null | undefined, notBefore?: string | null): JobRequest {
  const body: JobRequest = { kind: 'workspace_run', experiment_id: experimentId, carriers: [...carriers] }
  // the target a run records (the research baseline's, from the backend); never invented here
  if (typeof coverageTarget === 'number' && Number.isFinite(coverageTarget)) body.coverage_target = coverageTarget
  if (notBefore) body.not_before = notBefore
  return body
}

/**
 * The requested carriers a run can simulate: those the design's validation (backend) lists with a transmitting station.
 * In a mixed network a selected carrier may have none (the core then evaluates only the carriers with one); such a
 * carrier is reported as silent, never sent (the server refuses it: no_transmitter). Without the validation, or for a
 * carrier it does not list, the request is left to the server's check.
 */
export function runCarriers(requested: string[], validation: { carrier_id: string; transmitting_stations: string[] }[] | null | undefined): { run: string[]; silent: string[] } {
  const silent = new Set((validation ?? []).filter((c) => !c.transmitting_stations.length).map((c) => c.carrier_id))
  return { run: requested.filter((c) => !silent.has(c)), silent: requested.filter((c) => silent.has(c)) }
}

/** A17: a <input type="datetime-local"> value (the browser's local time) as an ISO time in UTC, or null */
export function scheduleIso(local: string | null | undefined): string | null {
  if (!local) return null
  const t = new Date(local)
  return Number.isFinite(t.getTime()) ? t.toISOString() : null
}

/** the retry allowance of the estimate, as a percentage (the share of failed worker attempts, capped like the core) */
export function retryAllowance(rate: number | null | undefined, max: number | null | undefined): number | null {
  if (rate == null || !Number.isFinite(rate) || rate <= 0) return null
  return Math.round(100 * Math.min(rate, max ?? rate))
}

export interface ProgressView {
  current: { carrier: string; station: string; sector: string; bearing: number | null } | null
  cached: number
  toTrace: number
  committed: number
  left: number
  elapsed: number | null
  remaining: number | null
  retries: number
  done: number
  total: number
  evaluating: boolean
}

/** what the run reports, laid out as the legacy workspace's progress (every number is the job's own) */
export function progressView(job: Job): ProgressView {
  const cur = (job.current ?? null) as { scenario?: string; station?: string; sector?: number | string; bearing_deg?: number | null } | null
  const cp = job.checkpoints.at(-1)
  const toTrace = cp?.to_trace ?? job.total
  return {
    current: cur ? { carrier: String(cur.scenario ?? ''), station: String(cur.station ?? ''), sector: String(cur.sector ?? ''), bearing: typeof cur.bearing_deg === 'number' ? cur.bearing_deg : null } : null,
    cached: cp?.cached ?? 0,
    toTrace,
    committed: job.committed,
    left: Math.max(toTrace - job.committed, 0),
    elapsed: job.elapsed_seconds ?? null,
    remaining: job.remaining_seconds ?? null,
    retries: job.retries,
    done: job.done,
    total: job.total,
    evaluating: job.evaluating,
  }
}

/** the i18n key and values of a refused reopening (bns.app.reopen.Refused codes) */
export function refusalText(code: string | null | undefined, values: Record<string, unknown>): { key: string; values: Record<string, unknown> } {
  const known = ['not_a_network', 'no_area', 'dataset_unavailable', 'sectors_unsupported', 'building_missing', 'monument', 'no_jobs', 'jobs_differ']
  return { key: `studio.reopen.refused.${code && known.includes(code) ? code : 'other'}`, values }
}

export function useDesignActions() {
  const studio = useStudioStore()
  const client = useQueryClient()
  const { t } = useI18n()
  const busy = ref(false)
  const error = ref<string | null>(null)
  const note = ref<string | null>(null)

  function fail(e: unknown): void {
    if (e instanceof ApiError) {
      if (e.code === 'reopen_refused') {
        const r = refusalText(e.details.code as string, e.details)
        error.value = t(r.key, r.values)
      } else error.value = e.message
    } else error.value = e instanceof Error ? e.message : String(e)
  }

  /** the answer was computed for an older design: dropped, and said so */
  function outdated(): null {
    note.value = t('studio.actions.outdated')
    return null
  }

  async function run<T>(fn: (config: ExperimentConfig) => Promise<T>): Promise<T | null> {
    const config = studio.config
    if (!config || busy.value) return null
    busy.value = true
    error.value = null
    note.value = null
    const sent = signature(config)
    try {
      const out = await fn(clone(config))
      return stillCurrent(sent, studio.config) ? out : outdated()
    } catch (e) {
      fail(e)
      return null
    } finally {
      busy.value = false
    }
  }

  /** another dataset of the area; the dropped stations are reported */
  async function setVariant(variant: string): Promise<boolean> {
    const out = await run((config) => changeDataset({ config: config as never, variant }))
    if (!out) return false
    studio.edit((d) => Object.assign(d, clone(out.config as unknown as ExperimentConfig)))
    if (out.dropped.length) note.value = t('studio.dataset.dropped', { stations: out.dropped.join(', ') })
    return true
  }

  async function ruleRoofs(count: number): Promise<number | null> {
    const out = await run((config) => placeRuleStations({ config: config as never, count }))
    if (!out) return null
    if (count > 0) {
      studio.edit((d) => (d.stations = out.stations as unknown as StationRecord[]))
      studio.select(null)
      note.value = t('studio.stations.placedRule', { n: out.placed })
    }
    return out.rule_roofs
  }

  async function applyToAll(): Promise<boolean> {
    const out = await run((config) => applyTemplate({ config: config as never, op: 'apply_all' }))
    if (!out) return false
    studio.edit((d) => (d.stations = out.stations as unknown as StationRecord[]))
    return true
  }

  async function resetBaseline(): Promise<boolean> {
    const out = await run((config) => resetToBaseline({ config: config as never }))
    if (!out) return false
    studio.edit((d) => Object.assign(d, clone(out.config as unknown as ExperimentConfig)))
    note.value = out.configuration_files.state === 'baseline' ? t('studio.reset.done') : t('studio.reset.filesModified', { items: out.configuration_files.modified.join(', ') })
    return true
  }

  async function resetCarriers(): Promise<boolean> {
    const out = await run((config) => editCarriers({ config: config as never, op: 'reset' }))
    if (!out) return false
    studio.edit((d) => {
      d.carriers = out.carriers as unknown as CarrierRecord[]
      d.stations = out.stations as unknown as StationRecord[]
    })
    return true
  }

  /**
   * One station's carriers through the core (its carriers become its own as the inspector lists them). Edits are
   * queued: each request is sent with the working copy as the previous one left it (typing a value sends one
   * request per keystroke, applied in order, one undo step each).
   */
  let queue: Promise<unknown> = Promise.resolve()
  function stationCarrier(stationId: string, op: 'set' | 'own' | 'one_set' | 'mast', carrierId?: string, field?: StationCarriersInField, value?: boolean | number | string): Promise<boolean> {
    const next = queue.then(async () => {
      const config = studio.config
      if (!config) return false
      error.value = null
      const sent = signature(config)
      try {
        const out = await editStationCarriers({ config: clone(config) as never, station_id: stationId, op, carrier_id: carrierId ?? null, field: field ?? null, value: value ?? null })
        if (!stillCurrent(sent, studio.config)) return !!outdated()
        studio.edit((d) => {
          const i = d.stations.findIndex((s) => s.station_id === stationId)
          if (i >= 0) d.stations[i] = out.station as unknown as StationRecord
        })
        return true
      } catch (e) {
        fail(e)
        return false
      }
    })
    queue = next.catch(() => undefined)
    return next
  }

  /** one carrier on or off for several stations (the bulk editor): one request, one undoable edit */
  function bulkCarrier(stationIds: string[], carrierId: string, enabled: boolean): Promise<boolean> {
    const next = queue.then(async () => {
      const config = studio.config
      if (!config || !stationIds.length) return false
      error.value = null
      const sent = signature(config)
      try {
        const out = await editStationCarriers({ config: clone(config) as never, station_id: stationIds[0]!, station_ids: stationIds, op: 'set', carrier_id: carrierId, field: 'enabled', value: enabled })
        if (!stillCurrent(sent, studio.config)) return !!outdated()
        const byId = new Map((out.stations as unknown as StationRecord[]).map((x) => [x.station_id, x]))
        studio.edit((d) => (d.stations = d.stations.map((x) => byId.get(x.station_id) ?? x)))
        return true
      } catch (e) {
        fail(e)
        return false
      }
    })
    queue = next.catch(() => undefined)
    return next
  }

  function opened(w: ExperimentWritten): void {
    void client.invalidateQueries({ queryKey: getListExperimentsQueryKey() })
    studio.experimentId = w.experiment_id
    studio.load({ config: w.config as unknown as ExperimentConfig, sha256: w.sha256 })
  }

  /** a saved run as a new experiment (saved at once; refused with the core's reason) */
  async function openRun(runId: string, name: string): Promise<boolean> {
    busy.value = true
    error.value = null
    try {
      const w = await createFromRun({ run_id: runId, name })
      opened(w)
      note.value = t('studio.reopen.opened', { run: runId, n: w.reopen.recorded })
      return true
    } catch (e) {
      fail(e)
      return false
    } finally {
      busy.value = false
    }
  }

  /** a copy of the saved experiment on the two candidate 6G presets */
  async function duplicate6g(name: string): Promise<boolean> {
    const id = studio.saved?.config.experiment_id
    if (!id) return false
    busy.value = true
    error.value = null
    try {
      opened(await createExperiment({ name, duplicate_of: id, as_candidate_6g: true, project_id: useUiStore().projectId }))
      return true
    } catch (e) {
      fail(e)
      return false
    } finally {
      busy.value = false
    }
  }

  return { busy, error, note, setVariant, ruleRoofs, applyToAll, resetBaseline, resetCarriers, stationCarrier, bulkCarrier, openRun, duplicate6g }
}
