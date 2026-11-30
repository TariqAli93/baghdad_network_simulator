<script setup lang="ts">
/**
 * Loading, error and empty states of a server request in Atlas's one state language (StateBlock, issue 15): "loading",
 * "the local server does not answer" (with a retry), the backend's error with its code, or why the list is empty and
 * what adds to it. Used by Projects, Study Area, Network Planning and Reports; the API is unchanged.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import StateBlock from '@/components/StateBlock.vue'
import { errorInfo } from '@/features/projects/util'

const props = defineProps<{ loading: boolean; error: unknown; empty?: boolean; emptyText?: string; compact?: boolean }>()
const emit = defineEmits<{ retry: [] }>()
const { t } = useI18n()

const info = computed(() => (props.error ? errorInfo(props.error) : null))
const detail = computed(() => (info.value && !info.value.offline ? `${info.value.code ?? ''} ${info.value.message}`.trim() : null))
/** an empty text's first sentence is the state, the rest the next step ("No experiment yet. Create one in …") */
const emptyParts = computed(() => {
  const s = props.emptyText ?? t('common.empty')
  const m = s.match(/^(.+?[.:])\s+(\S.*)$/s)
  return m ? { title: m[1]!, text: m[2]! } : { title: s, text: null }
})
</script>

<template>
  <StateBlock v-if="loading" kind="loading" :title="t('common.loading')" :compact="compact" plain />
  <StateBlock v-else-if="info" kind="error" :title="info.offline ? t('common.offline') : t('common.error')" :compact="compact">
    <bdi v-if="detail" dir="ltr" class="qs__detail">{{ detail }}</bdi>
    <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="emit('retry')">{{ t('common.retry') }}</button>
  </StateBlock>
  <StateBlock v-else-if="empty" kind="empty" :title="emptyParts.title" :text="emptyParts.text" :compact="compact" plain />
  <slot v-else />
</template>

<style scoped>
.qs__detail {
  flex-basis: 100%;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  overflow-wrap: anywhere;
}
</style>
