<script setup lang="ts">
/**
 * One language for loading, empty, error, stale and blocked states (issue 15): what is missing or wrong, why, and the
 * next step (the default slot holds the action). Loading is a quiet progress line, never a fake counter.
 */
import { AlertTriangle, CircleSlash, Clock3, Inbox, Loader2 } from '@lucide/vue'
import { computed } from 'vue'

const props = withDefaults(defineProps<{ kind: 'loading' | 'empty' | 'error' | 'stale' | 'blocked'; title: string; text?: string | null; compact?: boolean }>(), { text: null, compact: false })
const icon = computed(() => ({ loading: Loader2, empty: Inbox, error: AlertTriangle, stale: Clock3, blocked: CircleSlash })[props.kind])
</script>

<template>
  <div class="sb" :class="[`sb--${kind}`, { 'sb--compact': compact }]" :role="kind === 'error' ? 'alert' : 'status'" :aria-busy="kind === 'loading'" :data-state="kind">
    <span class="sb__icon" aria-hidden="true"><component :is="icon" :size="compact ? 16 : 18" :stroke-width="2" :class="{ 'sb__spin': kind === 'loading' }" /></span>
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
  background: rgb(var(--v-theme-surface-variant));
  color: rgb(var(--v-theme-ink-2));
}
.sb--compact {
  padding: 10px 12px;
  gap: 10px;
}
.sb__icon {
  display: grid;
  place-items: center;
  flex: none;
  inline-size: 32px;
  block-size: 32px;
  border-radius: 50%;
  background: rgb(var(--v-theme-surface));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-border));
  color: rgb(var(--v-theme-ink-2));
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
  gap: 4px;
  min-inline-size: 0;
  align-content: center;
}
.sb__title {
  font-size: 14px;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  text-wrap: balance;
}
.sb--compact .sb__title {
  font-size: 13px;
}
.sb__text {
  font-size: 13px;
  line-height: 1.5;
  text-wrap: pretty;
}
.sb__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-block-start: 6px;
}
.sb__spin {
  animation: sb-spin 900ms linear infinite;
}
@keyframes sb-spin {
  to {
    rotate: 360deg;
  }
}
@media (prefers-reduced-motion: reduce) {
  .sb__spin {
    animation: none;
  }
}
</style>
