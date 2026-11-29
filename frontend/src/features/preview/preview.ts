/**
 * Approximate placement preview while stations are placed or dragged (POST /api/v1/preview, bns.analysis.approximate):
 * 3GPP TR 38.901 median path loss with line of sight from the building footprints and roof heights, with the
 * experiment's antennas, powers, losses and SINR rule. NEVER a result: not ray-traced, never stored, compared or
 * reported; shown only under PreviewBadge.
 *
 * Requests leave 80 ms after the last change (spec §5.5). A newer request aborts the one in flight (AbortController)
 * and an answer that is no longer the latest is dropped, whatever order the answers arrive in. During a drag only the
 * float32 grid travels (one round trip); the metadata (grid corners, labels, assumptions) is fetched with the first
 * request and again whenever the inputs settle (no drag in progress), so it always matches the stations shown.
 */
import { computed, onScopeDispose, ref, shallowRef, toValue, watch, type MaybeRefOrGetter } from 'vue'

import type { GridMeta, Presentation } from '@/api/generated/model'
import { ApiError, request } from '@/api/http'
import { scaleFor, useRasterImage, type RasterInput } from '@/features/map/raster'
import { perfMark } from '@/lib/perf'

export const PREVIEW_DEBOUNCE_MS = 80
export const PREVIEW_LAYERS = ['rx_power_dbm', 'sinr_db', 'serving_station'] as const
export type PreviewLayer = (typeof PREVIEW_LAYERS)[number]
export type LosRule = 'height_2_5d' | 'footprint_2d'
/** codes of the core's placement refusals for a dragged station (bns.app.workspace.PlacementError) */
export const REFUSALS = ['outside', 'monument', 'rooftop_only', 'height_needed'] as const

export type PreviewState =
  | 'off' // disabled, or nothing to preview (no experiment, carrier or layer)
  | 'unsupported' // the shown layer has no preview (rates, coverage)
  | 'pending' // waiting for the 80 ms pause
  | 'loading'
  | 'ready'
  | 'refused' // the core would not place the dragged station there (the last preview stays)
  | 'empty' // no station transmits on the carrier
  | 'error'

export interface DragPosition {
  id: string
  lon: number
  lat: number
}

/**
 * An experiment configuration as bns.app.experiments stores it (the studio's working copy, useStudioStore().config);
 * typed structurally so the preview depends only on what it sends.
 */
export interface PreviewConfig {
  stations?: { station_id: string }[]
}

/** POST body: the experiment (saved id or unsaved configuration), the carrier, and during a drag the stations */
export interface PreviewBody {
  experiment_id?: string
  config?: PreviewConfig
  carrier_id: string
  layer: PreviewLayer
  /** only while a station is dragged: every station as stored, the dragged one with the pointer position */
  stations?: { station: object; lon?: number; lat?: number }[]
  los_rule?: LosRule
}

/** bns_studio.api.preview.PreviewGridMeta */
export interface PreviewMeta {
  approximate: true
  carrier: string
  layer: string
  shape: number[]
  dtype?: 'float32'
  byte_order?: 'little'
  row_order?: 'south_to_north'
  column_order?: 'west_to_east'
  crs: { kind?: 'local_transverse_mercator'; proj: string; center_lat: number; center_lon: number }
  x0: number
  y0: number
  cell_size_m: number
  unit: string
  corners_wgs84: number[][]
  value_range: { min: number; max: number } | null
  nodata: string
  index_labels: string[] | null
  outdoor_cells: number
  sha256: string
  bytes: number
}

/** bns_studio.api.preview.PreviewOut */
export interface PreviewInfo {
  approximate: true
  ray_traced: false
  label: string
  summary_note: string
  meta: PreviewMeta
  layers: string[]
  los_rule: LosRule
  station_ids: string[]
  transmitting_stations: string[]
  sectors: [string, number][]
  assumptions: Record<string, unknown>
  compute_ms: number
  cached: boolean
}

