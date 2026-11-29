<script setup lang="ts">
/**
 * One station of the working copy: position (moved by the core's placement), antenna height, its values on every
 * selected carrier or its own carriers (each with its own power and antenna), on/off, and the backend's checks of
 * this station. Every change is an undoable edit; the backend validates it as it is typed.
 */
import { RadioTower, Spline, Trash2 } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import Qty from '@/components/Qty.vue'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { useDesignActions } from '@/features/studio/actions'
import IssueList from '@/features/studio/IssueList.vue'
import { usePlacement } from '@/features/studio/placement'
import { onCarrier, useStudioStore, type StationCarrierRecord, type StationField, type StationRecord } from '@/features/studio/store'
import { ghz } from '@/lib/format'

const props = defineProps<{ station: StationRecord }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const placement = usePlacement()
const actions = useDesignActions()

const s = computed(() => props.station)
const pos = computed(() => studio.position(s.value))
const derived = computed(() => design.validation.value?.stations.find((x) => x.station_id === s.value.station_id) ?? null)
const issues = computed(() => ({
  errors: design.errors.value.filter((e) => e.station === s.value.station_id),
  warnings: design.warnings.value.filter((e) => e.station === s.value.station_id),
}))
const goto = ref({ lat: '', lon: '' })
watch(pos, (p) => (goto.value = p ? { lat: p[1].toFixed(6), lon: p[0].toFixed(6) } : { lat: '', lon: '' }), { immediate: true })

const fields: { key: StationField; label: string; unit: string; step: number }[] = [
  { key: 'tx_power_dbm', label: 'power', unit: 'dBm', step: 1 },
  { key: 'sectors', label: 'sectors', unit: '', step: 1 },
  { key: 'azimuth_deg', label: 'bearing', unit: '°', step: 5 },
  { key: 'downtilt_deg', label: 'downtilt', unit: '°', step: 1 },
]
/** the carriers this station is shown on: the selected carriers and any of its own (the workspace's inspector) */
const listed = computed(() => [...new Set([...studio.selectedCarriers.map((c) => c.id), ...(s.value.carriers ?? []).map((c) => c.carrier_id)])])
const selectedIds = computed(() => studio.selectedCarriers.map((c) => c.id))
const carrierText = (id: string) => {
  const c = d.carriers.value.find((x) => x.id === id)
  return c ? `${ghz(c.frequency_hz)} GHz · ${(c.bandwidth_hz / 1e6).toFixed(0)} MHz` : id
}

function num(raw: unknown): number | null {
  if (raw === null || raw === '' || raw === undefined) return null
  const v = Number(raw)
  return Number.isFinite(v) ? v : null
}

function update(fn: (x: StationRecord) => void): void {
  const id = s.value.station_id
  studio.edit((draft) => {
    const x = draft.stations.find((y) => y.station_id === id)
    if (x) fn(x)
  })
}

function setValue(key: StationField, raw: unknown): void {
  const v = num(raw)
  if (v !== null) update((x) => (x[key] = key === 'azimuth_deg' ? ((v % 360) + 360) % 360 : key === 'sectors' ? Math.round(v) : v))
}

function setPattern(p: string): void {
  update((x) => {
    x.pattern = p
    if (p === 'iso') x.sectors = 1
  })
}

/**
 * The mast of a rooftop station (the core puts the antenna on roof + mast: bns.app.design_actions.on_mast); the
 * antenna height above ground of a hypothetical station, as given.
 */
function setHeight(raw: unknown): void {
  const v = num(raw)
  if (v === null) return
  if (s.value.mount === 'rooftop' && s.value.roof_height_m !== null) void actions.stationCarrier(s.value.station_id, 'mast', undefined, undefined, v)
  else update((x) => (x.antenna_height_m = v))
}

/**
 * One value of one of the station's carriers, computed by the core (bns.app.design_actions.edit_station_carrier: its
 * carriers become its own as listed here, a missing one is added switched off; a bearing modulo 360°, one sector for
 * an isotropic antenna). A field that is empty or not a number changes nothing; the backend checks the range.
 */
function setCarrierValue(cid: string, key: StationField | 'pattern' | 'enabled', raw: unknown): void {
  if (key === 'pattern') return void actions.stationCarrier(s.value.station_id, 'set', cid, 'pattern', String(raw))
  if (key === 'enabled') return void actions.stationCarrier(s.value.station_id, 'set', cid, 'enabled', !!raw)
  const v = num(raw)
  if (v === null || (key === 'sectors' && !Number.isInteger(v))) return
  void actions.stationCarrier(s.value.station_id, 'set', cid, key, v)
}

