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
import RecordedDoc from '@/features/analysis/RecordedDoc.vue'
import '@/features/analysis/sheet.css'

const { t } = useI18n()
const engine = useGetEngineExperiments({ query: { staleTime: 60_000 } })
const records = useGetValidationRecords({ query: { staleTime: 60_000 } })
const KINDS = ['near_site', 'antenna_placement', 'backend_agreement', 'convergence'] as const
const notes = computed(() => (records.data.value ?? null) as Record<(typeof KINDS)[number], RecordedNote[]> | null)
</script>

<template>
  <div data-testid="validation-records">
    <section class="tw:border-b tw:border-line" aria-labelledby="val-engine">
      <h2 id="val-engine" class="an-sect">{{ t('analysis.validation.engine.title') }}</h2>
      <p v-if="engine.isPending.value" class="tw:px-4 tw:pb-3 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <table v-else class="an-table" data-testid="engine-experiments">
        <thead>
          <tr>
            <th class="tw:w-[14rem]">{{ t('analysis.validation.engine.experiment') }}</th>
            <th class="tw:w-[9rem]">{{ t('analysis.validation.engine.passed') }}</th>
            <th>{{ t('analysis.validation.engine.note') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="e in engine.data.value?.experiments ?? []" :key="e.id">
            <td class="tw:font-medium"><bdi dir="ltr" lang="en">{{ e.experiment }}</bdi></td>
            <td>
              <span v-if="!e.recorded" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-ink-3"><CircleMinus :size="13" aria-hidden="true" />{{ t('analysis.validation.engine.notRecorded') }}</span>
              <span v-else-if="e.passed" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-ok"><CircleCheck :size="13" aria-hidden="true" />{{ t('common.yes') }}</span>
              <span v-else-if="e.passed === false" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-bad"><CircleX :size="13" aria-hidden="true" />{{ t('common.no') }}</span>
              <span v-else class="tw:text-ink-3">—</span>
            </td>
            <td class="tw:whitespace-normal tw:text-ink-2"><bdi dir="ltr" lang="en">{{ e.note || '—' }}</bdi></td>
          </tr>
        </tbody>
      </table>
      <p class="tw:px-4 tw:py-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.validation.engine.note2') }}</p>
    </section>

    <section v-for="k in KINDS" :key="k" class="tw:border-b tw:border-line tw:pb-3" :aria-labelledby="`val-${k}`" :data-testid="`record-${k}`">
      <h2 :id="`val-${k}`" class="an-sect">{{ t(`analysis.validation.records.${k}`) }}</h2>
      <p v-if="!notes || !notes[k]?.length" class="tw:px-4 tw:text-xs tw:text-ink-3">{{ t('analysis.validation.records.none') }}</p>
      <details v-for="n in notes?.[k] ?? []" :key="n.path" class="tw:px-4 tw:py-1">
        <summary class="tw:cursor-pointer tw:text-xs tw:text-ink-2"><bdi dir="ltr" class="mono">{{ n.folder }}/{{ n.file }}</bdi></summary>
        <RecordedDoc class="tw:mt-2" :blocks="n.blocks" :source="n.path" />
      </details>
    </section>
  </div>
</template>
