<script setup lang="ts">
/**
 * Refusals and warnings of the backend (code, English message, details), in the interface language and Atlas's issue
 * style (components/Issues): the code selects `studyArea.issues.<code>` with the details as parameters; an unknown code
 * shows the backend's message. Each line keeps its code as data-code.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import Issues from '@/components/Issues.vue'
import type { AreaIssue } from '@/features/study-area/api'

const props = defineProps<{ issues: AreaIssue[]; kind: 'error' | 'warning' }>()
const { t, te } = useI18n()

/** numbers rounded; names (area ids, Latin text) isolated (FSI … PDI) so the Arabic sentence keeps its order around them */
function round(v: unknown): unknown {
  if (typeof v === 'string') return `⁨${v}⁩`
  return typeof v === 'number' && Number.isFinite(v) ? Number(v.toFixed(v >= 10 ? 0 : 3)) : v
}
function text(i: AreaIssue): string {
  const key = `studyArea.issues.${i.code}`
  if (!te(key)) return i.message
  const params = Object.fromEntries(Object.entries(i.details).map(([k, v]) => [k, round(v)]))
  if (typeof i.details.share_of_new === 'number') params.share = Math.round(i.details.share_of_new * 100)
  return t(key, params)
}
const items = computed(() => props.issues.map((i) => ({ level: props.kind, text: text(i), code: i.code })))
</script>

<template>
  <Issues :items="items" />
</template>
