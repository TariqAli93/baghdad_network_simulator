<script setup lang="ts">
/**
 * The studio's map (MapLibre GL), offline, in Atlas's map styling (Phase 7 gate B; used by the Studio, Study Area,
 * Planning and Analysis). A muted vector basemap is drawn underneath when the studio has a prepared PMTiles archive
 * (GET /api/v1/tiles, features/map/basemap.ts); without one the map shows only the studio's own data. On top: the
 * study area's real building footprints with their recorded heights (the authoritative buildings; the basemap's own
 * buildings are hidden), the receiver and clip boxes, a run's result grid as an image layer, stations with their
 * sector bearings, and candidate roofs.
 *
 * Atlas's presentation (docs/web-studio/phase7-direction-b.md §3, issues 1, 5, 6):
 * - the result plate: while a result layer is shown, plain buildings take a mid tone apart from both ends of the
 *   backend's result ramp (unchanged), with a contrasting outline, and the world outside the receiver box is veiled,
 *   so "no path" cells never pass for the plain ground
 * - station marks: a dot with a halo above every wedge, its label placed by a collision pass (east, west, north, south
 *   of the dot, or hidden when nothing fits; the selection is always labelled); selected, switched-off and
 *   hypothetical stations are marked apart; wedges are faint on a result, the selection's outlined in ink
 * - sheet-aware: `insets` (px covered by sheets) keep fitting, the controls and the scale bar on the free map
 * - an optional bearing handle (`handle`: the selected station's sector-1 bearing, dragged or turned with the keys)
 *
 * The map keeps its position, zoom and pitch when data changes; it fits the area only the first time a view key is
 * seen. Geographic orientation is never mirrored for right-to-left languages; label sides are compass sides.
 */
import * as maplibregl from "maplibre-gl";
// MapLibre names its worker file through a variable that Vite cannot follow; the worker is self-contained, so
// it is served as an asset (offline, same origin) and passed explicitly
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import type {
  GeoJSONSource,
  ImageSource,
  LngLatLike,
  Map as MlMap,
} from "maplibre-gl";
import { Compass, Maximize2, Minus, Plus } from "@lucide/vue";
import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  toRaw,
  watch,
} from "vue";
import { useI18n } from "vue-i18n";
import { useTheme } from "vuetify";

import { useListTileArchives } from "@/api/generated/tiles/tiles";
import {
  BASEMAP_SOURCE,
  basemapLayers,
  escapeHtml,
  mergeAttribution,
  pickBasemap,
  registerPmtiles,
  sourceUrl,
} from "@/features/map/basemap";
import { distance, metresPerDegree, offset, wedge } from "@/features/map/geo";
import {
  namedPlaces,
  WORLD_ATTRIBUTION,
  WORLD_SOURCE,
  WORLD_URL,
  worldLayers,
} from "@/features/map/places";
import {
  placeLabels as placeBoxes,
  type LabelSide,
} from "@/features/map/labels";
import { perfEnabled, perfMark } from "@/lib/perf";
import { useUiStore } from "@/stores/ui";
import { palettes } from "@/styles/tokens";

export interface StationMarker {
  id: string;
  label: string;
  lon: number;
  lat: number;
  enabled: boolean;
  hypothetical?: boolean;
  /** one entry per transmitting sector on the shown carrier */
  sectors: { bearingDeg: number; color: string }[];
  color: string;
}

export type MapTool = "select" | "add" | "move" | "measure" | "draw";
export type BuildingFill = "plain" | "height" | "category";

