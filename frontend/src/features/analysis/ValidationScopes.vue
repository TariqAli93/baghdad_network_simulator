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
import StateBlock from '@/components/StateBlock.vue'
import AnSection from '@/features/analysis/AnSection.vue'
import { errorMessage, stamp } from '@/lib/format'

const { t } = useI18n()
const scopes = useListValidationScopes({ query: { staleTime: 60_000 } })
const showAll = ref(false)
const rows = computed(() => {
  const all = scopes.data.value?.runs ?? []
  return showAll.value ? all : all.slice(0, 12)
})
const groups = computed(() => new Set((scopes.data.value?.runs ?? []).map((r) => r.key).filter(Boolean)).size)
const loadError = computed(() => (scopes.error.value ? errorMessage(scopes.error.value, t('common.offline')) : null))
</script>

<template>
  <AnSection id="val-scopes" :title="t('analysis.validation.scopes.title')" testid="validation-scopes">
    <p class="vs__lead">{{ t('analysis.validation.scope.text') }}</p>
    <StateBlock v-if="scopes.isPending.value" kind="loading" :title="t('analysis.validation.scopes.loading')" compact plain />
    <StateBlock v-else-if="loadError" kind="error" :title="t('analysis.validation.scopes.failed')" :text="loadError" compact>
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="scopes.refetch()">{{ t('common.retry') }}</button>
    </StateBlock>
    <template v-else-if="scopes.data.value">
      <p class="at-note">{{ t('analysis.validation.scopes.summary', { runs: scopes.data.value.runs.length, scopes: groups }) }}</p>
      <div class="vs__scroll">
        <table class="at-table at-table--compact">
          <caption class="tw:sr-only">{{ t('analysis.validation.scopes.title') }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('analysis.runs.run') }}</th>
              <th scope="col">{{ t('analysis.validation.scopes.key') }}</th>
              <th scope="col">{{ t('analysis.validation.scopes.validation') }}</th>
              <th scope="col">{{ t('analysis.validation.scopes.missing') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.run_id">
              <td class="vs__top">
                <span class="vs__run"><bdi dir="ltr" class="num vs__strong">{{ stamp(r.created_utc) }}</bdi> <span class="vs__quiet">{{ r.kind }}</span></span>
                <bdi dir="ltr" class="vs__id" :title="r.run_id">{{ r.run_id }}</bdi>
              </td>
              <td class="vs__top"><bdi dir="ltr" class="vs__key">{{ r.key || '—' }}</bdi></td>
              <td class="vs__top">
                <ClassificationBadge :result="r.result" :label="r.result" compact />
                <span class="vs__val" :class="r.validated ? 'vs__ok' : 'vs__quiet'"><bdi dir="ltr" lang="en">{{ r.validation }}</bdi></span>
              </td>
              <td class="vs__missing"><bdi dir="ltr" lang="en">{{ r.missing.join('; ') || '—' }}</bdi></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="scopes.data.value.runs.length > 12">
        <button type="button" class="at-btn at-btn--quiet at-btn--sm" :aria-expanded="showAll" @click="showAll = !showAll">
          {{ showAll ? t('analysis.validation.scopes.fewer') : t('analysis.validation.scopes.all', { n: scopes.data.value.runs.length }) }}
        </button>
      </div>
    </template>
    <template #notes><p>{{ t('analysis.validation.scopes.note') }}</p></template>
  </AnSection>
</template>

<style scoped>
.vs__lead {
  max-inline-size: 90ch;
  font-size: 0.875rem;
  line-height: 1.55;
  color: rgb(var(--v-theme-ink-2));
}
.vs__scroll {
  overflow-x: auto;
}
.vs__top {
  vertical-align: top;
}
.vs__run {
  display: block;
  white-space: nowrap;
}
.vs__strong {
  font-weight: 600;
}
.vs__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.vs__ok {
  color: rgb(var(--v-theme-success));
}
.vs__id {
  display: block;
  overflow: hidden;
  max-inline-size: 20rem;
  font-size: 0.75rem;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-3));
}
.vs__key {
  font-size: 0.75rem;
  overflow-wrap: anywhere;
}
.vs__val {
  display: block;
  margin-block-start: 4px;
  font-size: 0.75rem;
}
.vs__missing {
  min-inline-size: 16rem;
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-2));
}
</style>
