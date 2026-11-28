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
import { ApiError } from '@/api/http'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import { usePlanningData } from '@/features/planning/data'
import { changedValues, formFromDefaults, inRange, type ReevaluationForm } from '@/features/planning/reevaluate'
import { usePlanningStore } from '@/features/planning/store'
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
const sourceValue = computed({ get: () => store.reevalRunId ?? '', set: (v: string) => (store.reevalRunId = v || null) })
const carrierOptions = computed(() => (source.value?.carriers ?? []).map((c) => ({ value: c.id, title: `${(c.frequency_hz / 1e9).toFixed(c.frequency_hz % 1e8 === 0 ? 1 : 2)} GHz · ${c.id}` })))
const todays = computed(() => Object.entries((defaults.data.value?.todays_values ?? {}) as Record<string, { recorded: unknown; today: unknown }>))
const defaults = useGetReevaluationDefaults(runId, band, { query: { enabled: computed(() => !!runId.value && !!band.value), staleTime: Infinity, retry: false } })

const form = ref<ReevaluationForm | null>(null)
watch(
  () => defaults.data.value,
  (v) => {
    form.value = v ? formFromDefaults(v) : null
    result.value = null
  },
  { immediate: true },
)
const result = ref<Reevaluation | null>(null)
const busy = ref(false)
const failure = ref<string | null>(null)

const ranges = computed(() => defaults.data.value?.ranges ?? {})
const valid = computed(() => {
  const f = form.value
  if (!f || !f.sites.length) return false
  return inRange(f.interference_activity, ranges.value.interference_activity) && inRange(f.coverage_threshold, ranges.value.coverage_threshold) && inRange(f.target, ranges.value.coverage_target)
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
    failure.value = e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)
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
const pct = (v: unknown, digits = 1) => (typeof v === 'number' ? (v * 100).toFixed(digits) : null)
const num = (v: unknown, digits = 1) => (typeof v === 'number' ? v.toFixed(digits) : null)
const mbps = (v: unknown) => (typeof v === 'number' ? (v / 1e6).toFixed(1) : null)
const cat = (c: string | null | undefined) => (c && te(`studyArea.category.${c}`) ? t(`studyArea.category.${c}`) : (c ?? '—'))
const loadError = computed(() => {
  const e = defaults.error.value
  return e ? (e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)) : null
})
const reason = (r: Reevaluation) => (ui.lang === 'ar' ? (r.greedy.stopped_because_ar ?? r.greedy.stopped_because) : r.greedy.stopped_because)
</script>