export interface PreviewClient {
  meta(body: PreviewBody, signal: AbortSignal): Promise<PreviewInfo>
  grid(body: PreviewBody, signal: AbortSignal): Promise<ArrayBuffer>
}

export const previewClient: PreviewClient = {
  meta: (data, signal) => request<PreviewInfo>({ url: '/api/v1/preview', method: 'POST', data, signal }),
  grid: (data, signal) =>
    request<ArrayBuffer>({ url: '/api/v1/preview/grid', method: 'POST', data, signal, responseType: 'arraybuffer', headers: { Accept: 'application/octet-stream' } }),
}

export function isPreviewLayer(layer: string | null | undefined): layer is PreviewLayer {
  return !!layer && (PREVIEW_LAYERS as readonly string[]).includes(layer)
}

/**
 * The request for the working configuration (preferred: what the user sees, saved or not) or, without one, the
 * saved experiment as stored. While a station of the configuration is dragged, the stations travel with the pointer
 * position of that one: the core places it there (roof snapping) before the preview, as a drop would.
 */
export function previewBody(input: {
  experimentId?: string | null
  config?: PreviewConfig | null
  carrier?: string | null
  layer?: string | null
  dragging?: DragPosition | null
  losRule?: LosRule
}): PreviewBody | null {
  const { experimentId, config, carrier, layer, dragging, losRule } = input
  if (!carrier || !isPreviewLayer(layer) || (!config && !experimentId)) return null
  const stations = config?.stations ?? []
  const dragged = dragging && stations.some((s) => s.station_id === dragging.id) ? dragging : null
  return {
    ...(config ? { config } : { experiment_id: experimentId! }),
    carrier_id: carrier,
    layer,
    ...(dragged
      ? { stations: stations.map((s) => (s.station_id === dragged.id ? { station: s, lon: dragged.lon, lat: dragged.lat } : { station: s })) }
      : {}),
    ...(losRule ? { los_rule: losRule } : {}),
  }
}

// ---------------------------------------------------------------- scheduling: debounce, abort, latest answer only
export interface SchedulerOptions<B, R> {
  delayMs?: number
  key?: (body: B) => string
  fetch: (body: B, signal: AbortSignal) => Promise<R>
  onResult: (result: R, body: B, ms: number) => void
  onError: (error: unknown, body: B) => void
  /** pending: waiting for the pause; loading: sent; answered: the body asked for is the one already shown */
  onState?: (state: 'idle' | 'pending' | 'loading' | 'answered') => void
  now?: () => number
}

function isAbort(e: unknown): boolean {
  return (e instanceof DOMException || e instanceof Error) && e.name === 'AbortError'
}

/**
 * request(body) restarts the pause; when it ends the body is sent, aborting the request in flight. An answer
 * (or failure) is delivered only for the latest request sent; a body equal to the one in flight or last shown is
 * not sent again. request(null) cancels everything.
 */
export function createPreviewScheduler<B, R>(o: SchedulerOptions<B, R>) {
  const delay = o.delayMs ?? PREVIEW_DEBOUNCE_MS
  const keyOf = o.key ?? ((b: B) => JSON.stringify(b))
  const now = o.now ?? (() => performance.now())
  let timer: ReturnType<typeof setTimeout> | null = null
  let controller: AbortController | null = null
  let seq = 0
  let current: string | null = null // key of the request in flight or last answered

  function clearTimer(): void {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }

  function send(body: B, key: string): void {
    controller?.abort()
    const mine = ++seq
    const c = (controller = new AbortController())
    current = key
    o.onState?.('loading')
    const t0 = now()
    o.fetch(body, c.signal).then(
      (r) => {
        if (mine !== seq) return // superseded: an older answer arriving late is dropped
        controller = null
        o.onResult(r, body, now() - t0)
      },
      (e) => {
        if (mine !== seq || isAbort(e)) return
        controller = null
        current = null // a failed request may be retried with the same body
        o.onError(e, body)
      },
    )
  }

  return {
    request(body: B | null): void {
      clearTimer()
      if (body === null) {
        controller?.abort()
        controller = null
        seq++
        current = null
        o.onState?.('idle')
        return
      }
      const key = keyOf(body)
      if (key === current) {
        // back to what is in flight or shown (a change undone within the pause): nothing to send
        o.onState?.(controller ? 'loading' : 'answered')
        return
      }
      o.onState?.('pending')
      timer = setTimeout(() => {
        timer = null
        send(body, key)
      }, delay)
    },
    /** forget the last answer (the next identical body is sent again) */
    invalidate(): void {
      current = null
    },
    dispose(): void {
      clearTimer()
      controller?.abort()
      controller = null
      seq++
    },
  }
}

