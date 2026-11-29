<script setup lang="ts">
/**
 * The experiment's property sheet, shown when nothing on the map is selected (the experiment is then the selection):
 * its checks and the classification a run of it would get, the radio values (instant: re-evaluated from the cache),
 * resolution, receivers and dataset (these need ray tracing), the new-station template, the carrier set's actions,
 * the propagation mechanisms (read-only) and the reset. The rules are the production settings panel's
 * (features/studio/SettingsPanel.vue, DesignSection.vue, CarriersPanel.vue); every value is checked by the backend.
 */
import { Plus, RotateCcw } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { editCarriers } from '@/api/generated/experiments/experiments'
import type { CarrierEditInOp } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import SourcePanel from '@/features/reports/SourcePanel.vue'
import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { issueText } from '@/features/studio/issues'
import { clone, useStudioStore, type CarrierRecord, type RadioValues, type StationRecord } from '@/features/studio/store'

import ClassBadge from '../ui/ClassBadge.vue'
import Isolated from '../ui/Isolated.vue'
import IssueRows from '../ui/IssueRows.vue'
import NumField from '../ui/NumField.vue'
import SheetRow from '../ui/SheetRow.vue'
import SheetSection from '../ui/SheetSection.vue'
import Val from '../ui/Val.vue'

const { t, te } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()
const c = computed(() => studio.config)
const v = computed(() => design.validation.value)

type RadioKey = keyof RadioValues
const radio: { key: RadioKey; label: string; unit: string; step: number }[] = [
  { key: 'interference_activity', label: 'load', unit: '', step: 0.05 },
  { key: 'coverage_threshold', label: 'threshold', unit: 'dB', step: 1 },
  { key: 'noise_figure_db', label: 'noiseFigure', unit: 'dB', step: 0.5 },
  { key: 'rain_rate_mm_h', label: 'rain', unit: 'mm/h', step: 1 },
]
const SOURCED = new Set(['interference_activity', 'coverage_threshold', 'noise_figure_db', 'rx_height_m'])
const sourceOf = ref<string | null>(null)

function setRadio(key: RadioKey, value: number): void {
  studio.edit((x) => (x.radio = { ...x.radio, [key]: value }))
}
function setTop(key: 'rx_height_m' | 'cell_size_m' | 'rays_per_site', value: number): void {
  studio.edit((x) => (x[key] = key === 'rays_per_site' ? Math.round(value) : value))
}
function setProfile(p: string): void {
  const values = v.value?.profiles?.[p]
  studio.edit((x) => {
    x.profile = p
    if (values) {
      x.cell_size_m = values.cell_size_m
      x.rays_per_site = values.rays_per_site
    }
  })
}
const fieldMessage = (prefix: string) => design.errors.value.find((e) => (e.field ?? '').startsWith(prefix))?.message ?? null

// ------------------------------------------------------------------ dataset and template (DesignSection's rules)
const variants = computed(() => d.area.value?.variants ?? [])
const dataset = computed(() => v.value?.dataset ?? null)
const mech = computed(() => (dataset.value?.mechanisms ?? {}) as { max_depth?: number; specular_reflection?: boolean; diffraction?: boolean; refraction?: boolean })
/** a large count as mantissa × 10 to a power (1e9 → 1×10⁹); formatting only */
const SUP = '⁰¹²³⁴⁵⁶⁷⁸⁹'
const sci = (n: number): string => {
  const [m, x] = n.toExponential().split('e')
  const e10 = Number(x)
  return e10 < 4 ? String(n) : `${Number(m)}×10${String(e10).split('').map((d) => SUP[Number(d)]).join('')}`
}
/** a site-rule number as recorded (the configuration files; read-only) */
const siteRule = (k: string): number | string | null => {
  const x = (dataset.value?.site_rule as Record<string, unknown> | undefined)?.[k]
  return typeof x === 'number' || typeof x === 'string' ? x : null
}
const tpl = computed(() => (v.value?.template ?? {}) as Record<string, unknown>)
type Num = 'mast_height_m' | 'sectors' | 'azimuth_deg' | 'downtilt_deg' | 'tx_power_dbm' | 'hypothetical_height_m'
const tplFields: { key: Num; label: string; unit: string; step: number }[] = [
  { key: 'mast_height_m', label: 'station.mast', unit: 'm', step: 0.5 },
  { key: 'tx_power_dbm', label: 'station.power', unit: 'dBm', step: 1 },
  { key: 'sectors', label: 'station.sectors', unit: '', step: 1 },
  { key: 'azimuth_deg', label: 'station.bearing', unit: '°', step: 5 },
  { key: 'downtilt_deg', label: 'station.downtilt', unit: '°', step: 1 },
]
const tplValue = (key: Num) => (typeof tpl.value[key] === 'number' ? (tpl.value[key] as number) : null)
function setTemplate(key: Num | 'allow_hypothetical', raw: number | boolean): void {
  studio.edit((x) => (x.template = { ...tpl.value, ...x.template, [key]: key === 'sectors' && typeof raw === 'number' ? Math.round(raw) : raw }))
}

