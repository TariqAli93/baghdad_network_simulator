/**
 * The working design checked by the backend as it is edited: live validation (POST /experiments/validate), the
 * trace status of every selected carrier (POST /experiments/trace-status) and the results of the shown carrier
 * evaluated from the path-gain cache (POST /experiments/evaluate: bns.app.workspace.evaluate, or the recorded arrays
 * of a saved run of exactly this design). Requests are debounced and superseded answers are dropped. Nothing is
 * computed in the browser: the result state below only chooses what to show.
 *
 * One instance per Studio page (provideDesign), shared by its panels (useDesign).
 */
import { computed, inject, onBeforeUnmount, provide, ref, shallowRef, watch, type InjectionKey } from 'vue'

import { evaluateDesign, getTraceStatus, validateDesign } from '@/api/generated/experiments/experiments'
import type { Evaluation, Job, TraceStatusOut, Validation } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { signature, useStudioStore, type ExperimentConfig } from '@/features/studio/store'

export const DEBOUNCE_MS = 250

export type ResultKind = 'empty' | 'no_carrier' | 'invalid' | 'running' | 'no_transmitter' | 'current' | 'stale' | 'not_simulated' | 'checking'

export interface ResultInput {
  enabledStations: number
  selectedCarriers: number
  valid: boolean | null
  running: boolean
  transmitting: boolean | null
  current: boolean
  previous: boolean
  pending: boolean
}

/** which result to show, in the order of the legacy workspace's state (app/views/workspace.py) */
export function resultState(i: ResultInput): ResultKind {
  if (!i.enabledStations) return 'empty'
  if (!i.selectedCarriers) return 'no_carrier'
  if (i.valid === false) return 'invalid'
  if (i.running) return 'running'
  if (i.transmitting === false) return 'no_transmitter'
  if (i.current) return 'current'
  if (i.pending && !i.previous) return 'checking'
  return i.previous ? 'stale' : 'not_simulated'
}

export const ACTIVE_JOB = new Set(['queued', 'running', 'cancelling'])

/** the carriers of a generation that have no result in it (by_generation leaves carriers without results out) */
export function missingFromGeneration(generation: string, included: string[], carriers: { id: string; generation: string }[]): string[] {
  return carriers.filter((c) => c.generation === generation && !included.includes(c.id)).map((c) => c.id)
}

/**
 * An evaluation is current only for the design it was computed for (its configuration's signature) and the carrier
 * shown: after an edit the previous answer is a stale result until the new one arrives.
 */
export function isCurrent(e: { carrier: string } | null, evaluatedFor: string, carrier: string | null, design: string): boolean {
  return !!e && e.carrier === carrier && evaluatedFor === design
}

function createDesign() {
  const studio = useStudioStore()
  const validation = shallowRef<Validation | null>(null)
  const traces = shallowRef<TraceStatusOut | null>(null)
  /** the evaluation of the shown carrier for the current design (null: none) */
  const evaluation = shallowRef<Evaluation | null>(null)
  /** why there is none: traces_missing (with counts), no_transmitter, invalid_configuration */
  const refusal = shallowRef<{ code: string; details: Record<string, unknown> } | null>(null)
  /** the last evaluation shown per carrier (a stale result is drawn dimmed after an edit that needs tracing) */
  const last = shallowRef<Record<string, Evaluation>>({})
  const pending = ref(0)
  const designSig = computed(() => signature(studio.config))
  /** the signature of the design `evaluation` belongs to */
  const evaluatedFor = ref('')
  let seq = 0
  let timer: ReturnType<typeof setTimeout> | null = null
  let controller: AbortController | null = null

  async function check(config: ExperimentConfig, carrier: string | null): Promise<void> {
    const mine = ++seq
    const sig = signature(config)
    controller?.abort()
    controller = new AbortController()
    const signal = controller.signal
    pending.value++
    try {
      const v = await validateDesign({ config: config as never }, signal)
      if (mine !== seq) return
      validation.value = v
      studio.remember(v.stations)
      if (!v.valid) {
        traces.value = null
        evaluation.value = null
        refusal.value = { code: 'invalid_configuration', details: {} }
        return
      }
      const [t, e] = await Promise.all([
        getTraceStatus({ config: config as never }, signal),
        carrier ? evaluateDesign({ config: config as never, carrier, generations: true }, signal).catch((err: unknown) => err) : Promise.resolve(null),
      ])
      if (mine !== seq) return
      traces.value = t
      if (e instanceof ApiError) {
        evaluation.value = null
        refusal.value = { code: e.code, details: e.details }
      } else if (e && !(e instanceof Error)) {
        evaluation.value = e as Evaluation
        evaluatedFor.value = sig
        refusal.value = null
        last.value = { ...last.value, [(e as Evaluation).carrier]: e as Evaluation }
      } else {
        evaluation.value = null
        refusal.value = e instanceof Error ? { code: 'error', details: { message: e.message } } : null
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return
      if (mine !== seq) return
      // the check failed (server error, connection lost): no result is current; the last one is shown as stale
      evaluation.value = null
      refusal.value = { code: err instanceof ApiError ? err.code : 'error', details: err instanceof ApiError ? err.details : {} }
    } finally {
      pending.value--
    }
  }

  function schedule(delay = DEBOUNCE_MS): void {
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => {
      timer = null
      if (studio.config) void check(studio.config, studio.carrier)
    }, delay)
  }

  watch(
    () => studio.experimentId,
    () => {
      last.value = {}
      evaluation.value = null
      validation.value = null
      traces.value = null
      refusal.value = null
    },
  )
  watch([designSig, () => studio.carrier], () => schedule(), { immediate: true })
  onBeforeUnmount(() => {
    if (timer) clearTimeout(timer)
    controller?.abort()
  })

  /** re-check now (after a run completed: its traces are cached) */
  function refresh(): void {
    schedule(0)
  }

  const shownTraces = computed(() => traces.value?.carriers.find((c) => c.carrier_id === studio.carrier) ?? null)
  const previous = computed(() => (studio.carrier ? (last.value[studio.carrier] ?? null) : null))
  const current = computed(() => (isCurrent(evaluation.value, evaluatedFor.value, studio.carrier, designSig.value) ? evaluation.value : null))
  /** what is drawn: the current evaluation, else the last one of this carrier (stale) */
  const shown = computed(() => current.value ?? (refusal.value?.code === 'no_transmitter' ? null : previous.value))
  const errors = computed(() => validation.value?.errors ?? [])
  const warnings = computed(() => validation.value?.warnings ?? [])

  function kind(job: Job | null): ResultKind {
    return resultState({
      enabledStations: studio.stations.filter((s) => s.enabled).length,
      selectedCarriers: studio.selectedCarriers.length,
      valid: validation.value ? validation.value.valid : null,
      running: !!job && ACTIVE_JOB.has(job.state),
      transmitting: shownTraces.value ? shownTraces.value.transmitting : refusal.value?.code === 'no_transmitter' ? false : null,
      current: !!current.value,
      previous: !!previous.value,
      pending: pending.value > 0,
    })
  }

  return { validation, traces, evaluation, refusal, last, pending, shownTraces, previous, current, shown, errors, warnings, kind, refresh }
}

export type Design = ReturnType<typeof createDesign>
const KEY: InjectionKey<Design> = Symbol('studio-design')

export function provideDesign(): Design {
  const d = createDesign()
  provide(KEY, d)
  return d
}

export function useDesign(): Design {
  const d = inject(KEY)
  if (!d) throw new Error('useDesign() outside the Studio page')
  return d
}
