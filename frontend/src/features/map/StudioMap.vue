<script setup lang="ts">
/**
 * The studio's map (MapLibre GL), offline. A muted vector basemap is drawn underneath when the studio has a
 * prepared PMTiles archive (GET /api/v1/tiles; read by HTTP ranges from this origin, see features/map/basemap.ts);
 * without one the map shows only the studio's own data. On top: the study area's real building footprints with
 * their recorded heights (the authoritative buildings; the basemap's own buildings are hidden), the receiver and
 * clip boxes, a run's result grid as an image layer, stations with their sector bearings, and candidate roofs.
 *
 * The map keeps its position, zoom and pitch when data changes; it fits the area only the first time a view key
 * is seen. Geographic orientation is never mirrored for right-to-left languages.
 */
import * as maplibregl from 'maplibre-gl'
// MapLibre names its worker file through a variable that Vite cannot follow; the worker is self-contained, so
// it is served as an asset (offline, same origin) and passed explicitly
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type { GeoJSONSource, ImageSource, LngLatLike, Map as MlMap } from 'maplibre-gl'
import { Compass, Maximize2, Minus, Plus } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, toRaw, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useListTileArchives } from '@/api/generated/tiles/tiles'
import {
  BASEMAP_SOURCE,
  basemapLayers,
  escapeHtml,
  mergeAttribution,
  pickBasemap,
  registerPmtiles,
  sourceUrl,
} from '@/features/map/basemap'
import { distance, wedge } from '@/features/map/geo'
import { perfEnabled, perfMark } from '@/lib/perf'
import { useUiStore } from '@/stores/ui'
import { palettes } from '@/styles/tokens'

export interface StationMarker {
  id: string
  label: string
  lon: number
  lat: number
  enabled: boolean
  hypothetical?: boolean
  /** one entry per transmitting sector on the shown carrier */
  sectors: { bearingDeg: number; color: string }[]
  color: string
}

export type MapTool = 'select' | 'add' | 'move' | 'measure' | 'draw'
export type BuildingFill = 'plain' | 'height' | 'category'

type Ring = [number, number][]
type Feature = { type: 'Feature'; geometry: { type: string; coordinates: unknown }; properties: Record<string, unknown> }
export type FeatureCollection = { type: 'FeatureCollection'; features: Feature[] }

const props = withDefaults(
  defineProps<{
    viewKey: string
    buildings?: FeatureCollection | null
    receiverBox?: { type?: string; coordinates?: unknown } | null
    clipBox?: { type?: string; coordinates?: unknown } | null
    fill?: BuildingFill
    categoryColors?: Record<string, string>
    heightLut?: string[]
    heightRange?: [number, number]
    view3d?: boolean
    raster?: { url: string; corners: [number, number][]; opacity: number } | null
    stations?: StationMarker[]
    selectedStation?: string | null
    /** every selected station (multi-selection); selectedStation is the primary one */
    selectedStations?: string[]
    selectedBuilding?: string | null
    beamwidthDeg?: number | null
    sectorLengthM?: number
    candidates?: { id: string; lon: number; lat: number }[]
    tool?: MapTool
    attribution?: string
    cellOutline?: Ring | null
  }>(),
  {
    buildings: null,
    receiverBox: null,
    clipBox: null,
    fill: 'plain',
    categoryColors: () => ({}),
    heightLut: () => [],
    heightRange: () => [0, 60],
    view3d: false,
    raster: null,
    stations: () => [],
    selectedStation: null,
    selectedStations: () => [],
    selectedBuilding: null,
    beamwidthDeg: null,
    sectorLengthM: 70,
    candidates: () => [],
    tool: 'select',
    attribution: '© OpenStreetMap contributors (ODbL)',
    cellOutline: null,
  },
)

