<script setup lang="ts">
/**
 * No experiment in this project yet: the legacy workspace opened the newest valid multi-site run of the primary dataset
 * (a research-baseline run on the CPU preferred) on first start. The choice is the core's (bns.app.reopen.first_run);
 * here it is offered: open it as a new experiment (its job keys reproduce the run's, or the core says why not), or
 * start from the research baseline.
 */
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { getFirstRun } from '@/api/generated/experiments/experiments'
import { refusalText, useDesignActions } from '@/features/studio/actions'
import { useLifecycle } from '@/features/studio/lifecycle'

const props = defineProps<{ area: string; variant: string }>()
const { t } = useI18n()
const actions = useDesignActions()
const life = useLifecycle()

const first = useQuery({
  queryKey: ['first-run', computed(() => props.area), computed(() => props.variant)],
  enabled: computed(() => !!props.area && !!props.variant),
  retry: false,
  queryFn: ({ signal }) => getFirstRun({ area: props.area, variant: props.variant }, signal),
})
const refused = computed(() => {
  const f = first.data.value
  if (!f?.run_id || f.reopenable) return null
  const r = refusalText(f.code, (f.values ?? {}) as Record<string, unknown>)
  return t(r.key, r.values)
})
</script>

<template>
  <div class="tw:grid tw:max-w-md tw:gap-2 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:p-3 tw:text-xs" data-testid="first-run">
    <p class="tw:font-semibold">{{ t('studio.firstRun.title') }}</p>
    <template v-if="first.data.value?.run_id">
      <p>{{ t('studio.firstRun.offer') }} <bdi dir="ltr" class="mono tw:text-2xs">{{ first.data.value.run_id }}</bdi></p>
      <p v-if="refused" class="tw:text-2xs tw:text-bad">{{ refused }}</p>
      <v-btn color="primary" size="small" :disabled="!first.data.value.reopenable" :loading="actions.busy.value" data-testid="first-run-open" @click="actions.openRun(first.data.value.run_id, t('studio.firstRun.name'))">
        {{ t('studio.firstRun.open') }}
      </v-btn>
    </template>
    <p v-else-if="first.isFetched.value" class="tw:text-2xs tw:text-ink-3">{{ t('studio.firstRun.none') }}</p>
    <v-btn variant="outlined" size="small" :loading="life.busy.value" data-testid="first-run-new" @click="life.create(t('studio.lifecycle.new'), area)">{{ t('studio.firstRun.baseline') }}</v-btn>
    <p v-if="actions.error.value" class="tw:text-2xs tw:text-bad" role="alert">{{ actions.error.value }}</p>
  </div>
</template>
