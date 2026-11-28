<script setup lang="ts">
/**
 * Bulk edit of the selected stations (Shift/Ctrl-click in the list or on the map): power, sectors, bearing,
 * downtilt, on/off and per-carrier on/off. Each action is one undoable edit of every selected station (a station
 * with its own carriers gets the value on each of them, as the workspace's "apply to all"). A carrier switched on or
 * off is computed by the core (bns.app.design_actions.edit_station_carrier: the station's carriers become its own).
 */
import { Trash2 } from '@lucide/vue'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { setStationValue, useStudioStore, type StationField, type StationRecord } from '@/features/studio/store'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const actions = useDesignActions()
const fields: { key: StationField; label: string; unit: string; step: number }[] = [
  { key: 'tx_power_dbm', label: 'power', unit: 'dBm', step: 1 },
  { key: 'sectors', label: 'sectors', unit: '', step: 1 },
  { key: 'azimuth_deg', label: 'bearing', unit: '°', step: 5 },
  { key: 'downtilt_deg', label: 'downtilt', unit: '°', step: 1 },
]
const typed = ref<Record<string, string>>({})

/** the value every selected station uses (its own values, or those of each of its carriers), or null when they differ */
function common(key: StationField): number | null {
  const vals = new Set(studio.selection.flatMap((s: StationRecord) => (s.carriers == null ? [s[key]] : s.carriers.map((c) => c[key]))))
  return vals.size === 1 ? ([...vals][0] as number) : null
}

function apply(key: StationField): void {
  const raw = typed.value[key]
  const v = raw === undefined || raw === '' ? Number.NaN : Number(raw)
  if (!Number.isFinite(v)) return
  studio.editSelected((s) => setStationValue(s, key, key === 'sectors' ? Math.round(v) : v))
  typed.value = { ...typed.value, [key]: '' }
}

const ghz = (hz: number) => (hz / 1e9).toFixed(hz % 1e8 === 0 ? 1 : 2)
</script>

<template>
  <div class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-3" data-testid="bulk-editor">
    <div class="tw:mb-2 tw:flex tw:items-center tw:gap-2">
      <h2 class="tw:text-sm tw:font-semibold">{{ t('studio.bulk.title', { n: studio.selected.length }) }}</h2>
      <div class="tw:flex-1" />
      <v-btn size="x-small" variant="text" @click="studio.select(null)">{{ t('studio.bulk.clear') }}</v-btn>
    </div>
    <p class="tw:mb-2 tw:text-2xs tw:text-ink-3">{{ t('studio.bulk.note') }} <bdi dir="ltr" class="mono">{{ studio.selected.join(', ') }}</bdi></p>
    <form v-for="f in fields" :key="f.key" class="tw:mb-1.5 tw:grid tw:grid-cols-[1fr_auto] tw:items-end tw:gap-2" @submit.prevent="apply(f.key)">
      <v-text-field
        v-model="typed[f.key]"
        type="number"
        :label="t(`studio.station.${f.label}`)"
        :suffix="f.unit"
        :step="f.step"
        :placeholder="common(f.key) === null ? t('studio.bulk.mixed') : String(common(f.key))"
        persistent-placeholder
        dir="ltr"
        :data-testid="`bulk-${f.key}`"
      />
      <v-btn type="submit" size="small" variant="outlined" height="36" :data-testid="`bulk-set-${f.key}`">{{ t('studio.bulk.set') }}</v-btn>
    </form>
    <div class="tw:my-2 tw:flex tw:gap-2">
      <v-btn size="small" variant="outlined" data-testid="bulk-on" @click="studio.editSelected((s) => (s.enabled = true))">{{ t('studio.bulk.on') }}</v-btn>
      <v-btn size="small" variant="outlined" data-testid="bulk-off" @click="studio.editSelected((s) => (s.enabled = false))">{{ t('studio.bulk.off') }}</v-btn>
    </div>
    <div class="tw:mt-3 tw:mb-1 tw:text-xs tw:text-ink-2">{{ t('studio.bulk.carriers') }}</div>
    <ul class="tw:grid tw:gap-1">
      <li v-for="c in studio.selectedCarriers" :key="c.id" class="tw:flex tw:items-center tw:gap-2 tw:text-xs">
        <span class="tw:flex-1 tw:truncate"><bdi dir="ltr" class="num">{{ ghz(c.frequency_hz) }} GHz</bdi> · {{ c.label ?? c.id }}</span>
        <v-btn size="x-small" variant="outlined" @click="actions.bulkCarrier([...studio.selected], c.id, true)">{{ t('studio.bulk.carrierOn') }}</v-btn>
        <v-btn size="x-small" variant="outlined" :data-testid="`bulk-carrier-off-${c.id}`" @click="actions.bulkCarrier([...studio.selected], c.id, false)">{{ t('studio.bulk.carrierOff') }}</v-btn>
      </li>
    </ul>
    <v-btn class="tw:mt-4" size="small" color="error" variant="text" :prepend-icon="Trash2" @click="studio.removeSelected()">{{ t('studio.bulk.remove', { n: studio.selected.length }) }}</v-btn>
    <p v-if="!d.carriers.value.length" class="tw:text-2xs tw:text-ink-3">{{ t('studio.carriers.none') }}</p>
  </div>
</template>
