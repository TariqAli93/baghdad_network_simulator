<script setup lang="ts">
/**
 * Direction A's map: the production Studio map (features/map/StudioMap.vue) copied to restyle it, with the same data
 * and the same behaviour (offline PMTiles basemap, the area's own footprints with recorded heights, receiver and clip
 * boxes, the result grid as an image layer, stations with sector wedges, rule roofs, measuring, the cell outline).
 * What differs is presentation only:
 *
 * - station marks are survey marks (a ring and a centre dot in the station's colour on a halo; a diamond for a
 *   hypothetical location; hollow and dashed when switched off; an accent ring when selected);
 * - labels are placed around each mark where they cover no wedge, mark or other label (map/labels.ts) and hidden where
 *   nothing fits; each sector shows its bearing axis as a hairline;
 * - the basemap takes this direction's map tokens; controls are flat hairline buttons.
 *
 * Geographic orientation is never mirrored for right-to-left languages; the map keeps its position across data updates.
 */
import * as maplibregl from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type { GeoJSONSource, ImageSource, LngLatLike, Map as MlMap } from 'maplibre-gl'
import { Compass, Maximize2, Minus, Plus } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, toRaw, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useListTileArchives } from '@/api/generated/tiles/tiles'
import { BASEMAP_SOURCE, basemapLayers, escapeHtml, mergeAttribution, pickBasemap, registerPmtiles, sourceUrl } from '@/features/map/basemap'
import { distance, offset, wedge } from '@/features/map/geo'
import type { BuildingFill, FeatureCollection, MapTool, StationMarker } from '@/features/map/StudioMap.vue'
import { useUiStore } from '@/stores/ui'

import { palettes } from '../tokens'
import { placeLabels } from './labels'

type Ring = [number, number][]
type Feature = { type: 'Feature'; geometry: { type: string; coordinates: unknown }; properties: Record<string, unknown> }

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
    selectedStations?: string[]
    selectedBuilding?: string | null
    beamwidthDeg?: number | null
    sectorLengthM?: number
    candidates?: { id: string; lon: number; lat: number }[]
    tool?: MapTool
    attribution?: string
    cellOutline?: Ring | null
    /** draw the zoom, north and fit buttons on the map (false: the page docks them elsewhere) */
    controls?: boolean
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
    controls: true,
  },
)

const emit = defineEmits<{
  ready: [map: MlMap]
  building: [id: string | null]
  station: [id: string, additive: boolean]
  stationContext: [id: string, x: number, y: number]
  stationMoved: [id: string, lon: number, lat: number]
  stationDrag: [id: string, lon: number, lat: number]
  add: [lon: number, lat: number]
  inspect: [lon: number, lat: number]
  cursor: [pos: { lon: number; lat: number } | null]
  measure: [metres: number | null]
  context: [lon: number, lat: number, x: number, y: number]
  view: [v: { zoom: number; bearing: number; pitch: number }]
}>()

const el = ref<HTMLDivElement | null>(null)
const root = ref<HTMLDivElement | null>(null)
const map = shallowRef<MlMap | null>(null)
const ui = useUiStore()
const theme = useTheme()
const { t } = useI18n()
let fitted = false
let scaleControl: maplibregl.ScaleControl | null = null
let attribControl: maplibregl.AttributionControl | null = null
const markers = new Map<string, maplibregl.Marker>()
const labelWidth = new Map<string, number>()
const measurePts = ref<[number, number][]>([])
let loaded = false
let frame = 0

function color(name: string): string {
  return (theme.current.value.colors as Record<string, string>)[name] ?? '#888888'
}

maplibregl.setWorkerUrl(workerUrl)
registerPmtiles()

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
    for (let i = 0; i <= n; i++) stops.push(lo + ((hi - lo) * i) / n, props.heightLut[Math.round(((props.heightLut.length - 1) * i) / n)])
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

function isSelected(id: string): boolean {
  return id === props.selectedStation || props.selectedStations.includes(id)
}

