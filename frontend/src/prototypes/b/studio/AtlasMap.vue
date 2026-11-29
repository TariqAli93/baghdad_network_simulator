<script setup lang="ts">
/**
 * Direction B's map: a copy of the production StudioMap (features/map/StudioMap.vue) restyled for Atlas. The
 * behaviour is the production one (offline basemap, the area's real footprints, a result grid as an image layer,
 * stations with the core's sector bearings, candidate roofs, measure, inspect, context menu); what changes is the
 * presentation:
 *
 * - result plate (issue 1): while a result layer is shown, buildings take a mid tone apart from both ends of the
 *   backend's result ramp, with a contrasting outline; the ramp itself is unchanged
 * - station marks (issue 5): a dot with a halo above every wedge, a label placed by a collision pass (east, west,
 *   north, south of the dot, or hidden when nothing fits; the selection is always labelled), distinct marks for
 *   selected, switched off and hypothetical stations, lighter wedges for stations that are not selected
 * - direct manipulation: the bearing handle of the selected station (sector 1, dragged on the map; the value goes
 *   to the working copy through the store, the core computes the bearings) and station drag (the core's placement)
 * - map chrome follows the sheets: fitting uses the free part of the map, the scale bar sits above the results sheet
 *
 * Geographic orientation is never mirrored; label placement uses compass sides, not reading direction.
 */
import * as maplibregl from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type { GeoJSONSource, ImageSource, LngLatLike, Map as MlMap } from 'maplibre-gl'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, toRaw, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useListTileArchives } from '@/api/generated/tiles/tiles'
import { BASEMAP_SOURCE, basemapLayers, escapeHtml, mergeAttribution, pickBasemap, registerPmtiles, sourceUrl } from '@/features/map/basemap'
import { distance, metresPerDegree, offset, wedge } from '@/features/map/geo'
import type { BuildingFill, FeatureCollection, MapTool, StationMarker } from '@/features/map/StudioMap.vue'
import { useUiStore } from '@/stores/ui'

import { atlasPalettes } from '../tokens'

export interface MapInsets {
  top: number
  bottom: number
  left: number
  right: number
}

export interface BearingHandle {
  stationId: string
  lon: number
  lat: number
  bearingDeg: number
}

type Ring = [number, number][]
type Feature = FeatureCollection['features'][number]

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
    /** a result layer is drawn: buildings take the plate tone */
    plate?: boolean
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
    handle?: BearingHandle | null
    /** the part of the map covered by sheets (px): fitting and the scale bar keep out of it */
    insets?: MapInsets
    /** sheets at the map's side edges over the scale bar's corner (px, physical): the scale bar moves past them */
    ctlOffset?: { left: number; right: number }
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
    plate: false,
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
    handle: null,
    insets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
    ctlOffset: () => ({ left: 0, right: 0 }),
  },
)

const emit = defineEmits<{
  ready: [map: MlMap]
  building: [id: string | null]
  station: [id: string, additive: boolean]
  stationMoved: [id: string, lon: number, lat: number]
  stationDrag: [id: string, lon: number, lat: number]
  add: [lon: number, lat: number]
  inspect: [lon: number, lat: number]
  cursor: [pos: { lon: number; lat: number } | null]
  measure: [metres: number | null]
  context: [lon: number, lat: number, x: number, y: number]
  /** the bearing handle moved (final: released) */
  bearing: [stationId: string, deg: number, final: boolean]
  /** the camera moved (the contextual card follows its station) */
  view: []
}>()

const el = ref<HTMLDivElement | null>(null)
const map = shallowRef<MlMap | null>(null)
const ui = useUiStore()
const theme = useTheme()
const { t } = useI18n()
let fitted = false
let loaded = false
let scaleControl: maplibregl.ScaleControl | null = null
let attribControl: maplibregl.AttributionControl | null = null
const markers = new Map<string, maplibregl.Marker>()
let handleMarker: maplibregl.Marker | null = null
const measurePts = ref<[number, number][]>([])
/** the live angle while the handle is dragged (shown beside it) */
const dragAngle = ref<number | null>(null)