const emit = defineEmits<{
  ready: [map: MlMap]
  building: [id: string | null]
  /** additive: Shift, Ctrl or Cmd was held (toggle the station in a multi-selection) */
  station: [id: string, additive: boolean]
  stationMoved: [id: string, lon: number, lat: number]
  /** while a station marker is dragged: its pointer position (the approximate preview follows it) */
  stationDrag: [id: string, lon: number, lat: number]
  add: [lon: number, lat: number]
  inspect: [lon: number, lat: number]
  cursor: [pos: { lon: number; lat: number } | null]
  measure: [metres: number | null]
  context: [lon: number, lat: number, x: number, y: number]
}>()

const el = ref<HTMLDivElement | null>(null)
const map = shallowRef<MlMap | null>(null)
const ui = useUiStore()
const theme = useTheme()
const { t } = useI18n()
let fitted = false
let scaleControl: maplibregl.ScaleControl | null = null
let attribControl: maplibregl.AttributionControl | null = null
const markers = new Map<string, maplibregl.Marker>()
const measurePts = ref<[number, number][]>([])
let loaded = false

function color(name: string): string {
  return (theme.current.value.colors as Record<string, string>)[name] ?? '#888888'
}

maplibregl.setWorkerUrl(workerUrl)
registerPmtiles()

// the offline basemap, when the studio has one (the list changes only when an archive is prepared)
const tileCatalog = useListTileArchives({ query: { staleTime: Infinity, gcTime: Infinity, retry: false } })
const basemap = computed(() => pickBasemap(tileCatalog.data.value?.archives))
const attributionHtml = computed(() => escapeHtml(mergeAttribution(props.attribution, basemap.value?.attribution)))
let basemapUrl: string | null = null
let basemapIds: string[] = []

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }

function buildingColor(): unknown {
  if (props.fill === 'category') {
    const pairs = Object.entries(props.categoryColors).flat()
    return pairs.length ? ['match', ['get', 'cat'], ...pairs, color('map-building')] : color('map-building')
  }
  if (props.fill === 'height' && props.heightLut.length) {
    const [lo, hi] = props.heightRange
    const stops: unknown[] = []
    const n = 6
    for (let i = 0; i <= n; i++) {
      stops.push(lo + ((hi - lo) * i) / n, props.heightLut[Math.round(((props.heightLut.length - 1) * i) / n)])
    }
    return ['interpolate', ['linear'], ['get', 'h'], ...stops]
  }
  return color('map-building')
}

function areaFeatures(): FeatureCollection {
  const f: Feature[] = []
  if (props.clipBox) f.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: props.clipBox.coordinates }, properties: { kind: 'clip' } })
  if (props.receiverBox) f.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: props.receiverBox.coordinates }, properties: { kind: 'receiver' } })
  return { type: 'FeatureCollection', features: f }
}

function sectorFeatures(): FeatureCollection {
  if (!props.beamwidthDeg) return EMPTY
  return {
    type: 'FeatureCollection',
    features: props.stations.flatMap((s) =>
      s.enabled
        ? s.sectors.map((sec) => ({
            type: 'Feature' as const,
            geometry: { type: 'Polygon', coordinates: [wedge(s.lon, s.lat, sec.bearingDeg, props.beamwidthDeg!, props.sectorLengthM)] },
            properties: { color: sec.color, selected: isSelected(s.id) },
          }))
        : [],
    ),
  }
}

function candidateFeatures(): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: props.candidates.map((c) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [c.lon, c.lat] }, properties: { id: c.id } })),
  }
}

function measureFeatures(): FeatureCollection {
  const pts = measurePts.value
  const f: Feature[] = pts.map((p) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: p }, properties: {} }))
  if (pts.length === 2) f.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: pts }, properties: {} })
  return { type: 'FeatureCollection', features: f }
}