function sectorFeatures(): FeatureCollection {
  if (!props.beamwidthDeg) return EMPTY
  return {
    type: 'FeatureCollection',
    features: props.stations.flatMap((s) =>
      s.enabled
        ? s.sectors.flatMap((sec) => [
            { type: 'Feature' as const, geometry: { type: 'Polygon', coordinates: [wedge(s.lon, s.lat, sec.bearingDeg, props.beamwidthDeg!, props.sectorLengthM)] }, properties: { color: sec.color, selected: isSelected(s.id), kind: 'wedge' } },
            {
              type: 'Feature' as const,
              geometry: { type: 'LineString', coordinates: [[s.lon, s.lat], offset(s.lon, s.lat, props.sectorLengthM * 1.18 * Math.sin((sec.bearingDeg * Math.PI) / 180), props.sectorLengthM * 1.18 * Math.cos((sec.bearingDeg * Math.PI) / 180))] },
              properties: { color: sec.color, selected: isSelected(s.id), kind: 'axis' },
            },
          ])
        : [],
    ),
  }
}

function candidateFeatures(): FeatureCollection {
  return { type: 'FeatureCollection', features: props.candidates.map((c) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [c.lon, c.lat] }, properties: { id: c.id } })) }
}

function measureFeatures(): FeatureCollection {
  const pts = measurePts.value
  const f: Feature[] = pts.map((p) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: p }, properties: {} }))
  if (pts.length === 2) f.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: pts }, properties: {} })
  return { type: 'FeatureCollection', features: f }
}

function cellFeatures(): FeatureCollection {
  return props.cellOutline ? { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Polygon', coordinates: [props.cellOutline] }, properties: {} }] } : EMPTY
}

/** raw objects for MapLibre (the Phase 6 measurement: a reactive proxy cost 135 ms at start) */
function buildingData(): FeatureCollection {
  return toRaw(props.buildings) ?? EMPTY
}

function setData(id: string, data: FeatureCollection): void {
  ;(map.value?.getSource(id) as GeoJSONSource | undefined)?.setData(data as never)
}

function setBasemap(): void {
  const m = map.value
  if (!m || !loaded) return
  markBusy()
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
  m.setPaintProperty('candidates', 'circle-color', color('map-halo'))
  m.setPaintProperty('sectors-halo', 'line-color', color('map-halo'))
}

function setRaster(): void {
  const m = map.value
  if (!m || !loaded) return
  markBusy()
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
}

/**
 * Readiness on the map's root element (read by the screenshot spec and usable by tests): data-idle is 1 only after
 * MapLibre's idle event with every tile loaded; data-basemap, data-raster (1 loaded, 0 loading, none) and
 * data-buildings (feature count) say what was drawn by then. Any change of data marks the map busy again.
 */
function markBusy(): void {
  if (root.value) root.value.dataset.idle = '0'
}
function sourceLoaded(m: MlMap, id: string): boolean {
  try {
    return !!m.getSource(id) && m.isSourceLoaded(id)
  } catch {
    return false
  }
}
function markIdle(): void {
  const m = map.value
  const r = root.value
  if (!m || !r || !loaded) return
  const basemapState = basemapUrl ? (sourceLoaded(m, BASEMAP_SOURCE) ? '1' : '0') : 'none'
  const rasterState = props.raster ? (sourceLoaded(m, 'raster') ? '1' : '0') : 'none'
  const buildings = sourceLoaded(m, 'buildings') ? buildingData().features.length : 0
  r.dataset.basemap = basemapState
  r.dataset.raster = rasterState
  r.dataset.buildings = String(buildings)
  r.dataset.idle = m.areTilesLoaded() && basemapState !== '0' && rasterState !== '0' ? '1' : '0'
}

const GLYPH = `<svg class="pa-stn__g" viewBox="0 0 20 20" aria-hidden="true">
  <circle class="pa-stn__halo" cx="10" cy="10" r="8.2" />
  <circle class="pa-stn__sel" cx="10" cy="10" r="8.6" />
  <circle class="pa-stn__ring pa-stn__ring--roof" cx="10" cy="10" r="5" />
  <path class="pa-stn__ring pa-stn__ring--hypo" d="M10 3.6 L16.4 10 L10 16.4 L3.6 10 Z" />
  <circle class="pa-stn__dot" cx="10" cy="10" r="1.9" />
</svg><span class="pa-stn__label"></span>`

function markerElement(): HTMLElement {
  const root = document.createElement('div')
  root.className = 'pa-stn'
  root.innerHTML = GLYPH
  root.setAttribute('role', 'button')
  root.tabIndex = 0
  root.addEventListener('click', (e) => {
    e.stopPropagation()
    emit('station', root.dataset.id ?? '', e.shiftKey || e.ctrlKey || e.metaKey)
  })
  root.addEventListener('contextmenu', (e) => {
    e.preventDefault()
    e.stopPropagation()
    emit('stationContext', root.dataset.id ?? '', e.clientX, e.clientY)
  })
  root.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      emit('station', root.dataset.id ?? '', e.shiftKey || e.ctrlKey || e.metaKey)
    } else if (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) {
      e.preventDefault()
      const r = root.getBoundingClientRect()
      emit('stationContext', root.dataset.id ?? '', r.right, r.bottom)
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
        schedule()
      })
      marker.on('dragend', () => {
        const p = marker!.getLngLat()
        emit('stationMoved', s.id, p.lng, p.lat)
      })
      markers.set(s.id, marker)
    }
    const node = marker.getElement()
    node.dataset.id = s.id
    node.dataset.station = s.id
    node.style.setProperty('--stn', s.color)
    node.classList.toggle('pa-stn--selected', isSelected(s.id))
    node.classList.toggle('pa-stn--primary', s.id === props.selectedStation)
    node.classList.toggle('pa-stn--off', !s.enabled)
    node.classList.toggle('pa-stn--hypo', !!s.hypothetical)
    node.setAttribute('aria-label', s.label)
    node.setAttribute('aria-pressed', String(isSelected(s.id)))
    node.title = s.label
    const label = node.querySelector('.pa-stn__label') as HTMLElement
    if (label.textContent !== s.label) {
      label.textContent = s.label
      labelWidth.delete(s.id)
    }
    marker.setLngLat([s.lon, s.lat])
    marker.setDraggable(props.tool === 'move')
  }
  for (const [id, marker] of markers) {
    if (!seen.has(id)) {
      marker.remove()
      markers.delete(id)
      labelWidth.delete(id)
    }
  }
  schedule()
}