function color(name: string): string {
  return (theme.current.value.colors as Record<string, string>)[name] ?? '#888888'
}
const palette = computed(() => atlasPalettes[theme.current.value.dark ? 'dark' : 'light'])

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
  return color(props.plate ? 'map-building-plate' : 'map-building')
}

function buildingLine(): string {
  return color(props.plate && props.fill === 'plain' ? 'map-building-plate-line' : 'map-building-line')
}

function areaFeatures(): FeatureCollection {
  const f: Feature[] = []
  if (props.clipBox) f.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: props.clipBox.coordinates }, properties: { kind: 'clip' } })
  if (props.receiverBox) f.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: props.receiverBox.coordinates }, properties: { kind: 'receiver' } })
  return { type: 'FeatureCollection', features: f }
}

/** the world outside the receiver box (a polygon with the box as its hole): veiled while a result is shown */
function veilFeatures(): FeatureCollection {
  const box = (props.receiverBox as { coordinates?: number[][][] } | null)?.coordinates?.[0]
  if (!box) return EMPTY
  const world = [[-179, -85], [179, -85], [179, 85], [-179, 85], [-179, -85]]
  return { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Polygon', coordinates: [world, [...box].reverse()] }, properties: {} }] }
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
        ? s.sectors.map((sec, i) => ({
            type: 'Feature' as const,
            geometry: { type: 'Polygon', coordinates: [wedge(s.lon, s.lat, sec.bearingDeg, props.beamwidthDeg!, props.sectorLengthM)] },
            properties: { color: sec.color, selected: isSelected(s.id), first: i === 0 },
          }))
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

function guideFeatures(at: [number, number] | null): FeatureCollection {
  const h = props.handle
  if (!h || !at) return EMPTY
  return { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'LineString', coordinates: [[h.lon, h.lat], at] }, properties: {} }] }
}

/** the raw buildings (a reactive proxy makes MapLibre's walk 10× slower: Phase 6 measurement) */
function buildingData(): FeatureCollection {
  return toRaw(props.buildings) ?? EMPTY
}

function setData(id: string, data: FeatureCollection): void {
  ;(map.value?.getSource(id) as GeoJSONSource | undefined)?.setData(data as never)
}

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
  for (const layer of basemapLayers(palette.value)) {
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
  m.setPaintProperty('buildings-line', 'line-color', buildingLine())
  m.setPaintProperty('buildings-line', 'line-width', props.plate ? 0.8 : 0.5)
  m.setPaintProperty('area-line', 'line-color', color('map-area'))
  m.setPaintProperty('building-selected', 'line-color', color('ink'))
  m.setPaintProperty('measure-line', 'line-color', color('ink'))
  m.setPaintProperty('measure-points', 'circle-color', color('ink'))
  m.setPaintProperty('cell-line', 'line-color', color('ink'))
  m.setPaintProperty('candidates', 'circle-stroke-color', color('ink'))
  m.setPaintProperty('candidates', 'circle-color', color('map-halo'))
  m.setPaintProperty('sectors-line', 'line-color', ['case', ['get', 'selected'], color('ink'), props.plate ? color('ink-2') : ['get', 'color']])
  m.setPaintProperty('sectors-line', 'line-opacity', ['case', ['get', 'selected'], 0.95, props.plate ? 0.8 : 0.6])
  m.setPaintProperty('sectors-line', 'line-width', ['case', ['get', 'selected'], 1.6, props.plate ? 1.1 : 1])
  m.setPaintProperty('sectors', 'fill-opacity', ['case', ['get', 'selected'], props.plate ? 0.2 : 0.34, props.plate ? 0.06 : 0.16])
  m.setPaintProperty('handle-guide', 'line-color', color('ink'))
  m.setPaintProperty('veil', 'fill-color', theme.current.value.dark ? '#000000' : color('ink'))
  m.setPaintProperty('veil', 'fill-opacity', theme.current.value.dark ? 0.38 : 0.14)
  m.setLayoutProperty('veil', 'visibility', props.plate ? 'visible' : 'none')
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
}

