<script setup lang="ts">
/**
 * The inspector (end edge): the property sheet of whatever is selected, one object at a time: the station or
 * stations, a carrier, a building, a grid cell, or, with nothing selected, the experiment itself.
 */
import { Building2, Grid3x3, PanelRightClose } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { GridMeta } from '@/api/generated/model'
import { useGetBuilding } from '@/api/generated/study-areas/study-areas'
import CellValue from '@/features/studio/CellValue.vue'
import { useStudioData, type GridSource } from '@/features/studio/data'
import { useStudioStore } from '@/features/studio/store'
import { ghz } from '@/lib/format'

import { useInstrument } from '../context'
import SheetRow from '../ui/SheetRow.vue'
import SheetSection from '../ui/SheetSection.vue'
import Val from '../ui/Val.vue'
import CarrierSheet from './CarrierSheet.vue'
import ExperimentSheet from './ExperimentSheet.vue'
import StationSheet from './StationSheet.vue'

const props = defineProps<{ cell: { index: number; row: number; col: number } | null; grid: { meta: GridMeta } | null; source: GridSource | null; layers: string[]; stale: boolean }>()
const emit = defineEmits<{ fold: []; zoom: [lon: number, lat: number] }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const ia = useInstrument()

const what = computed<'stations' | 'carrier' | 'building' | 'cell' | 'experiment'>(() => {
  if (studio.selection.length) return 'stations'
  if (ia.inspectCarrier.value) return 'carrier'
  if (studio.selectedBuilding && building.value) return 'building'
  if (studio.inspectAt && props.source && studio.carrier) return 'cell'
  return 'experiment'
})
const buildingQuery = useGetBuilding(
  computed(() => d.area.value?.name ?? ''),
  d.variant,
  computed(() => studio.selectedBuilding ?? ''),
  { query: { enabled: computed(() => !!studio.selectedBuilding && !studio.selection.length), staleTime: Infinity } },
)
const building = computed(() => buildingQuery.data.value?.properties as Record<string, unknown> | undefined)
const cellLayers = computed(() => {
  const specs = d.presentation.data.value?.layers ?? []
  return props.layers.map((name) => {
    const spec = specs.find((l) => l.name === name || (name === 'serving_station' && l.name === 'serving_site'))
    return { name, unit: spec?.unit ?? '', scale: spec?.display_scale ?? 1 }
  })
})
const carrierLabel = (id: string) => {
  const c = d.carriers.value.find((x) => x.id === id)
  return c ? `${ghz(c.frequency_hz)} GHz · ${(c.bandwidth_hz / 1e6).toFixed(0)} MHz` : id
}
const kindLabel = computed(() => t(`protoA.inspector.kind.${what.value === 'stations' && studio.selection.length > 1 ? 'stations' : what.value === 'stations' ? 'station' : what.value}`))
</script>

