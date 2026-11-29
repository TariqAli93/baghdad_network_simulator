<script setup lang="ts">
/**
 * The station property sheet: every parameter of the selected station(s) visible at once, grouped, edited inline
 * (issue 4). One station: identity, position (moved by the core's placement), antenna, its radio values or, with its
 * own carriers, the carrier matrix (on, power, pattern, sectors, bearing, downtilt per carrier), tracing and checks.
 * Several stations: the same sheet; a value the stations share is shown, one they differ in is shown as mixed, and a
 * value set there applies to all of them (one undoable edit; the production bulk editor's rules). Every change goes
 * through the studio's store or the core (features/studio/actions.ts, placement.ts); the backend checks it.
 */
import { Crosshair, Spline, Trash2 } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { usePlacement } from '@/features/studio/placement'
import { onCarrier, setStationValue, useStudioStore, type StationCarrierRecord, type StationField, type StationRecord } from '@/features/studio/store'
import { ghz, mhz } from '@/lib/format'

import IssueRows from '../ui/IssueRows.vue'
import Isolated from '../ui/Isolated.vue'
import NumField from '../ui/NumField.vue'
import SheetRow from '../ui/SheetRow.vue'
import SheetSection from '../ui/SheetSection.vue'
import StationMark from '../ui/StationMark.vue'
import Val from '../ui/Val.vue'

const emit = defineEmits<{ zoom: [lon: number, lat: number] }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const placement = usePlacement()
const actions = useDesignActions()

const sel = computed(() => studio.selection)
const one = computed(() => (sel.value.length === 1 ? sel.value[0]! : null))
const many = computed(() => sel.value.length > 1)
const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const siteColors = computed(() => d.presentation.data.value?.site_colors ?? ['#2a6f97'])
const colorOf = (s: StationRecord) => siteColors.value[studio.stations.indexOf(s) % siteColors.value.length]!

const fields: { key: StationField; label: string; unit: string; step: number; integer?: boolean }[] = [
  { key: 'tx_power_dbm', label: 'power', unit: 'dBm', step: 1 },
  { key: 'sectors', label: 'sectors', unit: '', step: 1, integer: true },
  { key: 'azimuth_deg', label: 'bearing', unit: '°', step: 5 },
  { key: 'downtilt_deg', label: 'downtilt', unit: '°', step: 1 },
]

/** the value every selected station uses (its own values, or each of its own carriers'), or null when they differ */
function common(key: StationField): number | null {
  const vals = new Set(sel.value.flatMap((s) => (s.carriers == null ? [s[key]] : s.carriers.map((c) => c[key]))))
  return vals.size === 1 ? ([...vals][0] as number) : null
}
function sameOf<T>(get: (s: StationRecord) => T): { value: T | null; mixed: boolean } {
  const vals = [...new Set(sel.value.map(get))]
  return vals.length === 1 ? { value: vals[0]!, mixed: false } : { value: null, mixed: true }
}
const enabledState = computed(() => sameOf((s) => s.enabled))
const mountState = computed(() => sameOf((s) => (s.mount === 'rooftop' ? 'rooftop' : 'hypothetical')))
const modeState = computed(() => sameOf((s) => (s.carriers == null ? 'all' : s.carriers.length ? 'explicit' : 'empty')))

// ------------------------------------------------------------------ one station (StationEditor's rules, unchanged)
const pos = computed(() => (one.value ? studio.position(one.value) : null))
const derived = computed(() => (one.value ? (design.validation.value?.stations.find((x) => x.station_id === one.value!.station_id) ?? null) : null))
const issues = computed(() => {
  const ids = new Set(sel.value.map((s) => s.station_id))
  return { errors: design.errors.value.filter((e) => e.station && ids.has(e.station)), warnings: design.warnings.value.filter((e) => e.station && ids.has(e.station)) }
})
const traced = computed(() => {
  const c = design.traces.value?.carriers.find((x) => x.carrier_id === studio.carrier)
  return one.value ? (c?.per_station?.find((p) => p.station_id === one.value!.station_id) ?? null) : null
})

