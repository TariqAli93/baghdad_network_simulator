<script setup lang="ts">
/**
 * One map of the A/B comparison: the studio map with a run's recorded grid as an image layer, the run's building
 * footprints for orientation, a header naming what is shown and a legend strip under the map (never over the
 * scale bar). The parent keeps the maps in step.
 */
import type { Map as MlMap } from 'maplibre-gl'

import type { StudyAreaOut } from '@/api/generated/model'
import StudioMap, { type FeatureCollection } from '@/features/map/StudioMap.vue'

defineProps<{
  viewKey: string
  buildings: FeatureCollection | null
  area: StudyAreaOut | null
  raster: { url: string; corners: [number, number][]; opacity: number } | null
  attribution: string
  label: string
}>()
const emit = defineEmits<{ ready: [map: MlMap] }>()
</script>

<template>
  <section class="tw:flex tw:min-h-0 tw:min-w-0 tw:flex-col" :aria-label="label">
    <div class="tw:relative tw:min-h-0 tw:flex-1">
      <StudioMap
        :view-key="viewKey"
        :buildings="buildings"
        :receiver-box="area?.receiver_box ?? null"
        :clip-box="area?.clip_box ?? null"
        :raster="raster"
        :attribution="attribution"
        @ready="(m) => emit('ready', m)"
      />
      <div class="tw:pointer-events-none tw:absolute tw:start-2 tw:end-12 tw:top-2 tw:flex tw:min-w-0">
        <div class="tw:pointer-events-auto tw:flex tw:min-w-0 tw:max-w-full tw:items-center tw:gap-2 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs">
          <slot name="header" />
        </div>
      </div>
      <slot />
    </div>
    <!-- one fixed height for every pane: equal map heights keep the synchronised views aligned -->
    <div class="tw:h-[7.5rem] tw:shrink-0 tw:overflow-hidden tw:border-t tw:border-line tw:bg-surface">
      <slot name="legend" />
    </div>
  </section>
</template>