// ---------------------------------------------------------------- the composable
export interface PreviewOptions {
  /** the working configuration (useStudioStore().config), sent as an unsaved configuration */
  config: MaybeRefOrGetter<PreviewConfig | null | undefined>
  /** without a configuration: the saved experiment as stored */
  experimentId?: MaybeRefOrGetter<string | null | undefined>
  carrier: MaybeRefOrGetter<string | null | undefined>
  layer: MaybeRefOrGetter<string | null | undefined>
  presentation: MaybeRefOrGetter<Presentation | null | undefined>
  enabled?: MaybeRefOrGetter<boolean>
  /** the station being dragged and its pointer position (marker drag events); null when nothing is dragged */
  dragging?: MaybeRefOrGetter<DragPosition | null | undefined>
  opacity?: MaybeRefOrGetter<number>
  losRule?: MaybeRefOrGetter<LosRule | undefined>
  delayMs?: number
  client?: PreviewClient
}

/** a preview grid in the shape the run-grid helpers (scaleFor, useRasterImage, cellAt) read */
export function asGridMeta(m: PreviewMeta): GridMeta {
  const counts = { cells: m.shape[0]! * m.shape[1]!, outdoor: m.outdoor_cells, nan: 0, neg_inf: 0, pos_inf: 0 }
  return {
    run_id: '',
    carrier: m.carrier,
    layer: m.layer,
    key: `preview:${m.layer}`,
    shape: m.shape,
    dtype: 'float32',
    byte_order: 'little',
    row_order: 'south_to_north',
    column_order: 'west_to_east',
    crs: { kind: 'local_transverse_mercator', proj: m.crs.proj, center_lat: m.crs.center_lat, center_lon: m.crs.center_lon, source: 'preview' },
    x0: m.x0,
    y0: m.y0,
    cell_size_m: m.cell_size_m,
    unit: m.unit,
    source_dtype: 'float32',
    masked: true,
    nodata: m.nodata,
    corners_wgs84: m.corners_wgs84,
    value_range: m.value_range,
    counts,
    recorded_counts: counts,
    index_labels: m.index_labels,
    sha256: m.sha256,
    bytes: m.bytes,
  }
}

interface Answer {
  info: PreviewInfo
  buffer: ArrayBuffer
  identity: string
}

/** what the metadata depends on: the experiment or configuration (unchanged during a drag), carrier, layer, LOS rule */
function identity(b: PreviewBody): string {
  return JSON.stringify([b.experiment_id ?? null, b.config ?? null, b.carrier_id, b.layer, b.los_rule ?? null])
}

