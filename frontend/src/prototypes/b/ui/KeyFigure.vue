<script setup lang="ts">
/**
 * A key figure of a result: the backend's number large, in tabular figures, its unit quieter beside it, the label
 * above and what it is measured against below. Formatting only; a missing value is a dash, never a zero.
 */
import { computed } from 'vue'

const props = withDefaults(defineProps<{ label: string; value: string | null | undefined; unit?: string; note?: string | null; size?: 'lg' | 'md'; dim?: boolean; approx?: boolean; approxTitle?: string }>(), {
  unit: '',
  note: null,
  size: 'lg',
  dim: false,
  approx: false,
  approxTitle: '',
})
const text = computed(() => (props.value === null || props.value === undefined || props.value === '' ? '—' : props.value.replace('-', '−')))
</script>

<template>
  <div class="kf" :class="[`kf--${size}`, { 'kf--dim': dim }]">
    <div class="kf__label">{{ label }}</div>
    <div class="kf__value" dir="ltr">
      <span v-if="approx" class="kf__approx" :title="approxTitle">≈</span>
      <span class="kf__num">{{ text }}</span>
      <span v-if="unit && text !== '—'" class="kf__unit">{{ unit }}</span>
    </div>
    <div v-if="note" class="kf__note">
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
  font-size: 12px;
  font-weight: 500;
  line-height: 1.35;
  color: rgb(var(--v-theme-ink-2));
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  text-wrap: balance;
}
.kf__value {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  /* the run is left to right; in an Arabic sheet it sits at the reading start (the grid's start) */
  justify-self: start;
}
.kf__num {
  font-family: var(--b-font-display);
  font-size: 30px;
  line-height: 1.1;
  font-weight: 600;
  letter-spacing: -0.015em;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink));
}
.kf--md .kf__num {
  font-size: 22px;
  letter-spacing: -0.01em;
}
.kf__unit {
  font-size: 13px;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.kf__approx {
  font-size: 18px;
  color: rgb(var(--v-theme-warning));
}
.kf__note {
  font-size: 12px;
  line-height: 1.35;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.kf--dim .kf__num,
.kf--dim .kf__unit {
  color: rgb(var(--v-theme-ink-3));
}
</style>