/** the part of the map covered by sheets (px, physical sides): fitting, controls and the scale bar keep out of it */
export interface MapInsets {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

/** the selected station's sector-1 bearing, as a handle on the map */
export interface BearingHandle {
  stationId: string;
  lon: number;
  lat: number;
  bearingDeg: number;
}

type Ring = [number, number][];
type Feature = {
  type: "Feature";
  geometry: { type: string; coordinates: unknown };
  properties: Record<string, unknown>;
};
export type FeatureCollection = {
  type: "FeatureCollection";
  features: Feature[];
};

const props = withDefaults(
  defineProps<{
    viewKey: string;
    buildings?: FeatureCollection | null;
    receiverBox?: { type?: string; coordinates?: unknown } | null;
    clipBox?: { type?: string; coordinates?: unknown } | null;
    fill?: BuildingFill;
    categoryColors?: Record<string, string>;
    heightLut?: string[];
    heightRange?: [number, number];
    view3d?: boolean;
    raster?: {
      url: string;
      corners: [number, number][];
      opacity: number;
    } | null;
    /** the result plate and veil: on while a result layer is shown (null), or forced on / off */
    plate?: boolean | null;
    stations?: StationMarker[];
    selectedStation?: string | null;
    /** every selected station (multi-selection); selectedStation is the primary one */
    selectedStations?: string[];
    selectedBuilding?: string | null;
    beamwidthDeg?: number | null;
    sectorLengthM?: number;
    candidates?: { id: string; lon: number; lat: number }[];
    tool?: MapTool;
    attribution?: string;
    cellOutline?: Ring | null;
    handle?: BearingHandle | null;
    insets?: MapInsets;
    /** the zoom, north and fit buttons at the free map's end edge */
    controls?: boolean;
    worldMap?: boolean;
    placeLabels?: boolean;
  }>(),
  {
    buildings: null,
    receiverBox: null,
    clipBox: null,
    fill: "plain",
    categoryColors: () => ({}),
    heightLut: () => [],
    heightRange: () => [0, 60],
    view3d: false,
    raster: null,
    plate: null,
    stations: () => [],
    selectedStation: null,
    selectedStations: () => [],
    selectedBuilding: null,
    beamwidthDeg: null,
    sectorLengthM: 70,
    candidates: () => [],
    tool: "select",
    attribution: "© OpenStreetMap contributors (ODbL)",
    cellOutline: null,
    handle: null,
    insets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
    controls: true,
    worldMap: false,
    worldRetry: 0,
    placeLabels: false,
  },
);

const emit = defineEmits<{
  ready: [map: MlMap];
  building: [id: string | null];
  /** additive: Shift, Ctrl or Cmd was held (toggle the station in a multi-selection) */
  station: [id: string, additive: boolean];
  stationMoved: [id: string, lon: number, lat: number];
  /** while a station marker is dragged: its pointer position (the approximate preview follows it) */
  stationDrag: [id: string, lon: number, lat: number];
  add: [lon: number, lat: number];
  inspect: [lon: number, lat: number];
  cursor: [pos: { lon: number; lat: number } | null];
  measure: [metres: number | null];
  context: [lon: number, lat: number, x: number, y: number];
  /** the bearing handle moved (final: released, or a key) */
  bearing: [stationId: string, deg: number, final: boolean];
  /** the camera moved (a card placed beside a station follows it) */
  view: [];
}>();

const el = ref<HTMLDivElement | null>(null);
const map = shallowRef<MlMap | null>(null);
const ui = useUiStore();
const theme = useTheme();
const { t } = useI18n();
let fitted = false;
let scaleControl: maplibregl.ScaleControl | null = null;
let attribControl: maplibregl.AttributionControl | null = null;
const markers = new Map<string, maplibregl.Marker>();
let handleMarker: maplibregl.Marker | null = null;
const measurePts = ref<[number, number][]>([]);
const dragAngle = ref<number | null>(null);
let loaded = false;

const plated = computed(() =>
  props.plate === null ? !!props.raster : props.plate,
);
const rtl = computed(() => ui.lang === "ar");

function color(name: string): string {
  return (
    (theme.current.value.colors as Record<string, string>)[name] ?? "#888888"
  );
}
const dark = (): boolean => !!theme.current.value.dark;

maplibregl.setWorkerUrl(workerUrl);
registerPmtiles();

// the offline basemap, when the studio has one (the list changes only when an archive is prepared)
const tileCatalog = useListTileArchives({
  query: { staleTime: Infinity, gcTime: Infinity, retry: false },
});
const basemap = computed(() => pickBasemap(tileCatalog.data.value?.archives));
const attributionHtml = computed(() =>
  escapeHtml(
    mergeAttribution(
      props.attribution,
      props.worldMap ? WORLD_ATTRIBUTION : basemap.value?.attribution,
    ),
  ),
);
let basemapUrl: string | null = null;
let basemapIds: string[] = [];
let placeMarks: maplibregl.Marker[] = [];
let placeSignature = "";

const EMPTY: FeatureCollection = { type: "FeatureCollection", features: [] };

function buildingColor(): unknown {
  if (props.fill === "category") {
    const pairs = Object.entries(props.categoryColors).flat();
    return pairs.length
      ? ["match", ["get", "cat"], ...pairs, color("map-building")]
      : color("map-building");
  }
  if (props.fill === "height" && props.heightLut.length) {
    const [lo, hi] = props.heightRange;
    const stops: unknown[] = [];
    const n = 6;
    for (let i = 0; i <= n; i++) {
      stops.push(
        lo + ((hi - lo) * i) / n,
        props.heightLut[Math.round(((props.heightLut.length - 1) * i) / n)],
      );
    }
    return ["interpolate", ["linear"], ["get", "h"], ...stops];
  }
  return color(plated.value ? "map-building-plate" : "map-building");
}

function buildingLine(): string {
  return color(
    plated.value && props.fill === "plain"
      ? "map-building-plate-line"
      : "map-building-line",
  );
}

function areaFeatures(): FeatureCollection {
  const f: Feature[] = [];
  if (props.clipBox)
    f.push({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: props.clipBox.coordinates },
      properties: { kind: "clip" },
    });
  if (props.receiverBox)
    f.push({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: props.receiverBox.coordinates },
      properties: { kind: "receiver" },
    });
  return { type: "FeatureCollection", features: f };
}

/** the world outside the receiver box (a polygon with the box as its hole): veiled while a result is shown */
function veilFeatures(): FeatureCollection {
  const box = (props.receiverBox as { coordinates?: number[][][] } | null)
    ?.coordinates?.[0];
  if (!box) return EMPTY;
  const world = [
    [-179, -85],
    [179, -85],
    [179, 85],
    [-179, 85],
    [-179, -85],
  ];
  return {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: { type: "Polygon", coordinates: [world, [...box].reverse()] },
        properties: {},
      },
    ],
  };
}

function isSelected(id: string): boolean {
  return id === props.selectedStation || props.selectedStations.includes(id);
}

function sectorFeatures(): FeatureCollection {
  if (!props.beamwidthDeg) return EMPTY;
  return {
    type: "FeatureCollection",
    features: props.stations.flatMap((s) =>
      s.enabled
        ? s.sectors.map((sec) => ({
            type: "Feature" as const,
            geometry: {
              type: "Polygon",
              coordinates: [
                wedge(
                  s.lon,
                  s.lat,
                  sec.bearingDeg,
                  props.beamwidthDeg!,
                  props.sectorLengthM,
                ),
              ],
            },
            properties: { color: sec.color, selected: isSelected(s.id) },
          }))
        : [],
    ),
  };
}

function candidateFeatures(): FeatureCollection {
  return {
    type: "FeatureCollection",
    features: props.candidates.map((c) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [c.lon, c.lat] },
      properties: { id: c.id },
    })),
  };
}

function measureFeatures(): FeatureCollection {
  const pts = measurePts.value;
  const f: Feature[] = pts.map((p) => ({
    type: "Feature",
    geometry: { type: "Point", coordinates: p },
    properties: {},
  }));
  if (pts.length === 2)
    f.push({
      type: "Feature",
      geometry: { type: "LineString", coordinates: pts },
      properties: {},
    });
  return { type: "FeatureCollection", features: f };
}

function cellFeatures(): FeatureCollection {
  return props.cellOutline
    ? {
        type: "FeatureCollection",
        features: [
          {
            type: "Feature",
            geometry: { type: "Polygon", coordinates: [props.cellOutline] },
            properties: {},
          },
        ],
      }
    : EMPTY;
}

function guideFeatures(at: [number, number] | null): FeatureCollection {
  const h = props.handle;
  if (!h || !at) return EMPTY;
  return {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: { type: "LineString", coordinates: [[h.lon, h.lat], at] },
        properties: {},
      },
    ],
  };
}