function update(fn: (x: StationRecord) => void): void {
  const id = one.value?.station_id
  if (!id) return
  studio.edit((draft) => {
    const x = draft.stations.find((y) => y.station_id === id)
    if (x) fn(x)
  })
}
function setValue(key: StationField, v: number): void {
  if (many.value) {
    studio.editSelected((s) => setStationValue(s, key, key === 'sectors' ? Math.round(v) : v))
    return
  }
  update((x) => (x[key] = key === 'azimuth_deg' ? ((v % 360) + 360) % 360 : key === 'sectors' ? Math.round(v) : v))
}
function setPattern(p: string): void {
  update((x) => {
    x.pattern = p
    if (p === 'iso') x.sectors = 1
  })
}
function setHeight(v: number): void {
  const s = one.value
  if (!s) return
  if (s.mount === 'rooftop' && s.roof_height_m !== null) void actions.stationCarrier(s.station_id, 'mast', undefined, undefined, v)
  else update((x) => (x.antenna_height_m = v))
}
function setEnabled(on: boolean): void {
  if (many.value) studio.editSelected((s) => (s.enabled = on))
  else update((x) => (x.enabled = on))
}
function setMode(mode: 'all' | 'explicit'): void {
  const s = one.value
  if (!s) return
  if (mode === 'explicit' && s.carriers == null) void actions.stationCarrier(s.station_id, 'own')
  if (mode === 'all' && s.carriers != null) void actions.stationCarrier(s.station_id, 'one_set')
}
async function moveTo(lat: number | null, lon: number | null): Promise<void> {
  const s = one.value
  const p = pos.value
  if (!s || !p) return
  await placement.move(s.station_id, lon ?? p[0], lat ?? p[1])
}

/** the carriers the station is shown on: the selected ones and any of its own (the workspace's inspector) */
const listed = computed(() => (one.value ? [...new Set([...studio.selectedCarriers.map((c) => c.id), ...(one.value.carriers ?? []).map((c) => c.carrier_id)])] : []))
const selectedIds = computed(() => studio.selectedCarriers.map((c) => c.id))
function entry(cid: string): StationCarrierRecord {
  const s = one.value!
  const own = s.carriers?.find((c) => c.carrier_id === cid)
  if (own) return own
  const v = onCarrier(s, cid)
  return { carrier_id: cid, enabled: s.carriers == null && v !== null && selectedIds.value.includes(cid), ...(v ?? { tx_power_dbm: s.tx_power_dbm, pattern: s.pattern, sectors: s.sectors, azimuth_deg: s.azimuth_deg, downtilt_deg: s.downtilt_deg }) }
}
function setCarrierValue(cid: string, key: StationField | 'pattern' | 'enabled', raw: number | string | boolean): void {
  const s = one.value
  if (!s) return
  if (key === 'pattern') return void actions.stationCarrier(s.station_id, 'set', cid, 'pattern', String(raw))
  if (key === 'enabled') return void actions.stationCarrier(s.station_id, 'set', cid, 'enabled', !!raw)
  const v = Number(raw)
  if (!Number.isFinite(v) || (key === 'sectors' && !Number.isInteger(v))) return
  void actions.stationCarrier(s.station_id, 'set', cid, key, v)
}
const carrierOf = (id: string) => d.carriers.value.find((c) => c.id === id)

// ------------------------------------------------------------------ several stations: per carrier on/off
function bulkState(cid: string): 'on' | 'off' | 'mixed' {
  const on = sel.value.map((s) => !!onCarrier(s, cid))
  return on.every(Boolean) ? 'on' : on.some(Boolean) ? 'mixed' : 'off'
}

/** the backend's message for a field of the selected station (inline validation) */
function fieldIssue(field: string): string | null {
  const s = one.value
  if (!s) return null
  const i = studio.stations.indexOf(s)
  const hit = design.errors.value.find((e) => e.field === `stations[${i}].${field}` || (e.station === s.station_id && (e.field ?? '').endsWith(`.${field}`)))
  return hit ? hit.message : null
}
const ids = computed(() => sel.value.map((s) => s.station_id).join(' · '))
</script>

