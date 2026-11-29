<script setup lang="ts">
/**
 * A technical quantity: number and unit in one left-to-right run (never mirrored in Arabic), tabular digits.
 * Formatting only: the value arrives computed from the backend. The unit is quieter (ink-3) and one thin step apart.
 */
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{ value: number | string | null | undefined; unit?: string; digits?: number; signed?: boolean }>(),
  { unit: '', digits: undefined, signed: false },
)

const text = computed(() => {
  const v = props.value
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'string') return v
  if (!Number.isFinite(v)) return v > 0 ? '+∞' : v < 0 ? '−∞' : '—'
  const s = props.digits === undefined ? String(v) : v.toFixed(props.digits)
  const signed = props.signed && v > 0 ? `+${s}` : s
  return signed.replace('-', '−')
})
</script>

<template>
  <bdi dir="ltr" class="num tw:whitespace-nowrap">{{ text }}<span v-if="unit && text !== '—'" class="qty__unit">{{ unit }}</span></bdi>
</template>

<style scoped>
.qty__unit {
  margin-inline-start: 0.2em;
  font-weight: 400;
  color: rgb(var(--v-theme-ink-3));
}
</style>