/**
 * The buildings as MapLibre receives them: the raw objects. Vue Query keeps its data in a deep reactive proxy, and
 * MapLibre walks every property to post GeoJSON to its worker; through the proxy that walk took 135 ms of one long task
 * at Studio start, 12 ms without it (Phase 6 measurement, docs/web-studio/phase6-frontend.md). The map only reads it.
 */
function buildingData(): FeatureCollection {
  return toRaw(props.buildings) ?? EMPTY;
}

function setData(id: string, data: FeatureCollection): void {
  (map.value?.getSource(id) as GeoJSONSource | undefined)?.setData(
    data as never,
  );
}

/** adds, replaces or removes the basemap source; its layers follow the theme (below every studio layer) */
function setBasemap(): void {
  const m = map.value;
  if (!m || !loaded) return;
  const archive = basemap.value;
  const url = props.worldMap
    ? WORLD_URL
    : archive
      ? sourceUrl(archive.url)
      : null;
  if (url !== basemapUrl) {
    removeBasemapLayers();
    if (m.getSource(BASEMAP_SOURCE)) m.removeSource(BASEMAP_SOURCE);
    if (m.getSource(WORLD_SOURCE)) m.removeSource(WORLD_SOURCE);
    clearPlaceMarks();
    basemapUrl = null;
    if (!url) return;
    m.addSource(props.worldMap ? WORLD_SOURCE : BASEMAP_SOURCE, {
      type: "vector",
      url,
      attribution: props.worldMap ? WORLD_ATTRIBUTION : undefined,
    });
    basemapUrl = url;
  }
  if (!basemapUrl) return;
  removeBasemapLayers();
  const layers = props.worldMap
    ? worldLayers({ ...palettes[dark() ? "dark" : "light"] })
    : basemapLayers({ ...palettes[dark() ? "dark" : "light"] });
  for (const layer of layers) {
    m.addLayer(layer, "area-fill");
    basemapIds.push(layer.id);
  }
}

function clearPlaceMarks(): void {
  for (const mark of placeMarks) mark.remove();
  placeMarks = [];
  placeSignature = "";
}

/** Render text using the browser's fonts (Arabic shaping, no remote font dependency). */
function refreshPlaces(): void {
  const m = map.value;
  if (!m || !loaded || !props.placeLabels) return;
  const canvas = m.getCanvas();
  const places = namedPlaces(m, props.worldMap, ui.lang)
    .map((p) => ({ ...p, screen: m.project(p.point) }))
    .filter(
      (p) =>
        p.screen.x >= 0 &&
        p.screen.x <= canvas.clientWidth &&
        p.screen.y >= 0 &&
        p.screen.y <= canvas.clientHeight,
    );
  const centre = m.getCenter();
  places.sort(
    (a, b) =>
      distance([centre.lng, centre.lat], a.point) -
      distance([centre.lng, centre.lat], b.point),
  );
  const visible: typeof places = [];
  for (const place of places) {
    if (visible.length >= 45) break;
    if (
      !visible.some(
        (v) =>
          Math.abs(v.screen.x - place.screen.x) < 105 &&
          Math.abs(v.screen.y - place.screen.y) < 28,
      )
    )
      visible.push(place);
  }
  const signature = JSON.stringify([
    dark(),
    ...visible.map((p) => [p.name, p.point]),
  ]);
  if (signature === placeSignature) return;
  clearPlaceMarks();
  placeSignature = signature;
  for (const p of visible) {
    const label = document.createElement("span");
    label.textContent = p.name;
    label.dir = "auto";
    label.style.cssText = `font: 600 12px system-ui; color: ${color("ink")}; text-shadow: 0 1px 3px ${color("map-background")}; background: ${color("map-background")}dd; border-radius: 3px; padding: 1px 4px; pointer-events: none; white-space: nowrap;`;
    label.setAttribute("aria-hidden", "true");
    placeMarks.push(
      new maplibregl.Marker({
        element: label,
        anchor: "bottom",
        offset: [0, -4],
      })
        .setLngLat(p.point)
        .addTo(m),
    );
  }
}

function removeBasemapLayers(): void {
  const m = map.value;
  for (const id of basemapIds) if (m?.getLayer(id)) m.removeLayer(id);
  basemapIds = [];
}

function applyTheme(): void {
  const m = map.value;
  if (!m || !loaded) return;
  const plate = plated.value;
  m.setPaintProperty("bg", "background-color", color("map-background"));
  m.setPaintProperty("buildings-fill", "fill-color", buildingColor() as never);
  m.setPaintProperty(
    "buildings-3d",
    "fill-extrusion-color",
    buildingColor() as never,
  );
  m.setPaintProperty("buildings-line", "line-color", buildingLine());
  m.setPaintProperty("buildings-line", "line-width", plate ? 0.8 : 0.5);
  m.setPaintProperty("area-line", "line-color", color("map-area"));
  m.setPaintProperty("building-selected", "line-color", color("ink"));
  m.setPaintProperty("measure-line", "line-color", color("ink"));
  m.setPaintProperty("measure-points", "circle-color", color("ink"));
  m.setPaintProperty("cell-line", "line-color", color("ink"));
  m.setPaintProperty("candidates", "circle-stroke-color", color("ink"));
  m.setPaintProperty("candidates", "circle-color", color("map-halo"));
  m.setPaintProperty("sectors-line", "line-color", [
    "case",
    ["get", "selected"],
    color("ink"),
    plate ? color("ink-2") : ["get", "color"],
  ] as never);
  m.setPaintProperty("sectors-line", "line-opacity", [
    "case",
    ["get", "selected"],
    0.95,
    plate ? 0.8 : 0.6,
  ] as never);
  m.setPaintProperty("sectors-line", "line-width", [
    "case",
    ["get", "selected"],
    1.6,
    plate ? 1.1 : 1,
  ] as never);
  m.setPaintProperty("sectors", "fill-opacity", [
    "case",
    ["get", "selected"],
    plate ? 0.2 : 0.34,
    plate ? 0.06 : 0.16,
  ] as never);
  m.setPaintProperty("handle-guide", "line-color", color("ink"));
  m.setPaintProperty("veil", "fill-color", dark() ? "#000000" : color("ink"));
  m.setPaintProperty("veil", "fill-opacity", dark() ? 0.38 : 0.14);
  m.setLayoutProperty("veil", "visibility", plate ? "visible" : "none");
}

