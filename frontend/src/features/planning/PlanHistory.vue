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
import Qty from '@/components/Qty.vue'
import { downloadFile } from '@/features/analysis/data'
import { usePlanningData } from '@/features/planning/data'
import { historySteps } from '@/features/planning/reevaluate'

const { t } = useI18n()
const d = usePlanningData()
const runId = computed(() => d.plan.value?.run_id ?? '')
const history = useGetPlanHistory(runId, { query: { enabled: computed(() => !!runId.value), staleTime: Infinity } })
const steps = computed(() => (history.data.value && d.band.value ? historySteps(history.data.value.rows, d.band.value.scenario_id) : []))
const pct = (v: number) => (v * 100).toFixed(1)
const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toFixed(1)}`
const failed = ref<string | null>(null)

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
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col tw:text-xs" data-testid="plan-history">
    <div class="tw:flex tw:h-[30px] tw:shrink-0 tw:items-center tw:gap-2 tw:border-b tw:border-line tw:px-3 tw:text-2xs">
      <span class="tw:font-semibold tw:text-ink-2">{{ t('planning.history.title') }}</span>
      <bdi v-if="history.data.value?.recorded_label" dir="ltr" lang="en" class="tw:truncate tw:text-ink-3">{{ history.data.value.recorded_label }}</bdi>
      <v-btn v-if="history.data.value?.file" size="x-small" variant="text" class="tw:ms-auto" :prepend-icon="Download" data-testid="plan-history-download" @click="download">selection_history.csv</v-btn>
    </div>
    <div class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <p v-if="history.isPending.value" class="tw:p-3 tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <p v-else-if="failed" class="tw:p-3 tw:text-bad" role="alert">{{ failed }}</p>
      <p v-else-if="!steps.length" class="tw:p-3 tw:text-ink-3">{{ t('planning.steps.empty') }}</p>
      <table v-else class="tbl tw:w-full">
        <thead class="tw:sticky tw:top-0 tw:bg-surface-variant tw:text-ink-2">
          <tr>
            <th class="tw:ps-3 tw:pe-2 tw:py-1 tw:text-end tw:font-medium">{{ t('planning.steps.step') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('planning.steps.before') }}</th>
            <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('planning.history.evaluated') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in steps" :key="s.step">
            <td class="tw:ps-3 tw:pe-2 tw:py-1 tw:text-end tw:align-top"><span class="num">{{ s.step }}</span></td>
            <td class="tw:px-2 tw:text-end tw:align-top"><Qty :value="pct(s.before)" unit="%" /></td>
            <td class="tw:px-2 tw:py-1">
              <span
                v-for="c in s.candidates"
                :key="c.candidate"
                class="cand tw:me-1 tw:mb-0.5 tw:inline-flex tw:items-center tw:gap-1 tw:rounded-sm tw:px-1"
                :class="{ 'cand--on': c.selected, 'cand--bad': c.change < 0 }"
                :title="`${c.candidate}: ${signed(c.change)} pt`"
              >
                <bdi dir="ltr" class="mono">{{ c.candidate }}</bdi><Qty :value="pct(c.coverage)" unit="%" />
              </span>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="tw:px-3 tw:py-2 tw:text-2xs tw:text-ink-3">{{ t('planning.history.note') }}</p>
    </div>
  </div>
</template>

<style scoped>
.tbl td,
.tbl th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.cand {
  border: 1px solid rgb(var(--v-theme-border));
  font-size: 0.6875rem;
}
.cand--on {
  border-color: rgb(var(--v-theme-primary));
  background: rgb(var(--v-theme-primary) / 0.1);
  font-weight: 600;
}
.cand--bad {
  color: rgb(var(--v-theme-error));
}
</style>
