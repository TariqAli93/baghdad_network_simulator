/**
 * The studio's one server-sent event stream (GET /api/v1/events) and what it invalidates.
 *
 * - One EventSource for the whole application. The browser reconnects by itself (the server sends `retry: 3000`)
 *   and sends Last-Event-ID, so the server replays what happened meanwhile; if the browser gives up (an HTTP error),
 *   a new stream is opened after 5 s with `?after=` the last id seen.
 * - Events say what changed, not the new data: each one invalidates the Vue Query keys of its topic, and the
 *   queries refetch through REST (the database is the source of truth). Invalidations within 200 ms are merged.
 * - `reset` (the server no longer has the events after our id) and a reconnection after a lost stream refetch
 *   every list. While the stream is lost, screens may poll slowly (`eventStreamState`).
 */
import type { QueryClient, QueryKey } from '@tanstack/vue-query'
import { readonly, ref } from 'vue'

export type StreamState = 'connecting' | 'open' | 'lost'

export interface StreamEvent {
  seq: number
  topic: string
  type: string
  entity_id: string | null
  revision: number | null
  payload: Record<string, unknown>
  ts: string
}

export const TOPICS = ['job', 'run', 'experiment', 'project', 'migration', 'artifact', 'system', 'dataset'] as const

const JOBS: QueryKey = ['api', 'v1', 'jobs']
const RUNS: QueryKey = ['api', 'v1', 'runs']
const EXPERIMENTS: QueryKey = ['api', 'v1', 'experiments']
const PROJECTS: QueryKey = ['api', 'v1', 'projects']
const ARTIFACTS: QueryKey = ['api', 'v1', 'artifacts']
const STUDY_AREAS: QueryKey = ['api', 'v1', 'study-areas']
const EVERYTHING: QueryKey[] = [JOBS, RUNS, EXPERIMENTS, PROJECTS, ARTIFACTS]
const MERGE_MS = 200
const REOPEN_MS = 5000

const state = ref<StreamState>('connecting')
/** connecting | open | lost (shown in the status bar; JobStatus polls slowly only while lost) */
export const eventStreamState = readonly(state)

/** the query keys an event makes stale (prefixes: a list key also covers its items) */
export function keysFor(e: Pick<StreamEvent, 'topic' | 'type' | 'payload'>): QueryKey[] {
  switch (e.topic) {
    case 'job': {
      // a finished job wrote a run: the runs and the experiments' run lists change with it
      const finished = e.type === 'job.run_linked' || (e.type === 'job.state' && e.payload.to === 'completed')
      return finished ? [JOBS, RUNS, EXPERIMENTS] : [JOBS]
    }
    case 'run':
      return [RUNS, EXPERIMENTS]
    case 'migration':
      return [RUNS, EXPERIMENTS, PROJECTS]
    case 'experiment':
      return [EXPERIMENTS, PROJECTS]
    case 'project':
      return [PROJECTS]
    case 'artifact':
      return [ARTIFACTS]
    case 'dataset': {
      // study areas, snapshots, scene builds, observations (one area's observation lists only for those)
      const area = typeof e.payload.area === 'string' ? e.payload.area : null
      if (area && e.type.startsWith('dataset.observation')) return [[...STUDY_AREAS, area, 'observations'], [...STUDY_AREAS, area, 'worklist']]
      return e.type === 'dataset.imported' ? [STUDY_AREAS, PROJECTS] : [STUDY_AREAS]
    }
    default:
      return []
  }
}

type Listener = (e: StreamEvent) => void
const listeners = new Set<Listener>()

/** react to the stream's events directly (most screens only need the query invalidation); returns unsubscribe */
export function onStreamEvent(fn: Listener): () => void {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

/** Open the stream; returns a function that closes it. */
export function startEventStream(client: QueryClient, url = '/api/v1/events'): () => void {
  if (typeof EventSource === 'undefined') {
    state.value = 'lost'
    return () => {}
  }
  let source: EventSource | null = null
  let lastSeq = 0
  let lost = false
  let stopped = false
  let merge: ReturnType<typeof setTimeout> | null = null
  let reopen: ReturnType<typeof setTimeout> | null = null
  const pending = new Map<string, QueryKey>()

  function flush(): void {
    merge = null
    for (const key of pending.values()) void client.invalidateQueries({ queryKey: key })
    pending.clear()
  }
  function invalidate(keys: QueryKey[]): void {
    for (const k of keys) pending.set(JSON.stringify(k), k)
    if (keys.length) merge ??= setTimeout(flush, MERGE_MS)
  }
  function remember(e: MessageEvent): void {
    const id = Number(e.lastEventId)
    if (Number.isInteger(id) && id >= 0) lastSeq = id
  }

  function open(): void {
    reopen = null
    state.value = 'connecting'
    const s = new EventSource(lastSeq ? `${url}?after=${lastSeq}` : url)
    source = s
    s.onopen = () => {
      state.value = 'open'
      if (lost) {
        lost = false
        invalidate(EVERYTHING) // replay covers the gap; refetching also covers a server with a new database
      }
    }
    s.onerror = () => {
      if (stopped) return
      state.value = 'lost'
      lost = true
      if (s.readyState === EventSource.CLOSED) {
        // the browser gave up (the server answered with an error): open a new stream from the last id seen
        source = null
        reopen = setTimeout(open, REOPEN_MS)
      }
    }
    s.addEventListener('hello', (e) => remember(e as MessageEvent))
    s.addEventListener('reset', (e) => {
      remember(e as MessageEvent)
      invalidate(EVERYTHING)
    })
    for (const topic of TOPICS) {
      s.addEventListener(topic, (e) => {
        const m = e as MessageEvent<string>
        remember(m)
        let event: StreamEvent
        try {
          event = JSON.parse(m.data) as StreamEvent
        } catch {
          return
        }
        invalidate(keysFor(event))
        for (const fn of listeners) fn(event)
      })
    }
  }

  open()
  return () => {
    stopped = true
    source?.close()
    if (reopen) clearTimeout(reopen)
    if (merge) clearTimeout(merge)
    pending.clear()
  }
}
