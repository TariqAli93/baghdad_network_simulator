<script setup lang="ts">
/** A refused archive export or import: the interface's text, the item it names, the server's English folded as a detail. */
import { CircleAlert } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { ArchiveFailure } from '@/features/data/archive'

defineProps<{ failure: ArchiveFailure }>()
const { t } = useI18n()
</script>

<template>
  <div class="af" data-testid="archive-failure">
    <p class="af__text" role="alert">
      <CircleAlert :size="15" class="af__glyph" aria-hidden="true" />
      <span>
        {{ failure.text }}
        <bdi v-if="failure.item" dir="ltr" class="af__item" data-testid="archive-failure-item">{{ failure.item }}</bdi>
      </span>
    </p>
    <details v-if="failure.detail" class="af__det">
      <summary>{{ t('data.archives.detail') }}</summary>
      <p dir="ltr" lang="en" data-testid="archive-failure-detail">{{ failure.detail }}</p>
    </details>
  </div>
</template>

<style scoped>
.af {
  display: grid;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 8px;
  background: rgba(var(--v-theme-error), 0.07);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-error), 0.3);
}
.af__text {
  display: flex;
  gap: 8px;
  font-size: 0.8125rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-error));
}
.af__glyph {
  flex: none;
  margin-block-start: 2px;
}
.af__item {
  font-weight: 600;
}
.af__det {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.af__det summary {
  cursor: pointer;
  border-radius: 4px;
}
.af__det p {
  margin-block-start: 4px;
  text-align: start;
  overflow-wrap: anywhere;
}
</style>
