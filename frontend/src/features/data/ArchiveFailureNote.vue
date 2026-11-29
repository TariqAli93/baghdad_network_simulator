<script setup lang="ts">
/** A refused archive export or import: the interface's text, the item it names, the server's English as a detail. */
import { useI18n } from 'vue-i18n'

import type { ArchiveFailure } from '@/features/data/archive'

defineProps<{ failure: ArchiveFailure }>()
const { t } = useI18n()
</script>

<template>
  <div class="tw:grid tw:gap-1" data-testid="archive-failure">
    <p class="tw:text-bad" role="alert">
      {{ failure.text }}
      <bdi v-if="failure.item" dir="ltr" class="mono tw:text-2xs" data-testid="archive-failure-item">{{ failure.item }}</bdi>
    </p>
    <details v-if="failure.detail" class="tw:text-2xs tw:text-ink-3">
      <summary class="tw:cursor-pointer">{{ t('data.archives.detail') }}</summary>
      <p class="tw:mt-1" dir="ltr" lang="en" data-testid="archive-failure-detail">{{ failure.detail }}</p>
    </details>
  </div>
</template>
