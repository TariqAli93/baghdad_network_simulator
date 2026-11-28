<script setup lang="ts">
import { Building2, Grid3x3 } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { GridMeta } from '@/api/generated/model'
import { useGetBuilding } from '@/api/generated/study-areas/study-areas'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import BulkEditor from '@/features/studio/BulkEditor.vue'
import CellValue from '@/features/studio/CellValue.vue'
import { useStudioData, type GridSource } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import IssueList from '@/features/studio/IssueList.vue'
import StationEditor from '@/features/studio/StationEditor.vue'
import { useStudioStore } from '@/features/studio/store'

const props = defineProps<{ cell: { index: number; row: number; col: number } | null; grid: { meta: GridMeta } | null; source: GridSource | null; layers: string[]; stale: boolean }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()

const single = computed(() => (studio.selection.length === 1 ? studio.selection[0]! : null))
const buildingQuery = useGetBuilding(
  computed(() => d.area.value?.name ?? ''),
  d.variant,
  computed(() => studio.selectedBuilding ?? ''),
  { query: { enabled: computed(() => !!studio.selectedBuilding && !studio.selection.length), staleTime: Infinity } },
)
const building = computed(() => buildingQuery.data.value?.properties as Record<string, unknown> | undefined)
const carrierLabel = (id: string) => {
  const c = d.carriers.value.find((x) => x.id === id)
  return c ? `${(c.frequency_hz / 1e9).toFixed(c.frequency_hz % 1e8 === 0 ? 1 : 2)} GHz · ${(c.bandwidth_hz / 1e6).toFixed(0)} MHz` : id
}
const cellLayers = computed(() => {
  const specs = d.presentation.data.value?.layers ?? []
  return props.layers.map((name) => {
    const spec = specs.find((l) => l.name === name || (name === 'serving_station' && l.name === 'serving_site'))
    return { name, unit: spec?.unit ?? '', scale: spec?.display_scale ?? 1 }
  })
})
const v = computed(() => design.validation.value)
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <div class="tw:flex tw:h-[34px] tw:shrink-0 tw:items-center tw:border-b tw:border-line tw:px-3 tw:text-xs tw:font-semibold tw:text-ink-2">
      {{ t('studio.panel.inspector') }}
    </div>

    <BulkEditor v-if="studio.selection.length > 1" />
    <StationEditor v-else-if="single" :key="single.station_id" :station="single" />

    <!-- building -->
    <div v-else-if="studio.selectedBuilding && building" class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-3">
      <div class="tw:mb-3 tw:flex tw:items-center tw:gap-2">
        <Building2 :size="16" class="tw:text-ink-2" />
        <h2 class="tw:text-sm tw:font-semibold">{{ t('studio.inspect.building') }}</h2>
      </div>
      <dl class="tw:grid tw:grid-cols-[7rem_1fr] tw:gap-y-1.5 tw:text-xs">
        <dt class="tw:text-ink-3">ID</dt>
        <dd class="tw:break-all"><bdi dir="ltr" class="mono">{{ building.building_id }}</bdi></dd>
        <dt class="tw:text-ink-3">{{ t('studio.station.height') }}</dt>
        <dd><Qty :value="Number(building.height_m).toFixed(1)" unit="m" /></dd>
        <dt class="tw:text-ink-3">{{ t('studio.inspect.category') }}</dt>
        <dd><bdi dir="ltr">{{ buildingQuery.data.value?.display_category }}</bdi></dd>
        <dt class="tw:text-ink-3">{{ t('studio.inspect.heightSource') }}</dt>
        <dd class="tw:break-all"><bdi dir="ltr" class="mono">{{ building.height_source }}</bdi></dd>
        <dt class="tw:text-ink-3">{{ t('studio.inspect.footprint') }}</dt>
        <dd><Qty :value="Number(building.footprint_area_m2).toFixed(0)" unit="m²" /></dd>
        <dt class="tw:text-ink-3">{{ t('studio.inspect.uncertainty') }}</dt>
        <dd><Qty :value="building.height_uncertainty_m == null ? null : Number(building.height_uncertainty_m).toFixed(1)" unit="m" /></dd>
      </dl>
      <p v-if="buildingQuery.data.value?.display_category === 'synthetic'" class="tw:mt-3 tw:rounded-control tw:bg-surface-variant tw:p-2 tw:text-2xs tw:text-ink-2">
        {{ t('studio.inspect.synthetic') }}
      </p>
      <div class="tw:mt-3 tw:text-2xs tw:text-ink-3">{{ t('studio.inspect.method') }}</div>
      <p class="tw:mt-0.5 tw:text-2xs tw:text-ink-2" dir="ltr">{{ building.height_method }}</p>
      <div class="tw:mt-2 tw:text-2xs tw:text-ink-3">{{ t('studio.inspect.reference') }}</div>
      <p class="tw:mt-0.5 tw:text-2xs tw:text-ink-2" dir="ltr">{{ building.height_reference }}</p>
    </div>

    <!-- grid cell -->
    <div v-else-if="studio.inspectAt && props.source && studio.carrier" class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-3">
      <div class="tw:mb-3 tw:flex tw:items-center tw:gap-2">
        <Grid3x3 :size="16" class="tw:text-ink-2" />
        <h2 class="tw:text-sm tw:font-semibold">{{ t('studio.inspect.cell') }}</h2>
        <bdi v-if="props.cell" dir="ltr" class="mono tw:text-2xs tw:text-ink-3">[{{ props.cell.row }}, {{ props.cell.col }}]</bdi>
        <span v-if="props.stale" class="tw:text-2xs tw:text-stale">{{ t('studio.results.stale') }}</span>
      </div>
      <p v-if="!props.cell" class="tw:text-xs tw:text-ink-3">{{ t('studio.inspect.outside') }}</p>
      <dl v-else class="tw:grid tw:grid-cols-[1fr_auto] tw:gap-y-1.5 tw:text-xs" :class="{ 'tw:opacity-60': props.stale }">
        <template v-for="l in cellLayers" :key="l.name">
          <dt class="tw:text-ink-3">{{ t(`studio.layers.${l.name}`) }}</dt>
          <dd class="tw:text-end"><CellValue :source="props.source" :carrier="studio.carrier" :layer="l.name" :index="props.cell.index" :unit="l.unit" :scale="l.scale" /></dd>
        </template>
      </dl>
      <p v-if="props.grid" class="tw:mt-3 tw:text-2xs tw:text-ink-3">
        <Qty :value="props.grid.meta.cell_size_m" unit="m" /> · <bdi dir="ltr" class="mono">{{ carrierLabel(studio.carrier) }}</bdi>
      </p>
    </div>

    <!-- nothing selected: the design's checks and classification -->
    <div v-else class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-3 tw:text-xs" data-testid="design-checks">
      <p class="tw:mb-3 tw:text-ink-3">{{ t('studio.inspect.empty') }}</p>
      <h3 class="tw:mb-1 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.check.title') }}</h3>
      <p v-if="!v" class="tw:text-2xs tw:text-ink-3">{{ t('studio.check.checking') }}</p>
      <template v-else>
        <p class="tw:mb-1 tw:text-2xs" :class="v.errors.length ? 'tw:text-bad' : 'tw:text-ok'">{{ v.errors.length ? t('studio.check.errors', { n: v.errors.length }) : t('studio.check.ok') }} · {{ t('studio.check.warnings', { n: v.warnings.length }) }}</p>
        <IssueList :errors="v.errors" :warnings="v.warnings" />
        <div v-if="v.classification" class="tw:mt-3">
          <div class="tw:mb-1 tw:text-2xs tw:text-ink-3">{{ t('studio.check.preview') }}</div>
          <ClassificationBadge :result="v.classification.result" :label="v.classification.label" />
          <p class="tw:mt-1 tw:text-2xs tw:text-ink-2" dir="ltr">{{ v.classification.label }} · {{ v.classification.placement }}</p>
          <div v-if="v.deviations.length" class="tw:mt-2 tw:text-2xs tw:text-ink-3">{{ t('studio.check.deviations') }}</div>
          <ul class="tw:mt-0.5 tw:grid tw:gap-0.5 tw:text-2xs tw:text-ink-2" dir="ltr">
            <li v-for="dev in v.deviations" :key="dev">{{ dev }}</li>
          </ul>
        </div>
      </template>
    </div>
  </div>
</template>
