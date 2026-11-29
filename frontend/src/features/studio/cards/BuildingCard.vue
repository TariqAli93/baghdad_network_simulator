<script setup lang="ts">
/**
 * A building clicked on the map (outlined in ink): its recorded height with the height class, the source, method and
 * reference of that height, its uncertainty and footprint (GET /study-areas/{area}/buildings/{id}: the dataset's
 * provenance record, never re-derived). A synthetic height says that it is a model draw, not a measurement. Pinned to
 * the end edge like the station card.
 */
import { Building2, X } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetBuilding } from '@/api/generated/study-areas/study-areas'
import StateBlock from '@/components/StateBlock.vue'
import { useStudioData } from '@/features/studio/data'
import { useStudioStore } from '@/features/studio/store'

const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const q = useGetBuilding(
  computed(() => d.area.value?.name ?? ''),
  d.variant,
  computed(() => studio.selectedBuilding ?? ''),
  { query: { enabled: computed(() => !!studio.selectedBuilding && !!d.area.value), staleTime: Infinity, retry: false } },
)
const b = computed(() => q.data.value?.properties as Record<string, unknown> | undefined)
const num = (v: unknown, digits: number) => (v === null || v === undefined || !Number.isFinite(Number(v)) ? '—' : Number(v).toFixed(digits))
const category = computed(() => q.data.value?.display_category ?? null)
</script>

<template>
  <article class="bc" :aria-label="t('studio.inspect.building')" data-testid="building-card">
    <header class="bc__head">
      <Building2 :size="17" aria-hidden="true" class="bc__icon" />
      <h2 class="bc__title">{{ t('studio.inspect.building') }}</h2>
      <span class="bc__grow" />
      <button type="button" class="at-icon at-icon--sm" :aria-label="t('common.close')" :title="`${t('common.close')} (Esc)`" data-testid="building-close" @click="emit('close')"><X :size="16" /></button>
    </header>
    <div class="bc__body">
      <StateBlock v-if="q.isPending.value" kind="loading" :title="t('common.loading')" compact />
      <StateBlock v-else-if="q.isError.value" kind="error" :title="t('studio.inspect.buildingFailed')" :text="t('common.offline')" compact />
      <template v-else-if="b">
        <p class="bc__id"><bdi dir="ltr">{{ b.building_id }}</bdi></p>
        <div class="bc__keys">
          <div>
            <p class="bc__k">{{ t('studio.station.height') }}</p>
            <p><bdi dir="ltr" class="bc__big">{{ num(b.height_m, 1) }}<small>m</small></bdi></p>
            <p v-if="category" class="bc__sub">{{ t(`studio.inspect.categories.${category}`, category) }}</p>
          </div>
          <div>
            <p class="bc__k">{{ t('studio.inspect.footprint') }}</p>
            <p><bdi dir="ltr" class="bc__big">{{ num(b.footprint_area_m2, 0) }}<small>m²</small></bdi></p>
          </div>
        </div>
        <p v-if="category === 'synthetic'" class="at-callout">{{ t('studio.inspect.synthetic') }}</p>
        <dl class="at-rows">
          <div><dt>{{ t('studio.inspect.heightSource') }}</dt><dd><bdi dir="ltr">{{ b.height_source ?? '—' }}</bdi></dd></div>
          <div><dt>{{ t('studio.inspect.uncertainty') }}</dt><dd><bdi dir="ltr" class="num">{{ b.height_uncertainty_m == null ? '—' : `${num(b.height_uncertainty_m, 1)} m` }}</bdi></dd></div>
          <div><dt>{{ t('studio.inspect.method') }}</dt><dd><bdi dir="ltr">{{ b.height_method ?? '—' }}</bdi></dd></div>
          <div><dt>{{ t('studio.inspect.reference') }}</dt><dd><bdi dir="ltr">{{ b.height_reference ?? '—' }}</bdi></dd></div>
        </dl>
      </template>
      <StateBlock v-else kind="empty" :title="t('studio.inspect.noBuilding')" compact />
    </div>
  </article>
</template>

<style scoped>
.bc {
  display: flex;
  flex-direction: column;
  max-block-size: 100%;
  border-radius: 12px;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--bns-elev-2);
  overflow: hidden;
}
.bc__head {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
  padding-block: 8px;
  padding-inline: 16px 8px;
}
.bc__icon {
  color: rgb(var(--v-theme-ink-2));
}
.bc__title {
  font-size: 1rem;
  font-weight: 600;
}
.bc__grow {
  flex: 1;
}
.bc__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  min-block-size: 0;
  padding: 4px 16px 16px;
  overflow: auto;
}
.bc__id {
  font-size: 0.875rem;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.bc__keys {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px 16px;
}
.bc__k {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.bc__big {
  font-family: var(--font-display);
  font-size: 1.375rem;
  line-height: 1.15;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.bc__big small {
  margin-inline-start: 3px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.bc__sub {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
</style>