function cellFeatures(): FeatureCollection {
  return props.cellOutline
    ? { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Polygon', coordinates: [props.cellOutline] }, properties: {} }] }
    : EMPTY
}

/**
 * The buildings as MapLibre receives them: the raw objects. Vue Query keeps its data in a deep reactive proxy, and
 * MapLibre walks every property to post GeoJSON to its worker; through the proxy that walk took 135 ms of one long task
 * at Studio start, 12 ms without it (Phase 6 measurement, docs/web-studio/phase6-frontend.md). The map only reads it.
 */
function buildingData(): FeatureCollection {
  return toRaw(props.buildings) ?? EMPTY
}

function setData(id: string, data: FeatureCollection): void {
  ;(map.value?.getSource(id) as GeoJSONSource | undefined)?.setData(data as never)
}

/** adds, replaces or removes the basemap source; its layers follow the theme (below every studio layer) */
function setBasemap(): void {
  const m = map.value
  if (!m || !loaded) return
  const archive = basemap.value
  const url = archive ? sourceUrl(archive.url) : null
  if (url !== basemapUrl) {
    removeBasemapLayers()
    if (m.getSource(BASEMAP_SOURCE)) m.removeSource(BASEMAP_SOURCE)
    basemapUrl = null
    if (!url) return
    m.addSource(BASEMAP_SOURCE, { type: 'vector', url })
    basemapUrl = url
  }
  if (!basemapUrl) return
  removeBasemapLayers()
  for (const layer of basemapLayers(palettes[theme.current.value.dark ? 'dark' : 'light'])) {
    m.addLayer(layer, 'area-fill')
    basemapIds.push(layer.id)
  }
}

function removeBasemapLayers(): void {
  const m = map.value
  for (const id of basemapIds) if (m?.getLayer(id)) m.removeLayer(id)
  basemapIds = []
}

function applyTheme(): void {
  const m = map.value
  if (!m || !loaded) return
  m.setPaintProperty('bg', 'background-color', color('map-background'))
  m.setPaintProperty('buildings-fill', 'fill-color', buildingColor() as never)
  m.setPaintProperty('buildings-3d', 'fill-extrusion-color', buildingColor() as never)
  m.setPaintProperty('buildings-line', 'line-color', color('map-building-line'))
  m.setPaintProperty('area-line', 'line-color', color('map-area'))
  m.setPaintProperty('building-selected', 'line-color', color('primary'))
  m.setPaintProperty('measure-line', 'line-color', color('primary'))
  m.setPaintProperty('measure-points', 'circle-color', color('primary'))
  m.setPaintProperty('cell-line', 'line-color', color('ink'))
  m.setPaintProperty('candidates', 'circle-stroke-color', color('ink'))
}

function setRaster(): void {
  const m = map.value
  if (!m || !loaded) return
  const src = m.getSource('raster') as ImageSource | undefined
  if (!props.raster) {
    if (src) {
      m.removeLayer('raster')
      m.removeSource('raster')
    }
    return
  }
  const coordinates = props.raster.corners as [[number, number], [number, number], [number, number], [number, number]]
  if (src) src.updateImage({ url: props.raster.url, coordinates })
  else {
    m.addSource('raster', { type: 'image', url: props.raster.url, coordinates })
    m.addLayer({ id: 'raster', type: 'raster', source: 'raster', paint: { 'raster-resampling': 'nearest', 'raster-fade-duration': 0, 'raster-opacity': 1 } }, 'buildings-fill')
  }
  if (perfEnabled()) {
    // performance suite only: the image handed to the map, and the first idle frame that shows it
    const { url } = props.raster
    perfMark('raster-set', { view: props.viewKey, url })
    m.once('idle', () => perfMark('raster-idle', { view: props.viewKey, url }))
  }
}

function isSelected(id: string): boolean {
  return id === props.selectedStation || props.selectedStations.includes(id)
}

function markerElement(): HTMLElement {
  const root = document.createElement('div')
  root.className = 'stn'
  root.innerHTML = `<svg class="stn__glyph" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2 L18 17 L2 17 Z" /></svg><span class="stn__label"></span>`
  root.setAttribute('role', 'button')
  root.tabIndex = 0
  root.addEventListener('click', (e) => {
    e.stopPropagation()
    emit('station', root.dataset.id ?? '', e.shiftKey || e.ctrlKey || e.metaKey)
  })
  root.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      emit('station', root.dataset.id ?? '', e.shiftKey || e.ctrlKey || e.metaKey)
    }
  })
  return root
}

