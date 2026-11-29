/**
 * A preview layer of points on the Studio map, drawn on the map instance the map component exposes (not as stations):
 * the distribution suggestion (U5: proposed stations, lattice points without a roof, candidate roofs) and the picked
 * end of a line-of-sight profile (A11). Its own GeoJSON source and circle layer, styled apart from stations and rule
 * roofs; re-added if the style reloads; removed with the page. Display only.
 */
import type { Map as MlMap } from 'maplibre-gl'
import { onBeforeUnmount, watch, type Ref } from 'vue'

export interface OverlayPoint {
  lon: number
  lat: number
  kind: 'station' | 'unplaced' | 'candidate' | 'profile'
  id: string | null
}

export const OVERLAY_SOURCE = 'studio-preview-points'

export function overlayFeatures(points: OverlayPoint[]) {
  return {
    type: 'FeatureCollection' as const,
    features: points
      .filter((p) => Number.isFinite(p.lon) && Number.isFinite(p.lat))
      .map((p) => ({ type: 'Feature' as const, geometry: { type: 'Point' as const, coordinates: [p.lon, p.lat] }, properties: { kind: p.kind, id: p.id ?? '' } })),
  }
}

export function usePointOverlay(map: () => MlMap | null | undefined, points: Ref<OverlayPoint[]>, colors: () => { accent: string; muted: string; ink: string }) {
  let attached: MlMap | null = null

  function ensure(m: MlMap): void {
    if (!m.isStyleLoaded()) return
    const data = overlayFeatures(points.value) as never
    const src = m.getSource(OVERLAY_SOURCE) as { setData?: (d: unknown) => void } | undefined
    if (src?.setData) src.setData(data)
    else m.addSource(OVERLAY_SOURCE, { type: 'geojson', data })
    if (!m.getLayer(OVERLAY_SOURCE)) {
      const c = colors()
      m.addLayer({
        id: OVERLAY_SOURCE,
        type: 'circle',
        source: OVERLAY_SOURCE,
        paint: {
          'circle-radius': ['match', ['get', 'kind'], 'station', 7, 'profile', 6, 'unplaced', 5, 3],
          'circle-color': ['match', ['get', 'kind'], 'station', c.accent, 'profile', c.ink, 'rgba(0,0,0,0)'],
          'circle-opacity': 0.85,
          'circle-stroke-width': ['match', ['get', 'kind'], 'unplaced', 2, 1.5],
          'circle-stroke-color': ['match', ['get', 'kind'], 'station', '#ffffff', 'profile', '#ffffff', c.muted],
        },
      })
    }
  }

  function onStyle(): void {
    if (attached) ensure(attached)
  }

  function attach(): void {
    const m = map()
    if (!m) return
    if (attached !== m) {
      attached?.off('styledata', onStyle)
      attached = m
      m.on('styledata', onStyle)
    }
    ensure(m)
  }
  // the map instance is watched shallowly: a deep watcher would traverse MapLibre's internals, whose Set-like
  // objects make Vue's traversal throw ("Set.prototype.forEach called on incompatible receiver"); only the plain
  // overlay points are watched deeply
  watch(map, attach, { immediate: true })
  watch(points, attach, { deep: true })
  onBeforeUnmount(() => {
    attached?.off('styledata', onStyle)
    try {
      if (attached?.getLayer(OVERLAY_SOURCE)) attached.removeLayer(OVERLAY_SOURCE)
      if (attached?.getSource(OVERLAY_SOURCE)) attached.removeSource(OVERLAY_SOURCE)
    } catch {
      /* the map is already gone */
    }
  })
}
