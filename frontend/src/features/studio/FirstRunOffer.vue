<script setup lang="ts">
/**
 * No experiment in this project yet: the legacy workspace opened the newest valid multi-site run of the primary dataset
 * (a research-baseline run on the CPU preferred) on first start. The choice is the core's (bns.app.reopen.first_run);
 * here it is offered: open it as a new experiment (its job keys reproduce the run's, or the core says why not), or
 * start from the research baseline (or a template, from the experiment menu).
 */
import { useQuery } from '@tanstack/vue-query'
import { FilePlus2, FolderOpen } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { getFirstRun } from '@/api/generated/experiments/experiments'
import ExplainedAction from '@/components/ExplainedAction.vue'
import { refusalText, useDesignActions } from '@/features/studio/actions'
import { useLifecycle } from '@/features/studio/lifecycle'

const props = defineProps<{ area: string; variant: string }>()
const { t } = useI18n()
const actions = useDesignActions()
const life = useLifecycle()

// without a built default dataset there is no run to offer (the query would never run)
const enabled = computed(() => !!props.area && !!props.variant)
const first = useQuery({
  queryKey: ['first-run', computed(() => props.area), computed(() => props.variant)],
  enabled,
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
  <section class="fr" :aria-label="t('studio.firstRun.title')" data-testid="first-run">
    <h2 class="fr__title">{{ t('studio.firstRun.title') }}</h2>
    <p class="fr__text">{{ t('studio.empty.text') }}</p>
    <template v-if="first.data.value?.run_id">
      <p class="fr__text">{{ t('studio.firstRun.offer') }}</p>
      <p class="fr__run"><bdi dir="ltr">{{ first.data.value.run_id }}</bdi></p>
      <p v-if="refused" class="at-note at-note--bad" role="alert">{{ refused }}</p>
    </template>
    <p v-else-if="first.isFetched.value || !enabled" class="at-note">{{ t('studio.firstRun.none') }}</p>
    <p v-else class="at-note" role="status">{{ t('common.loading') }}</p>
    <div class="fr__actions">
      <ExplainedAction v-if="first.data.value?.run_id" :reason="refused">
        <template #default="{ disabled }">
          <button type="button" class="at-btn at-btn--primary" :disabled="disabled || actions.busy.value" data-testid="first-run-open" @click="actions.openRun(first.data.value!.run_id!, t('studio.firstRun.name'))"><FolderOpen :size="15" aria-hidden="true" />{{ t('studio.firstRun.open') }}</button>
        </template>
      </ExplainedAction>
      <button type="button" class="at-btn at-btn--secondary" :disabled="life.busy.value" data-testid="first-run-new" @click="life.create(t('studio.lifecycle.new'), area)"><FilePlus2 :size="15" aria-hidden="true" />{{ t('studio.firstRun.baseline') }}</button>
    </div>
    <p v-if="actions.error.value" class="at-note at-note--bad" role="alert">{{ actions.error.value }}</p>
  </section>
</template>

<style scoped>
.fr {
  display: grid;
  gap: 10px;
  inline-size: 460px;
  max-inline-size: calc(100% - 32px);
  padding: 20px 22px;
  border-radius: 14px;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--bns-elev-2);
  pointer-events: auto;
}
.fr__title {
  font-size: 1.125rem;
  font-weight: 600;
  text-wrap: balance;
}
.fr__text {
  font-size: 0.875rem;
  color: rgb(var(--v-theme-ink-2));
}
.fr__run {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  overflow-wrap: anywhere;
}
.fr__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-block-start: 4px;
}
</style>
