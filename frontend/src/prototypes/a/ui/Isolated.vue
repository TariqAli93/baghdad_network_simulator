<script setup lang="ts">
/** A sentence with its quantities and identifiers as left-to-right runs (ui/isolate.ts). */
import { computed } from 'vue'

import { runs } from './isolate'

const props = defineProps<{ text: string }>()
const parts = computed(() => runs(props.text))
</script>

<template>
  <template v-for="(p, i) in parts" :key="i"><bdi v-if="p.ltr" dir="ltr">{{ p.text }}</bdi><template v-else>{{ p.text }}</template></template>
</template>