// ------------------------------------------------------------------ station marks and their labels
function markerElement(): HTMLElement {
  const root = document.createElement('div')
  root.className = 'b-stn'
  root.innerHTML = '<span class="b-stn__dot" aria-hidden="true"></span><span class="b-stn__label" aria-hidden="true"></span>'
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
      const mk = marker
      mk.on('drag', () => {
        const p = mk.getLngLat()
        emit('stationDrag', s.id, p.lng, p.lat)
      })
      mk.on('dragend', () => {
        const p = mk.getLngLat()
        emit('stationMoved', s.id, p.lng, p.lat)
      })
      markers.set(s.id, marker)
    }
    const node = marker.getElement()
    node.dataset.id = s.id
    node.dataset.station = s.id
    node.style.setProperty('--stn', s.enabled ? s.color : color('ink-3'))
    node.classList.toggle('b-stn--selected', isSelected(s.id))
    node.classList.toggle('b-stn--primary', s.id === props.selectedStation)
    node.classList.toggle('b-stn--off', !s.enabled)
    node.classList.toggle('b-stn--hypo', !!s.hypothetical)
    node.setAttribute('aria-label', s.label)
    node.setAttribute('aria-pressed', String(isSelected(s.id)))
    node.title = s.label
    ;(node.querySelector('.b-stn__label') as HTMLElement).textContent = s.label
    marker.setLngLat([s.lon, s.lat])
    marker.setDraggable(props.tool === 'move')
    // the primary selection above every other mark
    node.style.zIndex = s.id === props.selectedStation ? '3' : isSelected(s.id) ? '2' : s.enabled ? '1' : '0'
  }
  for (const [id, marker] of markers) {
    if (!seen.has(id)) {
      marker.remove()
      markers.delete(id)
    }
  }
  placeLabels()
}

const SIDES = ['e', 'w', 'n', 's'] as const
type Side = (typeof SIDES)[number]
const widths = new Map<string, number>()

/**
 * Labels without collisions: in priority order (selection, stations on air, switched off), each label takes the
 * first compass side whose box overlaps neither a placed label nor another station's dot; a label that fits nowhere
 * is hidden (the station keeps its accessible name and tooltip). The selection is always labelled.
 */
function placeLabels(): void {
  const m = map.value
  if (!m) return
  const dot = 9 // half the dot with its halo
  const gap = 6
  const h = 22
  const items = props.stations
    .map((s) => ({ s, p: m.project([s.lon, s.lat]), sel: isSelected(s.id) }))
    .sort((a, b) => Number(b.sel) - Number(a.sel) || Number(b.s.enabled) - Number(a.s.enabled))
  const dots = items.map((i) => ({ x0: i.p.x - dot, y0: i.p.y - dot, x1: i.p.x + dot, y1: i.p.y + dot, id: i.s.id }))
  const placed: { x0: number; y0: number; x1: number; y1: number }[] = []
  const hit = (a: { x0: number; y0: number; x1: number; y1: number }, b: { x0: number; y0: number; x1: number; y1: number }) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1
  for (const it of items) {
    const node = markers.get(it.s.id)?.getElement()
    if (!node) continue
    let w = widths.get(it.s.label)
    if (w === undefined) {
      const label = node.querySelector('.b-stn__label') as HTMLElement
      w = label.offsetWidth || it.s.label.length * 7.5 + 14
      if (label.offsetWidth) widths.set(it.s.label, w)
    }
    const { x, y } = it.p
    const boxes: Record<Side, { x0: number; y0: number; x1: number; y1: number }> = {
      e: { x0: x + dot + gap, y0: y - h / 2, x1: x + dot + gap + w, y1: y + h / 2 },
      w: { x0: x - dot - gap - w, y0: y - h / 2, x1: x - dot - gap, y1: y + h / 2 },
      n: { x0: x - w / 2, y0: y - dot - gap - h, x1: x + w / 2, y1: y - dot - gap },
      s: { x0: x - w / 2, y0: y + dot + gap, x1: x + w / 2, y1: y + dot + gap + h },
    }
    let side: Side | null = null
    for (const sd of SIDES) {
      const b = boxes[sd]
      if (placed.some((p) => hit(p, b))) continue
      if (dots.some((d) => d.id !== it.s.id && hit(d, b))) continue
      side = sd
      break
    }
    if (!side && it.sel) side = 'e'
    for (const sd of SIDES) node.classList.toggle(`b-stn--${sd}`, sd === side)
    node.classList.toggle('b-stn--nolabel', !side)
    if (side) placed.push(boxes[side])
  }
}

