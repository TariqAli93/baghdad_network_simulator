<script setup lang="ts">
/** The registry entries a parameter cites (docs/references.md): id, document with its link, how it was checked. */
import { ExternalLink } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { SourceRef } from '@/api/generated/model'

defineProps<{ sources: SourceRef[]; compact?: boolean }>()
const { t } = useI18n()
</script>

<template>
  <span v-if="compact" class="sl-tags">
    <bdi v-for="s in sources" :key="s.id" dir="ltr" class="sl-ref" :class="{ 'sl-ref--bad': !s.known }" :title="s.title ?? t('reports.params.unknownSource')">{{ s.id }}</bdi>
  </span>
  <ul v-else class="sl-list">
    <li v-for="s in sources" :key="s.id" class="sl-item">
      <span class="sl-line">
        <bdi dir="ltr" class="sl-ref" :class="{ 'sl-ref--bad': !s.known }">{{ s.id }}</bdi>
        <a v-if="s.url" :href="s.url" target="_blank" rel="noopener noreferrer" class="at-link sl-open">
          <ExternalLink :size="12" aria-hidden="true" />{{ t('reports.params.open') }}<span class="tw:sr-only">: {{ s.id }}</span>
        </a>
      </span>
      <span v-if="s.title" class="sl-title" dir="ltr" lang="en">{{ s.title }}</span>
      <span v-else class="at-note at-note--bad">{{ t('reports.params.unknownSource') }}</span>
      <span v-if="s.check" class="at-note">{{ t('reports.params.check') }}: <bdi dir="ltr" lang="en">{{ s.check }}</bdi></span>
    </li>
  </ul>
</template>

<style scoped>
.sl-tags {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
}
.sl-ref {
  display: inline-flex;
  align-items: center;
  block-size: 20px;
  padding-inline: 7px;
  border-radius: 6px;
  font-size: 0.6875rem;
  font-weight: 600;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.sl-ref--bad {
  color: rgb(var(--v-theme-error));
  background: rgba(var(--v-theme-error), 0.08);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-error), 0.45);
}
.sl-list {
  display: grid;
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.sl-item {
  display: grid;
  gap: 4px;
}
.sl-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.sl-open {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
}
.sl-title {
  font-size: 0.8125rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
}
</style>