// ------------------------------------------------------------------ the carrier set (CarriersPanel's rules)
const presets = computed(() => d.technologies.data.value ?? [])
const adding = ref({ preset: 'nr_3500', f: 3.55, b: 100 })
const equal = ref(100)
const carrierBusy = ref(false)
const carrierError = ref<string | null>(null)
async function carriers(op: CarrierEditInOp, extra: Record<string, unknown>): Promise<void> {
  const config = studio.config
  if (!config) return
  carrierBusy.value = true
  carrierError.value = null
  try {
    const out = await editCarriers({ config: clone(config) as never, op, ...extra })
    studio.edit((draft) => {
      draft.carriers = out.carriers as unknown as CarrierRecord[]
      draft.stations = out.stations as unknown as StationRecord[]
    })
  } catch (e) {
    carrierError.value = e instanceof ApiError ? issueText(t, te, { code: e.code, message: e.message, station: null, carrier: String(e.details.id ?? ''), values: e.details }) : String(e)
  } finally {
    carrierBusy.value = false
  }
}
</script>

<template>
  <div v-if="c" class="es" data-testid="design-checks">
    <div class="es__head">
      <bdi dir="auto" class="es__name">{{ c.name }}</bdi>
      <bdi dir="ltr" class="id es__muted">{{ c.experiment_id }}</bdi>
    </div>
    <p class="caption es__hint">{{ t('protoA.sheet.experimentHint') }}</p>

    <SheetSection id="es-checks" :title="t('studio.check.title')" :count="v ? v.errors.length + v.warnings.length : null" :tone="v?.errors.length ? 'bad' : v?.warnings.length ? 'warn' : 'plain'">
      <div class="es__pad">
        <p v-if="!v" class="caption">{{ t('studio.check.checking') }}</p>
        <template v-else>
          <p class="es__status" :class="v.errors.length ? 'es__status--bad' : 'es__status--ok'">{{ v.errors.length ? t('studio.check.errors', { n: v.errors.length }) : t('studio.check.ok') }} · {{ t('studio.check.warnings', { n: v.warnings.length }) }}</p>
          <IssueRows :errors="v.errors" :warnings="v.warnings" />
        </template>
      </div>
      <template v-if="v?.classification">
        <SheetRow :label="t('studio.check.preview')"><ClassBadge :result="v.classification.result" :label="v.classification.label" size="sm" /></SheetRow>
        <SheetRow :label="t('protoA.sheet.placement')"><bdi dir="ltr" class="es__muted">{{ v.classification.placement || '—' }}</bdi></SheetRow>
      </template>
    </SheetSection>

    <SheetSection v-if="v?.deviation_texts?.length" id="es-deviations" :title="t('studio.check.deviations')" :count="v.deviation_texts.length" closed>
      <ul class="es__list es__pad">
        <li v-for="(dev, i) in v.deviation_texts" :key="i"><Isolated :text="$i18n.locale === 'ar' ? dev.ar : dev.en" /></li>
      </ul>
    </SheetSection>

    <SheetSection id="es-radio" :title="t('studio.settings.radio')">
      <template #aside><span class="tag tag--ok" :title="t('protoA.sheet.instantNote')">{{ t('studio.settings.instant') }}</span></template>
      <SheetRow v-for="r in radio" :key="r.key" :label="t(`studio.settings.${r.label}`)" :for="`pa-es-${r.key}`" :message="fieldMessage(`radio.${r.key}`)">
        <NumField :id="`pa-es-${r.key}`" :model-value="c.radio[r.key]" :unit="r.unit" :step="r.step" :label="t(`studio.settings.${r.label}`)" :testid="`radio-${r.key}`" @commit="(x) => setRadio(r.key, x)" />
        <button v-if="SOURCED.has(r.key)" type="button" class="es__src" :title="t('studio.settings.source')" :aria-label="`${t('studio.settings.source')}: ${t(`studio.settings.${r.label}`)}`" :data-testid="`source-${r.key}`" @click="sourceOf = r.key">§</button>
      </SheetRow>
      <p class="caption es__note">{{ t('studio.settings.rainNote') }}</p>
    </SheetSection>

    <SheetSection id="es-resolution" :title="t('studio.settings.resolution')">
      <template #aside><span class="tag tag--warn" :title="t('studio.carriers.traceTag')">{{ t('protoA.sheet.traceTag') }}</span></template>
      <SheetRow :label="t('studio.settings.profile')">
        <div class="seg" role="radiogroup" :aria-label="t('studio.settings.profile')">
          <button v-for="p in ['preview', 'standard', 'custom']" :key="p" type="button" role="radio" :aria-checked="c.profile === p" :data-testid="`profile-${p}`" @click="setProfile(p)">{{ t(`studio.settings.profiles.${p}`) }}</button>
        </div>
      </SheetRow>
      <SheetRow :label="t('protoA.sheet.status')"><span class="es__muted">{{ t(`studio.settings.profileStatus.${c.profile === 'custom' ? 'custom' : c.profile}`) }}</span></SheetRow>
      <SheetRow :label="t('studio.settings.cell')" for="pa-es-cell" :message="fieldMessage('cell_size_m')">
        <NumField v-if="c.profile === 'custom'" id="pa-es-cell" :model-value="c.cell_size_m" unit="m" :step="0.5" @commit="(x) => setTop('cell_size_m', x)" />
        <Val v-else :value="c.cell_size_m" unit="m" />
      </SheetRow>
      <SheetRow :label="t('studio.settings.rays')" for="pa-es-rays" :message="fieldMessage('rays_per_site')">
        <NumField v-if="c.profile === 'custom'" id="pa-es-rays" :model-value="c.rays_per_site" :step="100000" integer @commit="(x) => setTop('rays_per_site', x)" />
        <Val v-else :value="sci(c.rays_per_site)" />
      </SheetRow>
      <SheetRow v-if="v?.profile" :label="t('protoA.sheet.outdoorCells')"><Val :value="v.profile.outdoor_cells" /></SheetRow>
      <SheetRow :label="t('protoA.sheet.perTrace')">
        <Val v-if="design.traces.value?.expected_trace_seconds" :value="design.traces.value.expected_trace_seconds.toFixed(0)" unit="s" />
        <span v-else class="es__muted">{{ design.traces.value ? t('studio.settings.noTiming') : '—' }}</span>
      </SheetRow>
      <p v-if="design.traces.value?.expected_trace_seconds" class="caption es__note"><Isolated :text="t('studio.settings.perTrace', { s: design.traces.value.expected_trace_seconds.toFixed(0), basis: design.traces.value.basis ?? '' })" /></p>
      <SheetRow :label="t('studio.settings.backend')">
        <div class="seg" role="radiogroup" :aria-label="t('studio.settings.backend')">
          <button v-for="b in ['cpu', 'gpu']" :key="b" type="button" role="radio" :aria-checked="c.backend === b" @click="studio.edit((x) => (x.backend = b))">{{ t(`studio.settings.backends.${b}`) }}</button>
        </div>
      </SheetRow>
      <p class="caption es__note">{{ t('studio.settings.backendNote') }}</p>
      <div class="es__pad"><IssueRows :errors="design.errors.value.filter((e) => e.field === 'profile' || e.field === 'backend')" /></div>
    </SheetSection>

    <SheetSection id="es-receivers" :title="t('studio.settings.receivers')">
      <SheetRow :label="t('studio.settings.rxHeight')" for="pa-es-rx" :message="fieldMessage('rx_height_m')">
        <NumField id="pa-es-rx" :model-value="c.rx_height_m" unit="m" :step="0.5" testid="rx-height" @commit="(x) => setTop('rx_height_m', x)" />
        <button type="button" class="es__src" :title="t('studio.settings.source')" :aria-label="t('studio.settings.source')" @click="sourceOf = 'rx_height_m'">§</button>
      </SheetRow>
    </SheetSection>

    <SheetSection id="es-dataset" :title="t('studio.dataset.title')">
      <SheetRow :label="t('studio.dataset.variant')" for="pa-es-variant">
        <span class="fld es__select"><select id="pa-es-variant" :value="c.variant" :disabled="actions.busy.value" data-testid="dataset-variant" @change="(e) => actions.setVariant((e.target as HTMLSelectElement).value)"><option v-for="x in variants" :key="x" :value="x">{{ x }}</option></select></span>
      </SheetRow>
      <p v-if="dataset?.synthetic_percent != null" class="es__flag" data-testid="synthetic-note"><Isolated :text="t('studio.dataset.synthetic', { pct: dataset.synthetic_percent.toFixed(0) })" /></p>
      <SheetRow v-if="dataset" :label="t('protoA.sheet.ruleRoofs')"><Val :value="dataset.rule_roofs" /></SheetRow>
      <p class="caption es__note">{{ t('studio.dataset.rebindNote') }}</p>
      <p v-if="actions.note.value" class="es__flag es__flag--warn" role="status" data-testid="design-note"><Isolated :text="actions.note.value" /></p>
      <p v-if="actions.error.value" class="es__flag es__flag--bad" role="alert"><Isolated :text="actions.error.value" /></p>
    </SheetSection>

    <SheetSection id="es-template" :title="t('studio.template.title')">
      <SheetRow v-for="f in tplFields" :key="f.key" :label="t(`studio.${f.label}`)" :for="`pa-es-t-${f.key}`">
        <NumField :id="`pa-es-t-${f.key}`" :model-value="tplValue(f.key)" :unit="f.unit" :step="f.step" :integer="f.key === 'sectors'" :testid="`template-${f.key}`" @commit="(x) => setTemplate(f.key, x)" />
      </SheetRow>
      <SheetRow :label="t('protoA.sheet.allowHypothetical')" for="pa-es-allow" :hint="t('studio.template.allowHypothetical')">
        <input id="pa-es-allow" type="checkbox" role="switch" class="tgl" :checked="!!tpl.allow_hypothetical" data-testid="template-allow" @change="setTemplate('allow_hypothetical', ($event.target as HTMLInputElement).checked)" />
      </SheetRow>
      <SheetRow v-if="tpl.allow_hypothetical" :label="t('studio.station.hypHeight')" for="pa-es-hyp">
        <NumField id="pa-es-hyp" :model-value="tplValue('hypothetical_height_m')" unit="m" :step="1" :placeholder="t('studio.template.hypPlaceholder')" @commit="(x) => setTemplate('hypothetical_height_m', x)" />
      </SheetRow>
      <div class="es__pad">
        <IssueRows :errors="design.errors.value.filter((e) => (e.field ?? '').startsWith('template'))" />
        <button type="button" class="btn btn--sm" :disabled="!studio.stations.length || actions.busy.value" data-testid="template-apply-all" @click="actions.applyToAll()">{{ t('studio.template.applyAll') }}</button>
        <p class="caption">{{ t('studio.template.applyAllNote') }}</p>
      </div>
    </SheetSection>

    <SheetSection id="es-carriers" :title="t('protoA.sheet.carrierSet')">
      <template #aside><span class="tag tag--warn">{{ t('protoA.sheet.traceTag') }}</span></template>
      <div class="es__pad">
        <div class="legend">{{ t('studio.carriers.add') }}</div>
        <p class="caption">{{ t('studio.carriers.addNote') }}</p>
      </div>
      <SheetRow :label="t('studio.carriers.preset')" for="pa-es-preset">
        <span class="fld es__select"><select id="pa-es-preset" v-model="adding.preset"><option v-for="p in presets" :key="p.id" :value="p.id">{{ p.label }} · {{ Number((p.frequency_hz / 1e9).toFixed(4)) }} GHz</option></select></span>
      </SheetRow>
      <SheetRow :label="t('studio.carriers.frequency')" for="pa-es-f"><NumField id="pa-es-f" :model-value="adding.f" unit="GHz" :step="0.05" @commit="(x) => (adding.f = x)" /></SheetRow>
      <SheetRow :label="t('studio.carriers.bandwidth')" for="pa-es-b"><NumField id="pa-es-b" :model-value="adding.b" unit="MHz" :step="10" @commit="(x) => (adding.b = x)" /></SheetRow>
      <div class="es__pad es__actions">
        <button type="button" class="btn btn--sm" :disabled="carrierBusy" @click="carriers('add', { preset: adding.preset, frequency_hz: adding.f * 1e9, bandwidth_hz: adding.b * 1e6 })"><Plus :size="12" />{{ t('studio.carriers.addButton') }}</button>
      </div>
      <SheetRow :label="t('studio.carriers.equal')" for="pa-es-eq" :hint="t('studio.carriers.equalNote')">
        <NumField id="pa-es-eq" :model-value="equal" unit="MHz" :step="10" @commit="(x) => (equal = x)" />
        <button type="button" class="btn btn--sm" :disabled="carrierBusy" @click="carriers('equal_bandwidth', { bandwidth_hz: equal * 1e6 })">{{ t('studio.carriers.equalButton') }}</button>
      </SheetRow>
      <div class="es__pad es__actions">
        <button type="button" class="btn btn--sm btn--ghost" :disabled="carrierBusy" @click="carriers('reset', {})"><RotateCcw :size="12" />{{ t('studio.carriers.reset') }}</button>
      </div>
      <p v-if="carrierError" class="es__flag es__flag--bad" role="alert" data-testid="carrier-error"><Isolated :text="carrierError" /></p>
    </SheetSection>

    <SheetSection v-if="dataset" id="es-mechanisms" :title="t('studio.mechanisms.title')" closed>
      <SheetRow :label="t('protoA.sheet.depth')"><Val :value="mech.max_depth ?? null" /></SheetRow>
      <SheetRow :label="t('protoA.sheet.reflection')">{{ mech.specular_reflection ? t('studio.mechanisms.yes') : t('studio.mechanisms.no') }}</SheetRow>
      <SheetRow :label="t('protoA.sheet.diffraction')">{{ mech.diffraction ? t('studio.mechanisms.yes') : t('studio.mechanisms.no') }}</SheetRow>
      <SheetRow :label="t('protoA.sheet.refraction')">{{ mech.refraction ? t('studio.mechanisms.yes') : t('studio.mechanisms.no') }}</SheetRow>
      <SheetRow :label="t('protoA.sheet.minRoof')"><Val :value="siteRule('min_roof_height_m')" unit="m" /> <Val :value="siteRule('min_roof_area_m2')" unit="m²" /></SheetRow>
      <SheetRow :label="t('protoA.sheet.spacing')"><Val :value="siteRule('min_spacing_m')" unit="m" /></SheetRow>
      <p class="caption es__note">{{ t('studio.mechanisms.readOnly') }}</p>
    </SheetSection>

    <SheetSection id="es-reset" :title="t('studio.reset.title')" closed>
      <div class="es__pad">
        <button type="button" class="btn btn--sm" :disabled="actions.busy.value" data-testid="reset-baseline" @click="actions.resetBaseline()"><RotateCcw :size="12" />{{ t('studio.reset.baseline') }}</button>
        <p class="caption">{{ t('studio.reset.baselineNote') }}</p>
        <p class="caption">{{ t('studio.reset.undoNote') }}</p>
      </div>
    </SheetSection>

    <v-dialog :model-value="!!sourceOf" max-width="560" @update:model-value="(x) => !x && (sourceOf = null)">
      <div class="ia dlg es__dlg" data-testid="source-dialog"><SourcePanel v-if="sourceOf" entity="radio_system" :field="sourceOf" /></div>
    </v-dialog>
  </div>
  <div v-else class="es__empty">
    <p class="title">{{ t('protoA.sheet.noExperimentTitle') }}</p>
    <p class="caption">{{ t('protoA.sheet.noExperiment') }}</p>
  </div>
