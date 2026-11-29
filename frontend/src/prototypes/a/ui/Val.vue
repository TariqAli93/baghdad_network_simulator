<script setup lang="ts">
/**
 * A quantity as an instrument reads it: the number in IBM Plex Mono with tabular figures and the unit in a quieter
 * tone, one left-to-right run (never mirrored in Arabic). Formatting only: values arrive from the backend or the
 * configuration.
 */
import { computed } from 'vue'

const props = withDefaults(defineProps<{ value: number | string | null | undefined; unit?: string; digits?: number; signed?: boolean }>(), {
  unit: '',
  digits: undefined,
  signed: false,
})

const text = computed(() => {
  const v = props.value
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'string') return v.replace(/^-/, '−')
  if (!Number.isFinite(v)) return v > 0 ? '+∞' : v < 0 ? '−∞' : '—'
  const s = props.digits === undefined ? String(v) : v.toFixed(props.digits)
  return (props.signed && v > 0 ? `+${s}` : s).replace('-', '−')
})
</script>

<template>
  <bdi dir="ltr" class="q">{{ text }}<span v-if="unit && text !== '—'" class="q__u">{{ unit }}</span></bdi>
</template>