function setRaster(): void {
  const m = map.value;
  if (!m || !loaded) return;
  const src = m.getSource("raster") as ImageSource | undefined;
  if (!props.raster) {
    if (src) {
      m.removeLayer("raster");
      m.removeSource("raster");
    }
    return;
  }
  const coordinates = props.raster.corners as [
    [number, number],
    [number, number],
    [number, number],
    [number, number],
  ];
  if (src) src.updateImage({ url: props.raster.url, coordinates });
  else {
    m.addSource("raster", {
      type: "image",
      url: props.raster.url,
      coordinates,
    });
    m.addLayer(
      {
        id: "raster",
        type: "raster",
        source: "raster",
        paint: {
          "raster-resampling": "nearest",
          "raster-fade-duration": 0,
          "raster-opacity": 1,
        },
      },
      "buildings-fill",
    );
  }
  if (perfEnabled()) {
    // performance suite only: the image handed to the map, and the first idle frame that shows it
    const { url } = props.raster;
    perfMark("raster-set", { view: props.viewKey, url });
    m.once("idle", () => perfMark("raster-idle", { view: props.viewKey, url }));
  }
}

// ------------------------------------------------------------------ station marks and their labels
function markerElement(): HTMLElement {
  const root = document.createElement("div");
  root.className = "stn";
  root.innerHTML =
    '<span class="stn__dot" aria-hidden="true"></span><span class="stn__label" aria-hidden="true"></span>';
  root.setAttribute("role", "button");
  root.tabIndex = 0;
  root.addEventListener("click", (e) => {
    e.stopPropagation();
    emit(
      "station",
      root.dataset.id ?? "",
      e.shiftKey || e.ctrlKey || e.metaKey,
    );
  });
  root.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      emit(
        "station",
        root.dataset.id ?? "",
        e.shiftKey || e.ctrlKey || e.metaKey,
      );
    }
  });
  return root;
}

function syncMarkers(): void {
  const m = map.value;
  if (!m) return;
  const seen = new Set<string>();
  for (const s of props.stations) {
    seen.add(s.id);
    let marker = markers.get(s.id);
    if (!marker) {
      marker = new maplibregl.Marker({
        element: markerElement(),
        anchor: "center",
      })
        .setLngLat([s.lon, s.lat])
        .addTo(m);
      const mk = marker;
      mk.on("drag", () => {
        const p = mk.getLngLat();
        emit("stationDrag", s.id, p.lng, p.lat);
      });
      mk.on("dragend", () => {
        const p = mk.getLngLat();
        emit("stationMoved", s.id, p.lng, p.lat);
      });
      markers.set(s.id, marker);
    }
    const node = marker.getElement();
    node.dataset.id = s.id;
    node.style.setProperty("--stn", s.enabled ? s.color : color("ink-3"));
    node.classList.toggle("stn--selected", isSelected(s.id));
    node.classList.toggle("stn--primary", s.id === props.selectedStation);
    node.classList.toggle("stn--off", !s.enabled);
    node.classList.toggle("stn--hypo", !!s.hypothetical);
    node.setAttribute("aria-label", s.label);
    node.setAttribute("aria-pressed", String(isSelected(s.id)));
    node.title = s.label;
    (node.querySelector(".stn__label") as HTMLElement).textContent = s.label;
    marker.setLngLat([s.lon, s.lat]);
    marker.setDraggable(props.tool === "move");
    // the primary selection above every other mark
    node.style.zIndex =
      s.id === props.selectedStation
        ? "3"
        : isSelected(s.id)
          ? "2"
          : s.enabled
            ? "1"
            : "0";
  }
  for (const [id, marker] of markers) {
    if (!seen.has(id)) {
      marker.remove();
      markers.delete(id);
    }
  }
  placeStationLabels();
}

const SIDES: LabelSide[] = ["e", "w", "n", "s"];
const widths = new Map<string, number>();

/** labels without collisions (features/map/labels.ts): the side each label takes, or none */
function placeStationLabels(): void {
  const m = map.value;
  if (!m || typeof m.project !== "function") return;
  const items = props.stations.map((s) => {
    const node = markers.get(s.id)?.getElement();
    let w = widths.get(s.label);
    if (w === undefined && node) {
      const label = node.querySelector(".stn__label") as HTMLElement;
      w = label.offsetWidth || s.label.length * 7.5 + 14;
      if (label.offsetWidth) widths.set(s.label, w);
    }
    const p = m.project([s.lon, s.lat]);
    return {
      id: s.id,
      x: p.x,
      y: p.y,
      width: w ?? s.label.length * 7.5 + 14,
      priority: isSelected(s.id) ? 2 : s.enabled ? 1 : 0,
      always: isSelected(s.id),
    };
  });
  const sides = placeBoxes(items);
  for (const s of props.stations) {
    const node = markers.get(s.id)?.getElement();
    if (!node) continue;
    const side = sides.get(s.id) ?? null;
    for (const sd of SIDES) node.classList.toggle(`stn--${sd}`, sd === side);
    node.classList.toggle("stn--nolabel", !side);
  }
}

let frame = 0;
function onCamera(): void {
  if (frame) return;
  frame = requestAnimationFrame(() => {
    frame = 0;
    placeStationLabels();
    emit("view");
  });
}

// ------------------------------------------------------------------ the bearing handle (sector 1 of the selection)
function handlePoint(h: BearingHandle): [number, number] {
  const r = props.sectorLengthM + 18;
  const b = (h.bearingDeg * Math.PI) / 180;
  return offset(h.lon, h.lat, r * Math.sin(b), r * Math.cos(b));
}

function bearingTo(h: BearingHandle, lon: number, lat: number): number {
  const k = metresPerDegree(h.lat);
  const east = (lon - h.lon) * k.lon;
  const north = (lat - h.lat) * k.lat;
  return (
    Math.round(((Math.atan2(east, north) * 180) / Math.PI + 360) % 360) % 360
  );
}

