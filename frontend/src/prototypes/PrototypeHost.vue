<script setup lang="ts">
/**
 * /prototype/b[/system]: the approved Phase 7 direction "Atlas" (src/prototypes/kit.ts), its own chunk, opened outside
 * the production shell (route meta `bare`).
 */
import { computed, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
// Direction A was not chosen at gate A (2026-11-29) and is removed; git history keeps it
const roots = {
  b: defineAsyncComponent(() => import('./b/PrototypeRoot.vue')),
}
const direction = computed<'b'>(() => 'b')
const page = computed<'studio' | 'system'>(() => (route.params.page === 'system' ? 'system' : 'studio'))
</script>

<template>
  <component :is="roots[direction]" :key="direction" :page="page" />
</template>
