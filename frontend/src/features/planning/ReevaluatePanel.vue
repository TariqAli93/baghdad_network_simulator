<script setup lang="ts">
/**
 * Re-evaluation of the chosen plan from the path-gain cache (legacy Site planning page): transmitting sites, load,
 * SINR threshold and coverage target start at the run's recorded values (bns.app.planning.defaults; nothing assumed),
 * the backend evaluates the network of the chosen sites and reruns the SINR greedy (bns.app.planning.evaluate,
 * greedy) on the cached traces only, and refuses with the reason when a trace is missing. Values other than the
 * recorded ones are labelled a sensitivity case by the backend. The greedy is a heuristic, never a minimum.
 * The run re-evaluated is the plan shown or a script multi-site run of the same project (as the legacy page offered);
 * radio values that differ today from the run's record are named and classify the result (bns.app.planning).
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { reevaluatePlan, useGetReevaluationDefaults } from '@/api/generated/analysis/analysis'
import type { Reevaluation } from '@/api/generated/model'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import EngField from '@/components/EngField.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import KeyFigure from '@/components/KeyFigure.vue'
import Qty from '@/components/Qty.vue'
import StateBlock from '@/components/StateBlock.vue'
import Toggle from '@/components/Toggle.vue'
import FormSelect from '@/features/analysis/FormSelect.vue'
import { usePlanningData } from '@/features/planning/data'
import { changedValues, formFromDefaults, inRange, type ReevaluationForm } from '@/features/planning/reevaluate'
import { usePlanningStore } from '@/features/planning/store'
import { categoryLabel } from '@/features/projects/util'
import { errorMessage, ghz, pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const { t, te } = useI18n()
const ui = useUiStore()
const store = usePlanningStore()
const d = usePlanningData()

// the run re-evaluated: the plan shown, or a script multi-site run of the same project (workspace runs are refused by
// the core: they are re-evaluated in the Studio)
const networkRuns = computed(() =>
  (d.runs.data.value ?? []).filter((r) => r.kind === 'multi_site' && r.source === 'script' && !r.invalid && (!d.plan.value || r.area === d.plan.value.area)),
)
const source = computed(() => networkRuns.value.find((r) => r.run_id === store.reevalRunId) ?? null)
const runId = computed(() => source.value?.run_id ?? d.plan.value?.run_id ?? '')
const band = computed(() => {
  if (!source.value) return d.band.value?.scenario_id ?? ''
  const ids = source.value.carriers.map((c) => c.id)
  return ids.includes(store.reevalCarrier ?? '') ? store.reevalCarrier! : (ids[0] ?? '')
})
const sourceOptions = computed(() => [
  { value: '', title: t('planning.reeval.sourcePlan') },
  ...networkRuns.value.map((r) => ({ value: r.run_id, title: `${r.created_utc?.slice(0, 16).replace('T', ' ') ?? '—'} · ${r.profile ?? '—'} · ${t('planning.reeval.sitesN', { n: r.sites })}` })),
])
const sourceValue = computed({ get: () => store.reevalRunId ?? '', set: (v: string | null) => (store.reevalRunId = v || null) })
const carrierOptions = computed(() => (source.value?.carriers ?? []).map((c) => ({ value: c.id, title: `${ghz(c.frequency_hz)} GHz · ${c.id}` })))
const todays = computed(() => Object.entries((defaults.data.value?.todays_values ?? {}) as Record<string, { recorded: unknown; today: unknown }>))
const defaults = useGetReevaluationDefaults(runId, band, { query: { enabled: computed(() => !!runId.value && !!band.value), staleTime: Infinity, retry: false } })

const form = ref<ReevaluationForm | null>(null)
// declared before the immediate watcher below writes it (it ran in the temporal dead zone: a ReferenceError logged on
// every opening of this tab, Phase 7 audit)
const result = ref<Reevaluation | null>(null)
watch(
  () => defaults.data.value,
  (v) => {
    form.value = v ? formFromDefaults(v) : null
    result.value = null
  },
  { immediate: true },
)
const busy = ref(false)
const failure = ref<string | null>(null)

const ranges = computed(() => defaults.data.value?.ranges ?? {})
const rangeText = (r: number[] | undefined) => (r && r.length >= 2 ? t('planning.reeval.rangeOf', { min: String(r[0]).replace('-', '−'), max: String(r[1]).replace('-', '−') }) : null)
const fieldError = (k: 'interference_activity' | 'coverage_threshold' | 'target') => {
  const f = form.value
  if (!f) return null
  const r = k === 'target' ? ranges.value.coverage_target : ranges.value[k]
  return inRange(f[k], r) ? null : rangeText(r)
}
const valid = computed(() => {
  const f = form.value
  if (!f || !f.sites.length) return false
  return !fieldError('interference_activity') && !fieldError('coverage_threshold') && !fieldError('target')
})
/** why Re-evaluate is unavailable now (the user can act on it) */
const blocked = computed(() => {
  if (busy.value || !form.value) return null
  if (!form.value.sites.length) return t('planning.reeval.needSite')
  return valid.value ? null : t('planning.reeval.outOfRange')
})
const changed = computed(() => (defaults.data.value && form.value ? changedValues(defaults.data.value, form.value) : []))

