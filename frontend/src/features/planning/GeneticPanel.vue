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
import Chart, { type ChartOption } from '@/components/Chart.vue'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import EngField from '@/components/EngField.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import StateBlock from '@/components/StateBlock.vue'
import { tooltip } from '@/features/analysis/chart'
import { usePlanningData } from '@/features/planning/data'
import { convergence, gaFieldValid, gaRequest, gaRows, gaSettingsValid, gaVerdict, GA_DEFAULTS, GA_LIMITS, type GaSettings } from '@/features/planning/genetic'
import { errorMessage, pct } from '@/lib/format'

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
const FIELDS: (keyof GaSettings)[] = ['seed', 'population', 'generations', 'patience', 'penalty_per_point']
const label = (k: keyof GaSettings) => t(`planning.genetic.${k === 'penalty_per_point' ? 'penalty' : k}`)
/** the field's range, as the backend checks it (the penalty's lower bound is exclusive) */
const fieldError = (k: keyof GaSettings) =>
  gaFieldValid(k, settings[k]) ? null : t(k === 'penalty_per_point' ? 'planning.genetic.rangeAbove' : 'planning.genetic.rangeOf', { min: GA_LIMITS[k][0], max: GA_LIMITS[k][1].toLocaleString('en') })
const blocked = computed(() => (busy.value ? null : !key.value ? t('planning.genetic.noPlan') : valid.value ? null : t('planning.genetic.outOfRange')))

function setField(k: keyof GaSettings, v: number | string): void {
  if (typeof v === 'number') settings[k] = v
}
function setTarget(v: number | string): void {
  if (typeof v === 'number') target.value = v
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
    error.value = errorMessage(e, t('common.offline'))
  } finally {
    busy.value = false
  }
}

const rows = computed(() => (result.value ? gaRows(result.value) : []))
const verdict = computed(() => (result.value ? gaVerdict(result.value) : null))
const option = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const r = result.value
  return {
    grid: { left: 44, right: 16, top: 32, bottom: 40 },
    xAxis: { type: 'value', name: t('planning.genetic.generation'), nameLocation: 'middle', nameGap: 24, minInterval: 1, min: 0 },
    yAxis: { type: 'value', name: t('planning.genetic.fitnessCol'), nameGap: 8, scale: true },
    tooltip: tooltip(c, { trigger: 'axis' }),
    series: r
      ? [
          {
            type: 'line' as const,
            name: t('planning.genetic.genetic'),
            step: 'end' as const,
            data: convergence(r.genetic),
            showSymbol: false,
            lineStyle: { width: 2, color: c.ink },
            itemStyle: { color: c.ink },
            markLine: {
              silent: true,
              symbol: 'none',
              lineStyle: { type: 'dashed' as const, color: c['ink-2'], width: 1 },
              label: { formatter: t('planning.genetic.greedyLine'), color: c['ink-2'], fontSize: 11, position: 'insideEndTop' as const },
              data: [{ yAxis: r.greedy.fitness }],
            },
          },
        ]
      : [],
  }
})
</script>

