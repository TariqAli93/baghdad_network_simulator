<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { eventStreamState } from '@/api/events'
import { useGetHealth } from '@/api/generated/system/system'

const { t } = useI18n()
const streamLost = computed(() => eventStreamState.value === 'lost')
const health = useGetHealth({ query: { refetchInterval: 15_000, retry: false } })
const engine = computed(() => health.data.value?.engine)
const online = computed(() => !health.isError.value && health.data.value?.status === 'ok')
</script>

<template>
  <footer class="status tw:flex tw:min-w-0 tw:items-center tw:gap-4 tw:border-t tw:border-line tw:bg-surface tw:px-3 tw:text-2xs tw:text-ink-3">
    <span class="tw:flex tw:items-center tw:gap-1.5" :title="online ? t('settings.server') : t('common.offline')">
      <span class="status__dot" :class="online ? 'status__dot--ok' : 'status__dot--bad'" />
      <span>{{ online ? '127.0.0.1' : t('common.offline') }}</span>
    </span>
    <span v-if="streamLost && online" class="status__lost tw:flex tw:items-center tw:gap-1.5" role="status" :title="t('events.lost')" data-testid="events-lost">
      <span class="status__dot status__dot--warn" />
      <span>{{ t('events.lostShort') }}</span>
    </span>
    <bdi v-if="engine" dir="ltr" class="num">Sionna RT {{ engine['sionna-rt'] }} · Dr.Jit {{ engine.drjit }} · CPU</bdi>
    <!-- screens teleport cursor coordinates and map facts here -->
    <div id="status-slot" class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-4" />
    <!-- the interface's visual design awaits approval (deferred-ui-redesign.md); functions and saved data do not -->
    <v-tooltip :text="t('app.designReviewNote')" max-width="420">
      <template #activator="{ props }">
        <span v-bind="props" class="status__design tw:rounded-sm tw:px-1.5" tabindex="0" data-testid="design-review">{{ t('app.designReview') }}</span>
      </template>
    </v-tooltip>
  </footer>
</template>

<style scoped>
.status__dot {
  inline-size: 7px;
  block-size: 7px;
  border-radius: 50%;
}
.status__dot--ok {
  background: rgb(var(--v-theme-success));
}
.status__dot--bad {
  background: rgb(var(--v-theme-error));
}
.status__dot--warn {
  background: rgb(var(--v-theme-warning));
}
.status__lost {
  color: rgb(var(--v-theme-warning));
}
.status__design {
  color: rgb(var(--v-theme-ink-2));
  border: 1px solid rgb(var(--v-theme-border));
}
</style>
