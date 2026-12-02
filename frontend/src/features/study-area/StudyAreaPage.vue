<script setup lang="ts">
/**
 * Study Area (spec v2.1 §2, screen 2), map-first in Atlas: the map runs edge to edge; the stage sheet at the reading
 * start (AreaPanel: area and variant, data quality and statistics, drawing and the new-area form, data and builds,
 * observations), the building sheet at the end when a building is selected (its height provenance and observation),
 * the legend at the free map's start corner. The map shows the area's buildings with their recorded heights (2D by
 * height source or height, 3D extruded), outlines drawn with the pointer (polygon, rectangle, circle; Terra Draw) or
 * with the keyboard (points placed at the map's centre: issue 12), each measured by the backend, and the new area's
 * enclosing rectangle before it is saved. Undo/redo (Ctrl+Z / Ctrl+Y) covers the drawing and the observation edits.
 */
import {
  Box,
  Building2,
  Circle,
  ClipboardCheck,
  Database,
  Gauge,
  LocateFixed,
  MousePointer2,
  Palette,
  Pentagon,
  RectangleHorizontal,
  Redo2,
  Ruler,
  Trash2,
  Undo2,
  X,
} from "@lucide/vue";
import type { GeoJSONSource, Map as MlMap } from "maplibre-gl";
import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useTheme } from "vuetify";

import { useListTileArchives } from "@/api/generated/tiles/tiles";
import { pickBasemap } from "@/features/map/basemap";
import {
  areaKey,
  namedPlaces,
  placeName,
  type WorldMapStatus,
} from "@/features/map/places";
import { useValidateGeometry } from "@/api/generated/geometry/geometry";
import ExplainedAction from "@/components/ExplainedAction.vue";
import Segmented from "@/components/Segmented.vue";
import Sheet from "@/components/Sheet.vue";
import { clampSize } from "@/components/sheets";
import StateBlock from "@/components/StateBlock.vue";
import { provideCommands } from "@/composables/commands";
import { useScreenActive } from "@/composables/screen";
import { useShortcuts, type Shortcut } from "@/composables/shortcuts";
import StudioMap, { type MapInsets } from "@/features/map/StudioMap.vue";
import AreaLegend from "@/features/study-area/AreaLegend.vue";
import AreaPanel from "@/features/study-area/AreaPanel.vue";
import BuildingInspector from "@/features/study-area/BuildingInspector.vue";
import { attributionFor, useStudyAreaData } from "@/features/study-area/data";
import type { AreaProposal } from "@/features/study-area/api";
import {
  createAreaDraw,
  toDrawn,
  type AreaDraw,
  type DrawColors,
} from "@/features/study-area/draw";
import {
  drawKind,
  geometryBounds,
  validationInput,
  type DrawnFeature,
  type LonLat,
} from "@/features/study-area/geometry";
import { kbdOutline } from "@/features/study-area/keyboardDraw";
import {
  STAGE_SHEET,
  studyAreaViewKey,
  useStudyAreaStore,
  type DrawTool,
} from "@/features/study-area/store";
import { useUiStore } from "@/stores/ui";

const { t } = useI18n();
const ui = useUiStore();
const store = useStudyAreaStore();
const d = useStudyAreaData();
const theme = useTheme();

const HEIGHT_RANGE: [number, number] = [0, 45];
const GAP = 12;
const cursor = ref<{ lon: number; lat: number } | null>(null);
const map = shallowRef<MlMap | null>(null);
let draw: AreaDraw | null = null;
const viewKey = computed(() => studyAreaViewKey(ui.projectId));
const tileCatalog = useListTileArchives({
  query: { staleTime: Infinity, gcTime: Infinity, retry: false },
});
const basemap = computed(() => pickBasemap(tileCatalog.data.value?.archives));
const worldMap = ref(false);
const worldStatus = ref<WorldMapStatus>("off");
const worldRetry = ref(0);
function toggleWorld(): void {
  worldMap.value = !worldMap.value;
  worldStatus.value = worldMap.value ? "loading" : "off";
}
const lastSuggested = ref("");
const lastKey = ref("");
const basemapUnavailable = computed(() => {
  if (worldMap.value || tileCatalog.isPending.value) return false;
  const bounds = basemap.value?.header?.bounds;
  if (!basemap.value) return true;
  const center = ui.mapViews[viewKey.value]?.center ?? [44.4085, 33.328];
  return (
    !!bounds &&
    bounds.length === 4 &&
    (center[0]! < bounds[0]! ||
      center[0]! > bounds[2]! ||
      center[1]! < bounds[1]! ||
      center[1]! > bounds[3]!)
  );
});
store.view3d = (ui.mapViews[viewKey.value]?.pitch ?? 0) > 0;