/** its own carriers as it transmits now, or one set of values again (those of its first carrier that is on) */
function setMode(mode: string): void {
  if (mode === 'explicit' && s.value.carriers == null) void actions.stationCarrier(s.value.station_id, 'own')
  if (mode === 'all' && s.value.carriers != null) void actions.stationCarrier(s.value.station_id, 'one_set')
}

/** traced k/n of this station on the shown carrier (its own sector jobs found in the path-gain cache) */
const traced = computed(() => {
  const c = design.traces.value?.carriers.find((x) => x.carrier_id === studio.carrier)
  return c?.per_station?.find((p) => p.station_id === s.value.station_id) ?? null
})

function entry(cid: string): StationCarrierRecord {
  const own = s.value.carriers?.find((c) => c.carrier_id === cid)
  if (own) return own
  const v = onCarrier(s.value, cid)
  return { carrier_id: cid, enabled: s.value.carriers == null && v !== null && selectedIds.value.includes(cid), ...(v ?? { tx_power_dbm: s.value.tx_power_dbm, pattern: s.value.pattern, sectors: s.value.sectors, azimuth_deg: s.value.azimuth_deg, downtilt_deg: s.value.downtilt_deg }) }
}

async function moveTo(): Promise<void> {
  const lat = Number(goto.value.lat)
  const lon = Number(goto.value.lon)
  if (Number.isFinite(lat) && Number.isFinite(lon)) await placement.move(s.value.station_id, lon, lat)
}
</script>

