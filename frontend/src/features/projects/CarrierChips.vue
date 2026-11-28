<script setup lang="ts">
/** Carriers as compact frequency chips in their scenario colour (colours come from the backend's plot style). */
import { ghz } from '@/features/projects/util'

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
  <span class="tw:inline-flex tw:flex-wrap tw:items-center tw:gap-1">
    <span
      v-for="c in carriers"
      :key="c.id"
      class="chip tw:inline-flex tw:items-center tw:gap-1 tw:rounded-sm tw:px-1 tw:text-2xs"
      :title="`${c.label ?? c.id} · ${ghz(c.frequency_hz)} GHz · ${(c.bandwidth_hz / 1e6).toFixed(0)} MHz`"
    >
      <span class="chip__sw" :style="{ background: c.color ?? 'transparent' }" aria-hidden="true" />
      <bdi dir="ltr" class="num">{{ ghz(c.frequency_hz) }}</bdi>
    </span>
  </span>
</template>

<style scoped>
.chip {
  color: rgb(var(--v-theme-ink-2));
  border: 1px solid rgb(var(--v-theme-border));
  line-height: 1rem;
}
.chip__sw {
  inline-size: 7px;
  block-size: 7px;
  border-radius: 1px;
  border: 1px solid rgb(var(--v-theme-border-strong));
}
</style>