async function evaluate(): Promise<void> {
  if (!form.value || !valid.value) return
  busy.value = true
  failure.value = null
  try {
    result.value = await reevaluatePlan({ run_id: runId.value, scenario: band.value, ...form.value })
    store.reevaluationId = result.value.evaluation_id
    store.reevaluationSites = [...result.value.sites]
  } catch (e) {
    result.value = null
    failure.value = errorMessage(e, t('common.offline'))
  } finally {
    busy.value = false
  }
}

function reset(): void {
  if (defaults.data.value) form.value = formFromDefaults(defaults.data.value)
  result.value = null
  store.reevaluationId = null
  store.showReevaluation = false
}

/** a site on or off; the list keeps the recorded selection order, added sites after it */
const toggleSite = (id: string, on: boolean) => {
  if (!form.value) return
  const rest = form.value.sites.filter((s) => s !== id)
  form.value.sites = on ? [...rest, id] : rest
}
const setValue = (k: 'interference_activity' | 'coverage_threshold' | 'target', v: number | string) => {
  if (form.value && typeof v === 'number') form.value[k] = v
}
const num = (v: unknown, digits = 1) => (typeof v === 'number' ? v.toFixed(digits) : null)
const mbps = (v: unknown) => (typeof v === 'number' ? (v / 1e6).toFixed(1) : null)
const cat = (c: string | null | undefined) => categoryLabel(c, t, te)
const loadError = computed(() => {
  const e = defaults.error.value
  return e ? errorMessage(e, t('common.offline')) : null
})
const reason = (r: Reevaluation) => (ui.lang === 'ar' ? (r.greedy.stopped_because_ar ?? r.greedy.stopped_because) : r.greedy.stopped_because)
</script>