<template>
  <div class="ss" data-testid="station-editor" :data-count="sel.length">
    <!-- head: what is selected -->
    <div class="ss__head">
      <template v-if="one">
        <StationMark :color="colorOf(one)" :hypothetical="one.mount !== 'rooftop'" :off="!one.enabled" :size="16" />
        <bdi dir="ltr" class="id ss__id">{{ one.station_id }}</bdi>
        <span class="tag" :class="one.mount === 'rooftop' ? '' : 'tag--warn'">{{ t(`studio.station.mount.${one.mount === 'rooftop' ? 'rooftop' : 'hypothetical'}`) }}</span>
      </template>
      <template v-else>
        <span class="ss__id">{{ t('studio.bulk.title', { n: sel.length }) }}</span>
      </template>
      <span class="ss__fill" />
      <button v-if="pos" type="button" class="ibtn ibtn--sm" :aria-label="t('protoA.sheet.zoomTo')" :title="t('protoA.sheet.zoomTo')" @click="emit('zoom', pos[0], pos[1])"><Crosshair :size="13" /></button>
      <button type="button" class="ibtn ibtn--sm ss__del" :aria-label="many ? t('studio.bulk.remove', { n: sel.length }) : t('studio.station.remove')" :title="`${many ? t('studio.bulk.remove', { n: sel.length }) : t('studio.station.remove')} (Delete)`" @click="studio.removeSelected()"><Trash2 :size="13" /></button>
    </div>
    <p v-if="many" class="caption ss__note">{{ t('studio.bulk.note') }} <bdi dir="ltr" class="id">{{ ids }}</bdi></p>

    <SheetSection id="st-identity" :title="t('protoA.sheet.identity')">
      <SheetRow :label="t('studio.station.enabled')" for="pa-st-on">
        <input id="pa-st-on" type="checkbox" role="switch" class="tgl" :checked="enabledState.value === true" :indeterminate="enabledState.mixed" data-testid="station-enabled" @change="setEnabled(($event.target as HTMLInputElement).checked)" />
        <span class="ss__muted">{{ enabledState.mixed ? t('protoA.field.mixed') : enabledState.value ? t('protoA.sheet.on') : t('protoA.sheet.off') }}</span>
      </SheetRow>
      <SheetRow :label="t('protoA.sheet.mount')">
        <span v-if="mountState.mixed" class="ss__mixed">{{ t('protoA.field.mixed') }}</span>
        <span v-else>{{ t(`studio.station.mount.${mountState.value}`) }}</span>
      </SheetRow>
      <template v-if="one">
        <SheetRow v-if="one.mount === 'rooftop'" :label="t('studio.station.building')">
          <bdi dir="ltr" class="id ss__trunc" :title="one.building_id ?? ''">{{ one.building_id ?? '—' }}</bdi>
        </SheetRow>
        <SheetRow v-if="one.mount === 'rooftop'" :label="t('protoA.sheet.roof')">
          <Val :value="one.roof_height_m?.toFixed(1) ?? null" unit="m" />
          <span v-if="derived?.height_display" class="tag" :class="{ 'tag--warn': derived.height_display === 'synthetic' || derived.height_display === 'placeholder' }" data-testid="station-height-category">{{ t(`studio.inspect.categories.${derived.height_display}`) }}</span>
        </SheetRow>
        <SheetRow :label="t('studio.station.origin')"><bdi dir="ltr" class="id ss__muted">{{ one.origin || '—' }}</bdi></SheetRow>
      </template>
    </SheetSection>

    <SheetSection v-if="one" id="st-position" :title="t('studio.station.position')">
      <SheetRow :label="t('studio.station.lat')" for="pa-st-lat">
        <NumField id="pa-st-lat" :model-value="pos?.[1] ?? null" unit="°N" :step="0.0001" :digits="6" :disabled="!pos || placement.busy.value" :label="t('studio.station.lat')" @commit="(v) => moveTo(v, null)" />
      </SheetRow>
      <SheetRow :label="t('studio.station.lon')" for="pa-st-lon">
        <NumField id="pa-st-lon" :model-value="pos?.[0] ?? null" unit="°E" :step="0.0001" :digits="6" :disabled="!pos || placement.busy.value" :label="t('studio.station.lon')" @commit="(v) => moveTo(null, v)" />
      </SheetRow>
      <SheetRow v-if="derived?.nearest_station_m != null" :label="t('studio.station.nearestLabel')"><Val :value="derived.nearest_station_m.toFixed(0)" unit="m" /></SheetRow>
      <p v-if="placement.message.value" class="ss__err" role="alert">{{ placement.message.value }}</p>
    </SheetSection>

    <SheetSection v-if="one" id="st-antenna" :title="t('protoA.sheet.antenna')">
      <SheetRow :label="one.mount === 'rooftop' ? t('studio.station.mast') : t('studio.station.hypHeight')" for="pa-st-mast" :message="fieldIssue('antenna_height_m')">
        <NumField id="pa-st-mast" :model-value="one.mount === 'rooftop' && one.roof_height_m !== null ? Number((one.antenna_height_m - one.roof_height_m).toFixed(3)) : one.antenna_height_m" unit="m" :step="0.5" :label="t('studio.station.mast')" @commit="setHeight" />
      </SheetRow>
      <SheetRow :label="t('studio.station.height')"><Val :value="one.antenna_height_m.toFixed(1)" unit="m" /><span class="ss__muted">{{ t('protoA.sheet.aboveGround') }}</span></SheetRow>
    </SheetSection>

    <!-- radio values: one set for every selected carrier (or, for several stations, applied to each of their carriers) -->
    <SheetSection v-if="many || (one && one.carriers == null)" id="st-radio" :title="t('protoA.sheet.radio')">
      <template v-if="one">
        <SheetRow :label="t('studio.station.pattern')">
          <div class="seg" role="radiogroup" :aria-label="t('studio.station.pattern')">
            <button v-for="p in ['tr38901', 'iso']" :key="p" type="button" role="radio" :aria-checked="one.pattern === p" @click="setPattern(p)"><bdi dir="ltr" class="id">{{ p }}</bdi></button>
          </div>
        </SheetRow>
      </template>
      <SheetRow v-for="f in fields" :key="f.key" :label="t(`studio.station.${f.label}`)" :for="`pa-st-${f.key}`" :message="fieldIssue(f.key)">
        <NumField
          :id="`pa-st-${f.key}`"
          :model-value="many ? common(f.key) : one![f.key]"
          :mixed="many && common(f.key) === null"
          :unit="f.unit"
          :step="f.step"
          :integer="f.integer"
          :disabled="!!one && one.pattern === 'iso' && f.key !== 'tx_power_dbm'"
          :reason="t('protoA.sheet.isoReason')"
          :label="t(`studio.station.${f.label}`)"
          :testid="many ? `bulk-${f.key}` : `station-${f.key}`"
          @commit="(v) => setValue(f.key, v)"
        />
      </SheetRow>
      <SheetRow v-if="one" :label="t('studio.station.bearings')">
        <bdi dir="ltr" class="q">{{ (derived?.bearings_deg ?? []).map((b) => `${Number(b.toFixed(1))}°`).join('  ') || '—' }}</bdi>
      </SheetRow>
    </SheetSection>

    <!-- carriers: the matrix (one station) or per-carrier on/off (several) -->
    <SheetSection id="st-carriers" :title="t('studio.station.mode')" flush>
      <template v-if="one">
        <div class="ss__mode">
          <div class="seg seg--block" role="radiogroup" :aria-label="t('studio.station.mode')">
            <button type="button" role="radio" :aria-checked="one.carriers == null" data-testid="mode-all" @click="setMode('all')">{{ t('protoA.sheet.modeAll') }}</button>
            <button type="button" role="radio" :aria-checked="one.carriers != null" data-testid="mode-explicit" @click="setMode('explicit')">{{ t('protoA.sheet.modeOwn') }}</button>
          </div>
          <p class="caption">{{ one.carriers == null ? t('studio.station.modeAll') : one.carriers.length ? t('studio.station.modeExplicit') : t('protoA.sheet.modeEmpty') }}</p>
        </div>
        <table class="tbl mx" :class="{ 'mx--shared': one.carriers == null }" data-testid="carrier-matrix">
          <thead>
            <tr>
              <th class="mx__on"><span class="tw:sr-only">{{ t('studio.carriers.on') }}</span></th>
              <th>{{ t('studio.carrier') }}</th>
              <th class="n">P <bdi dir="ltr" class="mx__u">dBm</bdi></th>
              <th>{{ t('protoA.sheet.patternShort') }}</th>
              <th class="n">{{ t('protoA.sheet.sectorsShort') }}</th>
              <th class="n">{{ t('protoA.sheet.bearingShort') }} <bdi dir="ltr" class="mx__u">°</bdi></th>
              <th class="n">{{ t('protoA.sheet.tiltShort') }} <bdi dir="ltr" class="mx__u">°</bdi></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="cid in listed" :key="cid" :class="{ 'mx__row--off': !entry(cid).enabled }" :data-station-carrier="cid">
              <td class="mx__on"><input type="checkbox" role="switch" class="tgl" :checked="entry(cid).enabled" :aria-label="`${t('studio.carriers.on')}: ${carrierOf(cid)?.label ?? cid}`" :data-testid="`station-carrier-on-${cid}`" @change="setCarrierValue(cid, 'enabled', ($event.target as HTMLInputElement).checked)" /></td>
              <td>
                <span class="mx__car" :title="carrierOf(cid)?.label ?? cid">
                  <span class="sw" :style="{ background: colors[carrierOf(cid)?.preset ?? ''] ?? '#888' }" />
                  <bdi dir="ltr" class="q">{{ carrierOf(cid) ? ghz(carrierOf(cid)!.frequency_hz) : cid }}</bdi>
                  <bdi v-if="carrierOf(cid)?.custom" dir="ltr" class="q mx__bw">/{{ mhz(carrierOf(cid)!.bandwidth_hz) }}</bdi>
                </span>
              </td>
              <template v-if="one.carriers != null && entry(cid).enabled">
                <td class="mx__f"><NumField :model-value="entry(cid).tx_power_dbm" :step="1" :label="`P ${cid}`" @commit="(v) => setCarrierValue(cid, 'tx_power_dbm', v)" /></td>
                <td class="mx__f">
                  <span class="fld mx__sel"><select :value="entry(cid).pattern" :aria-label="`${t('studio.station.pattern')} ${cid}`" @change="setCarrierValue(cid, 'pattern', ($event.target as HTMLSelectElement).value)"><option value="tr38901">38901</option><option value="iso">iso</option></select></span>
                </td>
                <td class="mx__f"><NumField :model-value="entry(cid).sectors" :step="1" integer :disabled="entry(cid).pattern === 'iso'" :label="`${t('studio.station.sectors')} ${cid}`" @commit="(v) => setCarrierValue(cid, 'sectors', v)" /></td>
                <td class="mx__f"><NumField :model-value="entry(cid).azimuth_deg" :step="5" :disabled="entry(cid).pattern === 'iso'" :label="`${t('studio.station.bearing')} ${cid}`" @commit="(v) => setCarrierValue(cid, 'azimuth_deg', v)" /></td>
                <td class="mx__f"><NumField :model-value="entry(cid).downtilt_deg" :step="1" :disabled="entry(cid).pattern === 'iso'" :label="`${t('studio.station.downtilt')} ${cid}`" @commit="(v) => setCarrierValue(cid, 'downtilt_deg', v)" /></td>
              </template>
              <template v-else>
                <td class="n"><Val :value="entry(cid).tx_power_dbm" /></td>
                <td><bdi dir="ltr" class="id mx__ro">{{ entry(cid).pattern === 'tr38901' ? '38901' : entry(cid).pattern }}</bdi></td>
                <td class="n"><Val :value="entry(cid).sectors" /></td>
                <td class="n"><Val :value="entry(cid).azimuth_deg" /></td>
                <td class="n"><Val :value="entry(cid).downtilt_deg" /></td>
              </template>
            </tr>
          </tbody>
        </table>
        <p class="caption ss__foot">{{ one.carriers == null ? t('protoA.sheet.matrixShared') : t('protoA.sheet.matrixOwn') }}</p>
      </template>
      <template v-else>
        <SheetRow :label="t('protoA.sheet.carrierMode')">
          <span v-if="modeState.mixed" class="ss__mixed">{{ t('protoA.field.mixed') }}</span>
          <span v-else>{{ t(`protoA.net.mode.${modeState.value}`) }}</span>
        </SheetRow>
        <div v-for="c in studio.selectedCarriers" :key="c.id" class="ss__bulkc">
          <span class="sw" :style="{ background: colors[c.preset] ?? '#888' }" />
          <span class="ss__bulkc-name"><bdi dir="ltr" class="q">{{ ghz(c.frequency_hz) }}</bdi> {{ c.label ?? c.id }}</span>
          <input
            type="checkbox"
            role="switch"
            class="tgl"
            :checked="bulkState(c.id) === 'on'"
            :indeterminate="bulkState(c.id) === 'mixed'"
            :aria-label="`${t('studio.carriers.on')}: ${c.label ?? c.id}`"
            :data-testid="`bulk-carrier-${c.id}`"
            @change="actions.bulkCarrier([...studio.selected], c.id, ($event.target as HTMLInputElement).checked)"
          />
          <span class="ss__muted ss__bulkc-state">{{ bulkState(c.id) === 'mixed' ? t('protoA.field.mixed') : bulkState(c.id) === 'on' ? t('protoA.sheet.on') : t('protoA.sheet.off') }}</span>
        </div>
      </template>
      <p v-if="actions.error.value" class="ss__err" role="alert"><Isolated :text="actions.error.value" /></p>
      <p v-if="actions.note.value" class="ss__err ss__err--note" role="status"><Isolated :text="actions.note.value" /></p>
    </SheetSection>

    <SheetSection v-if="one" id="st-tracing" :title="t('protoA.sheet.tracing')">
      <SheetRow :label="t('protoA.sheet.tracedOn')">
        <template v-if="traced && studio.carrier">
          <bdi v-if="traced.jobs" dir="ltr" class="q" data-testid="station-traced" :data-cached="traced.cached" :data-jobs="traced.jobs">{{ traced.cached }}/{{ traced.jobs }}</bdi>
          <span v-else class="ss__muted">{{ t('studio.station.notOnCarrier') }}</span>
        </template>
        <span v-else class="ss__muted">—</span>
      </SheetRow>
      <p v-if="traced?.jobs" class="caption ss__foot">{{ t('protoA.sheet.tracedNote') }}</p>
      <div class="ss__tools">
        <button type="button" class="btn btn--sm" data-testid="station-profile" @click="studio.profile = { stationId: one.station_id, point: null }"><Spline :size="12" />{{ t('studio.profile.open') }}</button>
      </div>
      <p v-if="studio.profile?.stationId === one.station_id && !studio.profile.point" class="caption ss__picking" role="status" data-testid="station-profile-picking">{{ t('studio.profile.pick') }}</p>
    </SheetSection>

    <SheetSection id="st-checks" :title="t('studio.station.checks')" :count="issues.errors.length + issues.warnings.length" :tone="issues.errors.length ? 'bad' : issues.warnings.length ? 'warn' : 'plain'">
      <div class="ss__issues">
        <IssueRows v-bind="issues" />
        <p v-if="!issues.errors.length && !issues.warnings.length" class="caption">{{ t('protoA.sheet.noIssues') }}</p>
      </div>
    </SheetSection>
  </div>
