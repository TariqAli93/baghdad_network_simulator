<script setup lang="ts">
/**
 * The contextual station card (Atlas: progressive disclosure, direct manipulation). It opens beside the selected
 * station on the map and can be pinned to the map's edge. First the few values that matter: its site (building,
 * roof, height class), antenna height, the carriers it transmits on, its power and its state; "More" opens every
 * value as compact engineering fields: position, mast, carriers mode (every selected carrier / own carriers, values
 * per carrier), power, sectors, bearing, downtilt, pattern. Every change is an undoable edit of the working copy;
 * per-carrier values are computed by the core (actions.stationCarrier), positions by the core's placement.
 *
 * No EIRP is shown: the API gives none per station (the baseline peak EIRP of a preset does not apply to a station
 * with its own power), and the interface never derives one.
 */
import { ChevronDown, Move, Pin, PinOff, Trash2, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { issueText } from '@/features/studio/issues'
import { usePlacement } from '@/features/studio/placement'
import { onCarrier, useStudioStore, type StationCarrierRecord, type StationField, type StationRecord } from '@/features/studio/store'
import { ghz, mhz } from '@/lib/format'

import EngField from '../ui/EngField.vue'
import IssueList from '../ui/Issues.vue'
import Segmented from '../ui/Segmented.vue'
import Toggle from '../ui/Toggle.vue'

const props = defineProps<{ station: StationRecord; pinned: boolean; color: string }>()
const emit = defineEmits<{ pin: [on: boolean] }>()
const { t, te } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()
const placement = usePlacement()
const more = ref(false)
/** "More" needs room: a floating card docks to the edge while it is open (and floats again on "Fewer") */
let docked = false
function toggleMore(): void {
  more.value = !more.value
  if (more.value && !props.pinned) {
    docked = true
    emit('pin', true)
  } else if (!more.value && docked) {
    docked = false
    emit('pin', false)
  }
}

const s = computed(() => props.station)
const pos = computed(() => studio.position(s.value))
const derived = computed(() => design.validation.value?.stations.find((x) => x.station_id === s.value.station_id) ?? null)
const errors = computed(() => design.errors.value.filter((e) => e.station === s.value.station_id))
const warnings = computed(() => design.warnings.value.filter((e) => e.station === s.value.station_id))
const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const rooftop = computed(() => s.value.mount === 'rooftop' && s.value.roof_height_m !== null)
const mast = computed(() => (rooftop.value ? Number((s.value.antenna_height_m - (s.value.roof_height_m ?? 0)).toFixed(2)) : null))
const traced = computed(() => design.traces.value?.carriers.find((x) => x.carrier_id === studio.carrier)?.per_station?.find((p) => p.station_id === s.value.station_id) ?? null)

/** the carriers listed for this station: the selected carriers and any of its own (the production inspector's rule) */
const listed = computed(() => [...new Set([...studio.selectedCarriers.map((c) => c.id), ...(s.value.carriers ?? []).map((c) => c.carrier_id)])])
const selectedIds = computed(() => studio.selectedCarriers.map((c) => c.id))
const carrier = (id: string) => d.carriers.value.find((x) => x.id === id) ?? null
const chips = computed(() =>
  listed.value.map((id) => {
    const c = carrier(id)
    return { id, text: c ? `${ghz(c.frequency_hz)}` : id, color: colors.value[c?.preset ?? id] ?? '#888', on: !!onCarrier(s.value, id) }
  }),
)
const mode = computed<'all' | 'explicit' | 'none'>(() => (s.value.carriers == null ? 'all' : s.value.carriers.length ? 'explicit' : 'none'))
const power = computed(() => {
  if (s.value.carriers == null) return `${s.value.tx_power_dbm}`
  const v = [...new Set(s.value.carriers.filter((c) => c.enabled).map((c) => c.tx_power_dbm))]
  return v.length ? (v.length === 1 ? `${v[0]}` : `${Math.min(...v)}–${Math.max(...v)}`) : '—'
})

const fields: { key: StationField; label: string; unit: string; step: number }[] = [
  { key: 'tx_power_dbm', label: 'power', unit: 'dBm', step: 1 },
  { key: 'sectors', label: 'sectors', unit: '', step: 1 },
  { key: 'azimuth_deg', label: 'bearing', unit: '°', step: 5 },
  { key: 'downtilt_deg', label: 'downtilt', unit: '°', step: 1 },
]
const fieldError = (suffix: string) => {
  const e = errors.value.find((x) => (x.field ?? '').endsWith(suffix))
  return e ? issueText(t, te, e) : null
}

function update(fn: (x: StationRecord) => void): void {
  const id = s.value.station_id
  studio.edit((draft) => {
    const x = draft.stations.find((y) => y.station_id === id)
    if (x) fn(x)
  })
}
function setValue(key: StationField, v: number | string): void {
  const n = Number(v)
  update((x) => (x[key] = key === 'azimuth_deg' ? ((n % 360) + 360) % 360 : key === 'sectors' ? Math.round(n) : n))
}
function setPattern(p: string): void {
  update((x) => {
    x.pattern = p
    if (p === 'iso') x.sectors = 1
  })
}
function setHeight(v: number | string): void {
  const n = Number(v)
  if (rooftop.value) void actions.stationCarrier(s.value.station_id, 'mast', undefined, undefined, n)
  else update((x) => (x.antenna_height_m = n))
}
function setCarrierValue(cid: string, key: StationField | 'pattern' | 'enabled', v: unknown): void {
  if (key === 'pattern') return void actions.stationCarrier(s.value.station_id, 'set', cid, 'pattern', String(v))
  if (key === 'enabled') return void actions.stationCarrier(s.value.station_id, 'set', cid, 'enabled', !!v)
  void actions.stationCarrier(s.value.station_id, 'set', cid, key, Number(v))
}
function setMode(m: 'all' | 'explicit'): void {
  if (m === 'explicit' && s.value.carriers == null) void actions.stationCarrier(s.value.station_id, 'own')
  if (m === 'all' && s.value.carriers != null) void actions.stationCarrier(s.value.station_id, 'one_set')
}
function entry(cid: string): StationCarrierRecord {
  const own = s.value.carriers?.find((c) => c.carrier_id === cid)
  if (own) return own
  const v = onCarrier(s.value, cid)
  return { carrier_id: cid, enabled: s.value.carriers == null && v !== null && selectedIds.value.includes(cid), ...(v ?? { tx_power_dbm: s.value.tx_power_dbm, pattern: s.value.pattern, sectors: s.value.sectors, azimuth_deg: s.value.azimuth_deg, downtilt_deg: s.value.downtilt_deg }) }
}

const goto = ref<{ lat: number | null; lon: number | null }>({ lat: null, lon: null })
watch(pos, (p) => (goto.value = p ? { lat: Number(p[1].toFixed(6)), lon: Number(p[0].toFixed(6)) } : { lat: null, lon: null }), { immediate: true })
async function moveTo(): Promise<void> {
  if (goto.value.lat !== null && goto.value.lon !== null) await placement.move(s.value.station_id, goto.value.lon, goto.value.lat)
}
const patterns = computed(() => [
  { value: 'tr38901', label: t('protoB.card.sectorAntenna') },
  { value: 'iso', label: t('protoB.card.isotropic') },
])
</script>

<template>
  <article class="card" :class="{ 'card--pinned': pinned }" :aria-label="t('protoB.card.label', { station: s.station_id })" data-testid="b-station-card" :data-station="s.station_id">
    <header class="card__head">
      <span class="card__dot" :class="{ 'card__dot--hypo': s.mount !== 'rooftop', 'card__dot--off': !s.enabled }" :style="{ '--stn': color }" aria-hidden="true" />
      <h2 class="card__title"><bdi dir="ltr">{{ s.station_id }}</bdi></h2>
      <span class="b-tag" :class="{ 'b-tag--warn': s.mount !== 'rooftop' }">{{ t(`studio.station.mount.${s.mount === 'rooftop' ? 'rooftop' : 'hypothetical'}`) }}</span>
      <span class="tw:flex-1" />
      <Toggle :model-value="s.enabled" :label="t('studio.station.enabled')" testid="b-station-on" @update:model-value="(v) => update((x) => (x.enabled = v))" />
      <button type="button" class="b-icon" :aria-pressed="pinned" :aria-label="pinned ? t('protoB.card.unpin') : t('protoB.card.pin')" :title="pinned ? t('protoB.card.unpin') : t('protoB.card.pin')" data-testid="b-card-pin" @click="emit('pin', !pinned)">
        <PinOff v-if="pinned" :size="16" /><Pin v-else :size="16" />
      </button>
      <button type="button" class="b-icon" :aria-label="t('common.close')" :title="`${t('common.close')} (Esc)`" @click="studio.select(null)"><X :size="16" /></button>
    </header>

    <div class="card__body">
      <dl class="card__keys">
        <div class="card__key card__key--wide">
          <dt>{{ t('protoB.card.site') }}</dt>
          <dd v-if="rooftop">
            <bdi dir="ltr" class="card__id">{{ s.building_id }}</bdi>
            <span class="card__sub">
              {{ t('protoB.card.roof') }} <bdi dir="ltr" class="b-num">{{ s.roof_height_m?.toFixed(1) }} m</bdi>
              <template v-if="derived?.height_display"> · {{ t(`studio.inspect.categories.${derived.height_display}`) }}</template>
            </span>
          </dd>
          <dd v-else>{{ t('protoB.card.openGround') }}</dd>
        </div>
        <div class="card__key">
          <dt>{{ t('studio.station.height') }}</dt>
          <dd><bdi dir="ltr" class="card__big">{{ s.antenna_height_m.toFixed(1) }}<small>m</small></bdi><span v-if="mast !== null" class="card__sub">{{ t('protoB.card.mast', { m: mast }) }}</span></dd>
        </div>
        <div class="card__key">
          <dt>{{ t('studio.station.power') }}</dt>
          <dd><bdi dir="ltr" class="card__big">{{ power }}<small>dBm</small></bdi><span class="card__sub">{{ mode === 'all' ? t('protoB.card.oneSet') : t('protoB.card.perCarrier') }}</span></dd>
        </div>
        <div class="card__key card__key--wide">
          <dt>{{ t('protoB.card.transmits') }}</dt>
          <dd>
            <span class="card__chips">
              <span v-for="c in chips" :key="c.id" class="card__chip" :class="{ 'card__chip--off': !c.on }" :title="c.id">
                <span class="card__sw" :style="{ background: c.on ? c.color : 'transparent', borderColor: c.color }" aria-hidden="true" /><bdi dir="ltr">{{ c.text }}</bdi>
              </span>
              <span v-if="!chips.length" class="b-note">{{ t('studio.carriers.none') }}</span>
            </span>
            <span class="card__sub" data-testid="b-carriers-mode" :data-mode="derived?.carriers_mode ?? mode">{{ t(`protoB.card.mode.${mode}`) }}</span>
          </dd>
        </div>
      </dl>
      <p class="card__state" :class="{ 'card__state--bad': errors.length, 'card__state--warn': !errors.length && warnings.length }">
        <span class="card__state-dot" aria-hidden="true" />
        {{ !s.enabled ? t('studio.station.off') : errors.length ? t('protoB.card.errors', { n: errors.length }) : warnings.length ? t('protoB.card.warnings', { n: warnings.length }) : t('protoB.card.ok') }}
        <template v-if="traced && studio.carrier"> · {{ traced.jobs ? t('studio.station.traced', { have: traced.cached, n: traced.jobs }) : t('studio.station.notOnCarrier') }}</template>
      </p>
      <IssueList :errors="errors" :warnings="warnings" />
      <p v-if="actions.error.value" class="b-note b-note--bad" role="alert">{{ actions.error.value }}</p>

      <div class="card__actions">
        <button type="button" class="b-btn b-btn--secondary" :aria-pressed="studio.tool === 'move'" @click="studio.tool = studio.tool === 'move' ? 'select' : 'move'"><Move :size="15" />{{ t('protoB.card.drag') }}</button>
        <button type="button" class="b-btn b-btn--quiet card__more" :aria-expanded="more" data-testid="b-card-more" @click="toggleMore">
          {{ more ? t('protoB.card.less') : t('protoB.card.more') }}<ChevronDown :size="15" class="card__chev" :class="{ 'card__chev--open': more }" />
        </button>
      </div>

      <div v-if="more" class="card__more-body" data-testid="b-card-details">
        <section class="card__sec">
          <h3 class="b-sec__title">{{ t('studio.station.position') }}</h3>
          <form class="card__pos" @submit.prevent="moveTo">
            <EngField :model-value="goto.lat" :label="t('studio.station.lat')" unit="°N" :step="0.00005" @commit="(v) => (goto.lat = Number(v))" />
            <EngField :model-value="goto.lon" :label="t('studio.station.lon')" unit="°E" :step="0.00005" @commit="(v) => (goto.lon = Number(v))" />
            <button type="submit" class="b-btn b-btn--secondary card__go" :disabled="placement.busy.value">{{ t('studio.station.moveTo') }}</button>
          </form>
          <div class="b-grid2">
            <EngField :model-value="rooftop ? mast : s.antenna_height_m" :label="rooftop ? t('studio.station.mast') : t('studio.station.hypHeight')" unit="m" :step="0.5" :error="fieldError('antenna_height_m') ?? fieldError('mast_height_m')" @commit="setHeight" />
            <div class="card__fact">
              <span class="card__fact-k">{{ t('studio.station.nearestLabel') }}</span>
              <bdi dir="ltr" class="b-num">{{ derived?.nearest_station_m != null ? `${derived.nearest_station_m.toFixed(0)} m` : '—' }}</bdi>
            </div>
          </div>
        </section>

        <section class="card__sec">
          <h3 class="b-sec__title">{{ t('studio.station.mode') }}</h3>
          <Segmented :model-value="mode === 'all' ? 'all' : 'explicit'" :options="[{ value: 'all', label: t('studio.station.allCarriers') }, { value: 'explicit', label: t('studio.station.ownCarriers') }]" :label="t('studio.station.mode')" block @update:model-value="(v) => setMode(v as 'all' | 'explicit')" />
          <p class="b-note">{{ mode === 'all' ? t('studio.station.modeAll') : mode === 'none' ? t('protoB.card.mode.none') : t('studio.station.modeExplicit') }}</p>
          <template v-if="mode === 'all'">
            <div class="b-grid2">
              <EngField
                v-for="f in fields"
                :key="f.key"
                :model-value="s[f.key]"
                :label="t(`studio.station.${f.label}`)"
                :unit="f.unit"
                :step="f.step"
                :integer="f.key === 'sectors'"
                :disabled="s.pattern === 'iso' && f.key !== 'tx_power_dbm'"
                :disabled-reason="t('protoB.card.isoReason')"
                :error="fieldError(`.${f.key}`)"
                :testid="`b-station-${f.key}`"
                @commit="(v) => setValue(f.key, v)"
              />
            </div>
            <Segmented :model-value="s.pattern" :options="patterns" :label="t('studio.station.pattern')" size="sm" @update:model-value="setPattern" />
          </template>
          <div v-for="cid in listed" v-else :key="cid" class="card__carrier" :class="{ 'card__carrier--off': !entry(cid).enabled }" :data-station-carrier="cid">
            <div class="card__carrier-head">
              <span class="card__sw" :style="{ background: colors[carrier(cid)?.preset ?? cid] ?? '#888', borderColor: colors[carrier(cid)?.preset ?? cid] ?? '#888' }" aria-hidden="true" />
              <span class="card__carrier-text">
                <span class="card__carrier-name">{{ carrier(cid)?.label ?? cid }}</span>
                <bdi dir="ltr" class="b-num card__sub">{{ carrier(cid) ? `${ghz(carrier(cid)!.frequency_hz)} GHz · ${mhz(carrier(cid)!.bandwidth_hz)} MHz` : '' }}</bdi>
              </span>
              <Toggle :model-value="entry(cid).enabled" :label="`${t('studio.station.carrierOn')}: ${carrier(cid)?.label ?? cid}`" @update:model-value="(v) => setCarrierValue(cid, 'enabled', v)" />
            </div>
            <div v-if="entry(cid).enabled" class="b-grid2">
              <EngField
                v-for="f in fields"
                :key="f.key"
                :model-value="entry(cid)[f.key]"
                :label="t(`studio.station.${f.label}`)"
                :unit="f.unit"
                :step="f.step"
                :integer="f.key === 'sectors'"
                :disabled="entry(cid).pattern === 'iso' && f.key !== 'tx_power_dbm'"
                :disabled-reason="t('protoB.card.isoReason')"
                @commit="(v) => setCarrierValue(cid, f.key, v)"
              />
            </div>
          </div>
          <p class="b-note b-num">{{ t('studio.station.bearings') }}: <bdi dir="ltr">{{ (derived?.on_carriers.find((c) => c.carrier_id === studio.carrier)?.bearings_deg ?? derived?.bearings_deg ?? []).map((b) => `${Number(b.toFixed(1))}°`).join(' / ') || '—' }}</bdi></p>
        </section>

        <section class="card__sec">
          <dl class="b-rows">
            <div><dt>{{ t('studio.station.origin') }}</dt><dd><bdi dir="ltr">{{ s.origin || '—' }}</bdi></dd></div>
            <div v-if="pos"><dt>{{ t('protoB.card.coordinates') }}</dt><dd><bdi dir="ltr" class="b-num">{{ pos[1].toFixed(5) }}°N {{ pos[0].toFixed(5) }}°E</bdi></dd></div>
          </dl>
          <button type="button" class="b-btn b-btn--danger" @click="studio.remove(s.station_id)"><Trash2 :size="15" />{{ t('studio.station.remove') }}</button>
        </section>
      </div>
    </div>
  </article>
</template>

<style scoped>
.card {
  display: flex;
  flex-direction: column;
  max-block-size: 100%;
  block-size: 100%;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--b-elev-2);
  overflow: hidden;
}
.card__head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-block: 8px;
  padding-inline: 16px 8px;
  flex: none;
}
.card__dot {
  inline-size: 14px;
  block-size: 14px;
  border-radius: 50%;
  background: var(--stn);
  box-shadow: 0 0 0 2px rgb(var(--v-theme-surface-bright)), 0 0 0 4px rgb(var(--v-theme-ink));
  flex: none;
}
.card__dot--hypo {
  background: transparent;
  border: 2px dashed var(--stn);
}
.card__dot--off {
  background: transparent;
  border: 2px solid rgb(var(--v-theme-ink-3));
}
.card__title {
  font-family: var(--b-font-display);
  font-size: 20px;
  font-weight: 600;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
}
.card__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  padding: 4px 16px 16px;
  overflow: auto;
  overscroll-behavior: contain;
}
.card__keys {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px 16px;
}
.card__key--wide {
  grid-column: 1 / -1;
}
.card__key dt {
  font-size: 12px;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
  margin-block-end: 2px;
}
.card__key dd {
  display: grid;
  gap: 2px;
  font-size: 14px;
}
.card__id {
  justify-self: start;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.card__big {
  justify-self: start;
  font-family: var(--b-font-display);
  font-size: 22px;
  line-height: 1.15;
  font-weight: 600;
  letter-spacing: -0.01em;
  font-variant-numeric: tabular-nums;
}
.card__big small {
  margin-inline-start: 3px;
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0;
  color: rgb(var(--v-theme-ink-3));
}
.card__sub {
  font-size: 12px;
  color: rgb(var(--v-theme-ink-3));
}
.card__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.card__chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  block-size: 24px;
  padding-inline: 8px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.card__chip--off {
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
  text-decoration: line-through;
  background: transparent;
}
.card__sw {
  inline-size: 9px;
  block-size: 9px;
  border-radius: 50%;
  border: 1.5px solid;
  flex: none;
}
.card__state {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: rgb(var(--v-theme-ink-2));
}
.card__state-dot {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  background: rgb(var(--v-theme-success));
  flex: none;
}
.card__state--warn .card__state-dot {
  background: rgb(var(--v-theme-warning));
}
.card__state--bad .card__state-dot {
  background: rgb(var(--v-theme-error));
}
.card__actions {
  display: flex;
  gap: 8px;
}
.card__more {
  margin-inline-start: auto;
}
.card__chev {
  transition: rotate 150ms ease-out;
}
.card__chev--open {
  rotate: 180deg;
}
.card__more-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  padding-block-start: 12px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.card__sec {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
}
.card__pos {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  align-items: end;
  gap: 8px;
}
.card__go {
  block-size: 34px;
}
.card__fact {
  display: grid;
  gap: 4px;
  align-content: start;
  font-size: 14px;
}
.card__fact-k {
  font-size: 12px;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.card__fact bdi {
  justify-self: start;
  block-size: 34px;
  line-height: 34px;
}
.card__carrier {
  display: grid;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.card__carrier--off {
  background: transparent;
}
.card__carrier-head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-block-size: 32px;
}
.card__carrier-text {
  display: grid;
  flex: 1;
  min-inline-size: 0;
  line-height: 1.3;
}
.card__carrier-text bdi {
  justify-self: start;
  white-space: nowrap;
}
.card__carrier-name {
  font-size: 14px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@media (prefers-reduced-motion: reduce) {
  .card__chev {
    transition: none;
  }
}
</style>