<template>
  <div class="rv" data-testid="reevaluate">
    <section class="rv__form" :aria-label="t('planning.reeval.title')">
      <div v-if="networkRuns.length" class="rv__source">
        <FormSelect v-model="sourceValue" :items="sourceOptions" :label="t('planning.reeval.source')" testid="reeval-source" />
        <FormSelect v-if="source" v-model="store.reevalCarrier" :items="carrierOptions" :label="t('planning.band')" testid="reeval-carrier" />
      </div>
      <StateBlock v-if="!runId" kind="empty" :title="t('planning.noPlanSelected')" compact plain />
      <StateBlock v-else-if="defaults.isPending.value" kind="loading" :title="t('planning.reeval.loading')" compact plain />
      <StateBlock v-else-if="loadError" kind="blocked" :title="t('planning.reeval.refusedTitle')" :text="t('planning.reeval.refused', { message: loadError })" compact data-testid="reeval-refused" />
      <template v-else-if="defaults.data.value && form">
        <p class="rv__repro" :class="defaults.data.value.reproduction.exact ? 'rv__ok' : 'rv__warn'" data-testid="reeval-reproduction">
          {{
            defaults.data.value.reproduction.exact
              ? t('planning.reeval.reproduced', { n: defaults.data.value.reproduction.compared.length })
              : t('planning.reeval.notReproduced', { items: defaults.data.value.reproduction.differing.join(', ') || defaults.data.value.reproduction.error || '—' })
          }}
        </p>
        <div v-if="todays.length" class="at-callout at-callout--warn" data-testid="reeval-todays-values">
          {{ t('planning.reeval.todaysValues') }}
          <span v-for="[k, v] in todays" :key="k" class="rv__today"><bdi dir="ltr" class="rv__id">{{ k }}</bdi> <bdi dir="ltr" class="num">{{ v.recorded }} → {{ v.today }}</bdi></span>
        </div>
        <p v-else-if="defaults.data.value.parameter_changes.states?.length" class="at-note">{{ t('planning.reeval.statesChanged', { n: defaults.data.value.parameter_changes.states.length }) }}</p>

        <fieldset class="rv__sites">
          <legend class="rv__legend">{{ t('planning.reeval.sites') }} <span class="rv__count num">{{ form.sites.length }} / {{ defaults.data.value.candidates.length }}</span></legend>
          <div class="rv__checks">
            <label v-for="c in defaults.data.value.candidates" :key="c.candidate_id" class="rv__check">
              <input type="checkbox" :checked="form.sites.includes(c.candidate_id)" :data-testid="`reeval-site-${c.candidate_id}`" @change="toggleSite(c.candidate_id, ($event.target as HTMLInputElement).checked)" />
              <bdi dir="ltr" class="rv__id">{{ c.candidate_id }}</bdi>
              <span class="rv__quiet"><bdi dir="ltr">{{ c.building_id ?? '—' }}</bdi> · <Qty :value="c.roof_height_m" unit="m" /> · {{ cat(c.height_category) }}</span>
            </label>
          </div>
        </fieldset>
        <div class="rv__fields">
          <EngField :model-value="form.interference_activity" :label="t('planning.reeval.load')" :step="0.05" :error="fieldError('interference_activity')" testid="reeval-load" @update:model-value="(v) => setValue('interference_activity', v)" />
          <EngField :model-value="form.coverage_threshold" :label="t('planning.reeval.threshold')" unit="dB" :step="0.5" :error="fieldError('coverage_threshold')" testid="reeval-threshold" @update:model-value="(v) => setValue('coverage_threshold', v)" />
          <EngField :model-value="form.target" :label="t('planning.reeval.target')" :step="0.01" :error="fieldError('target')" testid="reeval-target" @update:model-value="(v) => setValue('target', v)" />
        </div>
        <p class="at-note">
          {{ t('planning.reeval.ranges', { load: (ranges.interference_activity ?? []).join('–'), threshold: (ranges.coverage_threshold ?? []).join('–').replace(/-(?=\d)/g, '−'), target: (ranges.coverage_target ?? []).join('–') }) }}
        </p>
        <p v-if="changed.some((c) => c !== 'sites')" class="at-callout rv__sens" data-testid="reeval-sensitivity-note">{{ t('planning.reeval.sensitivityNote') }}</p>
        <div class="rv__actions">
          <ExplainedAction v-slot="{ disabled }" :reason="blocked">
            <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="disabled || busy" :aria-busy="busy" data-testid="reeval-run" @click="evaluate">
              <span v-if="busy" class="rv__spin at-spin" aria-hidden="true" />{{ t('planning.reeval.run') }}
            </button>
          </ExplainedAction>
          <button type="button" class="at-btn at-btn--quiet at-btn--sm" :disabled="!changed.length && !result" @click="reset">{{ t('planning.reeval.reset') }}</button>
        </div>
        <p v-if="failure" class="at-callout at-callout--bad" role="alert">{{ failure }}</p>
      </template>
    </section>

    <section class="rv__result" :aria-label="t('planning.reeval.result')" aria-live="polite">
      <StateBlock v-if="!result" kind="empty" :title="t('planning.reeval.noneTitle')" :text="t('planning.reeval.none')" compact plain />
      <div v-else class="rv__out" data-testid="reeval-result">
        <div class="rv__badges">
          <ClassificationBadge :result="result.classification.result" :label="result.classification.label" />
          <span class="at-tag">{{ t('planning.reeval.cacheLabel') }}</span>
          <span v-if="result.sensitivity" class="at-tag rv__sens-tag" data-testid="reeval-sensitivity">{{ t('planning.reeval.isSensitivity', { items: Object.keys(result.overrides).join(', ') }) }}</span>
        </div>
        <div class="rv__figures" data-testid="reeval-metrics">
          <KeyFigure :label="t('planning.reeval.coverage')" :value="pct(result.network.coverage_fraction)" unit="%" />
          <KeyFigure :label="t('planning.reeval.sinr')" :value="num(result.network.sinr_db_median)" unit="dB" size="md" />
          <KeyFigure :label="t('planning.reeval.rateP5')" :value="mbps(result.network.rate_p5_bps)" unit="Mbit/s" size="md" />
          <KeyFigure :label="t('planning.reeval.interference')" :value="pct(result.network.interference_limited_share, 0)" unit="%" size="md" />
        </div>
        <Toggle v-model="store.showReevaluation" :label="t('planning.reeval.onMap')" show-label testid="reeval-on-map" />
        <div class="rv__greedy">
          <h4 class="rv__h">{{ t('planning.reeval.greedy') }}</h4>
          <p>
            <bdi dir="ltr" class="rv__id" data-testid="reeval-greedy-selected">{{ result.greedy.selected.join(', ') || '—' }}</bdi>
            → <Qty :value="pct(result.greedy.coverage_after.at(-1))" unit="%" />
            <span :class="result.greedy.target_reached ? 'rv__ok' : 'rv__warn'"> · {{ result.greedy.target_reached ? t('planning.auto.reached') : t('planning.auto.notReached') }}</span>
            <template v-if="result.greedy.stopped_because !== 'target reached'"> · <bdi :dir="ui.lang === 'ar' && result.greedy.stopped_because_ar !== result.greedy.stopped_because ? 'auto' : 'ltr'">{{ reason(result) }}</bdi></template>
          </p>
          <p v-if="result.greedy.degrading_additions.length" class="at-note at-note--warn">{{ t('planning.auto.degrading', { n: result.greedy.degrading_additions.length }) }}</p>
          <p class="at-note">{{ t('planning.greedyNote') }}</p>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.rv {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr);
  min-block-size: 0;
  font-size: 0.8125rem;
}
.rv__form,
.rv__result {
  display: grid;
  align-content: start;
  gap: 10px;
  min-block-size: 0;
  min-inline-size: 0;
  padding: 12px 14px 16px;
  overflow: auto;
}
.rv__form {
  border-inline-end: 1px solid rgb(var(--v-theme-border));
}
.rv__source {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr);
  gap: 10px;
}
.rv__repro {
  font-weight: 500;
  line-height: 1.45;
}
.rv__ok {
  color: rgb(var(--v-theme-success));
}
.rv__warn {
  color: rgb(var(--v-theme-warning));
}
.rv__today {
  display: inline-flex;
  gap: 4px;
  margin-inline-end: 10px;
}
.rv__id {
  font-weight: 500;
}
.rv__quiet {
  overflow: hidden;
  font-size: 0.75rem;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-3));
}
.rv__sites {
  min-inline-size: 0;
  margin: 0;
  padding: 0;
  border: 0;
}
.rv__legend {
  display: flex;
  gap: 8px;
  padding: 0;
  margin-block-end: 6px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.rv__count {
  color: rgb(var(--v-theme-ink-3));
}
.rv__checks {
  display: grid;
  gap: 2px;
  max-block-size: 9.5rem;
  overflow: auto;
  padding: 4px;
  border-radius: 8px;
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.rv__check {
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  min-block-size: 28px;
  padding-inline: 6px;
  border-radius: 6px;
  cursor: pointer;
}
.rv__check:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.rv__check input {
  flex: none;
  inline-size: 15px;
  block-size: 15px;
  accent-color: rgb(var(--v-theme-ink));
}
.rv__fields {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.rv__sens {
  color: rgb(var(--v-theme-class-sensitivity));
  background: rgba(var(--v-theme-class-sensitivity), 0.07);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-class-sensitivity), 0.3);
}
.rv__sens-tag {
  color: rgb(var(--v-theme-class-sensitivity));
  background: rgba(var(--v-theme-class-sensitivity), 0.08);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-class-sensitivity), 0.45);
}
.rv__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.rv__spin {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  border: 2px solid rgba(var(--v-theme-on-primary), 0.35);
  border-block-start-color: rgb(var(--v-theme-on-primary));
}
.rv__out {
  display: grid;
  gap: 12px;
}
.rv__badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.rv__figures {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
  gap: 12px 16px;
  padding: 12px 14px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
}
.rv__greedy {
  display: grid;
  gap: 6px;
  padding-block-start: 10px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.rv__h {
  font-size: 0.8125rem;
  font-weight: 600;
}
</style>
