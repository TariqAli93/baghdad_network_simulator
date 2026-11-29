<script setup lang="ts">
/**
 * The card for several selected stations (multi-selection): a value set here applies to every selected station, on
 * each of its own carriers (the production bulk editor's rule, store.setStationValue); a field shows "different
 * values" when they differ. Switching a carrier on or off for all of them is computed by the core in one request.
 */
import { Pin, PinOff, Trash2, X } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { setStationValue, useStudioStore, type StationField, type StationRecord } from '@/features/studio/store'
import { ghz } from '@/lib/format'

import EngField from '../ui/EngField.vue'

defineProps<{ pinned: boolean }>()
const emit = defineEmits<{ pin: [on: boolean] }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const actions = useDesignActions()
const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)

const fields: { key: StationField; label: string; unit: string; step: number }[] = [
  { key: 'tx_power_dbm', label: 'power', unit: 'dBm', step: 1 },
  { key: 'sectors', label: 'sectors', unit: '', step: 1 },
  { key: 'azimuth_deg', label: 'bearing', unit: '°', step: 5 },
  { key: 'downtilt_deg', label: 'downtilt', unit: '°', step: 1 },
]
function common(key: StationField): number | null {
  const vals = new Set(studio.selection.flatMap((s: StationRecord) => (s.carriers == null ? [s[key]] : s.carriers.map((c) => c[key]))))
  return vals.size === 1 ? ([...vals][0] as number) : null
}
function apply(key: StationField, v: number | string): void {
  const n = Number(v)
  studio.editSelected((s) => setStationValue(s, key, key === 'sectors' ? Math.round(n) : n))
}
</script>

<template>
  <article class="bulk" :aria-label="t('studio.bulk.title', { n: studio.selected.length })" data-testid="b-bulk-card">
    <header class="bulk__head">
      <h2 class="bulk__title">{{ t('studio.bulk.title', { n: studio.selected.length }) }}</h2>
      <span class="tw:flex-1" />
      <button type="button" class="b-icon" :aria-pressed="pinned" :aria-label="pinned ? t('protoB.card.unpin') : t('protoB.card.pin')" @click="emit('pin', !pinned)"><PinOff v-if="pinned" :size="16" /><Pin v-else :size="16" /></button>
      <button type="button" class="b-icon" :aria-label="t('studio.bulk.clear')" :title="t('studio.bulk.clear')" @click="studio.select(null)"><X :size="16" /></button>
    </header>
    <div class="bulk__body">
      <p class="bulk__ids"><bdi v-for="id in studio.selected" :key="id" dir="ltr" class="b-chip">{{ id }}</bdi></p>
      <p class="b-note">{{ t('studio.bulk.note') }}</p>
      <div class="b-grid2">
        <EngField v-for="f in fields" :key="f.key" :model-value="common(f.key)" :mixed="common(f.key) === null" :label="t(`studio.station.${f.label}`)" :unit="f.unit" :step="f.step" :integer="f.key === 'sectors'" :testid="`b-bulk-${f.key}`" @commit="(v) => apply(f.key, v)" />
      </div>
      <div class="bulk__row">
        <button type="button" class="b-btn b-btn--secondary" @click="studio.editSelected((s) => (s.enabled = true))">{{ t('studio.bulk.on') }}</button>
        <button type="button" class="b-btn b-btn--secondary" @click="studio.editSelected((s) => (s.enabled = false))">{{ t('studio.bulk.off') }}</button>
      </div>
      <h3 class="b-sec__title">{{ t('studio.bulk.carriers') }}</h3>
      <ul class="bulk__carriers">
        <li v-for="c in studio.selectedCarriers" :key="c.id">
          <span class="bulk__sw" :style="{ background: colors[c.preset] ?? '#888' }" aria-hidden="true" />
          <span class="bulk__cname">{{ c.label ?? c.id }} <bdi dir="ltr" class="b-num tw:text-ink-3">{{ ghz(c.frequency_hz) }} GHz</bdi></span>
          <button type="button" class="b-btn b-btn--quiet b-btn--sm" @click="actions.bulkCarrier([...studio.selected], c.id, true)">{{ t('studio.bulk.carrierOn') }}</button>
          <button type="button" class="b-btn b-btn--quiet b-btn--sm" @click="actions.bulkCarrier([...studio.selected], c.id, false)">{{ t('studio.bulk.carrierOff') }}</button>
        </li>
      </ul>
      <button type="button" class="b-btn b-btn--danger" @click="studio.removeSelected()"><Trash2 :size="15" />{{ t('studio.bulk.remove', { n: studio.selected.length }) }}</button>
    </div>
  </article>
</template>

<style scoped>
.bulk {
  display: flex;
  flex-direction: column;
  max-block-size: 100%;
  block-size: 100%;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--b-elev-2);
  overflow: hidden;
}
.bulk__head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-block: 8px;
  padding-inline: 16px 8px;
}
.bulk__title {
  font-size: 17px;
  font-weight: 600;
}
.bulk__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  padding: 4px 16px 16px;
  overflow: auto;
  overscroll-behavior: contain;
}
.bulk__ids {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.bulk__row {
  display: flex;
  gap: 8px;
}
.bulk__carriers {
  display: grid;
  gap: 4px;
}
.bulk__carriers li {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
}
.bulk__sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
  flex: none;
}
.bulk__cname {
  flex: 1;
  min-inline-size: 0;
}
</style>
