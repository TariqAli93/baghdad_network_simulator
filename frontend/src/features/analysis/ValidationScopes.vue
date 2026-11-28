<script setup lang="ts">
/**
 * The validation scope of every saved run (bns.analysis.validation_scope.run_evidence): the key of its propagation
 * scope, the evidence that covers exactly that scope (MATLAB B1, final-scene convergence), what is missing, and the
 * validation state the evidence gives. Evidence of another scope never applies; radio-only changes keep it.
 */
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListValidationScopes } from '@/api/generated/analysis/analysis'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import { stamp } from '@/features/analysis/runs'
import '@/features/analysis/sheet.css'

const { t } = useI18n()
const scopes = useListValidationScopes({ query: { staleTime: 60_000 } })
const showAll = ref(false)
const rows = computed(() => {
  const all = scopes.data.value?.runs ?? []
  return showAll.value ? all : all.slice(0, 12)
})
const groups = computed(() => new Set((scopes.data.value?.runs ?? []).map((r) => r.key).filter(Boolean)).size)
</script>

<template>
  <section class="tw:pb-4" aria-labelledby="val-scopes" data-testid="validation-scopes">
    <h2 id="val-scopes" class="an-sect">{{ t('analysis.validation.scopes.title') }}</h2>
    <p class="tw:px-4 tw:text-xs tw:text-ink-2">{{ t('analysis.validation.scope.text') }}</p>
    <p v-if="scopes.isPending.value" class="tw:px-4 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
    <template v-else-if="scopes.data.value">
      <p class="tw:px-4 tw:pt-1 tw:text-2xs tw:text-ink-3">{{ t('analysis.validation.scopes.summary', { runs: scopes.data.value.runs.length, scopes: groups }) }}</p>
      <div class="tw:overflow-x-auto">
        <table class="an-table">
          <thead>
            <tr>
              <th>{{ t('analysis.runs.run') }}</th>
              <th>{{ t('analysis.validation.scopes.key') }}</th>
              <th>{{ t('analysis.validation.scopes.validation') }}</th>
              <th>{{ t('analysis.validation.scopes.missing') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.run_id">
              <td>
                <bdi dir="ltr" class="num">{{ stamp(r.created_utc) }}</bdi> <span class="tw:text-2xs tw:text-ink-3">{{ r.kind }}</span>
                <bdi dir="ltr" class="mono tw:block tw:max-w-[20rem] tw:truncate tw:text-2xs tw:text-ink-3" :title="r.run_id">{{ r.run_id }}</bdi>
              </td>
              <td><bdi dir="ltr" class="mono">{{ r.key || '—' }}</bdi></td>
              <td>
                <ClassificationBadge :result="r.result" :label="r.result" />
                <span class="tw:block tw:text-2xs" :class="r.validated ? 'tw:text-ok' : 'tw:text-ink-3'"><bdi dir="ltr" lang="en">{{ r.validation }}</bdi></span>
              </td>
              <td class="tw:whitespace-normal tw:text-2xs tw:text-ink-2"><bdi dir="ltr" lang="en">{{ r.missing.join('; ') || '—' }}</bdi></td>
            </tr>
          </tbody>
        </table>
      </div>
      <v-btn v-if="scopes.data.value.runs.length > 12" size="x-small" variant="text" class="tw:ms-3" @click="showAll = !showAll">
        {{ showAll ? t('analysis.validation.scopes.fewer') : t('analysis.validation.scopes.all', { n: scopes.data.value.runs.length }) }}
      </v-btn>
      <p class="tw:px-4 tw:pt-1 tw:text-2xs tw:text-ink-3">{{ t('analysis.validation.scopes.note') }}</p>
    </template>
  </section>
</template>
