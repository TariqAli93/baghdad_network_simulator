/**
 * Phase 6 (measured): MapLibre serialises GeoJSON for its worker by walking every property. Vue Query keeps a query's
 * data in a deep reactive proxy, so the study area's buildings (≈ 2,500 footprints, 0.9 MB) were walked through
 * proxy traps: 135 ms of main-thread time in one long task at Studio start (12 ms with the raw objects). The map
 * component hands MapLibre the raw collection it is given (toRaw, shallow), on the first load and on every later
 * change. That is the whole gain where the collection is the query's own data (Studio, Analysis A/B); Study Area and
 * Planning build their collection from the reactive data, so its coordinate arrays stay proxies there (Phase 6 review
 * m4: not changed, not measured as a bottleneck on those screens).
 */
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { isProxy, nextTick, reactive, readonly } from 'vue'

const sent: { id: string; data: unknown }[] = []
const handlers: Record<string, ((e?: unknown) => void)[]> = {}

vi.mock('maplibre-gl/dist/maplibre-gl-worker.mjs?url', () => ({ default: '/assets/maplibre-gl-worker.mjs' }))
vi.mock('maplibre-gl', () => {
  const canvas = document.createElement('canvas')
  const container = document.createElement('div')
  class FakeMap {
    private sources: Record<string, unknown> = {}
    constructor() {
      for (const k of Object.keys(handlers)) delete handlers[k]
    }
    on(ev: string, fn: (e?: unknown) => void) {
      ;(handlers[ev] ??= []).push(fn)
      return this
    }
    once(ev: string, fn: (e?: unknown) => void) {
      return this.on(ev, fn)
    }
    off() {
      return this
    }
    addControl() {
      return this
    }
    removeControl() {
      return this
    }
    getContainer() {
      return container
    }
    getCanvas() {
      return canvas
    }
    addSource(id: string, src: { data?: unknown }) {
      sent.push({ id, data: src.data })
      this.sources[id] = { setData: (data: unknown) => sent.push({ id, data }) }
    }
    getSource(id: string) {
      return this.sources[id]
    }
    removeSource() {}
    addLayer() {}
    getLayer() {
      return undefined
    }
    removeLayer() {}
    setPaintProperty() {}
    setLayoutProperty() {}
    setFilter() {}
    fitBounds() {}
    getPitch() {
      return 0
    }
    getBearing() {
      return 0
    }
    getZoom() {
      return 15
    }
    getCenter() {
      return { lng: 44.4, lat: 33.3 }
    }
    remove() {}
  }
  class Control {}
  return { Map: FakeMap, ScaleControl: Control, AttributionControl: Control, Marker: class {}, setWorkerUrl: () => {}, addProtocol: () => {} }
})
vi.mock('@/api/generated/tiles/tiles', async () => {
  const { ref } = await import('vue')
  return { useListTileArchives: () => ({ data: ref({ archives: [] }) }) }
})
vi.mock('vuetify', () => ({ useTheme: () => ({ current: { value: { dark: false, colors: { 'map-building': '#ccc', primary: '#00f' } } } }) }))

import StudioMap, { type FeatureCollection } from '@/features/map/StudioMap.vue'
import { i18n } from '@/i18n'

const square = (id: string, x: number): FeatureCollection['features'][number] => ({
  type: 'Feature',
  geometry: { type: 'Polygon', coordinates: [[[x, 33.3], [x + 0.001, 33.3], [x + 0.001, 33.301], [x, 33.3]]] },
  properties: { id, h: 12, cat: 'observed' },
})

beforeEach(() => {
  setActivePinia(createPinia())
  sent.length = 0
})

describe('StudioMap hands MapLibre raw GeoJSON (never a reactive proxy)', () => {
  it('on load and when the buildings change', async () => {
    // as Vue Query returns them: a readonly deep reactive proxy
    const query = reactive({ data: { type: 'FeatureCollection' as const, features: [square('way/1', 44.4)] } })
    const w = mount(StudioMap, {
      props: { viewKey: 'test', buildings: readonly(query).data as unknown as FeatureCollection },
      global: { plugins: [[VueQueryPlugin, { queryClient: new QueryClient() }], i18n] as never },
    })
    for (const fn of handlers.load ?? []) fn()
    await flushPromises()
    const first = sent.find((s) => s.id === 'buildings')
    expect(first).toBeTruthy()
    expect(isProxy(first!.data)).toBe(false)
    expect((first!.data as FeatureCollection).features).toHaveLength(1)
    expect(isProxy((first!.data as FeatureCollection).features[0])).toBe(false)

    query.data = { type: 'FeatureCollection', features: [square('way/1', 44.4), square('way/2', 44.41)] }
    await w.setProps({ buildings: readonly(query).data as unknown as FeatureCollection })
    await nextTick()
    const later = sent.filter((s) => s.id === 'buildings').at(-1)!
    expect(later).not.toBe(first)
    expect(isProxy(later.data)).toBe(false)
    expect((later.data as FeatureCollection).features).toHaveLength(2)
    w.unmount()
  })
})
