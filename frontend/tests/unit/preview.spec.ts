import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'

import { ApiError } from '@/api/http'

vi.mock('@/features/map/raster', async () => {
  const { ref: vueRef } = await import('vue')
  return {
    // the real colouring runs in a Web Worker (absent in jsdom): stubbed, the composable's scheduling is tested
    scaleFor: vi.fn(() => ({ kind: 'seq', vmin: -10, vmax: 40, scale: 1, unit: 'dB', lut: ['#000000'], categories: [] })),
    useRasterImage: vi.fn(() => ({ url: vueRef('blob:preview'), clamped: vueRef({ low: 0, high: 0 }), error: vueRef(null) })),
  }
})

const { PREVIEW_DEBOUNCE_MS, createPreviewScheduler, previewBody, usePreview } = await import('@/features/preview/preview')
type PreviewInfo = import('@/features/preview/preview').PreviewInfo
type PreviewBody = import('@/features/preview/preview').PreviewBody

function deferred<T>() {
  let resolve!: (v: T) => void
  let reject!: (e: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

/** a station as bns.app.workspace.Station stores it (the studio's working configuration holds these) */
function station(id: string, extra: Record<string, unknown> = {}) {
  return {
    station_id: id,
    x: 10,
    y: 20,
    antenna_height_m: 21,
    mount: 'rooftop',
    tx_power_dbm: 46,
    pattern: 'tr38901',
    sectors: 3,
    azimuth_deg: 0,
    downtilt_deg: 10,
    building_id: 'way/1',
    enabled: true,
    origin: 'site rule',
    carriers: null as unknown[] | null,
    ...extra,
  }
}

function config(stations: ReturnType<typeof station>[]) {
  return { experiment_id: 'exp', area: 'tahrir_bab_al_sharqi_study', variant: 'v', profile: 'preview', stations }
}

describe('preview scheduler', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  function setup() {
    const calls: { body: string; signal: AbortSignal; answer: ReturnType<typeof deferred<string>> }[] = []
    const results: string[] = []
    const errors: unknown[] = []
    const states: string[] = []
    const s = createPreviewScheduler<string, string>({
      fetch: (body, signal) => {
        const answer = deferred<string>()
        calls.push({ body, signal, answer })
        return answer.promise
      },
      onResult: (r) => results.push(r),
      onError: (e) => errors.push(e),
      onState: (st) => states.push(st),
    })
    return { s, calls, results, errors, states }
  }

  it('sends only after 80 ms without a change, with the latest body', async () => {
    const { s, calls } = setup()
    s.request('a')
    await vi.advanceTimersByTimeAsync(40)
    s.request('b')
    await vi.advanceTimersByTimeAsync(70)
    s.request('c')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS - 1)
    expect(calls).toHaveLength(0)
    await vi.advanceTimersByTimeAsync(1)
    expect(calls.map((c) => c.body)).toEqual(['c'])
  })

  it('aborts the request in flight when a newer one is sent', async () => {
    const { s, calls } = setup()
    s.request('a')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    s.request('b')
    expect(calls[0]!.signal.aborted).toBe(false) // still waiting for the pause
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    expect(calls[0]!.signal.aborted).toBe(true)
    expect(calls[1]!.signal.aborted).toBe(false)
  })

  it('ignores answers that arrive out of order', async () => {
    const { s, calls, results } = setup()
    s.request('a')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    s.request('b')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    calls[1]!.answer.resolve('answer b')
    await vi.advanceTimersByTimeAsync(0)
    calls[0]!.answer.resolve('answer a') // the older request answers last (it ignored its abort)
    await vi.advanceTimersByTimeAsync(0)
    expect(results).toEqual(['answer b'])
  })

  it('drops a late failure of a superseded request and aborts silently', async () => {
    const { s, calls, results, errors } = setup()
    s.request('a')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    s.request('b')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    calls[0]!.answer.reject(new DOMException('aborted', 'AbortError'))
    calls[1]!.answer.resolve('answer b')
    await vi.advanceTimersByTimeAsync(0)
    expect(errors).toEqual([])
    expect(results).toEqual(['answer b'])
  })

  it('does not send a body again that is in flight or shown, and settles a change undone within the pause', async () => {
    const { s, calls, states } = setup()
    s.request('a')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    calls[0]!.answer.resolve('answer a')
    await vi.advanceTimersByTimeAsync(0)
    s.request('b') // moved ...
    s.request('a') // ... and back before the pause ended
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS * 2)
    expect(calls).toHaveLength(1)
    expect(states.at(-1)).toBe('answered')
  })

  it('sends the same body again after a failure', async () => {
    const { s, calls, errors } = setup()
    s.request('a')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    calls[0]!.answer.reject(new Error('server stopped'))
    await vi.advanceTimersByTimeAsync(0)
    expect(errors).toHaveLength(1)
    s.request('a')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    expect(calls).toHaveLength(2)
  })

  it('cancels the pause and the request in flight on null', async () => {
    const { s, calls, results } = setup()
    s.request('a')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    s.request('b')
    s.request(null)
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS * 2)
    expect(calls).toHaveLength(1)
    expect(calls[0]!.signal.aborted).toBe(true)
    calls[0]!.answer.resolve('late')
    await vi.advanceTimersByTimeAsync(0)
    expect(results).toEqual([])
  })
})