<template>
  <div class="ip" data-testid="inspector">
    <header class="ip__head">
      <h2 class="title">{{ t('studio.panel.inspector') }}</h2>
      <span class="legend ip__kind">{{ kindLabel }}</span>
      <span class="ip__fill" />
      <button type="button" class="ibtn ibtn--sm" :aria-label="t('protoA.pane.fold')" :title="`${t('protoA.pane.fold')} (])`" @click="emit('fold')"><PanelRightClose :size="14" class="flip" /></button>
    </header>
    <div class="ip__scroll">
      <StationSheet v-if="what === 'stations'" :key="studio.selection.length > 1 ? 'many' : studio.primary ?? ''" @zoom="(lon, lat) => emit('zoom', lon, lat)" />
      <CarrierSheet v-else-if="what === 'carrier'" :key="ia.inspectCarrier.value ?? ''" :carrier-id="ia.inspectCarrier.value!" />

      <div v-else-if="what === 'building' && building" data-testid="building-sheet">
        <div class="ip__obj"><Building2 :size="15" /><bdi dir="ltr" class="id">{{ building.building_id }}</bdi></div>
        <SheetSection id="bd-main" :title="t('studio.inspect.building')">
          <SheetRow :label="t('studio.station.height')"><Val :value="Number(building.height_m).toFixed(1)" unit="m" /></SheetRow>
          <SheetRow :label="t('studio.inspect.category')"><span class="tag" :class="{ 'tag--warn': buildingQuery.data.value?.display_category !== 'observed' }">{{ t(`studio.inspect.categories.${buildingQuery.data.value?.display_category ?? 'placeholder'}`) }}</span></SheetRow>
          <SheetRow :label="t('studio.inspect.heightSource')"><bdi dir="ltr" class="id ip__wrap">{{ building.height_source }}</bdi></SheetRow>
          <SheetRow :label="t('studio.inspect.footprint')"><Val :value="Number(building.footprint_area_m2).toFixed(0)" unit="m²" /></SheetRow>
          <SheetRow :label="t('studio.inspect.uncertainty')"><Val :value="building.height_uncertainty_m == null ? null : Number(building.height_uncertainty_m).toFixed(1)" unit="m" /></SheetRow>
        </SheetSection>
        <SheetSection id="bd-prov" :title="t('protoA.inspector.provenance')">
          <p v-if="buildingQuery.data.value?.display_category === 'synthetic'" class="ip__flag">{{ t('studio.inspect.synthetic') }}</p>
          <div class="ip__pad">
            <div class="legend">{{ t('studio.inspect.method') }}</div>
            <p class="ip__text" dir="ltr">{{ building.height_method }}</p>
            <div class="legend">{{ t('studio.inspect.reference') }}</div>
            <p class="ip__text" dir="ltr">{{ building.height_reference }}</p>
          </div>
        </SheetSection>
      </div>

      <div v-else-if="what === 'cell'" data-testid="cell-sheet">
        <div class="ip__obj">
          <Grid3x3 :size="15" />
          <span>{{ t('studio.inspect.cell') }}</span>
          <bdi v-if="cell" dir="ltr" class="id ip__muted">[{{ cell.row }}, {{ cell.col }}]</bdi>
          <span v-if="stale" class="tag tag--warn">{{ t('protoA.caption.stale') }}</span>
        </div>
        <p v-if="!cell" class="caption ip__pad">{{ t('studio.inspect.outside') }}</p>
        <SheetSection v-else id="cell-values" :title="t('protoA.inspector.values')">
          <div :class="{ 'ip__stale': stale }">
            <SheetRow v-for="l in cellLayers" :key="l.name" :label="t(`studio.layers.${l.name}`)">
              <CellValue :source="source!" :carrier="studio.carrier!" :layer="l.name" :index="cell.index" :unit="l.unit" :scale="l.scale" />
            </SheetRow>
          </div>
          <p v-if="grid" class="caption ip__pad"><Val :value="grid.meta.cell_size_m" unit="m" /> · <bdi dir="ltr" class="id">{{ carrierLabel(studio.carrier!) }}</bdi></p>
          <p v-if="stale" class="caption ip__pad">{{ t('studio.result.staleNote') }}</p>
        </SheetSection>
      </div>

      <ExperimentSheet v-else />
    </div>
  </div>
</template>

<style scoped>
.ip {
  display: flex;
  flex-direction: column;
  block-size: 100%;
  min-block-size: 0;
}
.ip__head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
  block-size: 30px;
  padding-inline: 10px 4px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.ip__fill {
  flex: 1;
}
.flip:dir(rtl) {
  transform: scaleX(-1);
}
.ip__scroll {
  flex: 1;
  min-block-size: 0;
  overflow: auto;
}
.ip__obj {
  display: flex;
  align-items: center;
  gap: 8px;
  min-block-size: 36px;
  padding-inline: 10px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
  font-weight: 600;
}
.ip__muted {
  color: rgb(var(--v-theme-ink-3));
  font-weight: 400;
}
.ip__wrap {
  overflow-wrap: anywhere;
  font-size: var(--ia-fs-caption);
}
.ip__pad {
  display: grid;
  gap: 2px;
  padding: 4px 10px;
}
.ip__text {
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-ink-2));
  overflow-wrap: anywhere;
  margin-block-end: 4px;
}
.ip__flag {
  margin: 0 10px 4px;
  padding: 4px 8px;
  border-inline-start: 2px solid rgb(var(--v-theme-warning));
  background: color-mix(in srgb, rgb(var(--v-theme-warning)) 7%, transparent);
  font-size: var(--ia-fs-caption);
}
.ip__stale {
  opacity: 0.6;
}
</style>