<template>
  <div class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-3" data-testid="station-editor">
    <div class="tw:mb-3 tw:flex tw:items-center tw:gap-2">
      <RadioTower :size="16" class="tw:text-accent" />
      <h2 class="mono tw:text-sm tw:font-semibold">{{ s.station_id }}</h2>
      <v-chip size="x-small">{{ t(`studio.station.mount.${s.mount === 'rooftop' ? 'rooftop' : 'hypothetical'}`) }}</v-chip>
      <div class="tw:flex-1" />
      <v-btn icon size="x-small" variant="text" color="error" :aria-label="t('studio.station.remove')" :title="`${t('studio.station.remove')} (Delete)`" @click="studio.remove(s.station_id)"><Trash2 :size="14" /></v-btn>
    </div>
    <dl class="tw:mb-3 tw:grid tw:grid-cols-[8rem_1fr] tw:gap-y-1.5 tw:text-xs">
      <dt class="tw:text-ink-3">{{ t('studio.station.position') }}</dt>
      <dd><bdi v-if="pos" dir="ltr" class="num mono">{{ pos[1].toFixed(5) }}°N {{ pos[0].toFixed(5) }}°E</bdi><span v-else>—</span></dd>
      <dt class="tw:text-ink-3">{{ t('studio.station.height') }}</dt>
      <dd><Qty :value="s.antenna_height_m.toFixed(1)" unit="m" /></dd>
      <template v-if="s.mount === 'rooftop'">
        <dt class="tw:text-ink-3">{{ t('studio.station.building') }}</dt>
        <dd class="tw:truncate"><bdi dir="ltr" class="mono">{{ s.building_id ?? '—' }}</bdi> · <Qty :value="s.roof_height_m?.toFixed(1) ?? null" unit="m" /> <span class="tw:text-ink-3" data-testid="station-height-category">{{ derived?.height_display ? t(`studio.inspect.categories.${derived.height_display}`) : '' }}</span></dd>
      </template>
      <dt class="tw:text-ink-3">{{ t('studio.station.origin') }}</dt>
      <dd><bdi dir="ltr" class="mono">{{ s.origin || '—' }}</bdi></dd>
      <template v-if="derived?.nearest_station_m != null">
        <dt class="tw:text-ink-3">{{ t('studio.station.nearestLabel') }}</dt>
        <dd><Qty :value="derived.nearest_station_m.toFixed(0)" unit="m" /></dd>
      </template>
    </dl>
    <p v-if="traced && studio.carrier" class="tw:mb-2 tw:text-2xs tw:text-ink-2" data-testid="station-traced" :data-cached="traced.cached" :data-jobs="traced.jobs">
      {{ traced.jobs ? t('studio.station.traced', { have: traced.cached, n: traced.jobs }) : t('studio.station.notOnCarrier') }}
    </p>
    <p v-if="actions.error.value" class="tw:mb-2 tw:text-2xs tw:text-bad" role="alert">{{ actions.error.value }}</p>
    <IssueList v-bind="issues" class="tw:mb-3" />
    <v-btn
      variant="outlined"
      size="small"
      class="tw:mb-3"
      :prepend-icon="Spline"
      data-testid="station-profile"
      @click="studio.profile = { stationId: s.station_id, point: null }"
    >
      {{ t('studio.profile.open') }}
    </v-btn>
    <p v-if="studio.profile?.stationId === s.station_id && !studio.profile.point" class="tw:mb-2 tw:text-2xs tw:text-accent" role="status" data-testid="station-profile-picking">{{ t('studio.profile.pick') }}</p>
    <form class="tw:mb-3 tw:grid tw:grid-cols-[1fr_1fr_auto] tw:items-end tw:gap-2" @submit.prevent="moveTo">
      <v-text-field v-model="goto.lat" :label="t('studio.station.lat')" inputmode="decimal" dir="ltr" />
      <v-text-field v-model="goto.lon" :label="t('studio.station.lon')" inputmode="decimal" dir="ltr" />
      <v-btn type="submit" variant="outlined" :loading="placement.busy.value" height="36">{{ t('studio.station.moveTo') }}</v-btn>
    </form>
    <p v-if="placement.message.value" class="tw:mb-2 tw:text-2xs tw:text-bad" role="alert">{{ placement.message.value }}</p>
    <v-switch :model-value="s.enabled" :label="t('studio.station.enabled')" data-testid="station-enabled" @update:model-value="(v) => update((x) => (x.enabled = !!v))" />
    <v-text-field
      type="number"
      :label="s.mount === 'rooftop' ? t('studio.station.mast') : t('studio.station.hypHeight')"
      suffix="m"
      :step="0.5"
      :model-value="s.mount === 'rooftop' && s.roof_height_m !== null ? Number((s.antenna_height_m - s.roof_height_m).toFixed(3)) : s.antenna_height_m"
      dir="ltr"
      @update:model-value="setHeight"
    />

    <div class="tw:mt-3 tw:mb-1 tw:text-xs tw:text-ink-2">{{ t('studio.station.mode') }}</div>
    <v-btn-toggle :model-value="s.carriers == null ? 'all' : 'explicit'" mandatory class="tw:w-full" @update:model-value="setMode">
      <v-btn value="all" class="tw:flex-1">{{ t('studio.station.allCarriers') }}</v-btn>
      <v-btn value="explicit" class="tw:flex-1">{{ t('studio.station.ownCarriers') }}</v-btn>
    </v-btn-toggle>
    <p class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ s.carriers == null ? t('studio.station.modeAll') : t('studio.station.modeExplicit') }}</p>

    <div v-if="s.carriers == null" class="tw:mt-3 tw:grid tw:grid-cols-2 tw:gap-2">
      <v-text-field
        v-for="f in fields"
        :key="f.key"
        type="number"
        :label="t(`studio.station.${f.label}`)"
        :suffix="f.unit"
        :step="f.step"
        :model-value="s[f.key]"
        :disabled="s.pattern === 'iso' && f.key !== 'tx_power_dbm'"
        :data-testid="`station-${f.key}`"
        dir="ltr"
        @update:model-value="(v) => setValue(f.key, v)"
      />
      <v-select :model-value="s.pattern" :items="['tr38901', 'iso']" :label="t('studio.station.pattern')" @update:model-value="setPattern" />
      <p class="tw:col-span-2 tw:text-2xs tw:text-ink-3">{{ t('studio.station.bearings') }}: <bdi dir="ltr" class="num">{{ (derived?.bearings_deg ?? []).map((b) => `${Number(b.toFixed(1))}°`).join(' / ') || '—' }}</bdi></p>
    </div>

    <section class="tw:mt-3 tw:grid tw:gap-2">
      <div v-for="cid in listed" :key="cid" class="tw:rounded-control tw:border tw:border-line tw:p-2" :data-station-carrier="cid">
        <v-switch :model-value="entry(cid).enabled" :label="carrierText(cid)" :data-testid="`station-carrier-on-${cid}`" @update:model-value="(v) => setCarrierValue(cid, 'enabled', v)" />
        <div v-if="s.carriers != null && entry(cid).enabled" class="tw:mt-2 tw:grid tw:grid-cols-2 tw:gap-2">
          <v-text-field
            v-for="f in fields"
            :key="f.key"
            type="number"
            :label="t(`studio.station.${f.label}`)"
            :suffix="f.unit"
            :step="f.step"
            :model-value="entry(cid)[f.key]"
            :disabled="entry(cid).pattern === 'iso' && f.key !== 'tx_power_dbm'"
            dir="ltr"
            @update:model-value="(v) => setCarrierValue(cid, f.key, v)"
          />
          <v-select :model-value="entry(cid).pattern" :items="['tr38901', 'iso']" :label="t('studio.station.pattern')" @update:model-value="(v) => setCarrierValue(cid, 'pattern', v)" />
        </div>
      </div>
    </section>
  </div>
</template>
