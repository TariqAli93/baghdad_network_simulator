<script setup lang="ts">
/**
 * Storage (A16): what each category of the studio's data takes, the safe cleanups (regenerable data only, moved to
 * a recycle batch after a confirmation showing the count and size, audited), the recycle batches (restore, or
 * delete for good after a second confirmation) and the artifact integrity check (damaged files are reported).
 */
import { ArchiveRestore, RefreshCw, ShieldCheck, Trash2 } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { emptyRecycle, getGetStorageUsageQueryKey, restoreRecycle, runCleanup, useGetStorageUsage, verifyArtifacts } from '@/api/generated/data/data'
import type { Integrity, RecycleBatch } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { formatBytes } from '@/features/reports/exports'
import QueryState from '@/features/projects/QueryState.vue'
import '@/features/analysis/sheet.css'

type Category = 'work_folders' | 'exports' | 'pathgain_unreferenced'
const CATEGORIES: Category[] = ['work_folders', 'exports', 'pathgain_unreferenced']
// an interrupted or half rolled-back cleanup ("moving", "incomplete") is restorable too; only a complete one is emptied
const RESTORABLE = ['recycled', 'incomplete', 'moving']
const { t, te } = useI18n()
const qc = useQueryClient()
const usage = useGetStorageUsage({ query: { staleTime: 0 } })
const u = computed(() => usage.data.value ?? null)
const label = (id: string) => (te(`data.storage.categories.${id}`) ? t(`data.storage.categories.${id}`) : id)

const busy = ref<string | null>(null)
const failure = ref<string | null>(null)
const ask = ref<null | { kind: 'move'; category: Category; count: number; bytes: number } | { kind: 'empty'; batch: RecycleBatch }>(null)
const integrity = ref<Integrity | null>(null)

function errorText(e: unknown): string {
  return e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String((e as Error).message ?? e)
}
async function act(key: string, fn: () => Promise<unknown>): Promise<void> {
  busy.value = key
  failure.value = null
  try {
    await fn()
  } catch (e) {
    failure.value = t('data.common.failed', { message: errorText(e) })
  } finally {
    busy.value = null
    ask.value = null
    await qc.invalidateQueries({ queryKey: getGetStorageUsageQueryKey() })
  }
}
function confirmMove(category: Category): void {
  const o = u.value?.cleanup[category]
  if (o && o.count) ask.value = { kind: 'move', category, count: o.count, bytes: o.bytes }
}
function confirmed(): void {
  const a = ask.value
  if (!a) return
  if (a.kind === 'move') void act(`move-${a.category}`, () => runCleanup(a.category, { count: a.count, bytes: a.bytes }))
  else void act(`empty-${a.batch.batch}`, () => emptyRecycle(a.batch.batch, { count: a.batch.count, bytes: a.batch.bytes }))
}
async function verify(): Promise<void> {
  busy.value = 'verify'
  failure.value = null
  try {
    integrity.value = await verifyArtifacts()
  } catch (e) {
    failure.value = t('data.common.failed', { message: errorText(e) })
  } finally {
    busy.value = null
  }
}
const dialogTitle = computed(() => {
  const a = ask.value
  if (!a) return ''
  return a.kind === 'move'
    ? t('data.storage.confirmTitle', { count: a.count, size: formatBytes(a.bytes) })
    : t('data.storage.emptyTitle', { count: a.batch.count, size: formatBytes(a.batch.bytes) })
})
</script>