export function usePreview(o: PreviewOptions) {
  const client = o.client ?? previewClient
  const state = ref<PreviewState>('off')
  const error = ref<string | null>(null)
  /** structured error code of the last failure (placement_outside, no_transmitter, ...) */
  const code = ref<string | null>(null)
  const latencyMs = ref<number | null>(null)
  const info = shallowRef<PreviewInfo | null>(null)
  const grid = shallowRef<RasterInput | null>(null)
  let metaKey: string | null = null

  const body = computed(() =>
    toValue(o.enabled ?? true)
      ? previewBody({
          experimentId: toValue(o.experimentId),
          config: toValue(o.config),
          carrier: toValue(o.carrier),
          layer: toValue(o.layer),
          dragging: toValue(o.dragging),
          losRule: toValue(o.losRule),
        })
      : null,
  )

  async function fetchPreview(b: PreviewBody, signal: AbortSignal): Promise<Answer> {
    const id = identity(b)
    // during a drag the configuration does not change (the move is saved to it on drop), so its metadata is reused
    // and only the grid travels. Otherwise the metadata request computes the preview and the grid request is
    // served from the server's preview cache.
    const reuse = !!toValue(o.dragging) && id === metaKey && info.value !== null
    perfMark('preview-send', { drag: !!b.stations, reuse })
    const meta = reuse ? info.value! : await client.meta(b, signal)
    const buffer = await client.grid(b, signal)
    if (buffer.byteLength !== meta.meta.bytes) throw new Error(`preview grid ${buffer.byteLength} bytes, expected ${meta.meta.bytes}`)
    return { info: meta, buffer, identity: id }
  }

  const scheduler = createPreviewScheduler<PreviewBody, Answer>({
    delayMs: o.delayMs,
    fetch: fetchPreview,
    onState: (s) => {
      if (s === 'pending' && state.value !== 'loading') state.value = 'pending'
      else if (s === 'loading') state.value = 'loading'
      else if (s === 'answered') state.value = grid.value ? 'ready' : state.value
    },
    onResult: (a, _b, ms) => {
      perfMark('preview-result', { ms })
      metaKey = a.identity
      info.value = a.info
      grid.value = { meta: asGridMeta(a.info.meta), values: new Float32Array(a.buffer) }
      latencyMs.value = Math.round(ms)
      error.value = null
      code.value = null
      state.value = 'ready'
    },
    onError: (e) => {
      code.value = e instanceof ApiError ? e.code : null
      perfMark('preview-error', { code: code.value })
      error.value = e instanceof Error ? e.message : String(e)
      const refusal = code.value?.startsWith('placement_')
      if (code.value === 'no_transmitter') {
        grid.value = null
        state.value = 'empty'
      } else state.value = refusal ? 'refused' : 'error' // a refused drag keeps the last preview on the map
    },
  })

  watch(
    body,
    (b) => {
      if (b) return scheduler.request(b)
      scheduler.request(null)
      grid.value = null
      info.value = null
      metaKey = null
      state.value = toValue(o.enabled ?? true) && !isPreviewLayer(toValue(o.layer)) && toValue(o.layer) ? 'unsupported' : 'off'
    },
    // deep: an edit made in place inside the configuration counts too (the scheduler compares request contents)
    { immediate: true, deep: true },
  )
  onScopeDispose(() => scheduler.dispose())

  const presentation = computed(() => toValue(o.presentation) ?? null)
  const scale = computed(() => {
    const p = presentation.value
    const g = grid.value
    if (!p || !g) return null
    const name = g.meta.layer
    return scaleFor(
      p.layers.find((l) => l.name === name),
      g.meta,
      p,
      'fixed',
    )
  })
  const raster = useRasterImage(
    grid,
    scale,
    computed(() => presentation.value?.colormaps.sequential_bad ?? '#e9e8e3'),
    computed(() => toValue(o.opacity ?? 0.85)),
  )
  /** for StudioMap's raster prop: the image, its corners and opacity */
  const rasterLayer = computed(() =>
    raster.url.value && grid.value ? { url: raster.url.value, corners: grid.value.meta.corners_wgs84 as [number, number][], opacity: toValue(o.opacity ?? 0.85) } : null,
  )

  return {
    approximate: true as const,
    state,
    error,
    code,
    latencyMs,
    info,
    grid,
    scale,
    url: raster.url,
    clamped: raster.clamped,
    rasterError: raster.error,
    rasterLayer,
    /** send the current inputs again (e.g. after the experiment was saved) */
    refresh(): void {
      scheduler.invalidate()
      metaKey = null
      if (body.value) scheduler.request(body.value)
    },
  }
}
