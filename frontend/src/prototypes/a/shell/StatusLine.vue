<script setup lang="ts">
/**
 * The status line (issue 11): facts that are true of the whole session, each said once. Start: the local server and
 * live updates, the engine, the dataset. Middle: the current tool's hint, the cursor, a measured distance, the
 * selection. End: the prototype marker. Run ids and classification live in the results bay, not here.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { eventStreamState } from '@/api/events'
import { useGetHealth } from '@/api/generated/system/system'

const props = defineProps<{ variant: string; cursor: { lon: number; lat: number } | null; measured: number | null; hint: string | null; selected: number; zoom: number | null }>()
const { t } = useI18n()
const health = useGetHealth({ query: { refetchInterval: 15_000, retry: false } })
const online = computed(() => !health.isError.value && health.data.value?.status === 'ok')
const engine = computed(() => health.data.value?.engine)
const lost = computed(() => eventStreamState.value === 'lost')
const coords = computed(() => (props.cursor ? `${props.cursor.lat.toFixed(5)}°N  ${props.cursor.lon.toFixed(5)}°E` : null))
</script>

<template>
  <footer class="sl" data-testid="status-line">
    <span class="sl__item" :title="online ? t('settings.server') : t('common.offline')">
      <span class="sl__dot" :class="online ? 'sl__dot--ok' : 'sl__dot--bad'" aria-hidden="true" />
      <span>{{ online ? t('protoA.status.local') : t('common.offline') }}</span>
    </span>
    <span v-if="lost && online" class="sl__item sl__item--warn" role="status" :title="t('events.lost')">{{ t('events.lostShort') }}</span>
    <bdi v-if="engine" dir="ltr" class="sl__item q">Sionna RT {{ engine['sionna-rt'] }} · Dr.Jit {{ engine.drjit }}</bdi>
    <span v-if="variant" class="sl__item"><span class="sl__k">{{ t('protoA.status.dataset') }}</span><bdi dir="ltr" class="id">{{ variant }}</bdi></span>
    <span class="sl__fill" />
    <span v-if="hint" class="sl__item sl__item--hint" role="status">{{ hint }}</span>
    <span v-if="selected" class="sl__item">{{ t('protoA.status.selected', { n: selected }) }}</span>
    <span v-if="measured !== null" class="sl__item sl__item--accent"><span class="sl__k">{{ t('studio.tools.measure') }}</span><bdi dir="ltr" class="q">{{ measured.toFixed(1) }} m</bdi></span>
    <span class="sl__item sl__coords"><span class="sl__k">{{ t('studio.cursor') }}</span><bdi dir="ltr" class="q">{{ coords ?? '—' }}</bdi></span>
    <span v-if="zoom !== null" class="sl__item"><span class="sl__k">z</span><bdi dir="ltr" class="q">{{ zoom.toFixed(1) }}</bdi></span>
    <span class="sl__proto" :title="t('protoA.status.prototypeNote')">{{ t('protoA.status.prototype') }}</span>
  </footer>
</template>

<style scoped>
.sl {
  display: flex;
  align-items: center;
  gap: 14px;
  min-inline-size: 0;
  block-size: 22px;
  padding-inline: 10px;
  background: rgb(var(--v-theme-surface));
  border-block-start: 1px solid rgb(var(--v-theme-border));
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
  line-height: 1;
  white-space: nowrap;
  overflow: hidden;
}
.sl__item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-inline-size: 0;
}
.sl__item .q,
.sl__item.q {
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-ink-2));
}
.sl__k {
  color: rgb(var(--v-theme-ink-3));
}
.sl__fill {
  flex: 1;
}
.sl__dot {
  inline-size: 6px;
  block-size: 6px;
  border-radius: 50%;
}
.sl__dot--ok {
  background: rgb(var(--v-theme-success));
}
.sl__dot--bad {
  background: rgb(var(--v-theme-error));
}
.sl__item--warn {
  color: rgb(var(--v-theme-warning));
}
.sl__item--hint {
  color: rgb(var(--v-theme-ink));
}
.sl__item--accent .q {
  color: rgb(var(--v-theme-primary));
}
.sl__coords .q {
  min-inline-size: 23ch;
}
.sl__proto {
  padding-inline: 6px;
  border-inline-start: 1px solid rgb(var(--v-theme-border));
  color: rgb(var(--v-theme-ink-3));
}
</style>
