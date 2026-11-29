<script setup lang="ts">
/**
 * One parameter with its sources (P17): value, unit, status, research-baseline state, justification and the
 * registry entries it cites, from GET /parameters/{entity}/{field}. Reusable wherever a radio parameter is shown
 * (Studio settings can open it with the parameter's entity and field). Configured texts are shown as recorded.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetParameterSource } from '@/api/generated/catalog/catalog'
import StateBlock from '@/components/StateBlock.vue'
import SourceList from '@/features/reports/SourceList.vue'
import { valueText } from '@/features/reports/exports'
import { errorMessage } from '@/lib/format'

const props = defineProps<{ entity: string; field: string }>()
const { t } = useI18n()
const q = useGetParameterSource(computed(() => props.entity), computed(() => props.field), {
  query: { enabled: computed(() => !!props.entity && !!props.field), staleTime: 5 * 60_000 },
})
const p = computed(() => q.data.value ?? null)
const failure = computed(() => (q.error.value ? errorMessage(q.error.value, t('common.offline')) : null))
</script>

<template>
  <StateBlock v-if="q.isLoading.value" kind="loading" :title="t('common.loading')" compact plain />
  <StateBlock v-else-if="failure" kind="error" :title="t('reports.params.sourceFailed')" :text="failure" compact>
    <v-btn size="small" variant="outlined" @click="q.refetch()">{{ t('common.retry') }}</v-btn>
  </StateBlock>
  <StateBlock v-else-if="!p" kind="empty" :title="t('reports.params.none')" compact />
  <div v-else class="sp" data-testid="source-panel">
    <h3 class="sp__field"><bdi dir="ltr">{{ p.field }}</bdi></h3>
    <dl class="at-rows">
      <div>
        <dt>{{ t('reports.params.value') }}</dt>
        <dd><bdi dir="ltr" class="sp__num">{{ valueText(p.value) }}</bdi> <bdi dir="ltr" class="sp__unit">{{ p.unit }}</bdi></dd>
      </div>
      <div>
        <dt>{{ t('reports.params.status') }}</dt>
        <dd><bdi dir="ltr" lang="en">{{ p.status }}</bdi></dd>
      </div>
      <div v-if="p.configuration">
        <dt>{{ t('reports.params.configuration') }}</dt>
        <dd><bdi dir="ltr" lang="en">{{ p.configuration }}</bdi></dd>
      </div>
      <div v-if="p.approved_by">
        <dt>{{ t('reports.params.approvedBy') }}</dt>
        <dd><bdi dir="ltr" lang="en">{{ p.approved_by }}</bdi></dd>
      </div>
      <div>
        <dt>{{ t('reports.params.file') }}</dt>
        <dd><bdi dir="ltr">{{ p.file }}</bdi></dd>
      </div>
    </dl>
    <p v-if="p.justification" class="sp__text" dir="ltr" lang="en">{{ p.justification }}</p>
    <p v-if="p.extra?.caveat" class="at-callout at-callout--warn sp__caveat" dir="ltr" lang="en">{{ p.extra.caveat }}</p>
    <h4 class="sp__sub">{{ t('reports.params.sources') }}</h4>
    <SourceList :sources="p.sources" />
    <p class="at-note">{{ t('reports.params.recordedEnglish') }}</p>
  </div>
</template>

<style scoped>
.sp {
  display: grid;
  gap: 12px;
}
.sp__field {
  font-size: 0.9375rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.sp__num {
  font-variant-numeric: tabular-nums;
}
.sp__unit {
  font-weight: 400;
  color: rgb(var(--v-theme-ink-3));
}
.sp__text {
  font-size: 0.8125rem;
  line-height: 1.55;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
  text-wrap: pretty;
}
.sp__caveat {
  text-align: start;
}
.sp__sub {
  font-size: 0.75rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-3));
}
</style>