let frame = 0
function onCamera(): void {
  if (frame) return
  frame = requestAnimationFrame(() => {
    frame = 0
    placeLabels()
    emit('view')
  })
}

// ------------------------------------------------------------------ the bearing handle (sector 1 of the selection)
function handlePoint(h: BearingHandle): [number, number] {
  const r = props.sectorLengthM + 18
  const b = (h.bearingDeg * Math.PI) / 180
  return offset(h.lon, h.lat, r * Math.sin(b), r * Math.cos(b))
}

function bearingTo(h: BearingHandle, lon: number, lat: number): number {
  const k = metresPerDegree(h.lat)
  const east = (lon - h.lon) * k.lon
  const north = (lat - h.lat) * k.lat
  return Math.round(((Math.atan2(east, north) * 180) / Math.PI + 360) % 360) % 360
}

function syncHandle(): void {
  const m = map.value
  const h = props.handle
  if (!m || !loaded) return
  if (!h || props.tool !== 'select') {
    handleMarker?.remove()
    handleMarker = null
    setData('handle-guide', EMPTY)
    return
  }
  if (!handleMarker) {
    const node = document.createElement('div')
    node.className = 'b-handle'
    node.setAttribute('role', 'slider')
    node.setAttribute('aria-valuemin', '0')
    node.setAttribute('aria-valuemax', '359')
    node.tabIndex = 0
    node.innerHTML = '<span class="b-handle__knob" aria-hidden="true"></span><span class="b-handle__angle" aria-hidden="true"></span>'
    node.addEventListener('keydown', (e) => {
      const cur = props.handle
      if (!cur) return
      const step = e.shiftKey ? 15 : 1
      const d = e.key === 'ArrowRight' || e.key === 'ArrowUp' ? step : e.key === 'ArrowLeft' || e.key === 'ArrowDown' ? -step : 0
      if (!d) return
      e.preventDefault()
      emit('bearing', cur.stationId, (((cur.bearingDeg + d) % 360) + 360) % 360, true)
    })
    handleMarker = new maplibregl.Marker({ element: node, anchor: 'center', draggable: true }).setLngLat(handlePoint(h)).addTo(m)
    const mk = handleMarker
    mk.on('drag', () => {
      const cur = props.handle
      if (!cur) return
      const p = mk.getLngLat()
      dragAngle.value = bearingTo(cur, p.lng, p.lat)
      ;(node.querySelector('.b-handle__angle') as HTMLElement).textContent = `${dragAngle.value}°`
      setData('handle-guide', guideFeatures([p.lng, p.lat]))
      emit('bearing', cur.stationId, dragAngle.value, false)
    })
    mk.on('dragend', () => {
      const cur = props.handle
      const p = mk.getLngLat()
      if (cur) emit('bearing', cur.stationId, bearingTo(cur, p.lng, p.lat), true)
      dragAngle.value = null
      setData('handle-guide', EMPTY)
    })
  }
  const node = handleMarker.getElement()
  node.setAttribute('aria-label', t('protoB.map.bearingHandle', { station: h.stationId }))
  node.setAttribute('aria-valuenow', String(Math.round(h.bearingDeg)))
  node.title = t('protoB.map.bearingHint')
  if (dragAngle.value === null) {
    ;(node.querySelector('.b-handle__angle') as HTMLElement).textContent = `${Math.round(h.bearingDeg)}°`
    handleMarker.setLngLat(handlePoint(h))
  }
}