function syncHandle(): void {
  const m = map.value;
  const h = props.handle;
  if (!m || !loaded) return;
  if (!h || props.tool !== "select") {
    handleMarker?.remove();
    handleMarker = null;
    setData("handle-guide", EMPTY);
    return;
  }
  if (!handleMarker) {
    const node = document.createElement("div");
    node.className = "stn-handle";
    node.setAttribute("role", "slider");
    node.setAttribute("aria-valuemin", "0");
    node.setAttribute("aria-valuemax", "359");
    node.tabIndex = 0;
    node.innerHTML =
      '<span class="stn-handle__knob" aria-hidden="true"></span><span class="stn-handle__angle" aria-hidden="true"></span>';
    node.addEventListener("keydown", (e) => {
      const cur = props.handle;
      if (!cur) return;
      const step = e.shiftKey ? 15 : 1;
      const d =
        e.key === "ArrowRight" || e.key === "ArrowUp"
          ? step
          : e.key === "ArrowLeft" || e.key === "ArrowDown"
            ? -step
            : 0;
      if (!d) return;
      // the map's keyboard handler listens on the canvas container: without this, Shift+Arrow also rotated the map
      e.preventDefault();
      e.stopPropagation();
      emit(
        "bearing",
        cur.stationId,
        (((cur.bearingDeg + d) % 360) + 360) % 360,
        true,
      );
    });
    handleMarker = new maplibregl.Marker({
      element: node,
      anchor: "center",
      draggable: true,
    })
      .setLngLat(handlePoint(h))
      .addTo(m);
    const mk = handleMarker;
    mk.on("drag", () => {
      const cur = props.handle;
      if (!cur) return;
      const p = mk.getLngLat();
      dragAngle.value = bearingTo(cur, p.lng, p.lat);
      (node.querySelector(".stn-handle__angle") as HTMLElement).textContent =
        `${dragAngle.value}°`;
      setData("handle-guide", guideFeatures([p.lng, p.lat]));
      emit("bearing", cur.stationId, dragAngle.value, false);
    });
    mk.on("dragend", () => {
      const cur = props.handle;
      const p = mk.getLngLat();
      if (cur)
        emit("bearing", cur.stationId, bearingTo(cur, p.lng, p.lat), true);
      dragAngle.value = null;
      setData("handle-guide", EMPTY);
    });
  }
  const node = handleMarker.getElement();
  node.setAttribute(
    "aria-label",
    t("shell.map.bearingHandle", { station: h.stationId }),
  );
  node.setAttribute("aria-valuenow", String(Math.round(h.bearingDeg)));
  node.title = t("shell.map.bearingHint");
  if (dragAngle.value === null) {
    (node.querySelector(".stn-handle__angle") as HTMLElement).textContent =
      `${Math.round(h.bearingDeg)}°`;
    handleMarker.setLngLat(handlePoint(h));
  }
}

/** scale bar and attribution on the reading direction's end side, so they never cover the legend (start side) */
function placeControls(): void {
  const m = map.value;
  if (!m) return;
  if (scaleControl) m.removeControl(scaleControl);
  if (attribControl) m.removeControl(attribControl);
  const end = rtl.value ? "left" : "right";
  scaleControl = new maplibregl.ScaleControl({ unit: "metric", maxWidth: 110 });
  attribControl = new maplibregl.AttributionControl({
    compact: true,
    customAttribution: attributionHtml.value,
  });
  m.addControl(scaleControl, `bottom-${end}`);
  m.addControl(attribControl, `bottom-${end}`);
  // compact attribution starts folded (the (i) button shows it); it would otherwise cover the map's edge
  m.getContainer()
    .querySelector(".maplibregl-ctrl-attrib")
    ?.classList.remove("maplibregl-compact-show");
}

/** the study area inside the free part of the map (the sheets' insets) */
function fitArea(animate = true): void {
  const m = map.value;
  const geom = (props.receiverBox ?? props.clipBox) as {
    coordinates: number[][][];
  } | null;
  if (!m || !geom) return;
  const first = !fitted;
  fitted = true;
  const ring = geom.coordinates[0] ?? [];
  const lons = ring.map((p) => p[0]!);
  const lats = ring.map((p) => p[1]!);
  const i = props.insets;
  const pad = 32;
  m.fitBounds(
    [
      [Math.min(...lons), Math.min(...lats)],
      [Math.max(...lons), Math.max(...lats)],
    ],
    {
      padding: {
        top: i.top + pad,
        bottom: i.bottom + pad,
        left: i.left + pad,
        right: i.right + pad,
      },
      duration: animate && !first ? 300 : 0,
      pitch: m.getPitch(),
    },
  );
}

