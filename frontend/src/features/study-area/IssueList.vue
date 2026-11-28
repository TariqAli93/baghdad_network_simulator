<script setup lang="ts">
/**
 * Refusals and warnings of the backend (code, English message, details), in the interface language: the code
 * selects `studyArea.issues.<code>` with the details as parameters; an unknown code shows the backend's message.
 */
import { CircleX, TriangleAlert } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { AreaIssue } from '@/features/study-area/api'

defineProps<{ issues: AreaIssue[]; kind: 'error' | 'warning' }>()
const { t, te } = useI18n()

function round(v: unknown): unknown {
  return typeof v === 'number' && Number.isFinite(v) ? Number(v.toFixed(v >= 10 ? 0 : 3)) : v
}
function text(i: AreaIssue): string {
  const key = `studyArea.issues.${i.code}`
  if (!te(key)) return i.message
  const params = Object.fromEntries(Object.entries(i.details).map(([k, v]) => [k, round(v)]))
  if (typeof i.details.share_of_new === 'number') params.share = Math.round(i.details.share_of_new * 100)
  return t(key, params)
}
</script>

<template>
  <ul v-if="issues.length" class="tw:list-none tw:grid tw:gap-1 tw:ps-0" :role="kind === 'error' ? 'alert' : undefined">
    <li v-for="(i, n) in issues" :key="`${i.code}-${n}`" class="tw:flex tw:gap-1.5 tw:text-2xs" :class="kind === 'error' ? 'tw:text-bad' : 'tw:text-warn'" :data-code="i.code">
      <component :is="kind === 'error' ? CircleX : TriangleAlert" :size="12" class="tw:mt-0.5 tw:shrink-0" aria-hidden="true" />
      <span>{{ text(i) }}</span>
    </li>
  </ul>
</template>
