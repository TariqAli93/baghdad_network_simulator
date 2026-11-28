<script setup lang="ts">
/** The registry entries a parameter cites (docs/references.md): id, document with its link, how it was checked. */
import { ExternalLink } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { SourceRef } from '@/api/generated/model'

defineProps<{ sources: SourceRef[]; compact?: boolean }>()
const { t } = useI18n()
</script>

<template>
  <span v-if="compact" class="tw:inline-flex tw:flex-wrap tw:gap-1">
    <bdi v-for="s in sources" :key="s.id" dir="ltr" class="an-tag mono" :class="{ 'an-tag--bad': !s.known }" :title="s.title ?? t('reports.params.unknownSource')">{{ s.id }}</bdi>
  </span>
  <ul v-else class="tw:m-0 tw:grid tw:list-none tw:gap-1.5 tw:ps-0">
    <li v-for="s in sources" :key="s.id" class="tw:grid tw:gap-0.5 tw:text-2xs">
      <span class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
        <bdi dir="ltr" class="an-tag mono" :class="{ 'an-tag--bad': !s.known }">{{ s.id }}</bdi>
        <span v-if="s.check" class="tw:text-ink-3">{{ t('reports.params.check') }}: <bdi dir="ltr" lang="en">{{ s.check }}</bdi></span>
        <a v-if="s.url" :href="s.url" target="_blank" rel="noopener noreferrer" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-primary">
          <ExternalLink :size="11" aria-hidden="true" />{{ t('reports.params.open') }}
        </a>
      </span>
      <span v-if="s.title" class="tw:text-ink-2" dir="ltr" lang="en">{{ s.title }}</span>
      <span v-else class="tw:text-bad">{{ t('reports.params.unknownSource') }}</span>
    </li>
  </ul>
</template>
