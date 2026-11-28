<script setup lang="ts">
import { Building2, Grid3x3, RadioTower, Trash2 } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetBuilding } from '@/api/generated/study-areas/study-areas'
import type { GridMeta } from '@/api/generated/model'
import Qty from '@/components/Qty.vue'
import CellValue from '@/features/studio/CellValue.vue'
import { useStudioData } from '@/features/studio/data'
import { usePlacement } from '@/features/studio/placement'
import { useStudioStore, type CarrierValues, type WorkingStation } from '@/features/studio/store'

const props = defineProps<{ cell: { index: number; row: number; col: number } | null; grid: { meta: GridMeta } | null }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()

const station = computed(() => studio.selection)

// moving by coordinates (the keyboard alternative to dragging): the core snaps the station again
const placement = usePlacement()
const goto = ref({ lat: '', lon: '' })
watch(station, (s) => (goto.value = s ? { lat: s.lat.toFixed(6), lon: s.lon.toFixed(6) } : { lat: '', lon: '' }), { immediate: true })
async function moveTo(): Promise<void> {
  const lat = Number(goto.value.lat)
  const lon = Number(goto.value.lon)
  if (!station.value || !Number.isFinite(lat) || !Number.isFinite(lon)) return
  await placement.move(station.value.station_id, lon, lat)
}
const buildingQuery = useGetBuilding(
  computed(() => d.area.value?.name ?? ''),
  d.variant,
  computed(() => studio.selectedBuilding ?? ''),
  { query: { enabled: computed(() => !!studio.selectedBuilding && !station.value), staleTime: Infinity } },
)
const building = computed(() => buildingQuery.data.value?.properties as Record<string, unknown> | undefined)

const ghz = (hz: number) => (hz / 1e9).toFixed(hz % 1e8 === 0 ? 1 : 2)
const carrierLabel = (id: string) => {
  const c = d.carriers.value.find((x) => x.id === id)
  return c ? `${ghz(c.frequency_hz)} GHz · ${(c.bandwidth_hz / 1e6).toFixed(0)} MHz` : id
}

type Field = 'tx_power_dbm' | 'sectors' | 'azimuth_deg' | 'downtilt_deg'
const fields: { key: Field; label: string; unit: string; min: number; max: number; step: number }[] = [
  { key: 'tx_power_dbm', label: 'power', unit: 'dBm', min: 0, max: 60, step: 1 },
  { key: 'sectors', label: 'sectors', unit: '', min: 1, max: 6, step: 1 },
  { key: 'azimuth_deg', label: 'bearing', unit: '°', min: 0, max: 359.9, step: 5 },
  { key: 'downtilt_deg', label: 'downtilt', unit: '°', min: -10, max: 30, step: 1 },
]

function update(fn: (s: WorkingStation) => void): void {
  const id = station.value?.station_id
  if (!id) return
  studio.edit((draft) => {
    const s = draft.find((x) => x.station_id === id)
    if (s) fn(s)
  })
}

/** an edited value within its field's limits; an empty field changes nothing (never 0) */
function accepted(key: Field, raw: string | number | null): number | null {
  if (raw === null || raw === '') return null
  const v = Number(raw)
  const f = fields.find((x) => x.key === key)!
  if (!Number.isFinite(v)) return null
  return key === 'azimuth_deg' ? v : Math.min(f.max, Math.max(f.min, v))
}

function setValue(key: Field, raw: string | number): void {
  const v = accepted(key, raw)
  if (v === null) return
  update((s) => {
    s.values[key] = key === 'azimuth_deg' ? ((v % 360) + 360) % 360 : v
    if (s.carriers_mode === 'all') for (const c of s.carriers) c[key] = s.values[key]
  })
}

