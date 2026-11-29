<script setup lang="ts">
/**
 * /prototype/<a|b>[/system]: one of the two Phase 7 directions (src/prototypes/kit.ts), each its own chunk, opened
 * outside the production shell (route meta `bare`).
 */
import { computed, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const roots = {
  a: defineAsyncComponent(() => import('./a/PrototypeRoot.vue')),
  b: defineAsyncComponent(() => import('./b/PrototypeRoot.vue')),
}
const direction = computed<'a' | 'b'>(() => (route.params.direction === 'b' ? 'b' : 'a'))
const page = computed<'studio' | 'system'>(() => (route.params.page === 'system' ? 'system' : 'studio'))
</script>

<template>
  <component :is="roots[direction]" :key="direction" :page="page" />
</template>