describe('preview request body', () => {
  it('sends the working configuration; during a drag the stations, with the pointer position of the dragged one', () => {
    const a = station('S1')
    const b = station('S2', { carriers: [{ carrier_id: 'lte_1800', enabled: true }] })
    const cfg = config([a, b])
    const still = previewBody({ config: cfg, carrier: 'lte_1800', layer: 'sinr_db' })!
    expect(still.config).toBe(cfg)
    expect(still.stations).toBeUndefined() // the configuration's stations, as they are
    const body = previewBody({ config: cfg, carrier: 'lte_1800', layer: 'sinr_db', dragging: { id: 'S2', lon: 44.42, lat: 33.34 } })!
    expect(body.stations).toEqual([{ station: a }, { station: b, lon: 44.42, lat: 33.34 }])
    expect(previewBody({ config: cfg, carrier: 'lte_1800', layer: 'sinr_db', dragging: { id: 'S9', lon: 1, lat: 2 } })!.stations).toBeUndefined()
  })

  it('previews only received power, SINR and the serving station', () => {
    const args = { config: config([station('S1')]), carrier: 'lte_1800' }
    expect(previewBody({ ...args, layer: 'rate_bps' })).toBeNull()
    expect(previewBody({ ...args, layer: 'covered' })).toBeNull()
    expect(previewBody({ ...args, layer: 'serving_station' })?.layer).toBe('serving_station')
    expect(previewBody({ ...args, carrier: null, layer: 'sinr_db' })).toBeNull()
    expect(previewBody({ experimentId: 'exp', carrier: 'lte_1800', layer: 'sinr_db' })).toEqual({ experiment_id: 'exp', carrier_id: 'lte_1800', layer: 'sinr_db' })
    expect(previewBody({ carrier: 'lte_1800', layer: 'sinr_db' })).toBeNull()
  })
})