// ------------------------------------------------------------------ the sheets and the free map
const stage = computed(() => ui.panel("study-area", "left"));
const side = computed(() => ui.panel("study-area", "right"));
const legendOpen = ref(true);
const SIDE_SHEET = { min: 300, max: 560 };
const rtl = computed(() => ui.lang === "ar");
const stageWidth = computed(() =>
  stage.value.collapsed
    ? 0
    : clampSize(stage.value.size, STAGE_SHEET.min, STAGE_SHEET.max) + 2 * GAP,
);
const buildingWidth = computed(() =>
  store.selectedBuilding && !side.value.collapsed
    ? clampSize(side.value.size, SIDE_SHEET.min, SIDE_SHEET.max) + 2 * GAP
    : 0,
);
/** the part of the map the sheets cover (physical sides: the stage sheet is at the reading start) */
const insets = computed<MapInsets>(() => {
  const start = stageWidth.value;
  const end = buildingWidth.value;
  return {
    top: 0,
    bottom: 0,
    left: rtl.value ? end : start,
    right: rtl.value ? start : end,
  };
});
const freeStart = computed(
  () => `${(stage.value.collapsed ? 0 : stageWidth.value - GAP) + GAP}px`,
);
watch(
  () => store.selectedBuilding,
  (id) => {
    if (id) side.value.collapsed = false;
  },
);

// ------------------------------------------------------------------ drawing and measurement
const validate = useValidateGeometry();

async function measure(id: string, feature: DrawnFeature): Promise<void> {
  const input = validationInput(feature);
  const shape = store.upsertShape(id, drawKind(feature), input);
  const rev = ++shape.rev;
  shape.error = null;
  if (!input) {
    shape.result = null;
    shape.error = new Error(t("studyArea.draw.unsupported"));
    return;
  }
  shape.pending = true;
  try {
    const result = await validate.mutateAsync({ data: input });
    if (shape.rev === rev) shape.result = result;
  } catch (e) {
    if (shape.rev === rev) shape.error = e;
  } finally {
    if (shape.rev === rev) shape.pending = false;
  }
}

function colors(): DrawColors {
  const c = theme.current.value.colors as Record<string, string>;
  return {
    accent: c.primary ?? "#1a1e23",
    ink: c.ink ?? "#1a1e23",
    surface: c.surface ?? "#ffffff",
  };
}

function onReady(m: MlMap): void {
  map.value = m;
  // a view saved while in 3D keeps its tilt; the 2D map is shown flat
  if (!store.view3d && m.getPitch() > 0) m.jumpTo({ pitch: 0, bearing: 0 });
  draw = createAreaDraw(m, colors(), {
    finish: (id, feature, drawn) => {
      void measure(id, feature);
      record(drawn ? "draw" : "edit");
      if (!drawn) return;
      store.tab = "draw";
      // leave the drawing mode after Terra Draw has finished its own clean-up, then select the new outline
      setTimeout(() => {
        if (map.value !== m) return; // a different project may have opened meanwhile
        store.tool = "select";
        draw?.setTool("select");
        draw?.select(id);
        store.outlineFinished(id);
      });
    },
    select: (id) => (store.selectedShape = id),
    deselect: () => (store.selectedShape = null),
    deleted: (ids) => {
      store.removeShapes(ids);
      record("delete");
    },
  });
  // outlines of an earlier visit are not restored (they live in Terra Draw, which starts empty)
  store.removeShapes(store.shapes.map((s) => s.id));
  draw.setTool(store.tool);
  shot = [];
  addPreviewLayers(m);
  m.getCanvas().addEventListener("keydown", onCanvasKey);
  m.on("idle", suggestName);
}

// ------------------------------------------------------------------ undo/redo of the drawing (A1)
type Shot = ReturnType<AreaDraw["snapshot"]>;
let shot: Shot = [];
let restoring = false;

/** a finished, edited or deleted outline: one step on the screen's undo stack */
function record(label: string): void {
  if (!draw || restoring) return;
  const before = shot;
  const after = draw.snapshot();
  if (JSON.stringify(before) === JSON.stringify(after)) return;
  shot = after;
  store.history.push({
    label,
    undo: () => restore(before),
    redo: () => restore(after),
  });
}
function restore(features: Shot): void {
  if (!draw) return;
  restoring = true;
  try {
    draw.restore(features);
    shot = draw.snapshot();
  } finally {
    restoring = false;
  }
  const ids = new Set(features.map((f) => String(f.id)));
  store.removeShapes(
    store.shapes.filter((x) => !ids.has(x.id)).map((x) => x.id),
  );
  for (const f of features) void measure(String(f.id), toDrawn(f));
}

