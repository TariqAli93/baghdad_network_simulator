<script setup lang="ts">
/**
 * Stage 4, Simulate: the design's checks (errors block Save and Simulate, warnings never do) and the classification a
 * run of it would get; what a run would trace (the backend's trace status per carrier, the run's own estimate); the
 * values that enter it — radio values are instant (re-evaluated from the path-gain cache, nothing traced), the
 * resolution, the receiver height and the backend need ray tracing — each checked by the backend as it is typed, with
 * the source of every approved value. Simulate itself is in the command sheet (Ctrl+Enter).
 */
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import ClassificationBadge from '@/components/ClassificationBadge.vue'
import EngField from '@/components/EngField.vue'
import StateBlock from '@/components/StateBlock.vue'
import SourcePanel from '@/features/reports/SourcePanel.vue'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import IssueList from '@/features/studio/IssueList.vue'
import { issueText } from '@/features/studio/issues'
import { useStudioStore, type RadioValues } from '@/features/studio/store'
import { ltr } from '@/features/studio/text'
import { ghz } from '@/lib/format'

const { t, te } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()

const c = computed(() => studio.config)
const v = computed(() => design.validation.value)
const traces = computed(() => design.traces.value)
const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const carrierRows = computed(() =>
  studio.selectedCarriers.map((x) => {
    const tr = traces.value?.carriers.find((y) => y.carrier_id === x.id)
    return { id: x.id, label: x.label ?? x.id, ghz: ghz(x.frequency_hz), color: colors.value[x.preset] ?? '#888', tr }
  }),
)
const fieldError = (prefix: string) => {
  const e = design.errors.value.find((x) => (x.field ?? '').startsWith(prefix))
  return e ? issueText(t, te, e) : null
}
const issuesOf = (prefix: string) => ({
  errors: design.errors.value.filter((e) => (e.field ?? '').startsWith(prefix)),
  warnings: design.warnings.value.filter((e) => (e.field ?? '').startsWith(prefix)),
})

type RadioKey = Exclude<keyof RadioValues, 'rx_power_threshold_dbm'>
const radio: { key: RadioKey; label: string; unit: string; step: number }[] = [
  { key: 'interference_activity', label: 'load', unit: '', step: 0.05 },
  { key: 'coverage_threshold', label: 'threshold', unit: 'dB', step: 1 },
  { key: 'noise_figure_db', label: 'noiseFigure', unit: 'dB', step: 0.5 },
  { key: 'rain_rate_mm_h', label: 'rain', unit: 'mm/h', step: 1 },
]
/** radio values with an entry in configs/radio_system.yaml (rain is an atmosphere sensitivity case, not one) */
const SOURCED = new Set(['interference_activity', 'coverage_threshold', 'noise_figure_db', 'rx_height_m'])
const sourceOf = ref<string | null>(null)

function setRadio(key: RadioKey, value: number | string): void {
  const n = Number(value)
  if (Number.isFinite(n)) studio.edit((x) => (x.radio = { ...x.radio, [key]: n }))
}
/**
 * The optional received-power threshold (dBm): no research-baseline value, so it is not in SOURCED; empty (cleared)
 * means not set (null), and setting it makes the design a custom experiment (the core classifies, not this sheet).
 */
const rxThreshold = computed(() => c.value?.radio.rx_power_threshold_dbm ?? null)
function setRxThreshold(value: number | string | null): void {
  const n = value === null ? null : Number(value)
  if (n !== null && !Number.isFinite(n)) return
  studio.edit((x) => (x.radio = { ...x.radio, rx_power_threshold_dbm: n }))
}
function setTop(key: 'rx_height_m' | 'cell_size_m' | 'rays_per_site', value: number | string): void {
  const n = Number(value)
  if (Number.isFinite(n)) studio.edit((x) => (x[key] = key === 'rays_per_site' ? Math.round(n) : n))
}
const profileStatus = computed(() => t(`studio.settings.profileStatus.${c.value?.profile === 'custom' ? 'custom' : (c.value?.profile ?? 'preview')}`))
</script>

