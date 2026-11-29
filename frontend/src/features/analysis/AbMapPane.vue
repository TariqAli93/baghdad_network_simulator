<script setup lang="ts">
/**
 * One map of the A/B comparison: the studio map with a run's recorded grid as an image layer (on the result plate),
 * the run's building footprints for orientation, a header chip naming what is shown, and a legend strip under the map
 * (never over the scale bar). A click inspects one cell (emitted; the parent reads A, B and B − A there and outlines
 * the cell on every map). The parent keeps the maps in step.
 */
import type { Map as MlMap } from 'maplibre-gl'

import type { StudyAreaOut } from '@/api/generated/model'
import StudioMap, { type FeatureCollection } from '@/features/map/StudioMap.vue'

withDefaults(
  defineProps<{
    viewKey: string
    buildings: FeatureCollection | null
    area: StudyAreaOut | null
    raster: { url: string; corners: [number, number][]; opacity: number } | null
    attribution: string
    label: string
    cellOutline?: [number, number][] | null
    testid?: string
  }>(),
  { cellOutline: null, testid: undefined },
)
const emit = defineEmits<{ ready: [map: MlMap]; inspect: [lon: number, lat: number] }>()
</script>

<template>
  <section class="mp" :aria-label="label" :data-testid="testid">
    <div class="mp__map">
      <StudioMap
        :view-key="viewKey"
        :buildings="buildings"
        :receiver-box="area?.receiver_box ?? null"
        :clip-box="area?.clip_box ?? null"
        :raster="raster"
        :cell-outline="cellOutline"
        :insets="{ top: 44, bottom: 0, left: 0, right: 0 }"
        :attribution="attribution"
        @ready="(m) => emit('ready', m)"
        @inspect="(lon, lat) => emit('inspect', lon, lat)"
      />
      <div class="mp__head">
        <div class="mp__chip"><slot name="header" /></div>
      </div>
      <slot />
    </div>
    <!-- one fixed height for every pane: equal map heights keep the synchronised views aligned -->
    <div class="mp__legend">
      <slot name="legend" />
    </div>
  </section>
</template>

<style scoped>
.mp {
  display: flex;
  flex-direction: column;
  min-block-size: 0;
  min-inline-size: 0;
}
.mp__map {
  position: relative;
  flex: 1;
  min-block-size: 0;
}
.mp__head {
  position: absolute;
  z-index: 3;
  inset-block-start: 8px;
  inset-inline: 8px 56px;
  display: flex;
  min-inline-size: 0;
  pointer-events: none;
}
.mp__chip {
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  max-inline-size: 100%;
  min-block-size: 30px;
  padding: 3px 10px 3px 4px;
  border-radius: 999px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
  pointer-events: auto;
}
.mp__legend {
  flex: none;
  block-size: 9.25rem;
  overflow: auto;
  border-block-start: 1px solid rgb(var(--v-theme-border));
  background: rgb(var(--v-theme-surface));
}
</style>