// ------------------------------------------------------------------ drawing with the keyboard (issue 12)
const fmt = (p: LonLat) => `${p[1].toFixed(5)}°N ${p[0].toFixed(5)}°E`;
function centre(): LonLat | null {
  const c = map.value?.getCenter();
  return c ? [c.lng, c.lat] : null;
}
/** a point at the map's centre cross; a circle is added at once, a rectangle with its second corner */
function kbdPlace(): void {
  const k = store.kbd;
  const c = centre();
  if (!c) return;
  if (k.kind === "circle") {
    k.points = [c];
    kbdFinish();
    return;
  }
  k.points = [...k.points, c];
  k.note = {
    text: t("studyArea.kbd.placed", { n: k.points.length, at: `⁦${fmt(c)}⁩` }),
    bad: false,
  };
  if (k.kind === "rectangle" && k.points.length >= 2) kbdFinish();
}
/** the placed points as an outline, added to the drawing like one drawn with the pointer and measured */
function kbdFinish(): void {
  const k = store.kbd;
  const out = kbdOutline(k.kind, k.points, k.radius_m ?? Number.NaN);
  if (!out.ok) {
    k.note = { text: t(`studyArea.kbd.${out.reason}`), bad: true };
    if (k.kind !== "polygon")
      k.points = k.kind === "rectangle" ? k.points.slice(0, 1) : [];
    return;
  }
  const added = draw?.add(out.feature);
  if (!added || "reason" in added) {
    k.note = {
      text: t("studyArea.kbd.refused", { reason: added?.reason ?? "" }),
      bad: true,
    };
    return;
  }
  const f = draw?.feature(added.id);
  if (f) void measure(added.id, f);
  record("draw");
  draw?.select(added.id);
  store.outlineFinished(added.id);
  k.points = [];
  k.note = {
    text: t("studyArea.kbd.added", {
      n: store.shapes.find((s) => s.id === added.id)?.n ?? store.shapes.length,
    }),
    bad: false,
  };
}
function onCanvasKey(e: KeyboardEvent): void {
  if (!store.kbd.on || e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.key === "Enter") kbdPlace();
  else if (e.key === "Backspace") {
    store.kbd.points = store.kbd.points.slice(0, -1);
    store.kbd.note = null;
  } else return;
  e.preventDefault();
  e.stopPropagation();
}
watch(
  () => store.kbd.on,
  (on) => {
    if (on) setTool("select");
    else {
      store.kbd.points = [];
      store.kbd.note = null;
    }
  },
);

// ------------------------------------------------------------------ map preview: proposed rectangle, drawn outline, keyboard points
const proposal = shallowRef<AreaProposal | null>(null);
const PREVIEW = "area-preview";
const KBD = "area-kbd";

