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
  <table class="at-table at-table--compact diff" data-testid="diff-list">
    <thead>
      <tr>
        <th scope="col">{{ t('studio.diff.part') }}</th>
        <th scope="col">{{ t('studio.diff.item') }}</th>
        <th scope="col">{{ t('studio.diff.change') }}</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="(r, i) in rows" :key="i">
        <td class="diff__group">{{ r.group }}</td>
        <td><bdi dir="ltr">{{ r.what }}</bdi></td>
        <td><bdi v-if="r.old !== undefined" dir="ltr" class="diff__change"><span class="diff__old">{{ r.old }}</span> → {{ r.new }}</bdi></td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.diff td {
  vertical-align: top;
}
.diff__group {
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
}
.diff__change {
  overflow-wrap: anywhere;
}
.diff__old {
  color: rgb(var(--v-theme-ink-3));
}
</style>