/** scale bar and attribution on the reading direction's end side, above the results sheet */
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
  m.getContainer().querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show')
}

/** the study area inside the free part of the map (the sheets' insets) */
function fitArea(animate = true): void {
  const m = map.value
  const geom = (props.receiverBox ?? props.clipBox) as { coordinates: number[][][] } | null
  if (!m || !geom) return
  fitted = true
  const ring = geom.coordinates[0] ?? []
  const lons = ring.map((p) => p[0]!)
  const lats = ring.map((p) => p[1]!)
  const i = props.insets
  const pad = 28
  m.fitBounds(
    [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]],
    { padding: { top: i.top + pad, bottom: i.bottom + pad, left: i.left + pad, right: i.right + pad }, duration: animate ? 300 : 0, pitch: m.getPitch() },
  )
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
    m.addSource('handle-guide', { type: 'geojson', data: EMPTY as never })
    m.addSource('veil', { type: 'geojson', data: veilFeatures() as never })
    m.addLayer({ id: 'area-fill', type: 'fill', source: 'area', filter: ['==', ['get', 'kind'], 'receiver'], paint: { 'fill-color': color('map-area'), 'fill-opacity': 0.02 } })
    m.addLayer({ id: 'buildings-fill', type: 'fill', source: 'buildings', layout: { visibility: props.view3d ? 'none' : 'visible' }, paint: { 'fill-color': buildingColor() as never, 'fill-opacity': 1 } })
    m.addLayer({ id: 'buildings-line', type: 'line', source: 'buildings', layout: { visibility: props.view3d ? 'none' : 'visible' }, paint: { 'line-color': buildingLine(), 'line-width': props.plate ? 0.8 : 0.5 } })
    m.addLayer({ id: 'buildings-3d', type: 'fill-extrusion', source: 'buildings', layout: { visibility: props.view3d ? 'visible' : 'none' }, paint: { 'fill-extrusion-color': buildingColor() as never, 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-base': 0, 'fill-extrusion-opacity': 0.9, 'fill-extrusion-vertical-gradient': true } })
    // the result plate (issue 1): outside the receiver box the map is veiled while a result is shown, so the result
    // area reads as one plate and its "no path" cells never pass for the plain ground around it
    m.addLayer({ id: 'veil', type: 'fill', source: 'veil', layout: { visibility: props.plate ? 'visible' : 'none' }, paint: { 'fill-color': theme.current.value.dark ? '#000000' : color('ink'), 'fill-opacity': theme.current.value.dark ? 0.38 : 0.14 } })
    m.addLayer({ id: 'building-selected', type: 'line', source: 'buildings', filter: ['==', ['get', 'id'], props.selectedBuilding ?? ''], paint: { 'line-color': color('ink'), 'line-width': 2.2 } })
    m.addLayer({ id: 'area-line', type: 'line', source: 'area', paint: { 'line-color': color('map-area'), 'line-width': ['match', ['get', 'kind'], 'receiver', 1.4, 0.8], 'line-dasharray': [4, 3], 'line-opacity': ['match', ['get', 'kind'], 'receiver', 0.7, 0.3] } })
    m.addLayer({ id: 'sectors', type: 'fill', source: 'sectors', paint: { 'fill-color': ['get', 'color'], 'fill-opacity': ['case', ['get', 'selected'], 0.34, 0.16] } })
    m.addLayer({ id: 'sectors-line', type: 'line', source: 'sectors', paint: { 'line-color': ['case', ['get', 'selected'], color('ink'), ['get', 'color']], 'line-width': ['case', ['get', 'selected'], 1.4, 1], 'line-opacity': ['case', ['get', 'selected'], 0.9, 0.55] } })
    m.addLayer({ id: 'candidates', type: 'circle', source: 'candidates', paint: { 'circle-radius': 4.5, 'circle-color': color('map-halo'), 'circle-stroke-width': 1.6, 'circle-stroke-color': color('ink') } })
    m.addLayer({ id: 'cell-line', type: 'line', source: 'cell', paint: { 'line-color': color('ink'), 'line-width': 2 } })
    m.addLayer({ id: 'measure-line', type: 'line', source: 'measure', paint: { 'line-color': color('ink'), 'line-width': 2, 'line-dasharray': [2, 1.5] } })
    m.addLayer({ id: 'measure-points', type: 'circle', source: 'measure', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 4, 'circle-color': color('ink') } })
    m.addLayer({ id: 'handle-guide', type: 'line', source: 'handle-guide', paint: { 'line-color': color('ink'), 'line-width': 1.4, 'line-dasharray': [2, 2] } })
    loaded = true
    applyTheme()
    setBasemap()
    setRaster()
    syncMarkers()
    syncHandle()
    if (!saved) fitArea(false)
    else fitted = true
    emit('ready', m)
  })

  m.on('move', onCamera)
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
    const hit = m.queryRenderedFeatures(e.point, { layers: props.view3d ? ['buildings-3d'] : ['buildings-fill'] })[0]
    emit('building', hit ? String(hit.properties?.id ?? '') : null)
    emit('inspect', lng, lat)
  })
})

