<script setup lang="ts">
/**
 * Scientific validation › engine and records (legacy Validation page): the Phase 0 engine experiments E1–E5 as
 * recorded (a missing record says so), the near-site diagnosis, the antenna-placement experiment, the CPU/GPU
 * agreement and the ray-count convergence summaries. Each is its own evidence; none is a validation of a run.
 */
import { CircleCheck, CircleMinus, CircleX } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetEngineExperiments, useGetValidationRecords } from '@/api/generated/analysis/analysis'
import type { RecordedNote } from '@/api/generated/model'
import StateBlock from '@/components/StateBlock.vue'
import AnSection from '@/features/analysis/AnSection.vue'
import RecordedDoc from '@/features/analysis/RecordedDoc.vue'
import { errorMessage } from '@/lib/format'

const { t } = useI18n()
const engine = useGetEngineExperiments({ query: { staleTime: 60_000 } })
const records = useGetValidationRecords({ query: { staleTime: 60_000 } })
const KINDS = ['near_site', 'antenna_placement', 'backend_agreement', 'convergence'] as const
const notes = computed(() => (records.data.value ?? null) as Record<(typeof KINDS)[number], RecordedNote[]> | null)
const fail = (e: unknown) => (e ? errorMessage(e, t('common.offline')) : null)
</script>

<template>
  <AnSection id="val-engine" :title="t('analysis.validation.engine.title')" testid="validation-records">
    <StateBlock v-if="engine.isPending.value" kind="loading" :title="t('analysis.validation.engine.loading')" compact plain />
    <StateBlock v-else-if="engine.error.value" kind="error" :title="t('analysis.validation.engine.failed')" :text="fail(engine.error.value)" compact />
    <div v-else class="vr__scroll">
      <table class="at-table at-table--compact" data-testid="engine-experiments">
        <caption class="tw:sr-only">{{ t('analysis.validation.engine.title') }}</caption>
        <thead>
          <tr>
            <th scope="col">{{ t('analysis.validation.engine.experiment') }}</th>
            <th scope="col">{{ t('analysis.validation.engine.passed') }}</th>
            <th scope="col">{{ t('analysis.validation.engine.note') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="e in engine.data.value?.experiments ?? []" :key="e.id">
            <td class="vr__exp"><bdi dir="ltr" lang="en">{{ e.experiment }}</bdi></td>
            <td class="vr__state">
              <span v-if="!e.recorded" class="vr__mark vr__mark--none"><CircleMinus :size="14" aria-hidden="true" />{{ t('analysis.validation.engine.notRecorded') }}</span>
              <span v-else-if="e.passed" class="vr__mark vr__mark--ok"><CircleCheck :size="14" aria-hidden="true" />{{ t('common.yes') }}</span>
              <span v-else-if="e.passed === false" class="vr__mark vr__mark--bad"><CircleX :size="14" aria-hidden="true" />{{ t('common.no') }}</span>
              <span v-else class="vr__mark vr__mark--none">—</span>
            </td>
            <td class="vr__note"><bdi dir="ltr" lang="en">{{ e.note || '—' }}</bdi></td>
          </tr>
        </tbody>
      </table>
    </div>
    <template #notes><p>{{ t('analysis.validation.engine.note2') }}</p></template>
  </AnSection>

  <AnSection v-for="k in KINDS" :id="`val-${k}`" :key="k" :title="t(`analysis.validation.records.${k}`)" :testid="`record-${k}`">
    <StateBlock v-if="records.isPending.value" kind="loading" :title="t('analysis.validation.engine.loading')" compact plain />
    <StateBlock v-else-if="records.error.value" kind="error" :title="t('analysis.validation.records.failed')" :text="fail(records.error.value)" compact />
    <p v-else-if="!notes || !notes[k]?.length" class="at-note">{{ t('analysis.validation.records.none') }}</p>
    <div v-else class="vr__notes">
      <details v-for="n in notes[k]" :key="n.path" class="vr__doc">
        <summary><bdi dir="ltr">{{ n.folder }}/{{ n.file }}</bdi></summary>
        <RecordedDoc class="vr__body" :blocks="n.blocks" :source="n.path" />
      </details>
    </div>
  </AnSection>
</template>

<style scoped>
.vr__scroll {
  overflow-x: auto;
}
.vr__exp {
  inline-size: 15rem;
  font-weight: 500;
  vertical-align: top;
}
.vr__state {
  inline-size: 9rem;
  vertical-align: top;
  white-space: nowrap;
}
.vr__note {
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-2));
}
.vr__mark {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-weight: 500;
}
.vr__mark--ok {
  color: rgb(var(--v-theme-success));
}
.vr__mark--bad {
  color: rgb(var(--v-theme-error));
}
.vr__mark--none {
  color: rgb(var(--v-theme-ink-3));
}
.vr__notes {
  display: grid;
  gap: 4px;
}
.vr__doc {
  border-radius: 8px;
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.vr__doc[open] {
  background: rgb(var(--v-theme-surface-bright));
}
.vr__doc summary {
  padding: 8px 12px;
  cursor: pointer;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  overflow-wrap: anywhere;
}
.vr__doc summary:hover {
  color: rgb(var(--v-theme-ink));
}
.vr__body {
  padding: 4px 12px 12px;
}
</style>
