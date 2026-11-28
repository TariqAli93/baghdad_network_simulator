<script setup lang="ts">
/** A structured difference of two configurations (from the backend): settings, stations and carriers by key. */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Difference } from '@/features/studio/lifecycle'

const props = defineProps<{ difference: Difference | null }>()
const { t } = useI18n()

function text(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

const rows = computed(() => {
  const d = props.difference
  if (!d) return []
  const out: { group: string; what: string; old?: string; new?: string }[] = []
  for (const [k, [a, b]] of Object.entries(d.fields)) out.push({ group: t('studio.diff.fields'), what: k, old: text(a), new: text(b) })
  for (const [group, keyed] of [[t('studio.diff.stations'), d.stations], [t('studio.diff.carriers'), d.carriers]] as const) {
    for (const id of keyed.added) out.push({ group, what: `${id}: ${t('studio.diff.added')}` })
    for (const id of keyed.removed) out.push({ group, what: `${id}: ${t('studio.diff.removed')}` })
    for (const [id, fields] of Object.entries(keyed.changed)) for (const [f, [a, b]] of Object.entries(fields)) out.push({ group, what: `${id} · ${f}`, old: text(a), new: text(b) })
    if (keyed.order) out.push({ group, what: t('studio.diff.order') })
  }
  return out
})
</script>

<template>
  <table class="diff tw:w-full tw:text-2xs" data-testid="diff-list">
    <tbody>
      <tr v-for="(r, i) in rows" :key="i">
        <td class="tw:py-0.5 tw:pe-2 tw:text-ink-3">{{ r.group }}</td>
        <td class="tw:pe-2"><bdi dir="ltr" class="mono">{{ r.what }}</bdi></td>
        <td v-if="r.old !== undefined"><bdi dir="ltr" class="mono tw:break-all"><span class="tw:text-ink-3">{{ r.old }}</span> → {{ r.new }}</bdi></td>
        <td v-else />
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.diff td {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  vertical-align: top;
}
</style>