function syncMarkers(): void {
  const m = map.value
  if (!m) return
  const seen = new Set<string>()
  for (const s of props.stations) {
    seen.add(s.id)
    let marker = markers.get(s.id)
    if (!marker) {
      marker = new maplibregl.Marker({ element: markerElement(), anchor: 'center' }).setLngLat([s.lon, s.lat]).addTo(m)
      marker.on('drag', () => {
        const p = marker!.getLngLat()
        emit('stationDrag', s.id, p.lng, p.lat)
      })
      marker.on('dragend', () => {
        const p = marker!.getLngLat()
        emit('stationMoved', s.id, p.lng, p.lat)
      })
      markers.set(s.id, marker)
    }
    const node = marker.getElement()
    node.dataset.id = s.id
    node.style.setProperty('--stn', s.enabled ? s.color : color('ink-3'))
    node.classList.toggle('stn--selected', isSelected(s.id))
    node.classList.toggle('stn--off', !s.enabled)
    node.classList.toggle('stn--hypo', !!s.hypothetical)
    node.setAttribute('aria-label', s.label)
    ;(node.querySelector('.stn__label') as HTMLElement).textContent = s.label
    marker.setLngLat([s.lon, s.lat])
    marker.setDraggable(props.tool === 'move')
  }
  for (const [id, marker] of markers) {
    if (!seen.has(id)) {
      marker.remove()
      markers.delete(id)
    }
  }
}

/** scale bar and attribution on the reading direction's end side, so they never cover the legend (start side) */
function placeControls(): void {
  const m = map.value
  if (!m) return
  if (scaleControl) m.removeControl(scaleControl)
  if (attribControl) m.removeControl(attribControl)
  const end = document.documentElement.dir === 'rtl' ? 'left' : 'right'
  scaleControl = new maplibregl.ScaleControl({ unit: 'metric', maxWidth: 110 })
  attribControl = new maplibregl.AttributionControl({ compact: true, customAttribution: attributionHtml.value })
  m.addControl(scaleControl, `bottom-${end}`)
  m.addControl(attribControl, `bottom-${end}`)
  // compact attribution starts folded (the (i) button shows it); it would otherwise cover the map's edge
  m.getContainer().querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show')
}

function fitArea(): void {
  const m = map.value
  const geom = (props.receiverBox ?? props.clipBox) as { coordinates: number[][][] } | null
  if (!m || !geom) return
  fitted = true
  const ring = geom.coordinates[0] ?? []
  const lons = ring.map((p) => p[0]!)
  const lats = ring.map((p) => p[1]!)
  m.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 36, duration: fitted ? 300 : 0, pitch: m.getPitch() })
}