</template>

<style scoped>
.ss__head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-block-size: 36px;
  padding-inline: 10px 6px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.ss__id {
  font-size: var(--ia-fs-title);
  font-weight: 600;
}
.ss__fill {
  flex: 1;
}
.ss__del:hover {
  color: rgb(var(--v-theme-error));
}
.ss__note {
  padding: 6px 10px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.ss__muted {
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.ss__mixed {
  color: rgb(var(--v-theme-ink-3));
  border-block-end: 1px dashed rgb(var(--v-theme-ink-3));
}
.ss__trunc {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ss__err {
  margin: 4px 10px;
  padding-inline-start: 8px;
  border-inline-start: 2px solid rgb(var(--v-theme-error));
  font-size: var(--ia-fs-caption);
}
.ss__err--note {
  border-color: rgb(var(--v-theme-warning));
}
.ss__mode {
  display: grid;
  gap: 4px;
  padding: 0 10px 8px;
}
.mx {
  table-layout: fixed;
}
.mx th,
.mx td {
  padding-inline: 3px;
}
.mx th:first-child,
.mx td:first-child {
  padding-inline-start: 10px;
}
.mx th:last-child,
.mx td:last-child {
  padding-inline-end: 8px;
}
.mx__on {
  inline-size: 40px;
}
.mx th:nth-child(2) {
  inline-size: 62px;
}
.mx th:nth-child(4) {
  inline-size: 56px;
}
.mx th:nth-child(5) {
  inline-size: 34px;
}
.mx__u {
  font-family: var(--ia-mono);
  font-weight: 400;
}
.mx__car {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-inline-size: 0;
}
.mx__bw {
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
/* one set of values for every carrier: the matrix reads them, dimmed (edited in Radio values above) */
.mx--shared td:not(.mx__on) :deep(.q),
.mx--shared td:not(.mx__on) .mx__ro {
  color: rgb(var(--v-theme-ink-2));
}
.mx__row--off td:not(.mx__on) {
  opacity: 0.55;
}
.mx__f :deep(.fld) {
  block-size: 20px;
}
.mx__f :deep(.fld > input) {
  padding-inline: 3px;
}
.mx__sel > select {
  appearance: none;
  padding-inline: 3px;
  text-align: left;
  cursor: pointer;
}
.mx__ro {
  color: rgb(var(--v-theme-ink-2));
}
.ss__foot {
  padding: 6px 10px 8px;
}
.ss__bulkc {
  display: flex;
  align-items: center;
  gap: 8px;
  min-block-size: 28px;
  padding-inline: 10px 8px;
}
.ss__bulkc-name {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ss__bulkc-state {
  inline-size: 56px;
}
.ss__tools {
  display: flex;
  gap: 6px;
  padding: 4px 10px 2px;
}
.ss__picking {
  padding: 4px 10px;
  color: rgb(var(--v-theme-primary));
}
.ss__issues {
  padding: 0 10px 4px;
}
</style>
