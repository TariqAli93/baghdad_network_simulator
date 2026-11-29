<script setup lang="ts">
/**
 * The genetic algorithm seeded with the greedy on the chosen plan and band (POST /planning/genetic): the plan's
 * cached path gain only, nothing traced. Both arms on the same candidates (sites, coverage, fitness, generations,
 * evaluations, time), the convergence by generation with the greedy's fitness as a line, the seed and settings
 * recorded, the classification of the genetic selection (a custom experiment). Both are heuristics with no
 * optimality guarantee. Answers that arrive for another plan or band are ignored.
 */
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { geneticPlan } from '@/api/generated/analysis/analysis'
import type { GeneticComparison } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import { usePlanningData } from '@/features/planning/data'
import { convergence, gaRequest, gaRows, gaSettingsValid, gaVerdict, GA_DEFAULTS, GA_LIMITS, type GaSettings } from '@/features/planning/genetic'

const { t } = useI18n()
const theme = useTheme()
const d = usePlanningData()

const key = computed(() => (d.runId.value && d.band.value ? `${d.runId.value}|${d.band.value.scenario_id}` : null))
const settings = reactive<GaSettings>({ ...GA_DEFAULTS })
const target = ref<number | null>(null)
const result = ref<GeneticComparison | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)
// another plan or band: its own recorded target, no result
watch(
  key,
  () => {
    target.value = d.band.value?.target ?? null
    result.value = null
    error.value = null
  },
  { immediate: true },
)

const targetOk = computed(() => target.value !== null && Number.isFinite(target.value) && target.value > 0 && target.value <= 1)
const valid = computed(() => targetOk.value && gaSettingsValid(settings))
const fieldOk = (k: keyof GaSettings) => {
  const v = settings[k]
  const [lo, hi] = GA_LIMITS[k]
  return typeof v === 'number' && v >= lo && v <= hi
}

async function run(): Promise<void> {
  if (!key.value || !valid.value) return
  const asked = key.value
  busy.value = true
  error.value = null
  try {
    const answer = await geneticPlan({ run_id: d.runId.value!, scenario: d.band.value!.scenario_id, target: target.value, ...gaRequest(settings) })
    if (key.value !== asked) return
    result.value = answer
  } catch (e) {
    if (key.value !== asked) return
    result.value = null
    error.value = e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)
  } finally {
    busy.value = false
  }
}

const rows = computed(() => (result.value ? gaRows(result.value) : []))
const verdict = computed(() => (result.value ? gaVerdict(result.value) : null))
const pct = (v: number) => (v * 100).toFixed(1)
const option = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const r = result.value
  return {
    grid: { left: 46, right: 18, top: 28, bottom: 36 },
    legend: { top: 0 },
    xAxis: { type: 'value', name: t('planning.genetic.generation'), nameLocation: 'middle', nameGap: 22, minInterval: 1, min: 0 },
    yAxis: { type: 'value', name: t('planning.genetic.fitnessCol'), nameGap: 8, scale: true },
    tooltip: { trigger: 'axis' },
    series: r
      ? [
          {
            type: 'line' as const,
            name: t('planning.genetic.genetic'),
            step: 'end' as const,
            data: convergence(r.genetic),
            showSymbol: false,
            lineStyle: { width: 2, color: c.primary },
            itemStyle: { color: c.primary },
            markLine: {
              silent: true,
              symbol: 'none',
              lineStyle: { type: 'dashed' as const, color: c['ink-2'], width: 1 },
              label: { formatter: t('planning.genetic.greedyLine'), color: c['ink-2'], fontSize: 10, position: 'insideEndTop' as const },
              data: [{ yAxis: r.greedy.fitness }],
            },
          },
        ]
      : [],
  }
})
const FIELDS: (keyof GaSettings)[] = ['seed', 'population', 'generations', 'patience', 'penalty_per_point']
const label = (k: keyof GaSettings) => t(`planning.genetic.${k === 'penalty_per_point' ? 'penalty' : k}`)
</script>