onMounted(() => {
  const cameraKey = props.viewKey; // the mounted map must never write into another project's view
  const saved = ui.mapViews[cameraKey];
  perfMark("map-create", { view: props.viewKey });
  const m = new maplibregl.Map({
    container: el.value!,
    style: {
      version: 8,
      sources: {},
      layers: [
        {
          id: "bg",
          type: "background",
          paint: { "background-color": color("map-background") },
        },
      ],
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
  });
  map.value = m;
  placeControls();

  m.on("idle", refreshPlaces);
  m.on("load", () => {
    perfMark("map-load", { view: props.viewKey });
    m.addSource("area", { type: "geojson", data: areaFeatures() as never });
    m.addSource("buildings", {
      type: "geojson",
      data: buildingData() as never,
      promoteId: "id",
    });
    m.addSource("sectors", {
      type: "geojson",
      data: sectorFeatures() as never,
    });
    m.addSource("candidates", {
      type: "geojson",
      data: candidateFeatures() as never,
    });
    m.addSource("measure", {
      type: "geojson",
      data: measureFeatures() as never,
    });
    m.addSource("cell", { type: "geojson", data: cellFeatures() as never });
    m.addSource("handle-guide", { type: "geojson", data: EMPTY as never });
    m.addSource("veil", { type: "geojson", data: veilFeatures() as never });
    m.addLayer({
      id: "area-fill",
      type: "fill",
      source: "area",
      filter: ["==", ["get", "kind"], "receiver"],
      paint: { "fill-color": color("map-area"), "fill-opacity": 0.02 },
    });
    m.addLayer({
      id: "buildings-fill",
      type: "fill",
      source: "buildings",
      layout: { visibility: props.view3d ? "none" : "visible" },
      paint: { "fill-color": buildingColor() as never, "fill-opacity": 1 },
    });
    m.addLayer({
      id: "buildings-line",
      type: "line",
      source: "buildings",
      layout: { visibility: props.view3d ? "none" : "visible" },
      paint: { "line-color": buildingLine(), "line-width": 0.5 },
    });
    m.addLayer({
      id: "buildings-3d",
      type: "fill-extrusion",
      source: "buildings",
      layout: { visibility: props.view3d ? "visible" : "none" },
      paint: {
        "fill-extrusion-color": buildingColor() as never,
        "fill-extrusion-height": ["get", "h"],
        "fill-extrusion-base": 0,
        "fill-extrusion-opacity": 0.9,
        "fill-extrusion-vertical-gradient": true,
      },
    });
    // the result plate (issue 1): outside the receiver box the map is veiled while a result is shown, so the result
    // area reads as one plate and its "no path" cells never pass for the plain ground around it
    m.addLayer({
      id: "veil",
      type: "fill",
      source: "veil",
      layout: { visibility: "none" },
      paint: { "fill-color": color("ink"), "fill-opacity": 0.14 },
    });
    m.addLayer({
      id: "building-selected",
      type: "line",
      source: "buildings",
      filter: ["==", ["get", "id"], props.selectedBuilding ?? ""],
      paint: { "line-color": color("ink"), "line-width": 2.2 },
    });
    m.addLayer({
      id: "area-line",
      type: "line",
      source: "area",
      paint: {
        "line-color": color("map-area"),
        "line-width": ["match", ["get", "kind"], "receiver", 1.4, 0.8],
        "line-dasharray": [4, 3],
        "line-opacity": ["match", ["get", "kind"], "receiver", 0.7, 0.3],
      },
    });
    m.addLayer({
      id: "sectors",
      type: "fill",
      source: "sectors",
      paint: { "fill-color": ["get", "color"], "fill-opacity": 0.16 },
    });
    m.addLayer({
      id: "sectors-line",
      type: "line",
      source: "sectors",
      paint: {
        "line-color": ["get", "color"],
        "line-width": 1,
        "line-opacity": 0.6,
      },
    });
    m.addLayer({
      id: "candidates",
      type: "circle",
      source: "candidates",
      paint: {
        "circle-radius": 4.5,
        "circle-color": color("map-halo"),
        "circle-stroke-width": 1.6,
        "circle-stroke-color": color("ink"),
      },
    });
    m.addLayer({
      id: "cell-line",
      type: "line",
      source: "cell",
      paint: { "line-color": color("ink"), "line-width": 2 },
    });
    m.addLayer({
      id: "measure-line",
      type: "line",
      source: "measure",
      paint: {
        "line-color": color("ink"),
        "line-width": 2,
        "line-dasharray": [2, 1.5],
      },
    });
    m.addLayer({
      id: "measure-points",
      type: "circle",
      source: "measure",
      filter: ["==", ["geometry-type"], "Point"],
      paint: { "circle-radius": 4, "circle-color": color("ink") },
    });
    m.addLayer({
      id: "handle-guide",
      type: "line",
      source: "handle-guide",
      paint: {
        "line-color": color("ink"),
        "line-width": 1.4,
        "line-dasharray": [2, 2],
      },
    });
    loaded = true;
    applyTheme();
    setBasemap();
    setRaster();
    syncMarkers();
    syncHandle();
    if (!saved) fitArea(false);
    else fitted = true;
    if (perfEnabled())
      m.once("idle", () => perfMark("map-idle", { view: props.viewKey }));
    emit("ready", m);
  });

  m.on("move", onCamera);
  m.on("moveend", () => {
    const c = m.getCenter();
    ui.mapViews[cameraKey] = {
      center: [c.wrap().lng, c.lat],
      zoom: m.getZoom(),
      pitch: m.getPitch(),
      bearing: m.getBearing(),
    };
  });
  m.on("mousemove", (e) =>
    emit("cursor", { lon: e.lngLat.lng, lat: e.lngLat.lat }),
  );
  m.on("contextmenu", (e) =>
    emit(
      "context",
      e.lngLat.lng,
      e.lngLat.lat,
      e.originalEvent.clientX,
      e.originalEvent.clientY,
    ),
  );
  m.getCanvas().addEventListener("mouseleave", () => emit("cursor", null));
  m.getCanvas().setAttribute("aria-label", t("map.label"));
  m.on("click", (e) => {
    const { lng, lat } = e.lngLat;
    if (props.tool === "add") return emit("add", lng, lat);
    if (props.tool === "measure") {
      measurePts.value =
        measurePts.value.length >= 2
          ? [[lng, lat]]
          : [...measurePts.value, [lng, lat]];
      return;
    }
    if (props.tool === "draw") return;
    const layers = props.view3d ? ["buildings-3d"] : ["buildings-fill"];
    const hit = m.queryRenderedFeatures(e.point, { layers })[0];
    emit("building", hit ? String(hit.properties?.id ?? "") : null);
    emit("inspect", lng, lat);
  });
});

onBeforeUnmount(() => {
  if (frame) cancelAnimationFrame(frame);
  for (const marker of markers.values()) marker.remove();
  markers.clear();
  clearPlaceMarks();
  handleMarker?.remove();
  handleMarker = null;
  map.value?.remove();
  map.value = null;
});

watch(
  () => props.buildings,
  () => loaded && setData("buildings", buildingData()),
);
watch(
  () => [props.receiverBox, props.clipBox],
  () => {
    if (!loaded) return;
    setData("area", areaFeatures());
    setData("veil", veilFeatures());
    if (!fitted) fitArea(false);
  },
);
watch(() => [ui.lang, attributionHtml.value], placeControls);
watch([basemap, () => props.worldMap], setBasemap);
watch(() => ui.lang, refreshPlaces);
watch(
  () => [
    props.fill,
    props.categoryColors,
    props.heightRange,
    props.heightLut,
    plated.value,
  ],
  applyTheme,
  { deep: true },
);
watch(
  () => theme.current.value.dark,
  () => {
    applyTheme();
    if (basemapUrl) setBasemap();
    syncMarkers();
  },
);
watch(
  () => props.view3d,
  (on) => {
    const m = map.value;
    if (!m || !loaded) return;
    m.setLayoutProperty("buildings-3d", "visibility", on ? "visible" : "none");
    m.setLayoutProperty(
      "buildings-fill",
      "visibility",
      on ? "none" : "visible",
    );
    m.setLayoutProperty(
      "buildings-line",
      "visibility",
      on ? "none" : "visible",
    );
    m.easeTo({
      pitch: on ? 58 : 0,
      bearing: on ? m.getBearing() || -18 : 0,
      duration: 450,
    });
  },
);
watch(() => props.raster, setRaster);
watch(
  () => [
    props.stations,
    props.selectedStation,
    props.selectedStations,
    props.tool,
  ],
  () => {
    syncMarkers();
    if (loaded) setData("sectors", sectorFeatures());
  },
  { deep: true },
);
watch(() => [props.handle, props.tool], syncHandle, { deep: true });
watch(
  () => [props.beamwidthDeg, props.sectorLengthM],
  () => loaded && setData("sectors", sectorFeatures()),
);
watch(
  () => props.candidates,
  () => loaded && setData("candidates", candidateFeatures()),
  { deep: true },
);
watch(
  () => props.selectedBuilding,
  (id) =>
    loaded &&
    map.value?.setFilter("building-selected", ["==", ["get", "id"], id ?? ""]),
);
watch(
  () => props.cellOutline,
  () => loaded && setData("cell", cellFeatures()),
);
watch(measurePts, (pts) => {
  if (loaded) setData("measure", measureFeatures());
  emit("measure", pts.length === 2 ? distance(pts[0]!, pts[1]!) : null);
});
watch(
  () => props.tool,
  (tool) => {
    if (tool !== "measure") measurePts.value = [];
    const canvas = map.value?.getCanvas();
    if (canvas)
      canvas.style.cursor =
        tool === "add" || tool === "measure" || tool === "draw"
          ? "crosshair"
          : "";
  },
);

/** start a measurement at a point (context menu) */
function measureFrom(lon: number, lat: number): void {
  measurePts.value = [[lon, lat]];
}

/** a point's screen position in the map's box (a card is placed beside its station) */
function project(lon: number, lat: number): { x: number; y: number } | null {
  const m = map.value;
  if (!m) return null;
  const p = m.project([lon, lat]);
  return { x: p.x, y: p.y };
}

/** the controls' and the scale bar's place on the free map (physical sides: MapLibre's own controls are physical) */
const chrome = computed(() => {
  const i = props.insets;
  return {
    "--map-top": `${i.top}px`,
    "--map-bottom": `${i.bottom}px`,
    "--map-left": `${i.left}px`,
    "--map-right": `${i.right}px`,
    "--map-end": `${rtl.value ? i.left : i.right}px`,
  };
});

defineExpose({ map, fitArea, measureFrom, syncMarkers, project });
</script>

<template>
  <div class="map-frame tw:absolute tw:inset-0" :style="chrome">
    <div ref="el" class="studio-map tw:h-full tw:w-full" />
    <!-- keyboard users act at the centre (arrow keys pan the focused map; I inspects, Shift+A adds a station) -->
    <div class="mapcross" aria-hidden="true" />
    <div
      v-if="controls"
      class="mapctl"
      role="group"
      :aria-label="t('shell.map.controls')"
    >
      <button
        type="button"
        class="mapctl__btn"
        :aria-label="t('map.zoomIn')"
        :title="t('map.zoomIn')"
        @click="map?.zoomIn()"
      >
        <Plus :size="17" />
      </button>
      <button
        type="button"
        class="mapctl__btn"
        :aria-label="t('map.zoomOut')"
        :title="t('map.zoomOut')"
        @click="map?.zoomOut()"
      >
        <Minus :size="17" />
      </button>
      <button
        type="button"
        class="mapctl__btn"
        :aria-label="t('map.north')"
        :title="t('map.north')"
        @click="map?.easeTo({ bearing: 0, pitch: view3d ? 58 : 0 })"
      >
        <Compass :size="17" />
      </button>
      <span class="mapctl__sep" aria-hidden="true" />
      <button
        type="button"
        class="mapctl__btn"
        :aria-label="t('map.fit')"
        :title="t('map.fit')"
        @click="fitArea()"
      >
        <Maximize2 :size="16" />
      </button>
    </div>
  </div>
</template>

<style scoped>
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
    linear-gradient(rgb(var(--v-theme-ink)), rgb(var(--v-theme-ink))) center /
      2px 100% no-repeat,
    linear-gradient(rgb(var(--v-theme-ink)), rgb(var(--v-theme-ink))) center /
      100% 2px no-repeat;
}
.studio-map:has(canvas:focus-visible) + .mapcross {
  opacity: 0.9;
}
/* the map controls: a level-1 sheet at the free map's end edge, below whatever the top inset covers */
.mapctl {
  position: absolute;
  z-index: 2;
  inset-block-start: calc(var(--map-top) + 12px);
  inset-inline-end: calc(var(--map-end) + 12px);
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 4px;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
  transition: inset 160ms ease-out;
}
.mapctl__btn {
  display: grid;
  place-items: center;
  inline-size: 34px;
  block-size: 34px;
  border-radius: 8px;
  color: rgb(var(--v-theme-ink-2));
}
.mapctl__btn:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.mapctl__btn:focus-visible {
  outline-offset: 0;
}
.mapctl__sep {
  block-size: 1px;
  margin: 2px 6px;
  background: rgb(var(--v-theme-border));
}
@media (prefers-reduced-motion: reduce) {
  .mapctl {
    transition: none;
  }
}
</style>

