<script setup lang="ts">
/**
 * The status line (Atlas): the facts of this computer, each said once — the local server (or that it does not
 * answer), lost live updates, the ray-tracing engine and its versions — then the screen's own facts (cursor position,
 * map facts: screens teleport them into #status-slot), and the honest note that the visual design awaits approval.
 */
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
  <footer class="status" :aria-label="t('shell.status.label')">
    <span class="status__item" :class="{ 'status__item--bad': !online }" :title="online ? t('shell.status.online') : t('shell.status.offline')" data-testid="server-state">
      <span class="status__dot" :class="online ? 'status__dot--ok' : 'status__dot--bad'" aria-hidden="true" />
      <bdi v-if="online" dir="ltr" class="num">127.0.0.1</bdi>
      <span v-else>{{ t('common.offline') }}</span>
    </span>
    <span v-if="streamLost && online" class="status__item status__item--warn" role="status" :title="t('events.lost')" data-testid="events-lost">
      <span class="status__dot status__dot--warn" aria-hidden="true" />
      <span>{{ t('events.lostShort') }}</span>
    </span>
    <bdi v-if="engine" dir="ltr" class="status__item num" :title="t('shell.status.engine')">Sionna RT {{ engine['sionna-rt'] }} · Dr.Jit {{ engine.drjit }} · CPU</bdi>
    <!-- screens teleport cursor coordinates and map facts here -->
    <div id="status-slot" class="status__slot" />
    <!-- the interface's visual design awaits approval (deferred-ui-redesign.md); functions and saved data do not -->
    <v-tooltip :text="t('app.designReviewNote')" max-width="420" location="top end">
      <template #activator="{ props }">
        <span v-bind="props" class="at-tag status__design" tabindex="0" data-testid="design-review">{{ t('app.designReview') }}</span>
      </template>
    </v-tooltip>
  </footer>
</template>

<style scoped>
.status {
  display: flex;
  align-items: center;
  gap: 16px;
  min-inline-size: 0;
  padding-inline: 12px 10px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
}
.status__item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
}
.status__item--bad {
  color: rgb(var(--v-theme-error));
  font-weight: 600;
}
.status__item--warn {
  color: rgb(var(--v-theme-warning));
  font-weight: 600;
}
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
.status__slot {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 16px;
  min-inline-size: 0;
  overflow: hidden;
}
.status__design {
  block-size: 18px;
  font-weight: 500;
}
</style>
