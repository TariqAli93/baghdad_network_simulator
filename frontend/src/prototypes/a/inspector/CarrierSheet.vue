<script setup lang="ts">
/**
 * The carrier property sheet (expanded carrier properties): identity, spectrum (frequency and bandwidth, changed
 * through the core: bns.app.carriers customize, which refuses what the models do not cover), propagation (the gas
 * attenuation it records), its scientific standing (candidate 6G, assumed for Iraq, WRC-27), every station's stored
 * values on it and the shown result's figures on it. Nothing is computed here: values are the configuration's, the
 * validation's and the evaluation's or run's.
 */
import { Eye, Trash2, X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { editCarriers } from '@/api/generated/experiments/experiments'
import type { CarrierEditInOp } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { issueText } from '@/features/studio/issues'
import { clone, onCarrier, useStudioStore, type CarrierRecord, type StationRecord } from '@/features/studio/store'
import { db, mbps, pct } from '@/lib/format'

import { useInstrument } from '../context'
import { useResultRows } from '../results/rows'
import IssueRows from '../ui/IssueRows.vue'
import Isolated from '../ui/Isolated.vue'
import NumField from '../ui/NumField.vue'
import SheetRow from '../ui/SheetRow.vue'
import SheetSection from '../ui/SheetSection.vue'
import StationMark from '../ui/StationMark.vue'
import Val from '../ui/Val.vue'

const props = defineProps<{ carrierId: string }>()
const { t, te } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const ia = useInstrument()
const results = useResultRows()

const c = computed(() => d.carriers.value.find((x) => x.id === props.carrierId) ?? null)
const color = computed(() => ((d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)[c.value?.preset ?? ''] ?? '#888')
const tech = computed(() => (d.technologies.data.value ?? []).find((x) => x.id === c.value?.preset) ?? null)
const derived = computed(() => design.validation.value?.carriers.find((x) => x.carrier_id === props.carrierId) ?? null)
const candidate = computed(() => (design.validation.value?.candidate_6g ?? []).includes(props.carrierId))
const warnings = computed(() => design.warnings.value.filter((w) => w.carrier === props.carrierId))
const errors = computed(() => design.errors.value.filter((w) => w.carrier === props.carrierId))
const siteColors = computed(() => d.presentation.data.value?.site_colors ?? ['#2a6f97'])
const colorOf = (s: StationRecord) => siteColors.value[studio.stations.indexOf(s) % siteColors.value.length]!
const ghzOf = (hz: number) => Number((hz / 1e9).toFixed(4))
const mhzOf = (hz: number) => Number((hz / 1e6).toFixed(3))

/** each station's stored values on this carrier (bns.app.workspace.on_carrier), and whether the core has it transmit */
const stations = computed(() =>
  studio.stations.map((s) => {
    const v = c.value?.selected !== false ? onCarrier(s, props.carrierId) : null
    const tx = (design.validation.value?.stations.find((x) => x.station_id === s.station_id)?.on_carriers ?? []).find((x) => x.carrier_id === props.carrierId)?.transmitting ?? false
    return { s, v, tx, own: s.carriers != null }
  }),
)
const row = computed(() => results.rows.value.find((r) => r.id === props.carrierId) ?? null)

const busy = ref(false)
const error = ref<string | null>(null)
async function run(op: CarrierEditInOp, extra: Record<string, unknown>): Promise<void> {
  const config = studio.config
  if (!config) return
  busy.value = true
  error.value = null
  try {
    const out = await editCarriers({ config: clone(config) as never, op, ...extra })
    studio.edit((draft) => {
      draft.carriers = out.carriers as unknown as CarrierRecord[]
      draft.stations = out.stations as unknown as StationRecord[]
    })
    if (op === 'remove') ia.inspect(null)
  } catch (e) {
    error.value = e instanceof ApiError ? issueText(t, te, { code: e.code, message: e.message, station: null, carrier: String(e.details.id ?? ''), values: e.details }) : String(e)
  } finally {
    busy.value = false
  }
}
function customize(f: number | null, b: number | null): void {
  const x = c.value
  if (!x) return
  void run('customize', { carrier_id: x.id, frequency_hz: (f ?? ghzOf(x.frequency_hz)) * 1e9, bandwidth_hz: (b ?? mhzOf(x.bandwidth_hz)) * 1e6 })
}
function toggle(on: boolean): void {
  studio.edit((draft) => {
    const r = draft.carriers.find((x) => x.id === props.carrierId)
    if (r) r.selected = on
  })
}
/** the gas attenuation the carrier records: the preset's stored value, a computed P.676 value, or recorded as omitted */
const gas = computed<{ kind: 'preset' | 'p676' | 'omitted' | 'other'; value: string | null; text: string }>(() => {
  const x = c.value
  if (!x || !x.custom) return { kind: 'preset', value: null, text: t('studio.carriers.presetState') }
  if (x.gas === 'p676') return { kind: 'p676', value: Number(x.gas_db_per_km ?? 0).toPrecision(3), text: 'ITU-R P.676' }
  if (x.gas === 'omitted') return { kind: 'omitted', value: null, text: t('studio.carriers.noGas') }
  return { kind: 'other', value: null, text: String(x.gas ?? '—') }
})
</script>

<template>
  <div v-if="c" class="cs" data-testid="carrier-sheet" :data-carrier="c.id">
    <div class="cs__head">
      <span class="cs__sw" :style="{ background: color }" />
      <bdi dir="auto" class="cs__name">{{ c.label ?? c.id }}</bdi>
      <span class="cs__fill" />
      <button type="button" class="ibtn ibtn--sm" :class="{ 'is-on': studio.carrier === c.id }" :disabled="c.selected === false" :aria-label="t('protoA.net.showCarrier')" :title="t('protoA.net.showCarrier')" @click="studio.carrier = c.id"><Eye :size="13" /></button>
      <button v-if="c.added" type="button" class="ibtn ibtn--sm cs__del" :disabled="busy" :aria-label="t('studio.carriers.remove')" :title="t('studio.carriers.remove')" @click="run('remove', { carrier_id: c.id })"><Trash2 :size="13" /></button>
      <button type="button" class="ibtn ibtn--sm" :aria-label="t('common.close')" :title="`${t('common.close')} (Esc)`" @click="ia.inspect(null)"><X :size="13" /></button>
    </div>

    <SheetSection id="cs-identity" :title="t('protoA.sheet.identity')">
      <SheetRow :label="t('protoA.carrier.id')"><bdi dir="ltr" class="id">{{ c.id }}</bdi></SheetRow>
      <SheetRow :label="t('studio.carriers.preset')"><bdi dir="ltr" class="id">{{ c.preset }}</bdi><span v-if="tech" class="cs__muted">{{ tech.label }}</span></SheetRow>
      <SheetRow :label="t('protoA.carrier.generation')"><bdi dir="ltr" class="id">{{ derived?.generation?.toUpperCase() ?? '—' }}</bdi></SheetRow>
      <SheetRow :label="t('protoA.carrier.kind')">
        <span v-if="c.custom" class="tag tag--custom">{{ t('studio.carriers.custom') }}</span>
        <span v-else class="tag">{{ t('studio.carriers.presetState') }}</span>
        <span v-if="c.added" class="tag">{{ t('protoA.carrier.added') }}</span>
      </SheetRow>
      <SheetRow :label="t('studio.carriers.on')" for="pa-cs-on">
        <input id="pa-cs-on" type="checkbox" role="switch" class="tgl" :checked="c.selected !== false" @change="toggle(($event.target as HTMLInputElement).checked)" />
        <span class="cs__muted">{{ c.selected !== false ? t('protoA.carrier.selected') : t('protoA.carrier.notSelected') }}</span>
      </SheetRow>
    </SheetSection>

    <SheetSection id="cs-spectrum" :title="t('protoA.carrier.spectrum')">
      <template #aside><span class="tag tag--warn" :title="t('studio.carriers.traceTag')">{{ t('protoA.sheet.traceTag') }}</span></template>
      <SheetRow :label="t('studio.carriers.frequency')" for="pa-cs-f">
        <NumField id="pa-cs-f" :model-value="ghzOf(c.frequency_hz)" unit="GHz" :step="0.05" :disabled="busy" :label="t('studio.carriers.frequency')" testid="carrier-frequency" @commit="(v) => customize(v, null)" />
      </SheetRow>
      <SheetRow :label="t('studio.carriers.bandwidth')" for="pa-cs-b">
        <NumField id="pa-cs-b" :model-value="mhzOf(c.bandwidth_hz)" unit="MHz" :step="10" :disabled="busy" :label="t('studio.carriers.bandwidth')" testid="carrier-bandwidth" @commit="(v) => customize(null, v)" />
      </SheetRow>
      <p v-if="error" class="cs__err" role="alert" data-testid="carrier-error"><Isolated :text="error" /></p>
      <p v-if="c.custom" class="caption cs__note">{{ t('studio.carriers.customNote') }}</p>
    </SheetSection>

    <SheetSection id="cs-propagation" :title="t('protoA.carrier.propagation')">
      <SheetRow :label="t('protoA.carrier.gas')">
        <template v-if="gas.kind === 'p676'"><Val :value="gas.value" unit="dB/km" /><bdi dir="ltr" class="id cs__muted">{{ gas.text }}</bdi></template>
        <span v-else class="cs__wrap">{{ gas.text }}</span>
      </SheetRow>
      <SheetRow :label="t('protoA.carrier.transmitting')">
        <bdi dir="ltr" class="q">{{ derived?.transmitting_stations.length ?? '—' }}</bdi>
        <bdi v-if="derived?.transmitting_stations.length" dir="ltr" class="id cs__muted">{{ derived.transmitting_stations.join(' ') }}</bdi>
      </SheetRow>
    </SheetSection>

    <SheetSection id="cs-standing" :title="t('protoA.carrier.standing')" :tone="errors.length ? 'bad' : warnings.length ? 'warn' : 'plain'">
      <div class="cs__pad">
        <p v-if="candidate" class="cs__flag cs__flag--custom" data-testid="carrier-candidate-6g">{{ t('studio.carriers.candidate6g') }}</p>
        <p v-else-if="tech?.status === 'assumed'" class="cs__flag cs__flag--warn">{{ t('studio.carriers.assumed') }}</p>
        <IssueRows :errors="errors" :warnings="warnings" data-testid="carrier-wrc27" />
        <p v-if="!candidate && tech?.status !== 'assumed' && !warnings.length && !errors.length" class="caption">{{ t('protoA.carrier.noFlags') }}</p>
      </div>
    </SheetSection>

    <SheetSection id="cs-stations" :title="t('protoA.carrier.stations')" :count="stations.filter((x) => x.tx).length" flush>
      <table class="tbl cs__tbl">
        <thead>
          <tr>
            <th>{{ t('protoA.net.station') }}</th>
            <th class="n">P <bdi dir="ltr" class="cs__u">dBm</bdi></th>
            <th class="n">{{ t('protoA.sheet.sectorsShort') }}</th>
            <th class="n">{{ t('protoA.sheet.bearingShort') }} <bdi dir="ltr" class="cs__u">°</bdi></th>
            <th class="n">{{ t('protoA.sheet.tiltShort') }} <bdi dir="ltr" class="cs__u">°</bdi></th>
            <th>{{ t('protoA.carrier.source') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in stations" :key="x.s.station_id" class="cs__row" :class="{ 'cs__row--off': !x.tx }" tabindex="0" @click="studio.select(x.s.station_id)" @keydown.enter="studio.select(x.s.station_id)">
            <td><span class="cs__st"><StationMark :color="colorOf(x.s)" :hypothetical="x.s.mount !== 'rooftop'" :off="!x.tx" :size="12" /><bdi dir="ltr" class="id">{{ x.s.station_id }}</bdi></span></td>
            <template v-if="x.v">
              <td class="n"><Val :value="x.v.tx_power_dbm" /></td>
              <td class="n"><Val :value="x.v.sectors" /></td>
              <td class="n"><Val :value="x.v.azimuth_deg" /></td>
              <td class="n"><Val :value="x.v.downtilt_deg" /></td>
            </template>
            <td v-else colspan="4" class="cs__muted">{{ x.s.enabled ? t('protoA.carrier.notOn') : t('studio.station.off') }}</td>
            <td class="cs__muted">{{ x.own ? t('protoA.net.modeShort.explicit') : t('protoA.net.modeShort.all') }}</td>
          </tr>
        </tbody>
      </table>
    </SheetSection>

    <SheetSection v-if="row" id="cs-results" :title="t('protoA.carrier.results')">
      <template v-if="row.network">
        <SheetRow :label="t('studio.results.coverage')"><Val :value="pct(row.network.coverage_fraction)" unit="%" /></SheetRow>
        <SheetRow :label="t('studio.results.sinrMedian')"><Val :value="db(row.network.sinr_db_median)" unit="dB" /></SheetRow>
        <SheetRow :label="t('studio.results.rateP5')"><Val :value="mbps(row.network.rate_p5_bps)" unit="Mbit/s" /></SheetRow>
        <p class="caption cs__note">{{ studio.view === 'run' ? t('protoA.carrier.fromRun') : results.stale.value ? t('studio.result.staleNote') : (results.source.value ?? '') }}</p>
      </template>
      <p v-else class="caption cs__note">{{ results.stateText(row) }}</p>
    </SheetSection>
  </div>
  <p v-else class="caption cs__pad">{{ t('protoA.carrier.gone') }}</p>
</template>

<style scoped>
.cs__head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-block-size: 36px;
  padding-inline: 10px 6px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.cs__sw {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 2px;
}
.cs__name {
  font-size: var(--ia-fs-title);
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cs__fill {
  flex: 1;
}
.cs__del:hover {
  color: rgb(var(--v-theme-error));
}
.cs__muted {
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.cs__wrap {
  white-space: normal;
  font-size: var(--ia-fs-caption);
  line-height: 1.4;
}
.cs__err {
  margin: 4px 10px;
  padding-inline-start: 8px;
  border-inline-start: 2px solid rgb(var(--v-theme-error));
  font-size: var(--ia-fs-caption);
}
.cs__note {
  padding: 4px 10px 0;
}
.cs__pad {
  display: grid;
  gap: 4px;
  padding: 0 10px 4px;
}
.cs__flag {
  padding: 4px 8px;
  border-inline-start: 2px solid rgb(var(--c));
  background: color-mix(in srgb, rgb(var(--c)) 7%, transparent);
  font-size: var(--ia-fs-caption);
  line-height: 1.45;
}
.cs__flag--custom {
  --c: var(--v-theme-class-custom);
}
.cs__flag--warn {
  --c: var(--v-theme-warning);
}
.cs__u {
  font-family: var(--ia-mono);
  font-weight: 400;
}
.cs__tbl th:first-child,
.cs__tbl td:first-child {
  padding-inline-start: 10px;
}
.cs__row {
  cursor: pointer;
}
.cs__row:hover td {
  background: color-mix(in srgb, rgb(var(--v-theme-ink)) 3.5%, transparent);
}
.cs__row--off td {
  color: rgb(var(--v-theme-ink-3));
}
.cs__st {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
</style>