/** label placement, at most once per frame while the map moves */
function schedule(): void {
  if (frame) return
  frame = requestAnimationFrame(() => {
    frame = 0
    layoutLabels()
  })
}

function layoutLabels(): void {
  const m = map.value
  if (!m) return
  const bearing = m.getBearing()
  const canvas = m.getCanvas()
  const inputs = props.stations.flatMap((s) => {
    const marker = markers.get(s.id)
    if (!marker) return []
    const label = marker.getElement().querySelector('.pa-stn__label') as HTMLElement
    let w = labelWidth.get(s.id)
    if (!w) {
      w = label.offsetWidth || s.label.length * 7 + 10
      labelWidth.set(s.id, w)
    }
    const p = m.project([s.lon, s.lat])
    const tip = m.project(offset(s.lon, s.lat, 0, props.sectorLengthM) as [number, number])
    return [{ id: s.id, x: p.x, y: p.y, w, h: label.offsetHeight || 17, bearings: s.enabled ? s.sectors.map((x) => x.bearingDeg - bearing) : [], wedgePx: Math.hypot(tip.x - p.x, tip.y - p.y), pinned: isSelected(s.id) }]
  })
  const placed = placeLabels(inputs, { w: canvas.clientWidth, h: canvas.clientHeight }, props.beamwidthDeg)
  for (const pl of placed) {
    const node = markers.get(pl.id)?.getElement()
    if (!node) continue
    const label = node.querySelector('.pa-stn__label') as HTMLElement
    label.style.transform = `translate(${Math.round(pl.dx)}px, ${Math.round(pl.dy)}px)`
    node.classList.toggle('pa-stn--nolabel', !pl.visible)
  }
}

function placeControls(): void {
  const m = map.value
  if (!m) return
  if (scaleControl) m.removeControl(scaleControl)
  if (attribControl) m.removeControl(attribControl)
  const end = document.documentElement.dir === 'rtl' ? 'left' : 'right'
  scaleControl = new maplibregl.ScaleControl({ unit: 'metric', maxWidth: 100 })
  attribControl = new maplibregl.AttributionControl({ compact: true, customAttribution: attributionHtml.value })
  m.addControl(scaleControl, `bottom-${end}`)
  m.addControl(attribControl, `bottom-${end}`)
  m.getContainer().querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show')
}

