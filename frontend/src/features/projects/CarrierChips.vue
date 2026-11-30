<script setup lang="ts">
/** Carriers as compact frequency chips with their scenario colour (colours come from the backend's plot style). */
import { ghz } from '@/lib/format'

export interface ChipCarrier {
  id: string
  frequency_hz: number
  bandwidth_hz: number
  label?: string | null
  color: string | null
}

defineProps<{ carriers: ChipCarrier[] }>()
</script>

<template>
  <span class="chips">
    <span v-for="c in carriers" :key="c.id" class="chip" :title="`${c.label ?? c.id} · ${ghz(c.frequency_hz)} GHz · ${(c.bandwidth_hz / 1e6).toFixed(0)} MHz`">
      <span class="chip__sw" :style="{ background: c.color ?? 'transparent' }" aria-hidden="true" />
      <bdi dir="ltr" class="num">{{ ghz(c.frequency_hz) }}</bdi>
    </span>
  </span>
</template>

<style scoped>
.chips {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 3px;
  max-inline-size: 13rem;
}
.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  block-size: 20px;
  padding-inline: 5px;
  border-radius: 6px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-variant));
}
.chip__sw {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  flex: none;
}
</style>
