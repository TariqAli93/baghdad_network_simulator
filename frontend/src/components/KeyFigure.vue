<script setup lang="ts">
/**
 * A key figure of a result: the backend's number large in tabular figures (Segoe UI Variable Display), its unit
 * quieter beside it, the label above, what it is measured against below. Formatting only: a missing value is a dash,
 * never a zero. `approx` marks a value that is not a ray-traced result (its title says why); `dim` a stale one.
 */
import { computed } from 'vue'

const props = withDefaults(defineProps<{ label: string; value: string | number | null | undefined; unit?: string; note?: string | null; size?: 'lg' | 'md'; dim?: boolean; approx?: boolean; approxTitle?: string }>(), {
  unit: '',
  note: null,
  size: 'lg',
  dim: false,
  approx: false,
  approxTitle: '',
})
const text = computed(() => {
  const v = props.value
  if (v === null || v === undefined || v === '' || (typeof v === 'number' && !Number.isFinite(v))) return '—'
  return String(v).replace('-', '−')
})
</script>

<template>
  <div class="kf" :class="[`kf--${size}`, { 'kf--dim': dim }]">
    <div class="kf__label">{{ label }}</div>
    <div class="kf__value" dir="ltr">
      <span v-if="approx" class="kf__approx" :title="approxTitle">≈</span>
      <span class="kf__num">{{ text }}</span>
      <span v-if="unit && text !== '—'" class="kf__unit">{{ unit }}</span>
    </div>
    <div v-if="note || $slots.note" class="kf__note">
      <bdi dir="auto"><slot name="note">{{ note }}</slot></bdi>
    </div>
  </div>
</template>

<style scoped>
.kf {
  display: grid;
  gap: 2px;
  min-inline-size: 0;
}
.kf__label {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  font-size: 0.75rem;
  font-weight: 500;
  line-height: 1.4;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: balance;
}
.kf__value {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  /* the run is left to right; in an Arabic sheet it sits at the reading start */
  justify-self: start;
}
.kf__num {
  font-family: var(--font-display);
  font-size: 1.875rem;
  line-height: 1.1;
  font-weight: 600;
  letter-spacing: -0.015em;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink));
}
.kf--md .kf__num {
  font-size: 1.375rem;
  letter-spacing: -0.01em;
}
.kf__unit {
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.kf__approx {
  font-size: 1.125rem;
  color: rgb(var(--v-theme-warning));
}
.kf__note {
  overflow: hidden;
  font-size: 0.75rem;
  line-height: 1.4;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
  text-overflow: ellipsis;
}
.kf--dim .kf__num,
.kf--dim .kf__unit {
  color: rgb(var(--v-theme-ink-3));
}
</style>