function previewFeatures() {
  const f: {
    type: "Feature";
    geometry: { type: "Polygon"; coordinates: unknown };
    properties: { kind: string };
  }[] = [];
  const p = proposal.value;
  if (p?.clip_box)
    f.push({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: p.clip_box.coordinates },
      properties: { kind: "clip" },
    });
  if (p?.receiver_box)
    f.push({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: p.receiver_box.coordinates },
      properties: { kind: "rectangle" },
    });
  const outline = d.area.value?.drawn_outline;
  if (outline)
    f.push({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: outline.coordinates },
      properties: { kind: "outline" },
    });
  return { type: "FeatureCollection" as const, features: f };
}
function kbdFeatures() {
  const pts = store.kbd.on ? store.kbd.points : [];
  const f: unknown[] = pts.map((p) => ({
    type: "Feature",
    geometry: { type: "Point", coordinates: p },
    properties: {},
  }));
  if (pts.length > 1)
    f.push({
      type: "Feature",
      geometry: {
        type: "LineString",
        coordinates:
          store.kbd.kind === "polygon" && pts.length > 2
            ? [...pts, pts[0]]
            : pts,
      },
      properties: {},
    });
  return { type: "FeatureCollection" as const, features: f };
}
function addPreviewLayers(m: MlMap): void {
  const add = () => {
    if (m.getSource(PREVIEW)) return;
    const c = colors();
    m.addSource(PREVIEW, { type: "geojson", data: previewFeatures() as never });
    m.addLayer({
      id: `${PREVIEW}-fill`,
      type: "fill",
      source: PREVIEW,
      filter: ["==", ["get", "kind"], "rectangle"],
      paint: { "fill-color": c.ink, "fill-opacity": 0.05 },
    });
    m.addLayer({
      id: `${PREVIEW}-line`,
      type: "line",
      source: PREVIEW,
      paint: {
        "line-color": c.ink,
        "line-width": ["match", ["get", "kind"], "rectangle", 2, 1.2],
        "line-dasharray": [
          "match",
          ["get", "kind"],
          "clip",
          ["literal", [2, 2]],
          ["literal", [1, 0]],
        ],
        "line-opacity": ["match", ["get", "kind"], "clip", 0.6, 0.9],
      },
    });
    m.addSource(KBD, { type: "geojson", data: kbdFeatures() as never });
    m.addLayer({
      id: `${KBD}-line`,
      type: "line",
      source: KBD,
      filter: ["==", ["geometry-type"], "LineString"],
      paint: {
        "line-color": c.ink,
        "line-width": 2,
        "line-dasharray": [2, 1.5],
      },
    });
    m.addLayer({
      id: `${KBD}-pt`,
      type: "circle",
      source: KBD,
      filter: ["==", ["geometry-type"], "Point"],
      paint: {
        "circle-radius": 5,
        "circle-color": c.surface,
        "circle-stroke-color": c.ink,
        "circle-stroke-width": 2,
      },
    });
  };
  if (m.isStyleLoaded()) add();
  else m.once("load", add);
}
function restylePreview(): void {
  const m = map.value;
  if (!m?.getLayer(`${PREVIEW}-line`)) return;
  const c = colors();
  m.setPaintProperty(`${PREVIEW}-fill`, "fill-color", c.ink);
  m.setPaintProperty(`${PREVIEW}-line`, "line-color", c.ink);
  m.setPaintProperty(`${KBD}-line`, "line-color", c.ink);
  m.setPaintProperty(`${KBD}-pt`, "circle-color", c.surface);
  m.setPaintProperty(`${KBD}-pt`, "circle-stroke-color", c.ink);
}
function updatePreview(): void {
  const src = map.value?.getSource(PREVIEW) as GeoJSONSource | undefined;
  src?.setData(previewFeatures() as never);
}
watch([proposal, () => d.area.value?.drawn_outline], updatePreview);
watch(
  () => [store.kbd.on, store.kbd.points, store.kbd.kind] as const,
  () =>
    (map.value?.getSource(KBD) as GeoJSONSource | undefined)?.setData(
      kbdFeatures() as never,
    ),
  { deep: true },
);
function suggestName(): void {
  const p = proposal.value;
  const m = map.value;
  if (!m || !p?.rectangle || store.createFrom !== "outline") return;
  const bounds = geometryBounds(p.receiver_box);
  if (!bounds) return;
  const name = placeName(namedPlaces(m, worldMap.value, ui.lang), bounds);
  if (
    !name ||
    (store.newDisplayName && store.newDisplayName !== lastSuggested.value)
  )
    return;
  if (!store.newName || store.newName === lastKey.value) {
    if (name !== lastSuggested.value || !store.newName) {
      lastKey.value = areaKey(name, crypto.randomUUID().slice(0, 8));
      store.newName = lastKey.value;
    }
  }
  lastSuggested.value = name;
  if (store.newDisplayName !== name) store.newDisplayName = name;
}

function onPreview(p: AreaProposal | null): void {
  proposal.value = p;
  suggestName();
  const r = p?.receiver_box?.coordinates?.[0] as number[][] | undefined;
  if (!r?.length || !map.value || !p?.valid) return;
  const lons = r.map((q) => q[0]!);
  const lats = r.map((q) => q[1]!);
  const bounds = map.value.getBounds();
  // bring the proposed rectangle into view only when it is outside the current view
  if (
    !bounds.contains([Math.min(...lons), Math.min(...lats)]) ||
    !bounds.contains([Math.max(...lons), Math.max(...lats)])
  ) {
    const i = insets.value;
    map.value.fitBounds(
      [
        [Math.min(...lons), Math.min(...lats)],
        [Math.max(...lons), Math.max(...lats)],
      ],
      {
        padding: {
          top: 80,
          bottom: 80,
          left: i.left + 60,
          right: i.right + 60,
        },
        duration: 300,
        maxZoom: 16,
      },
    );
  }
}

watch(
  () => store.tool,
  (tool) => draw?.setTool(tool),
);
watch(
  () => theme.current.value.dark,
  () => {
    draw?.restyle(colors());
    restylePreview();
  },
);
function disposeDraw(): void {
  map.value?.getCanvas().removeEventListener("keydown", onCanvasKey);
  map.value?.off("idle", suggestName);
  draw?.dispose();
  draw = null;
  map.value = null;
  shot = [];
}
watch(
  () => ui.projectId,
  () => {
    disposeDraw();
    proposal.value = null;
    lastSuggested.value = "";
    lastKey.value = "";
    cursor.value = null;
    store.resetDraft();
    store.view3d = (ui.mapViews[viewKey.value]?.pitch ?? 0) > 0;
  },
  { flush: "sync" },
);
onBeforeUnmount(disposeDraw);

