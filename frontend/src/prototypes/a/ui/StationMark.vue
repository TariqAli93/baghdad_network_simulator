<script setup lang="ts">
/** The station's survey mark, as on the map: ring and centre dot (rooftop), diamond (hypothetical), hollow dashed (off). */
defineProps<{ color: string; hypothetical?: boolean; off?: boolean; size?: number }>()
</script>

<template>
  <svg class="sm" :class="{ 'sm--off': off }" :width="size ?? 14" :height="size ?? 14" viewBox="0 0 20 20" aria-hidden="true" :style="{ '--stn': color }">
    <path v-if="hypothetical" class="sm__ring" d="M10 3.4 L16.6 10 L10 16.6 L3.4 10 Z" />
    <circle v-else class="sm__ring" cx="10" cy="10" r="5.6" />
    <circle v-if="!off" class="sm__dot" cx="10" cy="10" r="2" />
  </svg>
</template>

<style scoped>
.sm {
  flex: none;
}
.sm__ring {
  fill: none;
  stroke: var(--stn);
  stroke-width: 2.4;
}
.sm__dot {
  fill: var(--stn);
}
.sm--off .sm__ring {
  stroke: rgb(var(--v-theme-ink-3));
  stroke-width: 1.8;
  stroke-dasharray: 2.6 2;
}
</style>