<style>
/*
 * Station marks and the bearing handle are DOM nodes owned by MapLibre (not by Vue): global, namespaced styles in
 * `studio-base`, below the vendor layer, so MapLibre's own marker positioning (position: absolute, the transform)
 * always wins. They never set `position` on the marker itself (Phase 7 review M1); the absolute marker is already the
 * containing block of its dot and label.
 */
@layer studio-base {
  .stn {
    inline-size: 16px;
    block-size: 16px;
    cursor: pointer;
    pointer-events: auto;
  }
  .stn__dot {
    position: absolute;
    inset: 2px;
    border-radius: 50%;
    background: var(--stn);
    box-shadow:
      0 0 0 2.5px rgb(var(--v-theme-map-halo)),
      0 1px 4px 2px rgb(0 0 0 / 0.28);
    transition: box-shadow 120ms ease-out;
  }
  .stn--hypo .stn__dot {
    background: rgb(var(--v-theme-map-halo));
    border: 2px dashed var(--stn);
  }
  .stn--off .stn__dot {
    background: rgb(var(--v-theme-map-halo));
    border: 2px solid var(--stn);
  }
  .stn--selected .stn__dot {
    box-shadow:
      0 0 0 2.5px rgb(var(--v-theme-map-halo)),
      0 0 0 5px rgb(var(--v-theme-ink)),
      0 2px 8px 4px rgb(0 0 0 / 0.25);
  }
  .stn__label {
    position: absolute;
    padding: 4px 7px;
    border-radius: 6px;
    font: 600 12px/1 var(--font-sans);
    font-variant-numeric: tabular-nums;
    letter-spacing: 0;
    white-space: nowrap;
    color: rgb(var(--v-theme-ink));
    background: rgba(var(--v-theme-map-halo), 0.94);
    box-shadow:
      0 0 0 1px rgba(var(--v-theme-border-strong), 0.9),
      0 1px 3px rgb(0 0 0 / 0.18);
    pointer-events: none;
    visibility: hidden;
    /* map marks never mirror: the label sides are compass sides */
    direction: ltr;
  }
  .stn--e .stn__label,
  .stn--w .stn__label,
  .stn--n .stn__label,
  .stn--s .stn__label {
    visibility: visible;
  }
  .stn--e .stn__label {
    top: 50%;
    left: calc(100% + 6px);
    transform: translateY(-50%);
  }
  .stn--w .stn__label {
    top: 50%;
    right: calc(100% + 6px);
    transform: translateY(-50%);
  }
  .stn--n .stn__label {
    bottom: calc(100% + 6px);
    left: 50%;
    transform: translateX(-50%);
  }
  .stn--s .stn__label {
    top: calc(100% + 6px);
    left: 50%;
    transform: translateX(-50%);
  }
  .stn--off .stn__label {
    color: rgb(var(--v-theme-ink-2));
    font-weight: 500;
  }
  .stn--selected .stn__label {
    color: rgb(var(--v-theme-surface));
    background: rgb(var(--v-theme-ink));
    box-shadow: 0 1px 4px rgb(0 0 0 / 0.3);
  }
  .stn:focus-visible {
    outline: none;
  }
  .stn:focus-visible .stn__dot {
    box-shadow:
      0 0 0 2.5px rgb(var(--v-theme-map-halo)),
      0 0 0 5px rgb(var(--v-theme-focus)),
      0 0 0 7px rgb(var(--v-theme-map-halo));
  }
  .stn-handle {
    display: grid;
    place-items: center;
    inline-size: 28px;
    block-size: 28px;
    cursor: grab;
  }
  .stn-handle:active {
    cursor: grabbing;
  }
  .stn-handle__knob {
    inline-size: 14px;
    block-size: 14px;
    border-radius: 50%;
    background: rgb(var(--v-theme-map-halo));
    border: 2.5px solid rgb(var(--v-theme-ink));
    box-shadow: 0 1px 4px rgb(0 0 0 / 0.3);
  }
  .stn-handle__angle {
    position: absolute;
    left: calc(100% + 2px);
    top: 50%;
    transform: translateY(-50%);
    padding: 3px 6px;
    border-radius: 6px;
    font: 600 12px/1 var(--font-sans);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    color: rgb(var(--v-theme-ink));
    background: rgba(var(--v-theme-map-halo), 0.94);
    direction: ltr;
    pointer-events: none;
  }
  .stn-handle:focus-visible {
    outline: none;
  }
  .stn-handle:focus-visible .stn-handle__knob {
    box-shadow:
      0 0 0 3px rgb(var(--v-theme-map-halo)),
      0 0 0 5px rgb(var(--v-theme-focus));
  }
  @media (prefers-reduced-motion: reduce) {
    .stn__dot {
      transition: none;
    }
  }
}