function setTool(tool: DrawTool): void {
  store.tool = tool;
}
function removeShape(id: string): void {
  draw?.remove([id]);
  store.removeShapes([id]);
}
function removeSelected(): void {
  if (store.selectedShape) removeShape(store.selectedShape);
}
function clearShapes(): void {
  draw?.clear();
  store.removeShapes(store.shapes.map((s) => s.id));
}
function selectShape(id: string): void {
  store.tool = "select";
  draw?.setTool("select");
  draw?.select(id);
  store.selectedShape = id;
}

// ------------------------------------------------------------------ buildings
function focusBuilding(id: string): void {
  store.selectedBuilding = id;
  const f = d.buildings.data.value?.features.find(
    (x) => x.properties.id === id,
  );
  const b = geometryBounds(
    f?.geometry as { type?: unknown; coordinates?: unknown } | undefined,
  );
  const i = insets.value;
  if (b && map.value)
    map.value.fitBounds(
      [
        [b[0], b[1]],
        [b[2], b[3]],
      ],
      {
        padding: {
          top: 120,
          bottom: 120,
          left: i.left + 120,
          right: i.right + 120,
        },
        maxZoom: 17.5,
        duration: 400,
        pitch: map.value.getPitch(),
      },
    );
}

// ------------------------------------------------------------------ keyboard and palette (while shown)
const shown = useScreenActive();
const tools: { id: DrawTool; key: string; icon: typeof MousePointer2 }[] = [
  { id: "select", key: "V", icon: MousePointer2 },
  { id: "polygon", key: "P", icon: Pentagon },
  { id: "rectangle", key: "R", icon: RectangleHorizontal },
  { id: "circle", key: "C", icon: Circle },
];
const shortcuts: Shortcut[] = [
  ...tools.map((tool) => ({
    keys: tool.key.toLowerCase(),
    run: () => setTool(tool.id),
  })),
  {
    keys: "delete, backspace",
    when: () => !!store.selectedShape,
    run: removeSelected,
  },
  { keys: "escape", run: () => setTool("select") },
  { keys: "ctrl+z", run: () => void store.history.undo() },
  { keys: "ctrl+y, ctrl+shift+z", run: () => void store.history.redo() },
  { keys: "[", run: () => ui.togglePanel("study-area", "left") },
  { keys: "]", run: () => ui.togglePanel("study-area", "right") },
];
const AREA_TABS = [
  { id: "data" as const, icon: Gauge },
  { id: "draw" as const, icon: Pentagon },
  { id: "dataset" as const, icon: Database },
  { id: "observations" as const, icon: ClipboardCheck },
];
const commands = () => [
  ...tools.map((tool) => ({
    id: `area-tool-${tool.id}`,
    label: t(`studyArea.tools.${tool.id}`),
    hint: tool.key,
    icon: tool.icon,
    run: () => setTool(tool.id),
  })),
  {
    id: "area-3d",
    label: t("studyArea.view.toggle"),
    icon: Box,
    run: () => (store.view3d = !store.view3d),
  },
  {
    id: "area-fill",
    label: t("studyArea.fill.toggle"),
    icon: Palette,
    run: () => (store.fill = store.fill === "category" ? "height" : "category"),
  },
  ...AREA_TABS.map((tab) => ({
    id: `area-stage-${tab.id}`,
    label: t(`studyArea.tabs.${tab.id}`),
    icon: tab.icon,
    run: () => ((store.tab = tab.id), (stage.value.collapsed = false)),
  })),
  {
    id: "area-keyboard-draw",
    label: t("studyArea.kbd.title"),
    icon: Pentagon,
    run: () => (
      (store.tab = "draw"),
      (store.kbd.on = true),
      (stage.value.collapsed = false)
    ),
  },
];
useShortcuts(shortcuts);
provideCommands(commands);

const fillOptions = computed(() => [
  {
    value: "category" as const,
    label: t("studyArea.fill.categoryShort"),
    title: t("studyArea.fill.category"),
  },
  {
    value: "height" as const,
    label: t("studyArea.fill.heightShort"),
    title: t("studyArea.fill.height"),
  },
]);
const viewOptions = computed(() => [
  { value: false, label: "2D", title: t("studyArea.view.2d"), ltr: true },
  { value: true, label: "3D", title: t("studyArea.view.3d"), ltr: true },
]);
const hint = computed(() =>
  store.tool === "select" ? null : t(`studyArea.hint.${store.tool}`),
);
const buildingCount = computed(
  () => d.buildings.data.value?.features.length ?? null,
);
/** buildings per display category: the quality report's counts, else the shown footprints' own categories */
const categoryCounts = computed<Record<string, number> | undefined>(() => {
  const q = d.quality.data.value?.display_category_counts;
  if (q) return q;
  const features = d.buildings.data.value?.features;
  if (!features) return undefined;
  const out: Record<string, number> = {};
  for (const f of features)
    out[f.properties.cat] = (out[f.properties.cat] ?? 0) + 1;
  return out;
});
const categoryColors = computed(
  () =>
    (d.presentation.data.value?.height_category_colors as
      | Record<string, string>
      | undefined) ?? {},
);
const noVariant = computed(() => !!d.area.value && !d.variant.value);
const noAreas = computed(
  () => d.areas.isSuccess.value && !d.areas.data.value?.length,
);
</script>