<template>
  <div class="sim" data-testid="simulate-sheet">
    <StateBlock v-if="!c" kind="loading" :title="t('common.loading')" compact class="sim__state" />
    <template v-else>
      <section class="at-sec" data-testid="design-checks">
        <h3 class="at-sec__title">{{ t('studio.check.title') }}</h3>
        <p v-if="!v" class="at-note" role="status">{{ t('studio.check.checking') }}</p>
        <template v-else>
          <p class="sim__verdict" :class="v.errors.length ? 'sim__verdict--bad' : 'sim__verdict--ok'">
            {{ v.errors.length ? t('studio.check.errors', { n: v.errors.length }) : t('studio.check.ok') }} · {{ t('studio.check.warnings', { n: v.warnings.length }) }}
          </p>
          <IssueList :errors="v.errors" :warnings="v.warnings" />
          <div v-if="v.classification" class="sim__class">
            <p class="at-eyebrow">{{ t('studio.check.preview') }}</p>
            <ClassificationBadge :result="v.classification.result" :label="v.classification.label" />
            <p class="at-note"><bdi dir="ltr">{{ v.classification.label }} · {{ v.classification.placement }}</bdi></p>
            <template v-if="v.deviations.length">
              <p class="at-eyebrow">{{ t('studio.check.deviations') }}</p>
              <ul class="sim__list" dir="ltr">
                <li v-for="dev in v.deviations" :key="dev">{{ dev }}</li>
              </ul>
            </template>
          </div>
        </template>
      </section>

      <section class="at-sec">
        <h3 class="at-sec__title">{{ t('studio.simulate.traces') }}</h3>
        <ul class="sim__carriers">
          <li v-for="r in carrierRows" :key="r.id" class="sim__carrier" :data-carrier="r.id">
            <span class="sim__sw" :style="{ background: r.color }" aria-hidden="true" />
            <span class="sim__clabel">{{ r.label }} <bdi dir="ltr" class="sim__cq">{{ r.ghz }} GHz</bdi></span>
            <span v-if="!r.tr" class="at-note">…</span>
            <span v-else-if="!r.tr.transmitting" class="at-note at-note--warn">{{ t('studio.result.noTransmitter') }}</span>
            <span v-else-if="r.tr.missing" class="sim__count sim__count--todo">{{ t('studio.simulate.missing', { missing: r.tr.missing, jobs: r.tr.jobs }) }}</span>
            <span v-else class="sim__count">{{ t('studio.simulate.cached', { jobs: r.tr.jobs }) }}</span>
          </li>
        </ul>
        <!-- no carrier selected: the stage guide above says so and offers the Carriers stage (no second note here) -->
        <p v-if="traces?.all" class="at-note num" data-testid="trace-total">
          {{ traces.all.missing ? t('studio.run.traces', { missing: traces.all.missing, cached: traces.all.cached, jobs: traces.all.jobs }) : t('studio.run.allCached') }}
          <template v-if="traces.all.missing && traces.all.estimate_seconds"> · {{ t('studio.result.estimate', { m: ltr((traces.all.estimate_seconds / 60).toFixed(1)) }) }}</template>
        </p>
        <p v-if="traces?.expected_trace_seconds" class="at-note">{{ t('studio.settings.perTrace', { s: ltr(traces.expected_trace_seconds.toFixed(0)), basis: traces.basis ?? '' }) }}</p>
        <p v-else-if="traces" class="at-note">{{ t('studio.settings.noTiming') }}</p>
      </section>

      <section class="at-sec" data-testid="radio-values">
        <h3 class="at-sec__title">{{ t('studio.settings.radio') }} <span class="at-tag at-tag--ok">{{ t('studio.settings.instant') }}</span></h3>
        <div class="sim__grid">
          <div v-for="r in radio" :key="r.key" class="sim__field">
            <EngField
              :model-value="c.radio[r.key]"
              :label="t(`studio.settings.${r.label}`)"
              :unit="r.unit"
              :step="r.step"
              :error="fieldError(`radio.${r.key}`)"
              :testid="r.key === 'interference_activity' ? 'radio-load' : `radio-${r.key}`"
              @commit="(x) => setRadio(r.key, x)"
            />
            <button v-if="SOURCED.has(r.key)" type="button" class="at-link sim__source" :data-testid="`source-${r.key}`" @click="sourceOf = r.key">{{ t('studio.settings.source') }}</button>
          </div>
        </div>
        <div class="sim__field sim__rx" data-testid="rx-threshold">
          <EngField
            :model-value="rxThreshold"
            :label="t('studio.settings.rxThreshold')"
            unit="dBm"
            :step="1"
            :error="fieldError('radio.rx_power_threshold_dbm')"
            :hint="t('studio.settings.rxThresholdNote')"
            testid="radio-rx_power_threshold_dbm"
            @commit="setRxThreshold"
          />
          <button v-if="rxThreshold !== null" type="button" class="at-link sim__source" data-testid="rx-threshold-clear" @click="setRxThreshold(null)">{{ t('studio.settings.rxThresholdClear') }}</button>
        </div>
        <p class="at-note">{{ t('studio.settings.rainNote') }}</p>
        <IssueList v-bind="issuesOf('radio')" />
      </section>

      <section class="at-sec">
        <h3 class="at-sec__title">{{ t('studio.settings.resolution') }} <span class="at-tag at-tag--warn">{{ t('studio.settings.trace') }}</span></h3>
        <p class="at-note">{{ t('studio.settings.profile') }}: {{ t(`studio.settings.profiles.${c.profile}`) }} · {{ profileStatus }}</p>
        <div class="sim__grid">
          <EngField :model-value="c.cell_size_m" :label="t('studio.settings.cell')" unit="m" :step="1" :disabled="c.profile !== 'custom'" :disabled-reason="t('studio.simulate.fromProfile')" :error="fieldError('cell_size_m')" testid="cell-size" @commit="(x) => setTop('cell_size_m', x)" />
          <EngField :model-value="c.rays_per_site" :label="t('studio.settings.rays')" :step="100000" integer :disabled="c.profile !== 'custom'" :disabled-reason="t('studio.simulate.fromProfile')" :error="fieldError('rays_per_site')" testid="rays" @commit="(x) => setTop('rays_per_site', x)" />
        </div>
        <p v-if="v?.profile" class="at-note">{{ t('studio.settings.cells', { n: v.profile.outdoor_cells }) }}</p>
        <p class="at-note">{{ t('studio.settings.backend') }}: {{ t(`studio.settings.backends.${c.backend}`) }} · {{ t('studio.settings.backendNote') }}</p>
        <IssueList :errors="design.errors.value.filter((e) => e.field === 'profile' || e.field === 'backend')" />
      </section>

      <section class="at-sec">
        <h3 class="at-sec__title">{{ t('studio.settings.receivers') }} <span class="at-tag at-tag--warn">{{ t('studio.settings.trace') }}</span></h3>
        <div class="sim__grid">
          <div class="sim__field">
            <EngField :model-value="c.rx_height_m" :label="t('studio.settings.rxHeight')" unit="m" :step="0.5" :error="fieldError('rx_height_m')" testid="rx-height" @commit="(x) => setTop('rx_height_m', x)" />
            <button type="button" class="at-link sim__source" data-testid="source-rx_height_m" @click="sourceOf = 'rx_height_m'">{{ t('studio.settings.source') }}</button>
          </div>
        </div>
        <IssueList v-bind="issuesOf('rx_height_m')" />
      </section>
    </template>

    <v-dialog :model-value="!!sourceOf" max-width="600" scrollable @update:model-value="(x) => !x && (sourceOf = null)">
      <div class="at-dialog sim__dialog" data-testid="source-dialog">
        <SourcePanel v-if="sourceOf" entity="radio_system" :field="sourceOf" />
        <div class="at-dialog__actions">
          <button type="button" class="at-btn at-btn--quiet" @click="sourceOf = null">{{ t('common.close') }}</button>
        </div>
      </div>
    </v-dialog>
  </div>
</template>

<style scoped>
.sim {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
}
.sim__state {
  margin: 12px 16px;
}
.sim__verdict {
  font-size: 0.8125rem;
  font-weight: 600;
}
.sim__verdict--ok {
  color: rgb(var(--v-theme-success));
}
.sim__verdict--bad {
  color: rgb(var(--v-theme-error));
}
.sim__class {
  display: grid;
  justify-items: start;
  gap: 6px;
}
.sim__list {
  display: grid;
  gap: 4px;
  padding-inline-start: 18px;
  list-style: disc;
  font-size: 0.75rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-2));
}
.sim__carriers {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 6px;
}
.sim__carrier {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 0.875rem;
}
.sim__sw {
  flex: none;
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
}
.sim__clabel {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.sim__cq {
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
.sim__count {
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-success));
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.sim__count--todo {
  color: rgb(var(--v-theme-stale));
}
.sim__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 12px;
}
.sim__field {
  display: grid;
  align-content: start;
  gap: 4px;
}
.sim__rx {
  margin-block-start: 10px;
}
.sim__source {
  justify-self: start;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.sim__dialog {
  max-block-size: calc(100dvh - 48px);
  overflow: auto;
}
</style>