<template>
  <div class="tw:grid tw:min-h-0 tw:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]" data-testid="plan-genetic">
    <section class="tw:grid tw:content-start tw:gap-2 tw:overflow-auto tw:border-e tw:border-line tw:p-3 tw:text-xs">
      <header class="tw:flex tw:items-baseline tw:justify-between tw:gap-2">
        <h3 class="tw:font-semibold tw:text-ink">{{ t('planning.genetic.title') }}</h3>
        <span v-if="result" class="tw:text-2xs tw:text-ink-3">{{ t('planning.genetic.candidates', { n: result.candidates }) }}</span>
      </header>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('planning.genetic.heuristic') }}</p>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('planning.genetic.fitness') }}</p>
      <p v-if="!key" class="tw:text-ink-3">{{ t('planning.genetic.noPlan') }}</p>
      <template v-else>
        <div class="tw:flex tw:flex-wrap tw:items-end tw:gap-2">
          <v-text-field
            v-model.number="target"
            type="number"
            :step="0.01"
            density="compact"
            hide-details="auto"
            :label="t('planning.genetic.target')"
            :error-messages="targetOk ? [] : [t('planning.genetic.range')]"
            class="tw:max-w-[8rem]"
            dir="ltr"
            data-testid="ga-target"
          />
          <v-text-field
            v-for="k in FIELDS"
            :key="k"
            v-model.number="settings[k]"
            type="number"
            density="compact"
            hide-details="auto"
            :label="label(k)"
            :error-messages="fieldOk(k) ? [] : [t('planning.genetic.range')]"
            class="tw:max-w-[8rem]"
            dir="ltr"
            :data-testid="`ga-${k}`"
          />
        </div>
        <div>
          <v-btn size="small" color="primary" variant="flat" :loading="busy" :disabled="!valid" data-testid="ga-run" @click="run">{{ t('planning.genetic.run') }}</v-btn>
        </div>
      </template>
      <p v-if="error" class="tw:text-bad" role="alert" data-testid="ga-error">{{ t('planning.genetic.failed', { message: error }) }}</p>

      <div v-if="result" class="tw:grid tw:gap-1.5 tw:border-t tw:border-line tw:pt-2" data-testid="ga-result" :data-verdict="verdict">
        <table class="tbl tw:w-full">
          <thead class="tw:text-ink-2">
            <tr>
              <th class="tw:text-start tw:font-medium">{{ t('planning.genetic.arm') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.genetic.sites') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.genetic.coverage') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.genetic.fitnessCol') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.genetic.generationsCol') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.genetic.evaluations') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.genetic.seconds') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.arm" :data-testid="`ga-row-${r.arm}`">
              <td>{{ t(`planning.genetic.${r.arm}`) }}</td>
              <td class="tw:text-end"><span class="num" data-testid="ga-sites">{{ r.sites }}</span></td>
              <td class="tw:text-end"><Qty :value="pct(r.coverage)" unit="%" /></td>
              <td class="tw:text-end"><span class="num" data-testid="ga-fitness">{{ r.fitness.toFixed(2) }}</span></td>
              <td class="tw:text-end"><span class="num">{{ r.generations ?? '—' }}</span></td>
              <td class="tw:text-end"><span class="num">{{ r.evaluations ?? '—' }}</span></td>
              <td class="tw:text-end"><Qty :value="r.seconds == null ? null : r.seconds.toFixed(2)" unit="s" /></td>
            </tr>
          </tbody>
        </table>
        <p :class="verdict === 'worse' ? 'tw:text-bad' : verdict === 'better' ? 'tw:text-ok' : 'tw:text-ink-2'" data-testid="ga-verdict">{{ t(`planning.genetic.${verdict}`) }}</p>
        <p v-for="r in rows" :key="`sel-${r.arm}`" class="tw:text-2xs">
          <span class="tw:text-ink-3">{{ t(`planning.genetic.${r.arm}`) }} · {{ t('planning.genetic.selected') }}:</span>
          <bdi dir="ltr" class="mono tw:ms-1" :data-testid="`ga-selected-${r.arm}`">{{ r.selected.join(', ') || '—' }}</bdi>
        </p>
        <p class="tw:text-2xs tw:text-ink-3">
          {{ t('planning.genetic.stopped') }}: <bdi dir="ltr">{{ result.genetic.stopped_because }}</bdi> ·
          {{ t('planning.genetic.seedNote', { seed: result.genetic.params?.seed ?? '—' }) }}
        </p>
        <p v-if="Object.keys(result.overrides).length" class="tw:text-2xs tw:text-warn">{{ t('planning.genetic.overrides') }}</p>
        <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
          <ClassificationBadge :result="result.classification.result" />
          <span class="tw:text-2xs tw:text-ink-3">{{ t('planning.genetic.cache') }}</span>
        </div>
      </div>
    </section>
    <figure class="tw:m-0 tw:flex tw:min-h-0 tw:min-w-0 tw:flex-col tw:p-2">
      <figcaption class="tw:px-1 tw:text-2xs tw:font-semibold tw:text-ink-2">{{ t('planning.genetic.convergence') }}</figcaption>
      <Chart v-if="result" :option="option" class="tw:min-h-0 tw:flex-1" export-name="genetic-convergence" />
    </figure>
  </div>
</template>

<style scoped>
.tbl td,
.tbl th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  padding: 2px 6px;
  white-space: nowrap;
}
</style>