<template>
  <div class="tw:grid tw:gap-4 tw:text-xs" data-testid="storage-panel">
    <QueryState :loading="usage.isLoading.value" :error="usage.error.value" :empty="!u" compact @retry="usage.refetch()">
      <template v-if="u">
        <div class="tw:flex tw:items-center tw:gap-2">
          <p v-if="u.disk" class="tw:text-ink-2">{{ t('data.storage.disk', { free: formatBytes(u.disk.free), total: formatBytes(u.disk.total) }) }}</p>
          <span class="tw:flex-1" />
          <v-btn size="small" variant="text" :prepend-icon="RefreshCw" @click="usage.refetch()">{{ t('data.common.refresh') }}</v-btn>
        </div>
        <table class="an-table" data-testid="storage-categories">
          <thead>
            <tr><th /><th class="an-num">{{ t('data.common.size') }}</th><th class="an-num">{{ t('data.common.files') }}</th><th /></tr>
          </thead>
          <tbody>
            <tr v-for="c in u.categories" :key="c.id" :data-category="c.id">
              <td>{{ label(c.id) }}</td>
              <td class="an-num"><bdi dir="ltr" class="num">{{ formatBytes(c.bytes) }}</bdi></td>
              <td class="an-num"><bdi dir="ltr" class="num">{{ c.files }}</bdi></td>
              <td><span class="an-tag" :class="c.cleanable ? 'an-tag--note' : ''">{{ c.cleanable ? t('data.storage.cleanable') : t('data.storage.kept') }}</span></td>
            </tr>
          </tbody>
        </table>

        <section class="tw:grid tw:gap-2" aria-labelledby="dt-clean">
          <h3 id="dt-clean" class="tw:font-semibold tw:text-ink">{{ t('data.storage.offers') }}</h3>
          <p class="tw:text-2xs tw:text-ink-3">{{ t('data.storage.policy') }}</p>
          <div v-for="cat in CATEGORIES" :key="cat" class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
            <span class="tw:min-w-0 tw:flex-1">{{ label(cat) }}</span>
            <bdi dir="ltr" class="num tw:text-ink-2">{{ u.cleanup[cat]?.count ?? 0 }} · {{ formatBytes(u.cleanup[cat]?.bytes ?? 0) }}</bdi>
            <v-btn size="small" variant="outlined" :disabled="!u.cleanup[cat]?.count || !!busy" :loading="busy === `move-${cat}`" :data-testid="`clean-${cat}`" @click="confirmMove(cat)">{{ t('data.storage.move') }}</v-btn>
          </div>
          <p class="tw:text-2xs tw:text-ink-3">{{ t('data.storage.pathgainNote') }}</p>
        </section>

        <section v-if="u.recycle_batches.length" class="tw:grid tw:gap-1" aria-labelledby="dt-recycle">
          <h3 id="dt-recycle" class="tw:font-semibold tw:text-ink">{{ t('data.storage.recycle') }}</h3>
          <div v-for="b in u.recycle_batches" :key="b.batch" class="tw:flex tw:flex-wrap tw:items-center tw:gap-2" :data-batch="b.batch">
            <span class="tw:min-w-0 tw:flex-1">{{ label(b.category ?? '') }} · <bdi dir="ltr" class="num">{{ b.count }} · {{ formatBytes(b.bytes) }}</bdi> · {{ t(`data.storage.states.${b.state}`) }}</span>
            <v-btn v-if="RESTORABLE.includes(b.state)" size="x-small" variant="text" :prepend-icon="ArchiveRestore" :disabled="!!busy" data-testid="recycle-restore" @click="act(`restore-${b.batch}`, () => restoreRecycle(b.batch))">{{ t('data.storage.restore') }}</v-btn>
            <v-btn v-if="b.state === 'recycled'" size="x-small" variant="text" color="error" :prepend-icon="Trash2" :disabled="!!busy" data-testid="recycle-empty" @click="ask = { kind: 'empty', batch: b }">{{ t('data.storage.empty') }}</v-btn>
          </div>
        </section>

        <section class="tw:grid tw:gap-1" aria-labelledby="dt-int">
          <h3 id="dt-int" class="tw:font-semibold tw:text-ink">{{ t('data.storage.integrity') }}</h3>
          <div><v-btn size="small" variant="outlined" :prepend-icon="ShieldCheck" :loading="busy === 'verify'" :disabled="!!busy" data-testid="verify-artifacts" @click="verify">{{ t('data.storage.verify') }}</v-btn></div>
          <p v-if="integrity" data-testid="integrity-result">{{ t('data.storage.verified', { checked: integrity.checked, ok: integrity.ok, damaged: integrity.damaged.length, missing: integrity.missing.length }) }}</p>
        </section>
      </template>
    </QueryState>
    <p v-if="failure" class="tw:text-bad" role="alert">{{ failure }}</p>

    <v-dialog :model-value="!!ask" max-width="460" @update:model-value="(v) => !v && (ask = null)">
      <v-card v-if="ask" :title="dialogTitle" data-testid="storage-confirm">
        <v-card-text class="tw:text-xs">{{ ask.kind === 'move' ? t('data.storage.confirmBody') : t('data.storage.emptyBody') }}</v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn @click="ask = null">{{ t('data.common.cancel') }}</v-btn>
          <v-btn :color="ask.kind === 'empty' ? 'error' : 'primary'" data-testid="storage-confirm-yes" @click="confirmed">{{ t('data.common.confirm') }}</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>
