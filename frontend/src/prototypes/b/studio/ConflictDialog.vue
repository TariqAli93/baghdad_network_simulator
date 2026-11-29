<script setup lang="ts">
/**
 * A save answered 409: the experiment was saved elsewhere (another tab, the Streamlit workspace) since this copy was
 * opened. The production conflict dialog's choices and state (features/studio/ConflictDialog.vue, lifecycle.ts) in
 * Atlas's surfaces: what saving this version would change against theirs (the backend's structured difference),
 * "Reload their version" (the edits are dropped) or "Keep mine…" (a confirmation, then this version is saved over
 * theirs). Nothing is written until one is chosen.
 */
import { AlertTriangle } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { changes, useLifecycle } from '@/features/studio/lifecycle'

const { t } = useI18n()
const life = useLifecycle()
const confirming = ref(false)
const c = computed(() => life.conflict.value)
watch(c, () => (confirming.value = false))
const n = computed(() => changes(c.value?.difference ?? null))
const time = computed(() => (c.value?.modifiedUtc ?? '').slice(0, 19).replace('T', ' '))

function text(v: unknown): string {
  if (v === null || v === undefined) return '—'
  return typeof v === 'object' ? JSON.stringify(v) : String(v)
}
/** the difference as rows (the production DiffList's reading of it) */
const rows = computed(() => {
  const d = c.value?.difference
  if (!d) return []
  const out: { group: string; what: string; old?: string; now?: string }[] = []
  for (const [k, [a, b]] of Object.entries(d.fields)) out.push({ group: t('studio.diff.fields'), what: k, old: text(a), now: text(b) })
  for (const [group, keyed] of [[t('studio.diff.stations'), d.stations], [t('studio.diff.carriers'), d.carriers]] as const) {
    for (const id of keyed.added) out.push({ group, what: `${id}: ${t('studio.diff.added')}` })
    for (const id of keyed.removed) out.push({ group, what: `${id}: ${t('studio.diff.removed')}` })
    for (const [id, fields] of Object.entries(keyed.changed)) for (const [f, [a, b]] of Object.entries(fields)) out.push({ group, what: `${id} · ${f}`, old: text(a), now: text(b) })
    if (keyed.order) out.push({ group, what: t('studio.diff.order') })
  }
  return out
})
</script>

<template>
  <v-dialog :model-value="!!c" max-width="640" persistent>
    <div v-if="c" class="b-dialog cf" role="alertdialog" aria-labelledby="b-conflict-title" data-testid="b-conflict-dialog">
      <h2 id="b-conflict-title" class="b-dialog__title cf__title"><AlertTriangle :size="18" class="cf__icon" aria-hidden="true" />{{ t('studio.conflict.title') }}</h2>
      <p class="b-dialog__text">
        {{ t('protoB.conflict.text', { name: c.current.name, n }) }} <bdi dir="ltr" class="b-num cf__time">{{ time }}</bdi>
      </p>
      <div v-if="n" class="cf__diff">
        <table class="b-table b-table--compact" data-testid="b-conflict-diff">
          <thead>
            <tr>
              <th>{{ t('protoB.conflict.what') }}</th>
              <th>{{ t('protoB.conflict.item') }}</th>
              <th>{{ t('protoB.conflict.change') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(r, i) in rows" :key="i">
              <td>{{ r.group }}</td>
              <td><bdi dir="ltr">{{ r.what }}</bdi></td>
              <td><bdi v-if="r.old !== undefined" dir="ltr" class="cf__change"><span class="cf__old">{{ r.old }}</span> → {{ r.now }}</bdi></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="b-note">{{ t('studio.conflict.none') }}</p>
      <p v-if="confirming" class="b-callout b-callout--warn" role="alert">{{ t('studio.conflict.keepConfirm') }}</p>
      <div class="b-dialog__actions">
        <button type="button" class="b-btn b-btn--secondary" data-testid="b-conflict-reload" @click="life.reloadTheirs()">{{ t('studio.conflict.reload') }}</button>
        <button v-if="!confirming" type="button" class="b-btn b-btn--quiet" data-testid="b-conflict-keep" @click="confirming = true">{{ t('studio.conflict.keep') }}</button>
        <button v-else type="button" class="b-btn b-btn--primary" :disabled="life.busy.value" data-testid="b-conflict-keep-confirm" @click="life.keepMine()">{{ t('studio.conflict.confirmKeep') }}</button>
      </div>
    </div>
  </v-dialog>
</template>

<style scoped>
.cf__title {
  display: flex;
  align-items: center;
  gap: 8px;
}
.cf__icon {
  flex: none;
  color: rgb(var(--v-theme-warning));
}
.cf__diff {
  max-block-size: 40vh;
  overflow: auto;
  overscroll-behavior: contain;
  border-radius: 8px;
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.cf__change {
  white-space: normal;
  overflow-wrap: anywhere;
}
.cf__time {
  white-space: nowrap;
}
.cf__old {
  color: rgb(var(--v-theme-ink-3));
}
</style>