/* MapLibre's own controls in Atlas's surfaces: the studio's adjustments of a vendor stylesheet stay in its layer */
@layer vendor {
  .map-frame .maplibregl-ctrl-bottom-left,
  .map-frame .maplibregl-ctrl-bottom-right {
    bottom: var(--map-bottom, 0px);
    transition:
      bottom 160ms ease-out,
      left 160ms ease-out,
      right 160ms ease-out;
  }
  .map-frame .maplibregl-ctrl-bottom-left {
    left: var(--map-left, 0px);
  }
  .map-frame .maplibregl-ctrl-bottom-right {
    right: var(--map-right, 0px);
  }
  .map-frame .maplibregl-ctrl-scale {
    border-color: rgb(var(--v-theme-ink-2));
    font: 11px var(--font-sans);
    font-variant-numeric: tabular-nums;
    color: rgb(var(--v-theme-ink));
    background: rgba(var(--v-theme-surface), 0.9);
  }
  .map-frame .maplibregl-ctrl-attrib {
    font-size: 11px;
    color: rgb(var(--v-theme-ink-2));
    background: rgba(var(--v-theme-surface), 0.9);
  }
  .map-frame .maplibregl-ctrl-attrib a {
    color: inherit;
  }
  [data-theme="dark"] .map-frame .maplibregl-ctrl-attrib-button {
    filter: invert(1);
  }
}
</style>
