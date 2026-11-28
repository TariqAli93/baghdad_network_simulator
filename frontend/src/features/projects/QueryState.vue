<script setup lang="ts">
/**
 * Loading, error and empty states of a server request, so every list says what is happening: "loading",
 * "the local server does not answer" (with a retry), the backend's error code, or why the list is empty.
 */
import { CloudOff, TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { errorInfo } from '@/features/projects/util'

const props = defineProps<{ loading: boolean; error: unknown; empty?: boolean; emptyText?: string; compact?: boolean }>()
const emit = defineEmits<{ retry: [] }>()
const { t } = useI18n()

const info = computed(() => (props.error ? errorInfo(props.error) : null))
</script>

<template>
  <p v-if="loading" role="status" class="tw:text-xs tw:text-ink-3" :class="compact ? 'tw:px-3 tw:py-2' : 'tw:p-4'">{{ t('common.loading') }}</p>
  <div v-else-if="info" role="alert" class="tw:flex tw:flex-wrap tw:items-center tw:gap-2 tw:text-xs" :class="compact ? 'tw:px-3 tw:py-2' : 'tw:p-4'">
    <CloudOff v-if="info.offline" :size="15" class="tw:shrink-0 tw:text-bad" />
    <TriangleAlert v-else :size="15" class="tw:shrink-0 tw:text-bad" />
    <span class="tw:min-w-0 tw:text-ink-2">
      {{ info.offline ? t('common.offline') : t('common.error') }}
      <bdi v-if="!info.offline" dir="ltr" class="mono tw:text-2xs! tw:text-ink-3">{{ info.code ?? '' }} {{ info.message }}</bdi>
    </span>
    <v-btn variant="outlined" size="x-small" @click="emit('retry')">{{ t('common.retry') }}</v-btn>
  </div>
  <p v-else-if="empty" class="tw:text-xs tw:text-ink-3" :class="compact ? 'tw:px-3 tw:py-2' : 'tw:p-4'">{{ emptyText ?? t('common.empty') }}</p>
  <slot v-else />
</template>
