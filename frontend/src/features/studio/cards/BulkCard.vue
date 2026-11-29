<script setup lang="ts">
/**
 * Several selected stations (Shift/Ctrl-click in the list or on the map): a value set here applies to every selected
 * station, on each of its own carriers (store.setStationValue, the workspace's "apply to all"); a field shows
 * "different values" when they differ and changes them only when a value is typed. On/off for all of them, a carrier
 * on or off for all of them (computed by the core in one request: their carriers become their own) and removing them.
 * Each action is one undoable edit.
 */
import { Pin, PinOff, Trash2, X } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import EngField from '@/components/EngField.vue'
import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { setStationValue, useStudioStore, type StationField, type StationRecord } from '@/features/studio/store'
import { ghz } from '@/lib/format'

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
/** the value every selected station uses (its own values, or those of each of its carriers), or null when they differ */
function common(key: StationField): number | null {
  const vals = new Set(studio.selection.flatMap((s: StationRecord) => (s.carriers == null ? [s[key]] : s.carriers.map((c) => c[key]))))
  return vals.size === 1 ? ([...vals][0] as number) : null
}
function apply(key: StationField, v: number | string): void {
  const n = Number(v)
  if (Number.isFinite(n)) studio.editSelected((s) => setStationValue(s, key, key === 'sectors' ? Math.round(n) : n))
}
</script>

<template>
  <article class="bulk" :aria-label="t('studio.bulk.title', { n: studio.selected.length })" data-testid="bulk-editor">
    <header class="bulk__head">
      <h2 class="bulk__title">{{ t('studio.bulk.title', { n: studio.selected.length }) }}</h2>
      <span class="bulk__grow" />
      <button type="button" class="at-icon at-icon--sm" :aria-pressed="pinned" :aria-label="pinned ? t('studio.card.unpin') : t('studio.card.pin')" :title="pinned ? t('studio.card.unpin') : t('studio.card.pin')" data-testid="card-pin" @click="emit('pin', !pinned)"><PinOff v-if="pinned" :size="16" /><Pin v-else :size="16" /></button>
      <button type="button" class="at-icon at-icon--sm" :aria-label="t('studio.bulk.clear')" :title="`${t('studio.bulk.clear')} (Esc)`" data-testid="bulk-clear" @click="studio.select(null)"><X :size="16" /></button>
    </header>
    <div class="bulk__body">
      <p class="bulk__ids"><bdi v-for="id in studio.selected" :key="id" dir="ltr" class="bulk__chip">{{ id }}</bdi></p>
      <p class="at-note">{{ t('studio.bulk.note') }}</p>
      <div class="bulk__grid">
        <EngField
          v-for="f in fields"
          :key="f.key"
          :model-value="common(f.key)"
          :mixed="common(f.key) === null"
          :label="t(`studio.station.${f.label}`)"
          :unit="f.unit"
          :step="f.step"
          :integer="f.key === 'sectors'"
          :testid="`bulk-${f.key}`"
          @commit="(v) => apply(f.key, v)"
        />
      </div>
      <div class="bulk__row">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="bulk-on" @click="studio.editSelected((s) => (s.enabled = true))">{{ t('studio.bulk.on') }}</button>
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="bulk-off" @click="studio.editSelected((s) => (s.enabled = false))">{{ t('studio.bulk.off') }}</button>
      </div>
      <h3 class="at-sec__title">{{ t('studio.bulk.carriers') }}</h3>
      <ul class="bulk__carriers">
        <li v-for="c in studio.selectedCarriers" :key="c.id">
          <span class="bulk__sw" :style="{ background: colors[c.preset] ?? '#888' }" aria-hidden="true" />
          <span class="bulk__cname">{{ c.label ?? c.id }} <bdi dir="ltr" class="bulk__cq">{{ ghz(c.frequency_hz) }} GHz</bdi></span>
          <button type="button" class="at-btn at-btn--quiet at-btn--sm" :aria-label="`${t('studio.bulk.carrierOn')}: ${c.label ?? c.id}`" :data-testid="`bulk-carrier-on-${c.id}`" @click="actions.bulkCarrier([...studio.selected], c.id, true)">{{ t('studio.bulk.carrierOn') }}</button>
          <button type="button" class="at-btn at-btn--quiet at-btn--sm" :aria-label="`${t('studio.bulk.carrierOff')}: ${c.label ?? c.id}`" :data-testid="`bulk-carrier-off-${c.id}`" @click="actions.bulkCarrier([...studio.selected], c.id, false)">{{ t('studio.bulk.carrierOff') }}</button>
        </li>
      </ul>
      <p v-if="!studio.selectedCarriers.length" class="at-note">{{ t('studio.carriers.none') }}</p>
      <p v-if="actions.error.value" class="at-note at-note--bad" role="alert">{{ actions.error.value }}</p>
      <div><button type="button" class="at-btn at-btn--danger at-btn--sm" data-testid="bulk-remove" @click="studio.removeSelected()"><Trash2 :size="15" aria-hidden="true" />{{ t('studio.bulk.remove', { n: studio.selected.length }) }}</button></div>
    </div>
  </article>
</template>

<style scoped>
.bulk {
  display: flex;
  flex-direction: column;
  max-block-size: 100%;
  border-radius: 12px;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--bns-elev-2);
  overflow: hidden;
}
.bulk__head {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
  padding-block: 8px;
  padding-inline: 16px 8px;
}
.bulk__title {
  font-size: 1.0625rem;
  font-weight: 600;
}
.bulk__grow {
  flex: 1;
}
.bulk__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  min-block-size: 0;
  padding: 4px 16px 16px;
  overflow: auto;
  overscroll-behavior: contain;
}
.bulk__ids {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.bulk__chip {
  display: inline-flex;
  align-items: center;
  block-size: 22px;
  padding-inline: 8px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.bulk__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 12px;
}
.bulk__row {
  display: flex;
  gap: 8px;
}
.bulk__carriers {
  display: grid;
  gap: 2px;
}
.bulk__carriers li {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
}
.bulk__sw {
  flex: none;
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
}
.bulk__cname {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.bulk__cq {
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
</style>