<template>
  <div class="sa" :class="{ 'sa--rtl': rtl }">
    <Teleport v-if="shown" to="#screen-toolbar" defer>
      <div class="sa__tools">
        <Segmented
          v-model="store.fill"
          :options="fillOptions"
          :label="t('studyArea.fill.label')"
          size="sm"
          testid="area-fill"
        />
        <Segmented
          v-model="store.view3d"
          :options="viewOptions"
          :label="t('studyArea.view.toggle')"
          size="sm"
          testid="area-view"
        />
        <button
          type="button"
          class="at-btn at-btn--secondary at-btn--sm"
          :aria-pressed="worldMap"
          data-testid="world-map-toggle"
          @click="toggleWorld"
        >
          {{ t(worldMap ? "studyArea.mapOffline" : "studyArea.mapWorld") }}
        </button>
        <span class="sa__sep" aria-hidden="true" />
        <div
          class="sa__group"
          role="group"
          :aria-label="t('studyArea.tools.label')"
        >
          <button
            v-for="tool in tools"
            :key="tool.id"
            type="button"
            class="at-tool sa__tool"
            :aria-pressed="store.tool === tool.id"
            :aria-label="t(`studyArea.tools.${tool.id}`)"
            :title="`${t(`studyArea.tools.${tool.id}`)} (${tool.key})`"
            :data-testid="`area-tool-${tool.id}`"
            @click="setTool(tool.id)"
          >
            <component :is="tool.icon" :size="16" />
          </button>
        </div>
        <ExplainedAction
          :reason="
            store.selectedShape ? null : t('studyArea.reasons.noSelection')
          "
          ><button
            type="button"
            class="at-icon at-icon--sm"
            :disabled="!store.selectedShape"
            :aria-label="t('studyArea.tools.delete')"
            :title="`${t('studyArea.tools.delete')} (Delete)`"
            @click="removeSelected"
          >
            <Trash2 :size="16" /></button
        ></ExplainedAction>
        <span class="sa__sep" aria-hidden="true" />
        <ExplainedAction
          :reason="
            store.history.canUndo.value
              ? null
              : t('studyArea.reasons.nothingToUndo')
          "
          ><button
            type="button"
            class="at-icon at-icon--sm"
            :disabled="!store.history.canUndo.value"
            :aria-label="t('studyArea.undo')"
            :title="`${t('studyArea.undo')} (Ctrl+Z)`"
            data-testid="toolbar-undo"
            @click="store.history.undo()"
          >
            <Undo2 :size="16" /></button
        ></ExplainedAction>
        <ExplainedAction
          :reason="
            store.history.canRedo.value
              ? null
              : t('studyArea.reasons.nothingToRedo')
          "
          ><button
            type="button"
            class="at-icon at-icon--sm"
            :disabled="!store.history.canRedo.value"
            :aria-label="t('studyArea.redo')"
            :title="`${t('studyArea.redo')} (Ctrl+Y)`"
            data-testid="toolbar-redo"
            @click="store.history.redo()"
          >
            <Redo2 :size="16" /></button
        ></ExplainedAction>
      </div>
    </Teleport>

    <Teleport v-if="shown" to="#status-slot" defer>
      <span v-if="cursor" class="sa__cursor"
        >{{ t("studyArea.cursor") }}
        <bdi dir="ltr" class="num"
          >{{ cursor.lat.toFixed(5) }}°N {{ cursor.lon.toFixed(5) }}°E</bdi
        ></span
      >
      <span v-if="buildingCount !== null">{{
        t("studyArea.status.buildings", {
          n: buildingCount.toLocaleString("en"),
        })
      }}</span>
      <span v-if="store.shapes.length" class="sa__warn">{{
        t("studyArea.status.notSaved")
      }}</span>
    </Teleport>

    <StudioMap
      :key="viewKey"
      :view-key="viewKey"
      :world-map="worldMap"
      :world-retry="worldRetry"
      @world-status="(status: WorldMapStatus) => (worldStatus = status)"
      place-labels
      :buildings="d.featureCollection.value"
      :receiver-box="d.area.value?.receiver_box ?? null"
      :clip-box="d.area.value?.clip_box ?? null"
      :fill="store.fill"
      :category-colors="categoryColors"
      :height-lut="d.presentation.data.value?.colormaps.sequential ?? []"
      :height-range="HEIGHT_RANGE"
      :view3d="store.view3d"
      :selected-building="store.selectedBuilding"
      :tool="store.tool === 'select' ? 'select' : 'draw'"
      :attribution="attributionFor(d.variant.value)"
      :insets="insets"
      @ready="onReady"
      @building="(id) => (store.selectedBuilding = id)"
      @cursor="(p) => (cursor = p)"
    />

    <!-- the stage sheet (reading start), first in the focus order after the toolbar -->
    <div class="sa__stage" :class="{ 'sa__stage--folded': stage.collapsed }">
      <AreaPanel
        :key="viewKey"
        @focus-building="focusBuilding"
        @select-shape="selectShape"
        @remove-shape="removeShape"
        @clear-shapes="clearShapes"
        @preview="onPreview"
        @kbd-place="kbdPlace"
        @kbd-finish="kbdFinish"
      />
    </div>

    <!-- what the map shows right now, at the top of the free map -->
    <div class="sa__status" :style="{ insetInlineStart: freeStart }">
      <div v-if="d.areas.isError.value" class="sa__chip sa__chip--bad">
        <StateBlock
          kind="error"
          :title="t('studyArea.areasError')"
          compact
          plain
        >
          <button
            type="button"
            class="at-btn at-btn--secondary at-btn--sm"
            @click="d.areas.refetch()"
          >
            {{ t("common.retry") }}
          </button>
        </StateBlock>
      </div>
      <div v-else-if="noAreas" class="sa__chip" data-testid="no-areas">
        <StateBlock
          kind="empty"
          :title="t('studyArea.noAreas')"
          :text="t('studyArea.noAreasText')"
          compact
          plain
        >
          <button
            type="button"
            class="at-btn at-btn--secondary at-btn--sm"
            @click="
              store.tab = 'draw';
              setTool('rectangle');
              stage.collapsed = false;
            "
          >
            {{ t("studyArea.create.title") }}
          </button>
        </StateBlock>
      </div>
      <div v-else-if="d.buildings.isLoading.value" class="sa__chip">
        <StateBlock
          kind="loading"
          :title="t('studyArea.loadingBuildings')"
          compact
          plain
        />
      </div>
      <div v-else-if="d.buildings.error.value" class="sa__chip sa__chip--bad">
        <StateBlock
          kind="error"
          :title="t('studyArea.buildingsError')"
          compact
          plain
        >
          <button
            type="button"
            class="at-btn at-btn--secondary at-btn--sm"
            @click="d.buildings.refetch()"
          >
            {{ t("common.retry") }}
          </button>
        </StateBlock>
      </div>
      <div v-else-if="noVariant" class="sa__chip">
        <StateBlock
          kind="empty"
          :title="t('studyArea.noBuildings')"
          :text="t('studyArea.noBuildingsText')"
          compact
          plain
        />
      </div>
      <p v-if="worldMap && worldStatus === 'ready'" class="sa__chip sa__note">
        {{ t("studyArea.worldMapNote") }}
      </p>
      <p
        v-else-if="worldMap && worldStatus !== 'error'"
        class="sa__chip sa__note"
        role="status"
        data-testid="world-map-loading"
      >
        {{
          t(
            worldStatus === "retrying"
              ? "studyArea.worldMapRetrying"
              : "studyArea.worldMapLoading",
          )
        }}
      </p>
      <div v-else-if="worldMap" class="sa__chip" data-testid="world-map-error">
        <StateBlock
          kind="error"
          :title="t('studyArea.worldMapFailed')"
          :text="t('studyArea.worldMapFailedText')"
          compact
          plain
        >
          <button
            type="button"
            class="at-btn at-btn--secondary at-btn--sm"
            @click="worldRetry++"
          >
            {{ t("common.retry") }}
          </button>
          <button
            type="button"
            class="at-btn at-btn--quiet at-btn--sm"
            @click="toggleWorld"
          >
            {{ t("studyArea.mapOffline") }}
          </button>
        </StateBlock>
      </div>
      <p
        v-if="basemapUnavailable"
        class="sa__chip sa__note"
        role="status"
        data-testid="basemap-unavailable"
      >
        {{ t("studyArea.basemapUnavailable") }}
      </p>
      <p
        v-if="d.area.value?.creation?.method === 'drawn'"
        class="sa__chip sa__note"
      >
        {{ t("studyArea.create.outlineOnly") }}
      </p>
      <p v-if="store.view3d" class="sa__chip sa__note">
        <Ruler :size="14" aria-hidden="true" />{{ t("studyArea.view.note") }}
      </p>
      <p v-if="hint" class="sa__hint">{{ hint }}</p>
      <p v-else-if="store.kbd.on" class="sa__hint">
        {{ t("studyArea.kbd.mapHint") }}
      </p>
      <p
        v-else-if="!store.selectedBuilding && buildingCount"
        class="sa__chip sa__note"
      >
        <Building2 :size="14" aria-hidden="true" />{{
          t("studyArea.inspector.empty")
        }}
      </p>
    </div>

    <!-- the building sheet (reading end) -->
    <div
      v-if="store.selectedBuilding"
      class="sa__side"
      :class="{ 'sa__side--folded': side.collapsed }"
    >
      <Sheet
        :title="t('studyArea.inspector.building')"
        :icon="Building2"
        :meta="store.selectedBuilding"
        resize="inline-start"
        :size="side.size"
        :collapsed="side.collapsed"
        :min="SIDE_SHEET.min"
        :max="SIDE_SHEET.max"
        testid="building-sheet"
        @update:size="(v) => (side.size = v)"
        @update:collapsed="(v) => (side.collapsed = v)"
      >
        <template #meta
          ><bdi dir="ltr" class="sa__id">{{
            store.selectedBuilding
          }}</bdi></template
        >
        <template #actions>
          <button
            type="button"
            class="at-icon at-icon--sm"
            :aria-label="t('studyArea.showOnMap')"
            :title="t('studyArea.showOnMap')"
            @click="focusBuilding(store.selectedBuilding)"
          >
            <LocateFixed :size="16" />
          </button>
          <button
            type="button"
            class="at-icon at-icon--sm"
            :aria-label="t('studyArea.inspector.close')"
            :title="t('studyArea.inspector.close')"
            data-testid="building-close"
            @click="store.selectedBuilding = null"
          >
            <X :size="16" />
          </button>
        </template>
        <BuildingInspector />
      </Sheet>
    </div>

    <div class="sa__legend" :style="{ insetInlineStart: freeStart }">
      <AreaLegend
        v-model:open="legendOpen"
        :fill="store.fill"
        :category-colors="categoryColors"
        :counts="categoryCounts"
        :lut="d.presentation.data.value?.colormaps.sequential ?? []"
        :range="HEIGHT_RANGE"
      />
    </div>
  </div>