<template>
  <div class="ga" data-testid="plan-genetic">
    <section class="ga__form" :aria-label="t('planning.genetic.title')">
      <header class="ga__head">
        <h3 class="ga__title">{{ t('planning.genetic.title') }}</h3>
        <span v-if="result" class="at-note">{{ t('planning.genetic.candidates', { n: result.candidates }) }}</span>
      </header>
      <p class="at-callout ga__heuristic">{{ t('planning.genetic.heuristic') }}</p>
      <p class="at-note">{{ t('planning.genetic.fitness') }}</p>
      <StateBlock v-if="!key" kind="empty" :title="t('planning.genetic.noPlan')" compact plain />
      <template v-else>
        <div class="ga__fields">
          <EngField :model-value="target" :label="t('planning.genetic.target')" :step="0.01" :error="targetOk ? null : t('planning.genetic.targetRange')" testid="ga-target" @update:model-value="setTarget" />
          <EngField
            v-for="k in FIELDS"
            :key="k"
            :model-value="settings[k]"
            :label="label(k)"
            :integer="k !== 'penalty_per_point'"
            :error="fieldError(k)"
            :testid="`ga-${k}`"
            @update:model-value="(v) => setField(k, v)"
          />
        </div>
        <div>
          <ExplainedAction v-slot="{ disabled }" :reason="blocked">
            <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="disabled || busy" :aria-busy="busy" data-testid="ga-run" @click="run">
              <span v-if="busy" class="ga__spin at-spin" aria-hidden="true" />{{ t('planning.genetic.run') }}
            </button>
          </ExplainedAction>
        </div>
      </template>
      <p v-if="error" class="at-callout at-callout--bad" role="alert" data-testid="ga-error">{{ t('planning.genetic.failed', { message: error }) }}</p>

      <div v-if="result" class="ga__result" data-testid="ga-result" :data-verdict="verdict">
        <p class="ga__verdict" :class="`ga__verdict--${verdict}`" data-testid="ga-verdict">{{ t(`planning.genetic.${verdict}`) }}</p>
        <table class="at-table at-table--compact">
          <caption class="tw:sr-only">{{ t('planning.genetic.title') }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('planning.genetic.arm') }}</th>
              <th scope="col" class="num">{{ t('planning.genetic.sites') }}</th>
              <th scope="col" class="num">{{ t('planning.genetic.coverage') }} <span class="ga__unit">%</span></th>
              <th scope="col" class="num">{{ t('planning.genetic.fitnessCol') }}</th>
              <th scope="col" class="num">{{ t('planning.genetic.generationsCol') }}</th>
              <th scope="col" class="num">{{ t('planning.genetic.evaluations') }}</th>
              <th scope="col" class="num">{{ t('planning.genetic.seconds') }} <span class="ga__unit">s</span></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.arm" :data-testid="`ga-row-${r.arm}`">
              <th scope="row" class="ga__arm">{{ t(`planning.genetic.${r.arm}`) }}</th>
              <td class="num ga__strong" data-testid="ga-sites">{{ r.sites }}</td>
              <td class="num"><bdi dir="ltr">{{ pct(r.coverage) ?? '—' }}</bdi></td>
              <td class="num" data-testid="ga-fitness">{{ r.fitness.toFixed(2) }}</td>
              <td class="num">{{ r.generations ?? '—' }}</td>
              <td class="num">{{ r.evaluations ?? '—' }}</td>
              <td class="num">{{ r.seconds == null ? '—' : r.seconds.toFixed(2) }}</td>
            </tr>
          </tbody>
        </table>
        <p v-for="r in rows" :key="`sel-${r.arm}`" class="ga__sel">
          <span class="ga__quiet">{{ t(`planning.genetic.${r.arm}`) }} · {{ t('planning.genetic.selected') }}:</span>
          <bdi dir="ltr" class="ga__ids" :data-testid="`ga-selected-${r.arm}`">{{ r.selected.join(', ') || '—' }}</bdi>
        </p>
        <p class="at-note">
          {{ t('planning.genetic.stopped') }}: <bdi dir="ltr">{{ result.genetic.stopped_because }}</bdi> ·
          {{ t('planning.genetic.seedNote', { seed: result.genetic.params?.seed ?? '—' }) }}
        </p>
        <p v-if="Object.keys(result.overrides).length" class="at-note at-note--warn">{{ t('planning.genetic.overrides') }}</p>
        <div class="ga__badges">
          <ClassificationBadge :result="result.classification.result" />
          <span class="at-note">{{ t('planning.genetic.cache') }}</span>
        </div>
      </div>
    </section>
    <figure class="ga__fig">
      <figcaption class="ga__cap">{{ t('planning.genetic.convergence') }}</figcaption>
      <Chart v-if="result" :option="option" class="ga__chart" export-name="genetic-convergence" :label="t('planning.genetic.convergence')" />
      <StateBlock v-else kind="empty" :title="t('planning.genetic.noResult')" compact plain />
    </figure>
  </div>
</template>

<style scoped>
.ga {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  min-block-size: 0;
  font-size: 0.8125rem;
}
.ga__form {
  display: grid;
  align-content: start;
  gap: 10px;
  min-block-size: 0;
  min-inline-size: 0;
  padding: 12px 14px 16px;
  overflow: auto;
  border-inline-end: 1px solid rgb(var(--v-theme-border));
}
.ga__head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.ga__title {
  font-size: 0.8125rem;
  font-weight: 600;
}
.ga__heuristic {
  font-size: 0.75rem;
}
.ga__fields {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(108px, 1fr));
  gap: 10px;
}
.ga__spin {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  border: 2px solid rgba(var(--v-theme-on-primary), 0.35);
  border-block-start-color: rgb(var(--v-theme-on-primary));
}
.ga__result {
  display: grid;
  gap: 8px;
  padding-block-start: 10px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.ga__verdict {
  font-weight: 600;
  color: rgb(var(--v-theme-ink-2));
}
.ga__verdict--better {
  color: rgb(var(--v-theme-success));
}
.ga__verdict--worse {
  color: rgb(var(--v-theme-error));
}
.ga__unit {
  font-weight: 500;
}
.ga__arm {
  position: static;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
  background: transparent;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.ga__strong {
  font-weight: 600;
}
.ga__sel {
  font-size: 0.75rem;
}
.ga__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.ga__ids {
  margin-inline-start: 4px;
  font-weight: 500;
}
.ga__badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.ga__fig {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-block-size: 0;
  min-inline-size: 0;
  margin: 0;
  padding: 10px 12px 8px;
}
.ga__cap {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.ga__chart {
  flex: 1;
  min-block-size: 140px;
}
</style>