</template>

<style scoped>
.es__head {
  display: grid;
  gap: 1px;
  padding: 8px 10px 2px;
}
.es__name {
  font-size: var(--ia-fs-title);
  font-weight: 600;
  line-height: 1.35;
  text-wrap: balance;
}
.es__muted {
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.es__hint {
  padding: 2px 10px 8px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.es__pad {
  display: grid;
  gap: 4px;
  padding: 2px 10px 4px;
}
.es__actions {
  justify-items: start;
}
.es__status {
  font-size: var(--ia-fs-caption);
  font-weight: 600;
}
.es__status--ok {
  color: rgb(var(--v-theme-success));
}
.es__status--bad {
  color: rgb(var(--v-theme-error));
}
.es__list {
  display: grid;
  gap: 2px;
  padding-inline-start: 12px;
  list-style: square;
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-ink-2));
}
.es__note {
  padding: 2px 10px 0;
}
.es__src {
  flex: none;
  inline-size: 18px;
  block-size: 18px;
  border-radius: 2px;
  color: rgb(var(--v-theme-ink-3));
  font-family: var(--ia-mono);
}
.es__src:hover {
  color: rgb(var(--v-theme-primary));
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 10%, transparent);
}
.es__select {
  flex: 1;
}
.es__select > select {
  appearance: none;
  text-align: start;
  direction: ltr;
  font-size: var(--ia-fs-caption);
  cursor: pointer;
}
.es__flag {
  margin: 2px 10px 4px;
  padding: 4px 8px;
  border-inline-start: 2px solid rgb(var(--c, var(--v-theme-ink-3)));
  background: color-mix(in srgb, rgb(var(--c, var(--v-theme-ink-3))) 7%, transparent);
  font-size: var(--ia-fs-caption);
  line-height: 1.45;
}
.es__flag--warn {
  --c: var(--v-theme-warning);
}
.es__flag--bad {
  --c: var(--v-theme-error);
}
.es__dlg {
  padding: 12px;
}
.es__empty {
  display: grid;
  gap: 4px;
  padding: 16px 12px;
}
</style>