function fitArea(): void {
  const m = map.value
  const geom = (props.receiverBox ?? props.clipBox) as { coordinates: number[][][] } | null
  if (!m || !geom) return
  const animate = fitted
  fitted = true
  const ring = geom.coordinates[0] ?? []
  const lons = ring.map((p) => p[0]!)
  const lats = ring.map((p) => p[1]!)
  m.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 40, duration: animate ? 280 : 0, pitch: m.getPitch() })
}

/** centre the map on stations (the context menu's "zoom to") */
function flyTo(lon: number, lat: number): void {
  map.value?.easeTo({ center: [lon, lat], zoom: Math.max(map.value.getZoom(), 17), duration: 320 })
}

onMounted(() => {
  const saved = ui.mapViews[props.viewKey]
  const m = new maplibregl.Map({
    container: el.value!,
    style: { version: 8, sources: {}, layers: [{ id: 'bg', type: 'background', paint: { 'background-color': color('map-background') } }] },
    center: (saved?.center ?? [44.4085, 33.328]) as LngLatLike,
    zoom: saved?.zoom ?? 15,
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
    m.addSource('area', { type: 'geojson', data: areaFeatures() as never })
    m.addSource('buildings', { type: 'geojson', data: buildingData() as never, promoteId: 'id' })
    m.addSource('sectors', { type: 'geojson', data: sectorFeatures() as never })
    m.addSource('candidates', { type: 'geojson', data: candidateFeatures() as never })
    m.addSource('measure', { type: 'geojson', data: measureFeatures() as never })
    m.addSource('cell', { type: 'geojson', data: cellFeatures() as never })
    m.addLayer({ id: 'area-fill', type: 'fill', source: 'area', filter: ['==', ['get', 'kind'], 'receiver'], paint: { 'fill-color': color('map-area'), 'fill-opacity': 0.02 } })
    m.addLayer({ id: 'buildings-fill', type: 'fill', source: 'buildings', layout: { visibility: props.view3d ? 'none' : 'visible' }, paint: { 'fill-color': buildingColor() as never, 'fill-opacity': 0.94 } })
    m.addLayer({ id: 'buildings-line', type: 'line', source: 'buildings', layout: { visibility: props.view3d ? 'none' : 'visible' }, paint: { 'line-color': color('map-building-line'), 'line-width': 0.6 } })
    m.addLayer({ id: 'buildings-3d', type: 'fill-extrusion', source: 'buildings', layout: { visibility: props.view3d ? 'visible' : 'none' }, paint: { 'fill-extrusion-color': buildingColor() as never, 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-base': 0, 'fill-extrusion-opacity': 0.9, 'fill-extrusion-vertical-gradient': true } })
    m.addLayer({ id: 'building-selected', type: 'line', source: 'buildings', filter: ['==', ['get', 'id'], props.selectedBuilding ?? ''], paint: { 'line-color': color('primary'), 'line-width': 2 } })
    m.addLayer({ id: 'area-line', type: 'line', source: 'area', paint: { 'line-color': color('map-area'), 'line-width': ['match', ['get', 'kind'], 'receiver', 1.2, 0.8], 'line-dasharray': [4, 3], 'line-opacity': ['match', ['get', 'kind'], 'receiver', 0.8, 0.35] } })
    m.addLayer({ id: 'sectors', type: 'fill', source: 'sectors', filter: ['==', ['get', 'kind'], 'wedge'], paint: { 'fill-color': ['get', 'color'], 'fill-opacity': ['case', ['get', 'selected'], 0.32, 0.15] } })
    // a halo under each wedge's edge: the wedge stays legible over a result raster of its own hue
    m.addLayer({ id: 'sectors-halo', type: 'line', source: 'sectors', filter: ['==', ['get', 'kind'], 'wedge'], paint: { 'line-color': color('map-halo'), 'line-width': ['case', ['get', 'selected'], 3.4, 2.6], 'line-opacity': 0.75 } })
    m.addLayer({ id: 'sectors-line', type: 'line', source: 'sectors', filter: ['==', ['get', 'kind'], 'wedge'], paint: { 'line-color': ['get', 'color'], 'line-width': ['case', ['get', 'selected'], 1.6, 1.1], 'line-opacity': ['case', ['get', 'selected'], 1, 0.8] } })
    m.addLayer({ id: 'sectors-axis', type: 'line', source: 'sectors', filter: ['==', ['get', 'kind'], 'axis'], paint: { 'line-color': ['get', 'color'], 'line-width': 1, 'line-dasharray': [2, 2], 'line-opacity': ['case', ['get', 'selected'], 0.95, 0.55] } })
    m.addLayer({ id: 'candidates', type: 'circle', source: 'candidates', paint: { 'circle-radius': 3.6, 'circle-color': color('map-halo'), 'circle-opacity': 0.7, 'circle-stroke-width': 1.2, 'circle-stroke-color': color('ink') } })
    m.addLayer({ id: 'cell-line', type: 'line', source: 'cell', paint: { 'line-color': color('ink'), 'line-width': 1.6 } })
    m.addLayer({ id: 'measure-line', type: 'line', source: 'measure', paint: { 'line-color': color('primary'), 'line-width': 2, 'line-dasharray': [2, 1.5] } })
    m.addLayer({ id: 'measure-points', type: 'circle', source: 'measure', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 4, 'circle-color': color('primary') } })
    loaded = true
    setBasemap()
    setRaster()
    syncMarkers()
    if (!saved) fitArea()
    else fitted = true
    emit('ready', m)
  })

  m.on('move', schedule)
  m.on('movestart', markBusy)
  m.on('dataloading', markBusy)
  m.on('idle', markIdle)
  m.on('resize', schedule)
  m.on('moveend', () => {
    const c = m.getCenter()
    ui.mapViews[props.viewKey] = { center: [c.lng, c.lat], zoom: m.getZoom(), pitch: m.getPitch(), bearing: m.getBearing() }
    emit('view', { zoom: m.getZoom(), bearing: m.getBearing(), pitch: m.getPitch() })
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
  if (frame) cancelAnimationFrame(frame)
  for (const marker of markers.values()) marker.remove()
  markers.clear()
  map.value?.remove()
  map.value = null
})

watch(() => props.buildings, () => {
  if (!loaded) return
  markBusy()
  setData('buildings', buildingData())
})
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
watch(() => [props.beamwidthDeg, props.sectorLengthM], () => {
  if (loaded) setData('sectors', sectorFeatures())
  schedule()
})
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

function measureFrom(lon: number, lat: number): void {
  measurePts.value = [[lon, lat]]
}

/** north up (and the 3D tilt back to its default) */
function north(): void {
  map.value?.easeTo({ bearing: 0, pitch: props.view3d ? 58 : 0 })
}

defineExpose({ map, fitArea, measureFrom, syncMarkers, flyTo, north })
</script>

<template>
  <div ref="root" class="pa-map" data-testid="pa-map" data-idle="0">
    <div ref="el" class="pa-map__canvas" />
    <div class="pa-map__cross" aria-hidden="true" />
    <div v-if="controls" class="pa-map__ctl" role="group" :aria-label="t('map.label')">
      <button type="button" :aria-label="t('map.zoomIn')" :title="t('map.zoomIn')" @click="map?.zoomIn()"><Plus :size="14" /></button>
      <button type="button" :aria-label="t('map.zoomOut')" :title="t('map.zoomOut')" @click="map?.zoomOut()"><Minus :size="14" /></button>
      <button type="button" :aria-label="t('map.north')" :title="t('map.north')" @click="map?.easeTo({ bearing: 0, pitch: view3d ? 58 : 0 })"><Compass :size="14" /></button>
      <button type="button" :aria-label="t('map.fit')" :title="`${t('map.fit')} (F)`" @click="fitArea()"><Maximize2 :size="13" /></button>
    </div>
  </div>
</template>

<style>
/* station marks are DOM nodes owned by MapLibre (not Vue): global styles, namespaced pa-stn */
/* MapLibre positions the mark (absolute, its own transform): never set position here */
.pa-stn {
  inline-size: 20px;
  block-size: 20px;
  cursor: pointer;
  pointer-events: auto;
}
.pa-stn__g {
  display: block;
  inline-size: 20px;
  block-size: 20px;
  overflow: visible;
  transition: transform 120ms cubic-bezier(0.23, 1, 0.32, 1);
}
.pa-stn:hover .pa-stn__g {
  transform: scale(1.14);
}
.pa-stn__halo {
  fill: color-mix(in srgb, rgb(var(--v-theme-map-halo)) 82%, transparent);
}
.pa-stn__sel {
  fill: none;
  stroke: rgb(var(--v-theme-primary));
  stroke-width: 2;
  opacity: 0;
}
.pa-stn__ring {
  fill: rgb(var(--v-theme-map-halo));
  stroke: var(--stn);
  stroke-width: 2.2;
}
.pa-stn__ring--hypo {
  display: none;
}
.pa-stn--hypo .pa-stn__ring--roof {
  display: none;
}
.pa-stn--hypo .pa-stn__ring--hypo {
  display: inline;
}
.pa-stn__dot {
  fill: var(--stn);
}
.pa-stn--off .pa-stn__ring {
  stroke: rgb(var(--v-theme-ink-3));
  stroke-width: 1.6;
  stroke-dasharray: 2.4 1.8;
}
.pa-stn--off .pa-stn__dot {
  display: none;
}
.pa-stn--selected .pa-stn__sel {
  opacity: 1;
}
/* the map is never mirrored: labels are placed from the mark's centre in screen pixels (map/labels.ts), so they use
   physical offsets in both reading directions */
.pa-stn__label {
  position: absolute;
  top: 10px;
  left: 10px;
  padding: 1px 4px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 2px;
  background: color-mix(in srgb, rgb(var(--v-theme-surface)) 92%, transparent);
  color: rgb(var(--v-theme-ink));
  font: 500 10.5px/14px 'IBM Plex Mono', ui-monospace, monospace;
  white-space: nowrap;
  direction: ltr;
  pointer-events: none;
}
.pa-stn--off .pa-stn__label {
  color: rgb(var(--v-theme-ink-3));
  border-style: dashed;
}
.pa-stn--selected .pa-stn__label {
  border-color: rgb(var(--v-theme-primary));
  color: rgb(var(--v-theme-primary));
}
.pa-stn--primary .pa-stn__label {
  background: rgb(var(--v-theme-primary));
  color: rgb(var(--v-theme-on-primary));
}
.pa-stn--nolabel:not(:hover):not(:focus-visible) .pa-stn__label {
  visibility: hidden;
}
.pa-stn:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: 1px;
  border-radius: 50%;
}
@media (prefers-reduced-motion: reduce) {
  .pa-stn__g {
    transition: none;
  }
}

.pa-map {
  position: absolute;
  inset: 0;
}
.pa-map__canvas {
  inline-size: 100%;
  block-size: 100%;
}
.pa-map__cross {
  position: absolute;
  inset-block-start: 50%;
  inset-inline-start: 50%;
  inline-size: 22px;
  block-size: 22px;
  margin: -11px;
  pointer-events: none;
  opacity: 0;
  background:
    linear-gradient(rgb(var(--v-theme-primary)), rgb(var(--v-theme-primary))) center / 1px 100% no-repeat,
    linear-gradient(rgb(var(--v-theme-primary)), rgb(var(--v-theme-primary))) center / 100% 1px no-repeat;
}
.pa-map__canvas:has(canvas:focus-visible) + .pa-map__cross {
  opacity: 1;
}
.pa-map__ctl {
  position: absolute;
  inset-block-start: 8px;
  inset-inline-end: 8px;
  display: flex;
  flex-direction: column;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 2px;
  background: rgb(var(--v-theme-surface));
  overflow: hidden;
}
.pa-map__ctl button {
  display: grid;
  place-items: center;
  inline-size: 26px;
  block-size: 26px;
  color: rgb(var(--v-theme-ink-2));
}
.pa-map__ctl button + button {
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.pa-map__ctl button:hover {
  background: rgb(var(--v-theme-surface-variant));
  color: rgb(var(--v-theme-ink));
}
.pa-map .maplibregl-ctrl-scale {
  background: color-mix(in srgb, rgb(var(--v-theme-surface)) 88%, transparent);
  border-color: rgb(var(--v-theme-ink-2));
  color: rgb(var(--v-theme-ink));
  font: 10px 'IBM Plex Mono', ui-monospace, monospace;
}
.pa-map .maplibregl-ctrl-attrib {
  background: color-mix(in srgb, rgb(var(--v-theme-surface)) 88%, transparent);
  color: rgb(var(--v-theme-ink-2));
  font-size: 10px;
}
.pa-map .maplibregl-ctrl-attrib a {
  color: inherit;
}
.pa-map .maplibregl-ctrl-group {
  background: rgb(var(--v-theme-surface));
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 2px;
  box-shadow: none;
}
[data-theme='dark'] .pa-map .maplibregl-ctrl-group button span {
  filter: invert(1);
}
</style>
