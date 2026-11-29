<script setup lang="ts">
/**
 * One language for loading, empty, error, stale and blocked states (issue 15): what is missing or wrong, why, and the
 * next step (the default slot holds the action). Loading is a quiet line with a spinner, never a fake counter or a
 * percentage the server did not report. Errors are announced (role="alert"), the others politely (role="status").
 */
import { CircleAlert, CircleSlash, Clock3, Inbox, LoaderCircle } from '@lucide/vue'
import { computed } from 'vue'

export type StateKind = 'loading' | 'empty' | 'error' | 'stale' | 'blocked'

const props = withDefaults(defineProps<{ kind: StateKind; title: string; text?: string | null; compact?: boolean; plain?: boolean }>(), { text: null, compact: false, plain: false })
const icon = computed(() => ({ loading: LoaderCircle, empty: Inbox, error: CircleAlert, stale: Clock3, blocked: CircleSlash })[props.kind])
</script>

<template>
  <div class="sb" :class="[`sb--${kind}`, { 'sb--compact': compact, 'sb--plain': plain }]" :role="kind === 'error' ? 'alert' : 'status'" :aria-busy="kind === 'loading'" :data-state="kind">
    <span class="sb__icon" aria-hidden="true"><component :is="icon" :size="compact ? 16 : 18" :stroke-width="2" :class="{ 'at-spin': kind === 'loading' }" /></span>
    <div class="sb__body">
      <p class="sb__title">{{ title }}</p>
      <p v-if="text" class="sb__text">{{ text }}</p>
      <div v-if="$slots.default" class="sb__actions"><slot /></div>
    </div>
  </div>
</template>

<style scoped>
.sb {
  display: flex;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 10px;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-variant));
}
.sb--plain {
  background: transparent;
  padding: 8px 0;
}
.sb--compact {
  gap: 10px;
  padding: 10px 12px;
}
.sb__icon {
  display: grid;
  place-items: center;
  flex: none;
  inline-size: 32px;
  block-size: 32px;
  border-radius: 50%;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-border));
}
.sb--compact .sb__icon {
  inline-size: 26px;
  block-size: 26px;
}
.sb--error .sb__icon {
  color: rgb(var(--v-theme-error));
}
.sb--stale .sb__icon {
  color: rgb(var(--v-theme-stale));
}
.sb__body {
  display: grid;
  align-content: center;
  gap: 4px;
  min-inline-size: 0;
}
.sb__title {
  font-size: 0.875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  text-wrap: balance;
}
.sb--compact .sb__title {
  font-size: 0.8125rem;
}
.sb--error .sb__title {
  color: rgb(var(--v-theme-error));
}
.sb__text {
  font-size: 0.8125rem;
  line-height: 1.5;
  text-wrap: pretty;
}
.sb__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-block-start: 6px;
}
</style>