onMounted(() => {
  const saved = ui.mapViews[props.viewKey]
  perfMark('map-create', { view: props.viewKey })
  const m = new maplibregl.Map({
    container: el.value!,
    style: {
      version: 8,
      sources: {},
      layers: [{ id: 'bg', type: 'background', paint: { 'background-color': color('map-background') } }],
    },
    center: (saved?.center ?? [44.4085, 33.328]) as LngLatLike,
    zoom: saved?.zoom ?? 15,
    // a 2D map never reopens tilted from a saved 3D session
    pitch: props.view3d ? (saved?.pitch ?? 58) : 0,
    bearing: props.view3d ? (saved?.bearing ?? 0) : 0,
    maxPitch: 70,
    attributionControl: false,
    dragRotate: true,
    pitchWithRotate: true,
    fadeDuration: 0,
  })
  map.value = m
  placeControls()

  m.on('load', () => {
    perfMark('map-load', { view: props.viewKey })
    m.addSource('area', { type: 'geojson', data: areaFeatures() as never })
    m.addSource('buildings', { type: 'geojson', data: buildingData() as never, promoteId: 'id' })
    m.addSource('sectors', { type: 'geojson', data: sectorFeatures() as never })
    m.addSource('candidates', { type: 'geojson', data: candidateFeatures() as never })
    m.addSource('measure', { type: 'geojson', data: measureFeatures() as never })
    m.addSource('cell', { type: 'geojson', data: cellFeatures() as never })
    m.addLayer({ id: 'area-fill', type: 'fill', source: 'area', filter: ['==', ['get', 'kind'], 'receiver'], paint: { 'fill-color': color('map-area'), 'fill-opacity': 0.025 } })
    m.addLayer({ id: 'buildings-fill', type: 'fill', source: 'buildings', layout: { visibility: props.view3d ? 'none' : 'visible' }, paint: { 'fill-color': buildingColor() as never, 'fill-opacity': 0.92 } })
    m.addLayer({ id: 'buildings-line', type: 'line', source: 'buildings', layout: { visibility: props.view3d ? 'none' : 'visible' }, paint: { 'line-color': color('map-building-line'), 'line-width': 0.5 } })
    m.addLayer({ id: 'buildings-3d', type: 'fill-extrusion', source: 'buildings', layout: { visibility: props.view3d ? 'visible' : 'none' }, paint: { 'fill-extrusion-color': buildingColor() as never, 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-base': 0, 'fill-extrusion-opacity': 0.88, 'fill-extrusion-vertical-gradient': true } })
    m.addLayer({ id: 'building-selected', type: 'line', source: 'buildings', filter: ['==', ['get', 'id'], props.selectedBuilding ?? ''], paint: { 'line-color': color('primary'), 'line-width': 2 } })
    m.addLayer({ id: 'area-line', type: 'line', source: 'area', paint: { 'line-color': color('map-area'), 'line-width': ['match', ['get', 'kind'], 'receiver', 1.4, 0.8], 'line-dasharray': [3, 2], 'line-opacity': ['match', ['get', 'kind'], 'receiver', 0.85, 0.4] } })
    m.addLayer({ id: 'sectors', type: 'fill', source: 'sectors', paint: { 'fill-color': ['get', 'color'], 'fill-opacity': ['case', ['get', 'selected'], 0.42, 0.24] } })
    m.addLayer({ id: 'sectors-line', type: 'line', source: 'sectors', paint: { 'line-color': ['get', 'color'], 'line-width': 1, 'line-opacity': 0.8 } })
    m.addLayer({ id: 'candidates', type: 'circle', source: 'candidates', paint: { 'circle-radius': 4, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-width': 1.4, 'circle-stroke-color': color('ink') } })
    m.addLayer({ id: 'cell-line', type: 'line', source: 'cell', paint: { 'line-color': color('ink'), 'line-width': 1.6 } })
    m.addLayer({ id: 'measure-line', type: 'line', source: 'measure', paint: { 'line-color': color('primary'), 'line-width': 2, 'line-dasharray': [2, 1.5] } })
    m.addLayer({ id: 'measure-points', type: 'circle', source: 'measure', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 4, 'circle-color': color('primary') } })
    loaded = true
    setBasemap()
    setRaster()
    syncMarkers()
    if (!saved) fitArea()
    else fitted = true
    if (perfEnabled()) m.once('idle', () => perfMark('map-idle', { view: props.viewKey }))
    emit('ready', m)
  })

  m.on('moveend', () => {
    const c = m.getCenter()
    ui.mapViews[props.viewKey] = { center: [c.lng, c.lat], zoom: m.getZoom(), pitch: m.getPitch(), bearing: m.getBearing() }
  })
  m.on('mousemove', (e) => emit('cursor', { lon: e.lngLat.lng, lat: e.lngLat.lat }))
  m.on('contextmenu', (e) => emit('context', e.lngLat.lng, e.lngLat.lat, e.originalEvent.clientX, e.originalEvent.clientY))
  m.getCanvas().addEventListener('mouseleave', () => emit('cursor', null))
  m.getCanvas().setAttribute('aria-label', t('map.label'))
  m.on('click', (e) => {
    const { lng, lat } = e.lngLat
    if (props.tool === 'add') return emit('add', lng, lat)
    if (props.tool === 'measure') {
      measurePts.value = measurePts.value.length >= 2 ? [[lng, lat]] : [...measurePts.value, [lng, lat]]
      return
    }
    if (props.tool === 'draw') return
    const layers = props.view3d ? ['buildings-3d'] : ['buildings-fill']
    const hit = m.queryRenderedFeatures(e.point, { layers })[0]
    emit('building', hit ? String(hit.properties?.id ?? '') : null)
    emit('inspect', lng, lat)
  })
})

onBeforeUnmount(() => {
  for (const marker of markers.values()) marker.remove()
  markers.clear()
  map.value?.remove()
  map.value = null
})

watch(() => props.buildings, () => loaded && setData('buildings', buildingData()))
watch(() => [props.receiverBox, props.clipBox], () => {
  if (!loaded) return
  setData('area', areaFeatures())
  if (!fitted) fitArea()
})
watch(() => [ui.lang, attributionHtml.value], placeControls)
watch(basemap, setBasemap)
watch(() => [props.fill, props.categoryColors, props.heightRange, props.heightLut], applyTheme, { deep: true })
watch(() => theme.current.value.dark, () => {
  applyTheme()
  if (basemapUrl) setBasemap()
  syncMarkers()
})
watch(() => props.view3d, (on) => {
  const m = map.value
  if (!m || !loaded) return
  m.setLayoutProperty('buildings-3d', 'visibility', on ? 'visible' : 'none')
  m.setLayoutProperty('buildings-fill', 'visibility', on ? 'none' : 'visible')
  m.setLayoutProperty('buildings-line', 'visibility', on ? 'none' : 'visible')
  m.easeTo({ pitch: on ? 58 : 0, bearing: on ? m.getBearing() || -18 : 0, duration: 450 })
})
watch(() => props.raster, setRaster)
watch(() => [props.stations, props.selectedStation, props.selectedStations, props.tool], () => {
  syncMarkers()
  if (loaded) setData('sectors', sectorFeatures())
}, { deep: true })
watch(() => [props.beamwidthDeg, props.sectorLengthM], () => loaded && setData('sectors', sectorFeatures()))
watch(() => props.candidates, () => loaded && setData('candidates', candidateFeatures()), { deep: true })
watch(() => props.selectedBuilding, (id) => loaded && map.value?.setFilter('building-selected', ['==', ['get', 'id'], id ?? '']))
watch(() => props.cellOutline, () => loaded && setData('cell', cellFeatures()))
watch(measurePts, (pts) => {
  if (loaded) setData('measure', measureFeatures())
  emit('measure', pts.length === 2 ? distance(pts[0]!, pts[1]!) : null)
})
watch(() => props.tool, (tool) => {
  if (tool !== 'measure') measurePts.value = []
  const canvas = map.value?.getCanvas()
  if (canvas) canvas.style.cursor = tool === 'add' || tool === 'measure' || tool === 'draw' ? 'crosshair' : ''
})

/** start a measurement at a point (context menu) */
function measureFrom(lon: number, lat: number): void {
  measurePts.value = [[lon, lat]]
}

defineExpose({ map, fitArea, measureFrom, syncMarkers })
</script>

<template>
  <div class="tw:absolute tw:inset-0">
    <div ref="el" class="studio-map tw:h-full tw:w-full" />
    <!-- keyboard users act at the centre (arrow keys pan the focused map; I inspects, Shift+A adds a station) -->
    <div class="mapcross" aria-hidden="true" />
    <div class="mapctl tw:absolute tw:end-3 tw:top-3 tw:flex tw:flex-col tw:overflow-hidden tw:rounded-panel tw:border tw:border-line tw:bg-surface" role="group">
      <button type="button" class="mapctl__btn" :aria-label="t('map.zoomIn')" :title="t('map.zoomIn')" @click="map?.zoomIn()"><Plus :size="15" /></button>
      <button type="button" class="mapctl__btn" :aria-label="t('map.zoomOut')" :title="t('map.zoomOut')" @click="map?.zoomOut()"><Minus :size="15" /></button>
      <button type="button" class="mapctl__btn" :aria-label="t('map.north')" :title="t('map.north')" @click="map?.easeTo({ bearing: 0, pitch: view3d ? 58 : 0 })"><Compass :size="15" /></button>
      <button type="button" class="mapctl__btn" :aria-label="t('map.fit')" :title="t('map.fit')" @click="fitArea()"><Maximize2 :size="14" /></button>
    </div>
  </div>
</template>

<style>
/* station markers are DOM nodes owned by MapLibre (not by Vue), so their styles are global and namespaced */
.stn {
  display: flex;
  align-items: center;
  gap: 3px;
  cursor: pointer;
  pointer-events: auto;
}
.stn__glyph {
  width: 16px;
  height: 16px;
  fill: var(--stn);
  stroke: rgb(var(--v-theme-surface));
  stroke-width: 1.6;
  filter: drop-shadow(0 1px 1.5px rgb(0 0 0 / 0.35));
}
.stn--hypo .stn__glyph {
  fill: none;
  stroke: var(--stn);
  stroke-dasharray: 2 1.5;
}
.stn__label {
  font: 600 10.5px/1 'IBM Plex Mono', ui-monospace, monospace;
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-surface), 0.88);
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 3px;
  padding: 2px 4px;
  transform: translateY(1px);
}
.stn--selected .stn__label {
  border-color: rgb(var(--v-theme-primary));
  color: rgb(var(--v-theme-primary));
}
.stn--selected .stn__glyph {
  stroke: rgb(var(--v-theme-primary));
  stroke-width: 2.4;
}
.stn--off {
  opacity: 0.6;
}
.stn:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: 2px;
  border-radius: 3px;
}
.mapcross {
  position: absolute;
  inset-block-start: 50%;
  inset-inline-start: 50%;
  inline-size: 22px;
  block-size: 22px;
  margin: -11px;
  pointer-events: none;
  opacity: 0;
  background:
    linear-gradient(rgb(var(--v-theme-primary)), rgb(var(--v-theme-primary))) center / 2px 100% no-repeat,
    linear-gradient(rgb(var(--v-theme-primary)), rgb(var(--v-theme-primary))) center / 100% 2px no-repeat;
}
.studio-map:has(canvas:focus-visible) + .mapcross {
  opacity: 0.9;
}
.mapctl__btn {
  display: grid;
  place-items: center;
  inline-size: 30px;
  block-size: 30px;
  color: rgb(var(--v-theme-ink-2));
}
.mapctl__btn + .mapctl__btn {
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.mapctl__btn:hover {
  background: rgb(var(--v-theme-surface-variant));
  color: rgb(var(--v-theme-ink));
}
.studio-map .maplibregl-ctrl-group {
  background: rgb(var(--v-theme-surface));
  border: 1px solid rgb(var(--v-theme-border));
  box-shadow: none;
}
.studio-map .maplibregl-ctrl-group button + button {
  border-top-color: rgb(var(--v-theme-border));
}
.studio-map .maplibregl-ctrl-scale {
  background: rgba(var(--v-theme-surface), 0.85);
  border-color: rgb(var(--v-theme-ink-2));
  color: rgb(var(--v-theme-ink));
  font: 10px var(--font-mono);
}
.studio-map .maplibregl-ctrl-attrib {
  background: rgba(var(--v-theme-surface), 0.85);
  color: rgb(var(--v-theme-ink-2));
  font-size: 10px;
}
.studio-map .maplibregl-ctrl-attrib a {
  color: inherit;
}
[data-theme='dark'] .studio-map .maplibregl-ctrl-group button span {
  filter: invert(1);
}
</style>