describe('usePreview', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  const meta = {
    approximate: true,
    carrier: 'lte_1800',
    layer: 'sinr_db',
    shape: [2, 3],
    crs: { proj: '+proj=tmerc', center_lat: 33.3, center_lon: 44.4 },
    x0: 0,
    y0: 0,
    cell_size_m: 25,
    unit: 'dB',
    corners_wgs84: [
      [44.4, 33.31],
      [44.41, 33.31],
      [44.41, 33.3],
      [44.4, 33.3],
    ],
    value_range: { min: -5, max: 20 },
    nodata: 'NaN',
    index_labels: null,
    outdoor_cells: 6,
    sha256: 'x',
    bytes: 24,
  } as const

  function client() {
    const info = { approximate: true, label: 'Approximate preview', meta, assumptions: { status: 'provisional' } } as unknown as PreviewInfo
    return {
      meta: vi.fn<(b: PreviewBody, s: AbortSignal) => Promise<PreviewInfo>>(async () => info),
      grid: vi.fn<(b: PreviewBody, s: AbortSignal) => Promise<ArrayBuffer>>(async () => new Float32Array([1, 2, 3, 4, 5, 6]).buffer),
    }
  }

  it('fetches the metadata once per drag and a grid after each pause; marks everything approximate', async () => {
    const c = client()
    const cfg = ref(config([station('S1'), station('S2', { x: 300 })]))
    const dragging = ref<{ id: string; lon: number; lat: number } | null>(null)
    const scope = effectScope()
    const p = scope.run(() => usePreview({ config: cfg, carrier: 'lte_1800', layer: 'sinr_db', presentation: null, dragging, client: c }))!
    expect(p.approximate).toBe(true)
    expect(p.state.value).toBe('pending')
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    expect(c.meta).toHaveBeenCalledTimes(1)
    expect(c.grid).toHaveBeenCalledTimes(1)
    expect(p.state.value).toBe('ready')
    expect(Array.from(p.grid.value!.values)).toEqual([1, 2, 3, 4, 5, 6])
    expect(p.rasterLayer.value?.corners).toEqual(meta.corners_wgs84)

    for (const lat of [33.331, 33.332, 33.333]) {
      dragging.value = { id: 'S1', lon: 44.41, lat }
      await nextTick()
      await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    }
    expect(c.grid).toHaveBeenCalledTimes(4)
    expect(c.meta).toHaveBeenCalledTimes(1) // during the drag only the grid travels
    expect(c.grid.mock.calls.at(-1)![0].stations![0]).toMatchObject({ lon: 44.41, lat: 33.333 })
    expect(c.grid.mock.calls.at(-1)![0].stations![1]).toEqual({ station: cfg.value.stations[1] })

    dragging.value = null // dropped: the core placed it (the store's edit), the metadata is fetched again
    cfg.value = config([station('S1', { x: 11, y: 22 }), station('S2', { x: 300 })])
    await nextTick()
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    expect(c.meta).toHaveBeenCalledTimes(2)
    scope.stop()
  })

  it('keeps the last preview when the core refuses the dragged position', async () => {
    const c = client()
    const dragging = ref<{ id: string; lon: number; lat: number } | null>(null)
    const scope = effectScope()
    const p = scope.run(() => usePreview({ config: config([station('S1')]), carrier: 'lte_1800', layer: 'sinr_db', presentation: null, dragging, client: c }))!
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    c.grid.mockRejectedValueOnce(new ApiError(422, 'placement_monument', 'monument'))
    dragging.value = { id: 'S1', lon: 44.5, lat: 33.4 }
    await nextTick()
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    expect(p.state.value).toBe('refused')
    expect(p.code.value).toBe('placement_monument')
    expect(p.grid.value).not.toBeNull()
    scope.stop()
  })

  it('is off when disabled and empty when no station transmits', async () => {
    const c = client()
    const enabled = ref(false)
    const scope = effectScope()
    const p = scope.run(() => usePreview({ config: config([station('S1')]), carrier: 'lte_1800', layer: 'sinr_db', presentation: null, enabled, client: c }))!
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    expect(p.state.value).toBe('off')
    expect(c.meta).not.toHaveBeenCalled()
    c.meta.mockRejectedValueOnce(new ApiError(422, 'no_transmitter', 'none'))
    enabled.value = true
    await nextTick()
    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS)
    expect(p.state.value).toBe('empty')
    expect(p.grid.value).toBeNull()
    scope.stop()
  })
})
