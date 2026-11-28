<script setup lang="ts">
/**
 * One parameter with its sources (P17): value, unit, status, research-baseline state, justification and the
 * registry entries it cites, from GET /parameters/{entity}/{field}. Reusable wherever a radio parameter is shown
 * (Studio settings can open it with the parameter's entity and field).
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetParameterSource } from '@/api/generated/catalog/catalog'
import QueryState from '@/features/projects/QueryState.vue'
import SourceList from '@/features/reports/SourceList.vue'
import { valueText } from '@/features/reports/exports'

const props = defineProps<{ entity: string; field: string }>()
const { t } = useI18n()
const q = useGetParameterSource(computed(() => props.entity), computed(() => props.field), {
  query: { enabled: computed(() => !!props.entity && !!props.field), staleTime: 5 * 60_000 },
})
const p = computed(() => q.data.value ?? null)
</script>

<template>
  <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!p" :empty-text="t('reports.params.none')" compact @retry="q.refetch()">
    <div v-if="p" class="tw:grid tw:gap-2 tw:text-xs" data-testid="source-panel">
      <h3 class="tw:font-semibold tw:text-ink"><bdi dir="ltr" class="mono">{{ p.field }}</bdi></h3>
      <dl class="an-kv">
        <dt>{{ t('reports.params.value') }}</dt>
        <dd><bdi dir="ltr" class="num">{{ valueText(p.value) }}</bdi> <bdi dir="ltr" class="tw:text-ink-3">{{ p.unit }}</bdi></dd>
        <dt>{{ t('reports.params.status') }}</dt>
        <dd><bdi dir="ltr" lang="en">{{ p.status }}</bdi></dd>
        <template v-if="p.configuration">
          <dt>{{ t('reports.params.configuration') }}</dt>
          <dd><bdi dir="ltr" lang="en">{{ p.configuration }}</bdi></dd>
        </template>
        <template v-if="p.approved_by">
          <dt>{{ t('reports.params.approvedBy') }}</dt>
          <dd><bdi dir="ltr" lang="en">{{ p.approved_by }}</bdi></dd>
        </template>
        <dt>{{ t('reports.params.file') }}</dt>
        <dd><bdi dir="ltr" class="mono">{{ p.file }}</bdi></dd>
      </dl>
      <p v-if="p.justification" class="tw:text-2xs tw:text-ink-2" dir="ltr" lang="en">{{ p.justification }}</p>
      <p v-if="p.extra?.caveat" class="tw:text-2xs tw:text-warn" dir="ltr" lang="en">{{ p.extra.caveat }}</p>
      <h4 class="tw:text-2xs tw:font-semibold tw:text-ink-3">{{ t('reports.params.sources') }}</h4>
      <SourceList :sources="p.sources" />
      <p class="tw:text-2xs tw:text-ink-3">{{ t('reports.params.recordedEnglish') }}</p>
    </div>
  </QueryState>
</template>