function setCarrier(c: CarrierValues, key: Field | 'enabled', raw: string | number | boolean): void {
  update((s) => {
    const e = s.carriers.find((x) => x.carrier_id === c.carrier_id)
    if (!e) return
    if (key === 'enabled') e.enabled = Boolean(raw)
    else {
      const v = accepted(key, raw as string | number)
      if (v !== null) e[key] = key === 'azimuth_deg' ? ((v % 360) + 360) % 360 : v
    }
  })
}

function setMode(mode: 'all' | 'explicit'): void {
  update((s) => {
    s.carriers_mode = mode
    if (mode === 'all') for (const c of s.carriers) Object.assign(c, s.values, { enabled: true })
  })
}

const cellLayers = computed(() => {
  const specs = d.presentation.data.value?.layers ?? []
  return (d.runCarrier.value?.layers ?? []).map((name) => {
    const spec = specs.find((l) => l.name === name || (name === 'serving_station' && l.name === 'serving_site'))
    return { name, unit: spec?.unit ?? '', scale: spec?.display_scale ?? 1 }
  })
})
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <div class="tw:flex tw:h-[34px] tw:shrink-0 tw:items-center tw:border-b tw:border-line tw:px-3 tw:text-xs tw:font-semibold tw:text-ink-2">
      {{ t('studio.panel.inspector') }}
    </div>

    <!-- station -->
    <div v-if="station" class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-3">
      <div class="tw:mb-3 tw:flex tw:items-center tw:gap-2">
        <RadioTower :size="16" class="tw:text-accent" />
        <h2 class="mono tw:text-sm tw:font-semibold">{{ station.station_id }}</h2>
        <v-chip size="x-small">{{ t(`studio.station.mount.${station.mount === 'rooftop' ? 'rooftop' : 'hypothetical'}`) }}</v-chip>
        <div class="tw:flex-1" />
        <v-btn icon size="x-small" variant="text" color="error" :aria-label="t('studio.station.remove')" :title="`${t('studio.station.remove')} (Delete)`" @click="studio.remove(station.station_id)"><Trash2 :size="14" /></v-btn>
      </div>
      <dl class="kv tw:mb-3 tw:grid tw:grid-cols-[8rem_1fr] tw:gap-y-1.5 tw:text-xs">
        <dt class="tw:text-ink-3">{{ t('studio.station.position') }}</dt>
        <dd><bdi dir="ltr" class="num mono">{{ station.lat.toFixed(5) }}°N {{ station.lon.toFixed(5) }}°E</bdi></dd>
        <dt class="tw:text-ink-3">{{ t('studio.station.height') }}</dt>
        <dd><Qty :value="station.antenna_height_m.toFixed(1)" unit="m" /></dd>
        <dt class="tw:text-ink-3">{{ t('studio.station.building') }}</dt>
        <dd class="tw:truncate"><bdi dir="ltr" class="mono">{{ station.building_id ?? '—' }}</bdi></dd>
        <dt class="tw:text-ink-3">{{ t('studio.station.origin') }}</dt>
        <dd><bdi dir="ltr" class="mono">{{ station.origin || '—' }}</bdi></dd>
      </dl>
      <form class="tw:mb-3 tw:grid tw:grid-cols-[1fr_1fr_auto] tw:items-end tw:gap-2" @submit.prevent="moveTo">
        <v-text-field v-model="goto.lat" :label="t('studio.station.lat')" inputmode="decimal" dir="ltr" />
        <v-text-field v-model="goto.lon" :label="t('studio.station.lon')" inputmode="decimal" dir="ltr" />
        <v-btn type="submit" variant="outlined" :loading="placement.busy.value" height="36">{{ t('studio.station.moveTo') }}</v-btn>
      </form>
      <p v-if="placement.message.value" class="tw:mb-2 tw:text-2xs tw:text-bad" role="alert">{{ placement.message.value }}</p>
      <v-switch :model-value="station.enabled" :label="t('studio.station.enabled')" @update:model-value="(v) => update((s) => (s.enabled = !!v))" />

      <div class="tw:mt-3 tw:mb-1 tw:text-xs tw:text-ink-2">{{ t('studio.station.mode') }}</div>
      <v-btn-toggle :model-value="station.carriers_mode" mandatory class="tw:w-full" @update:model-value="setMode">
        <v-btn value="all" class="tw:flex-1">{{ t('studio.station.allCarriers') }}</v-btn>
        <v-btn value="explicit" class="tw:flex-1">{{ t('studio.station.ownCarriers') }}</v-btn>
      </v-btn-toggle>
      <p class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ station.carriers_mode === 'all' ? t('studio.station.modeAll') : t('studio.station.modeExplicit') }}</p>

      <div v-if="station.carriers_mode === 'all'" class="tw:mt-3 tw:grid tw:grid-cols-2 tw:gap-2">
        <v-text-field
          v-for="f in fields"
          :key="f.key"
          type="number"
          :label="t(`studio.station.${f.label}`)"
          :suffix="f.unit"
          :min="f.min"
          :max="f.max"
          :step="f.step"
          :model-value="station.values[f.key]"
          :disabled="station.values.pattern === 'iso' && f.key !== 'tx_power_dbm'"
          @update:model-value="(v) => setValue(f.key, v)"
        />
      </div>

      <section v-else class="tw:mt-3 tw:grid tw:gap-2">
        <div v-for="c in station.carriers" :key="c.carrier_id" class="tw:rounded-control tw:border tw:border-line tw:p-2">
          <v-switch :model-value="c.enabled" :label="carrierLabel(c.carrier_id)" @update:model-value="(v) => setCarrier(c, 'enabled', !!v)" />
          <div v-if="c.enabled" class="tw:mt-2 tw:grid tw:grid-cols-2 tw:gap-2">
            <v-text-field
              v-for="f in fields"
              :key="f.key"
              type="number"
              :label="t(`studio.station.${f.label}`)"
              :suffix="f.unit"
              :min="f.min"
              :max="f.max"
              :step="f.step"
              :model-value="c[f.key]"
              @update:model-value="(v) => setCarrier(c, f.key, v)"
            />
          </div>
        </div>
      </section>
    </div>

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
    <div v-else-if="studio.inspectAt && d.runId.value && studio.carrier" class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-3">
      <div class="tw:mb-3 tw:flex tw:items-center tw:gap-2">
        <Grid3x3 :size="16" class="tw:text-ink-2" />
        <h2 class="tw:text-sm tw:font-semibold">{{ t('studio.inspect.cell') }}</h2>
        <bdi v-if="props.cell" dir="ltr" class="mono tw:text-2xs tw:text-ink-3">[{{ props.cell.row }}, {{ props.cell.col }}]</bdi>
      </div>
      <p v-if="!props.cell" class="tw:text-xs tw:text-ink-3">{{ t('studio.inspect.outside') }}</p>
      <dl v-else class="tw:grid tw:grid-cols-[1fr_auto] tw:gap-y-1.5 tw:text-xs">
        <template v-for="l in cellLayers" :key="l.name">
          <dt class="tw:text-ink-3">{{ t(`studio.layers.${l.name}`) }}</dt>
          <dd class="tw:text-end"><CellValue :run-id="d.runId.value" :carrier="studio.carrier" :layer="l.name" :index="props.cell.index" :unit="l.unit" :scale="l.scale" /></dd>
        </template>
      </dl>
      <p v-if="props.grid" class="tw:mt-3 tw:text-2xs tw:text-ink-3">
        <Qty :value="props.grid.meta.cell_size_m" unit="m" /> · <bdi dir="ltr" class="mono">{{ carrierLabel(studio.carrier) }}</bdi>
      </p>
    </div>

    <p v-else class="tw:p-4 tw:text-xs tw:text-ink-3">{{ t('studio.inspect.empty') }}</p>
  </div>
</template>