<template>
  <div class="tw:grid tw:h-full tw:min-h-0 tw:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] tw:text-xs" data-testid="reevaluate">
    <section class="tw:min-h-0 tw:overflow-auto tw:border-e tw:border-line tw:p-3" :aria-label="t('planning.reeval.title')">
      <div v-if="networkRuns.length" class="tw:mb-2 tw:grid tw:grid-cols-[minmax(0,1fr)_auto] tw:gap-2">
        <v-select v-model="sourceValue" :items="sourceOptions" item-title="title" item-value="value" density="compact" hide-details :label="t('planning.reeval.source')" data-testid="reeval-source" />
        <v-select v-if="source" v-model="store.reevalCarrier" :items="carrierOptions" item-title="title" item-value="value" density="compact" hide-details :label="t('planning.band')" class="tw:min-w-[10rem]" data-testid="reeval-carrier" />
      </div>
      <p v-if="!runId" class="tw:text-ink-3">{{ t('planning.noPlanSelected') }}</p>
      <p v-else-if="defaults.isPending.value" class="tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <p v-else-if="loadError" class="tw:text-bad" role="alert" data-testid="reeval-refused">{{ t('planning.reeval.refused', { message: loadError }) }}</p>
      <template v-else-if="defaults.data.value && form">
        <p class="tw:mb-2 tw:flex tw:flex-wrap tw:items-center tw:gap-2" data-testid="reeval-reproduction">
          <span :class="defaults.data.value.reproduction.exact ? 'tw:text-ok' : 'tw:text-warn'">
            {{ defaults.data.value.reproduction.exact ? t('planning.reeval.reproduced', { n: defaults.data.value.reproduction.compared.length }) : t('planning.reeval.notReproduced', { items: defaults.data.value.reproduction.differing.join(', ') || defaults.data.value.reproduction.error || '—' }) }}
          </span>
        </p>
        <p v-if="todays.length" class="tw:mb-2 tw:text-warn" data-testid="reeval-todays-values">
          {{ t('planning.reeval.todaysValues') }}
          <span v-for="[k, v] in todays" :key="k" class="tw:me-2 tw:inline-flex tw:gap-1"><bdi dir="ltr" class="mono">{{ k }}</bdi> <bdi dir="ltr" class="num">{{ v.recorded }} → {{ v.today }}</bdi></span>
        </p>
        <p v-else-if="defaults.data.value.parameter_changes.states?.length" class="tw:mb-2 tw:text-2xs tw:text-ink-3">{{ t('planning.reeval.statesChanged', { n: defaults.data.value.parameter_changes.states.length }) }}</p>

        <fieldset class="tw:mb-2">
          <legend class="tw:mb-1 tw:font-semibold tw:text-ink-2">{{ t('planning.reeval.sites') }}</legend>
          <div class="tw:grid tw:max-h-40 tw:gap-0.5 tw:overflow-auto">
            <label v-for="c in defaults.data.value.candidates" :key="c.candidate_id" class="tw:flex tw:items-center tw:gap-2">
              <input type="checkbox" :checked="form.sites.includes(c.candidate_id)" :data-testid="`reeval-site-${c.candidate_id}`" @change="toggleSite(c.candidate_id, ($event.target as HTMLInputElement).checked)" />
              <bdi dir="ltr" class="mono">{{ c.candidate_id }}</bdi>
              <span class="tw:truncate tw:text-2xs tw:text-ink-3"><bdi dir="ltr" class="mono">{{ c.building_id ?? '—' }}</bdi> · <Qty :value="c.roof_height_m" unit="m" /> · {{ cat(c.height_category) }}</span>
            </label>
          </div>
        </fieldset>
        <div class="tw:grid tw:grid-cols-3 tw:gap-2">
          <v-text-field v-model.number="form.interference_activity" type="number" :step="0.05" density="compact" hide-details :label="t('planning.reeval.load')" dir="ltr" data-testid="reeval-load" />
          <v-text-field v-model.number="form.coverage_threshold" type="number" :step="0.5" density="compact" hide-details :label="t('planning.reeval.threshold')" suffix="dB" dir="ltr" data-testid="reeval-threshold" />
          <v-text-field v-model.number="form.target" type="number" :step="0.01" density="compact" hide-details :label="t('planning.reeval.target')" dir="ltr" data-testid="reeval-target" />
        </div>
        <p class="tw:mt-1 tw:text-2xs tw:text-ink-3">
          {{ t('planning.reeval.ranges', { load: (ranges.interference_activity ?? []).join('–'), threshold: (ranges.coverage_threshold ?? []).join('–'), target: (ranges.coverage_target ?? []).join('–') }) }}
        </p>
        <p v-if="changed.some((c) => c !== 'sites')" class="tw:mt-1 tw:text-2xs tw:text-class-sensitivity" data-testid="reeval-sensitivity-note">{{ t('planning.reeval.sensitivityNote') }}</p>
        <div class="tw:mt-2 tw:flex tw:gap-2">
          <v-btn size="small" color="primary" variant="flat" :loading="busy" :disabled="!valid" data-testid="reeval-run" @click="evaluate">{{ t('planning.reeval.run') }}</v-btn>
          <v-btn size="small" variant="text" :disabled="!changed.length && !result" @click="reset">{{ t('planning.reeval.reset') }}</v-btn>
        </div>
        <p v-if="!valid" class="tw:mt-1 tw:text-2xs tw:text-bad">{{ t('planning.reeval.invalid') }}</p>
        <p v-if="failure" class="tw:mt-1 tw:text-bad" role="alert">{{ failure }}</p>
      </template>
    </section>

    <section class="tw:min-h-0 tw:overflow-auto tw:p-3" :aria-label="t('planning.reeval.result')">
      <p v-if="!result" class="tw:text-ink-3">{{ t('planning.reeval.none') }}</p>
      <div v-else class="tw:grid tw:gap-2" data-testid="reeval-result">
        <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
          <ClassificationBadge :result="result.classification.result" :label="result.classification.label" />
          <span class="tw:text-2xs tw:text-ink-3">{{ t('planning.reeval.cacheLabel') }}</span>
          <span v-if="result.sensitivity" class="tw:text-2xs tw:text-class-sensitivity" data-testid="reeval-sensitivity">{{ t('planning.reeval.isSensitivity', { items: Object.keys(result.overrides).join(', ') }) }}</span>
        </div>
        <dl class="tw:grid tw:grid-cols-4 tw:gap-2" data-testid="reeval-metrics">
          <div><dt class="tw:text-ink-3">{{ t('planning.reeval.coverage') }}</dt><dd class="tw:font-semibold"><Qty :value="pct(result.network.coverage_fraction)" unit="%" /></dd></div>
          <div><dt class="tw:text-ink-3">{{ t('planning.reeval.sinr') }}</dt><dd><Qty :value="num(result.network.sinr_db_median)" unit="dB" /></dd></div>
          <div><dt class="tw:text-ink-3">{{ t('planning.reeval.rateP5') }}</dt><dd><Qty :value="mbps(result.network.rate_p5_bps)" unit="Mbit/s" /></dd></div>
          <div><dt class="tw:text-ink-3">{{ t('planning.reeval.interference') }}</dt><dd><Qty :value="pct(result.network.interference_limited_share, 0)" unit="%" /></dd></div>
        </dl>
        <label class="tw:flex tw:items-center tw:gap-2 tw:text-2xs">
          <input v-model="store.showReevaluation" type="checkbox" data-testid="reeval-on-map" />
          {{ t('planning.reeval.onMap') }}
        </label>
        <div class="tw:border-t tw:border-line tw:pt-2">
          <h4 class="tw:font-semibold tw:text-ink-2">{{ t('planning.reeval.greedy') }}</h4>
          <p>
            <bdi dir="ltr" class="mono" data-testid="reeval-greedy-selected">{{ result.greedy.selected.join(', ') || '—' }}</bdi>
            → <Qty :value="pct(result.greedy.coverage_after.at(-1))" unit="%" />
            <span :class="result.greedy.target_reached ? 'tw:text-ok' : 'tw:text-warn'"> · {{ result.greedy.target_reached ? t('planning.auto.reached') : t('planning.auto.notReached') }}</span>
            <template v-if="result.greedy.stopped_because !== 'target reached'"> · <bdi :dir="ui.lang === 'ar' && result.greedy.stopped_because_ar !== result.greedy.stopped_because ? 'rtl' : 'ltr'">{{ reason(result) }}</bdi></template>
          </p>
          <p v-if="result.greedy.degrading_additions.length" class="tw:text-2xs tw:text-warn">{{ t('planning.auto.degrading', { n: result.greedy.degrading_additions.length }) }}</p>
          <p class="tw:text-2xs tw:text-ink-3">{{ t('planning.greedyNote') }}</p>
        </div>
      </div>
    </section>
  </div>
</template>