</template>

<style scoped>
.sa {
  position: relative;
  block-size: 100%;
  min-block-size: 0;
  overflow: hidden;
  background: rgb(var(--v-theme-map-background));
}

.sa__tools {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
  overflow-x: auto;
  scrollbar-width: thin;
}

.sa__sep {
  inline-size: 1px;
  block-size: 20px;
  flex: none;
  margin-inline: 2px;
  background: rgb(var(--v-theme-border-strong));
}

.sa__group {
  display: inline-flex;
  flex: none;
  gap: 2px;
}

.sa__tool {
  inline-size: 32px;
  justify-content: center;
  padding-inline: 0;
}

.sa__cursor {
  white-space: nowrap;
}

.sa__warn {
  color: rgb(var(--v-theme-warning));
}

/* sheets are anchored 12 px off the map's edges */
.sa__stage {
  position: absolute;
  z-index: 3;
  inset-block: 12px;
  inset-inline-start: 12px;
  display: grid;
  grid-template-rows: minmax(0, 1fr);
}

.sa__stage--folded {
  inset-block-end: auto;
  grid-template-rows: auto;
}

.sa__side {
  position: absolute;
  z-index: 3;
  inset-block: 12px;
  inset-inline-end: 12px;
  display: grid;
  grid-template-rows: minmax(0, 1fr);
  justify-items: end;
}

.sa__side--folded {
  inset-block-start: auto;
  grid-template-rows: auto;
}

.sa__id {
  overflow: hidden;
  text-overflow: ellipsis;
}

.sa__status {
  position: absolute;
  z-index: 2;
  inset-block-start: 12px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  max-inline-size: min(420px, 45%);
  pointer-events: none;
}

.sa__status > * {
  pointer-events: auto;
}

.sa__chip {
  padding: 4px 12px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}

.sa__chip--bad {
  box-shadow:
    var(--bns-elev-1),
    inset 0 0 0 1px rgba(var(--v-theme-error), 0.4);
}

.sa__note {
  display: flex;
  align-items: center;
  gap: 6px;
  padding-block: 7px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}

.sa__hint {
  padding: 6px 12px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
  box-shadow: var(--bns-elev-1);
}

.sa__legend {
  position: absolute;
  z-index: 2;
  inset-block-end: 12px;
}
</style>
