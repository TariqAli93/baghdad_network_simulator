<script setup lang="ts">
/**
 * The selection history of the chosen plan and band (selection_history.csv as recorded): at every step, every
 * candidate the greedy evaluated with the coverage the network would have with it, the chosen one marked. The file
 * itself can be downloaded unchanged.
 */
import { Download } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetPlanHistory } from '@/api/generated/analysis/analysis'
import { ApiError } from '@/api/http'
import StateBlock from '@/components/StateBlock.vue'
import { downloadFile } from '@/features/analysis/data'
import { usePlanningData } from '@/features/planning/data'
import { historySteps } from '@/features/planning/reevaluate'
import { errorMessage, pct } from '@/lib/format'

const { t } = useI18n()
const d = usePlanningData()
const runId = computed(() => d.plan.value?.run_id ?? '')
const history = useGetPlanHistory(runId, { query: { enabled: computed(() => !!runId.value), staleTime: Infinity } })
const steps = computed(() => (history.data.value && d.band.value ? historySteps(history.data.value.rows, d.band.value.scenario_id) : []))
const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toFixed(1)}`
const failed = ref<string | null>(null)
const loadError = computed(() => (history.error.value ? errorMessage(history.error.value, t('common.offline')) : null))

async function download(): Promise<void> {
  failed.value = null
  try {
    await downloadFile(`/api/v1/planning/plans/${encodeURIComponent(runId.value)}/history.csv`, 'selection_history.csv')
  } catch (e) {
    failed.value = e instanceof ApiError ? e.message : String(e)
  }
}
</script>

<template>
  <div class="ph" data-testid="plan-history">
    <div class="ph__head">
      <span class="ph__title">{{ t('planning.history.title') }}</span>
      <bdi v-if="history.data.value?.recorded_label" dir="ltr" lang="en" class="ph__label">{{ history.data.value.recorded_label }}</bdi>
      <button v-if="history.data.value?.file" type="button" class="at-btn at-btn--quiet at-btn--sm ph__dl" data-testid="plan-history-download" @click="download">
        <Download :size="14" aria-hidden="true" /><bdi dir="ltr">selection_history.csv</bdi>
      </button>
    </div>
    <div class="ph__scroll">
      <StateBlock v-if="!runId" kind="empty" :title="t('planning.noPlanSelected')" compact plain class="ph__state" />
      <StateBlock v-else-if="history.isPending.value" kind="loading" :title="t('planning.history.loading')" compact plain class="ph__state" />
      <StateBlock v-else-if="loadError" kind="error" :title="t('planning.history.failed')" :text="loadError" compact class="ph__state">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="history.refetch()">{{ t('common.retry') }}</button>
      </StateBlock>
      <StateBlock v-else-if="failed" kind="error" :title="t('planning.history.downloadFailed')" :text="failed" compact class="ph__state" />
      <StateBlock v-else-if="!steps.length" kind="empty" :title="t('planning.steps.empty')" compact plain class="ph__state" />
      <table v-else class="at-table at-table--compact">
        <caption class="tw:sr-only">{{ t('planning.history.title') }}</caption>
        <thead>
          <tr>
            <th scope="col" class="num">{{ t('planning.steps.step') }}</th>
            <th scope="col" class="num">{{ t('planning.steps.before') }} <span class="ph__unit">%</span></th>
            <th scope="col">{{ t('planning.history.evaluated') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in steps" :key="s.step">
            <td class="num ph__top">{{ s.step }}</td>
            <td class="num ph__top ph__quiet"><bdi dir="ltr">{{ pct(s.before) ?? '—' }}</bdi></td>
            <td>
              <ul class="ph__cands">
                <li
                  v-for="c in s.candidates"
                  :key="c.candidate"
                  class="ph__cand"
                  :class="{ 'ph__cand--on': c.selected, 'ph__cand--bad': c.change < 0 }"
                  :title="`${c.candidate}: ${signed(c.change)} pt`"
                >
                  <bdi dir="ltr" class="ph__cid">{{ c.candidate }}</bdi>
                  <bdi dir="ltr" class="num">{{ pct(c.coverage) ?? '—' }} %</bdi>
                  <span v-if="c.selected" class="tw:sr-only">{{ t('planning.history.chosen') }}</span>
                </li>
              </ul>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="at-note ph__note">{{ t('planning.history.note') }}</p>
    </div>
  </div>
</template>

<style scoped>
.ph {
  display: flex;
  flex-direction: column;
  min-block-size: 0;
  font-size: 0.8125rem;
}
.ph__head {
  display: flex;
  align-items: center;
  gap: 10px;
  min-block-size: 40px;
  padding: 4px 8px 4px 14px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.ph__title {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.ph__label {
  overflow: hidden;
  font-size: 0.75rem;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-3));
}
.ph__dl {
  margin-inline-start: auto;
}
.ph__scroll {
  flex: 1;
  min-block-size: 0;
  overflow: auto;
}
.ph__state {
  margin: 12px 14px;
}
.ph__unit {
  font-weight: 500;
}
.ph__top {
  vertical-align: top;
}
.ph__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.ph__cands {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.ph__cand {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 1px 8px;
  border-radius: 6px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.ph__cid {
  font-weight: 500;
}
.ph__cand--on {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-selected-bg));
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-ink));
}
.ph__cand--bad {
  color: rgb(var(--v-theme-error));
}
.ph__note {
  padding: 10px 14px 14px;
}
</style>