onBeforeUnmount(() => {
  if (frame) cancelAnimationFrame(frame)
  for (const marker of markers.values()) marker.remove()
  markers.clear()
  handleMarker?.remove()
  map.value?.remove()
  map.value = null
})

watch(() => props.buildings, () => loaded && setData('buildings', buildingData()))
watch(() => [props.receiverBox, props.clipBox], () => {
  if (!loaded) return
  setData('area', areaFeatures())
  setData('veil', veilFeatures())
  if (!fitted) fitArea(false)
})
watch(() => [ui.lang, attributionHtml.value], placeControls)
watch(basemap, setBasemap)
watch(() => [props.fill, props.categoryColors, props.heightRange, props.heightLut, props.plate], applyTheme, { deep: true })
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
watch(() => [props.handle, props.tool], syncHandle, { deep: true })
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
  if (canvas) canvas.style.cursor = tool === 'add' || tool === 'measure' ? 'crosshair' : ''
})

function measureFrom(lon: number, lat: number): void {
  measurePts.value = [[lon, lat]]
}

/** a station's screen position (the contextual card is placed beside it) */
function project(lon: number, lat: number): { x: number; y: number } | null {
  const m = map.value
  if (!m) return null
  const p = m.project([lon, lat])
  return { x: p.x, y: p.y }
}

defineExpose({ map, fitArea, measureFrom, syncMarkers, project })
</script>

<template>
  <div class="b-map tw:absolute tw:inset-0" :style="{ '--b-map-bottom': `${insets.bottom}px`, '--b-map-left': `${ctlOffset.left}px`, '--b-map-right': `${ctlOffset.right}px` }">
    <div ref="el" class="b-map__canvas tw:h-full tw:w-full" />
    <div class="b-map__cross" aria-hidden="true" />
  </div>
</template>

<style>
/* the station marks, labels and the bearing handle are DOM nodes owned by MapLibre: their styles are in atlas.css
   (global under html.b-atlas, shared with the design-system page) */
</style>
