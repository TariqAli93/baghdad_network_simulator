<script setup lang="ts">
/**
 * Storage (A16): what each category of the studio's data takes (largest first, with its share as a bar of the
 * measured bytes), the safe cleanups (regenerable data only, moved to a recycle batch after a confirmation showing the
 * count and size, audited), the recycle batches (restore, or delete for good after a second confirmation) and the
 * artifact integrity check (damaged and missing files are listed, never deleted).
 */
import { ArchiveRestore, LoaderCircle, RefreshCw, ShieldCheck, Trash2, Undo2 } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { emptyRecycle, getGetStorageUsageQueryKey, restoreRecycle, runCleanup, useGetStorageUsage, verifyArtifacts } from '@/api/generated/data/data'
import type { Integrity, RecycleBatch } from '@/api/generated/model'
import ExplainedAction from '@/components/ExplainedAction.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { ltr } from '@/features/data/text'
import { formatBytes } from '@/features/reports/exports'
import { errorMessage } from '@/lib/format'

type Category = 'work_folders' | 'exports' | 'pathgain_unreferenced'
const CATEGORIES: Category[] = ['work_folders', 'exports', 'pathgain_unreferenced']
// an interrupted or half rolled-back cleanup ("moving", "incomplete") is restorable too; only a complete one is emptied
const RESTORABLE = ['recycled', 'incomplete', 'moving']
const { t, te } = useI18n()
const qc = useQueryClient()
const usage = useGetStorageUsage({ query: { staleTime: 0 } })
const u = computed(() => usage.data.value ?? null)
const label = (id: string) => (te(`data.storage.categories.${id}`) ? t(`data.storage.categories.${id}`) : id)
const largest = computed(() => Math.max(1, ...(u.value?.categories ?? []).map((c) => c.bytes)))
const categories = computed(() => [...(u.value?.categories ?? [])].sort((a, b) => b.bytes - a.bytes))

const busy = ref<string | null>(null)
const failure = ref<string | null>(null)
const ask = ref<null | { kind: 'move'; category: Category; count: number; bytes: number } | { kind: 'empty'; batch: RecycleBatch }>(null)
const integrity = ref<Integrity | null>(null)

function errorText(e: unknown): string {
  return errorMessage(e, t('common.offline'))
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
/** why a cleanup cannot start now: another data action, or nothing regenerable in the category */
function moveReason(cat: Category): string | null {
  if (busy.value) return t('data.common.busy')
  return u.value?.cleanup[cat]?.count ? null : t('data.storage.nothingToClean')
}
const damaged = computed(() => (integrity.value?.damaged ?? []).map((d) => String(d.path ?? d.artifact_id ?? d.id ?? JSON.stringify(d))))
const dialogTitle = computed(() => {
  const a = ask.value
  if (!a) return ''
  return a.kind === 'move'
    ? t('data.storage.confirmTitle', { count: a.count, size: ltr(formatBytes(a.bytes)) })
    : t('data.storage.emptyTitle', { count: a.batch.count, size: ltr(formatBytes(a.batch.bytes)) })
})
</script>

<template>
  <div class="sp" data-testid="storage-panel">
    <QueryState :loading="usage.isLoading.value" :error="usage.error.value" :empty="!u" compact @retry="usage.refetch()">
      <template v-if="u">
        <div class="sp__head">
          <p v-if="u.disk" class="sp__disk num">{{ t('data.storage.disk', { free: ltr(formatBytes(u.disk.free)), total: ltr(formatBytes(u.disk.total)) }) }}</p>
          <span class="sp__fill" />
          <button type="button" class="at-btn at-btn--quiet at-btn--sm" :disabled="usage.isFetching.value" @click="usage.refetch()">
            <RefreshCw :size="14" :class="{ 'at-spin': usage.isFetching.value }" aria-hidden="true" />{{ t('data.common.refresh') }}
          </button>
        </div>
        <div class="tbl-wrap">
          <table class="at-table at-table--compact" data-testid="storage-categories">
            <thead>
              <tr>
                <th>{{ t('data.storage.category') }}</th>
                <th class="num">{{ t('data.common.size') }}</th>
                <th class="sp__barcol"><span class="tw:sr-only">{{ t('data.storage.share') }}</span></th>
                <th class="num">{{ t('data.common.files') }}</th>
                <th>{{ t('data.storage.offers') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in categories" :key="c.id" :data-category="c.id">
                <td>{{ label(c.id) }}</td>
                <td class="num"><bdi dir="ltr">{{ formatBytes(c.bytes) }}</bdi></td>
                <td class="sp__barcol"><span class="sp__bar" aria-hidden="true"><span :style="{ inlineSize: `${(c.bytes / largest) * 100}%` }" /></span></td>
                <td class="num"><bdi dir="ltr">{{ c.files }}</bdi></td>
                <td><span class="at-tag" :class="{ 'at-tag--info': c.cleanable }">{{ c.cleanable ? t('data.storage.cleanable') : t('data.storage.kept') }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>

        <section class="sp__sec" aria-labelledby="dt-clean">
          <h3 id="dt-clean" class="sp__title">{{ t('data.storage.offers') }}</h3>
          <p class="at-note">{{ t('data.storage.policy') }}</p>
          <ul class="sp__rows">
            <li v-for="cat in CATEGORIES" :key="cat" class="sp__row">
              <span class="sp__what">{{ label(cat) }}</span>
              <bdi dir="ltr" class="sp__qty num">{{ u.cleanup[cat]?.count ?? 0 }} · {{ formatBytes(u.cleanup[cat]?.bytes ?? 0) }}</bdi>
              <ExplainedAction :reason="moveReason(cat)">
                <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="!!moveReason(cat)" :aria-busy="busy === `move-${cat}`" :data-testid="`clean-${cat}`" @click="confirmMove(cat)">
                  <LoaderCircle v-if="busy === `move-${cat}`" :size="14" class="at-spin" aria-hidden="true" />{{ t('data.storage.move') }}
                </button>
              </ExplainedAction>
            </li>
          </ul>
          <p class="at-note">{{ t('data.storage.pathgainNote') }}</p>
        </section>

        <section v-if="u.recycle_batches.length" class="sp__sec" aria-labelledby="dt-recycle">
          <h3 id="dt-recycle" class="sp__title">{{ t('data.storage.recycle') }}</h3>
          <ul class="sp__rows">
            <li v-for="b in u.recycle_batches" :key="b.batch" class="sp__row" :data-batch="b.batch">
              <span class="sp__what">
                {{ label(b.category ?? '') }}
                <span class="sp__state">{{ t(`data.storage.states.${b.state}`) }}</span>
              </span>
              <bdi dir="ltr" class="sp__qty num">{{ b.count }} · {{ formatBytes(b.bytes) }}</bdi>
              <span class="sp__btns">
                <button v-if="RESTORABLE.includes(b.state)" type="button" class="at-btn at-btn--quiet at-btn--sm" :disabled="!!busy" data-testid="recycle-restore" @click="act(`restore-${b.batch}`, () => restoreRecycle(b.batch))">
                  <Undo2 :size="14" aria-hidden="true" />{{ t('data.storage.restore') }}
                </button>
                <button v-if="b.state === 'recycled'" type="button" class="at-btn at-btn--danger at-btn--sm" :disabled="!!busy" data-testid="recycle-empty" @click="ask = { kind: 'empty', batch: b }">
                  <Trash2 :size="14" aria-hidden="true" />{{ t('data.storage.empty') }}
                </button>
              </span>
            </li>
          </ul>
        </section>

        <section class="sp__sec" aria-labelledby="dt-int">
          <h3 id="dt-int" class="sp__title">{{ t('data.storage.integrity') }}</h3>
          <div>
            <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="!!busy" :aria-busy="busy === 'verify'" data-testid="verify-artifacts" @click="verify">
              <LoaderCircle v-if="busy === 'verify'" :size="14" class="at-spin" aria-hidden="true" />
              <ShieldCheck v-else :size="14" aria-hidden="true" />{{ t('data.storage.verify') }}
            </button>
          </div>
          <p v-if="integrity" class="sp__result" :class="{ 'sp__result--bad': integrity.damaged.length || integrity.missing.length }" role="status" data-testid="integrity-result">
            {{ t('data.storage.verified', { checked: integrity.checked, ok: integrity.ok, damaged: integrity.damaged.length, missing: integrity.missing.length }) }}
          </p>
          <ul v-if="damaged.length || integrity?.missing.length" class="sp__files">
            <li v-for="d in damaged" :key="`d-${d}`"><span class="at-tag at-tag--bad">{{ t('data.storage.damaged') }}</span> <bdi dir="ltr">{{ d }}</bdi></li>
            <li v-for="m in integrity?.missing ?? []" :key="`m-${m}`"><span class="at-tag at-tag--warn">{{ t('data.storage.missing') }}</span> <bdi dir="ltr">{{ m }}</bdi></li>
          </ul>
        </section>
      </template>
    </QueryState>
    <p v-if="failure" class="at-note at-note--bad" role="alert">{{ failure }}</p>

    <v-dialog :model-value="!!ask" max-width="480" :aria-label="dialogTitle" @update:model-value="(v) => !v && (ask = null)">
      <div v-if="ask" class="at-dialog" data-testid="storage-confirm">
        <div class="at-dialog__head">
          <ArchiveRestore v-if="ask.kind === 'move'" :size="18" aria-hidden="true" />
          <Trash2 v-else :size="18" class="sp__danger" aria-hidden="true" />
          <h2 class="at-dialog__title">{{ dialogTitle }}</h2>
        </div>
        <p class="at-dialog__text">{{ ask.kind === 'move' ? t('data.storage.confirmBody') : t('data.storage.emptyBody') }}</p>
        <div class="at-dialog__actions">
          <button type="button" class="at-btn at-btn--quiet" @click="ask = null">{{ t('data.common.cancel') }}</button>
          <button type="button" class="at-btn" :class="ask.kind === 'empty' ? 'at-btn--danger' : 'at-btn--primary'" data-testid="storage-confirm-yes" @click="confirmed">
            {{ ask.kind === 'empty' ? t('data.storage.empty') : t('data.storage.move') }}
          </button>
        </div>
      </div>
    </v-dialog>
  </div>
</template>

<style scoped>
.sp {
  display: grid;
  gap: 14px;
}
.sp__head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sp__disk {
  font-size: 0.875rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
}
.sp__fill {
  flex: 1;
}
.tbl-wrap {
  overflow-x: auto;
}
.sp__barcol {
  inline-size: 96px;
}
.sp__bar {
  display: block;
  inline-size: 88px;
  block-size: 6px;
  border-radius: 3px;
  overflow: hidden;
  background: rgb(var(--v-theme-surface-sunken));
}
.sp__bar > span {
  display: block;
  block-size: 100%;
  min-inline-size: 1px;
  background: rgb(var(--v-theme-ink-3));
}
.sp__sec {
  display: grid;
  gap: 8px;
  padding-block-start: 14px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.sp__title {
  font-size: 0.9375rem;
  font-weight: 600;
}
.sp__rows {
  display: grid;
  margin: 0;
  padding: 0;
  list-style: none;
}
.sp__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  padding-block: 8px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
  font-size: 0.8125rem;
}
.sp__what {
  flex: 1;
  min-inline-size: 12rem;
  color: rgb(var(--v-theme-ink));
}
.sp__state {
  display: block;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.sp__qty {
  color: rgb(var(--v-theme-ink-2));
}
.sp__btns {
  display: inline-flex;
  gap: 4px;
}
.sp__result {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-success));
}
.sp__result--bad {
  color: rgb(var(--v-theme-warning));
}
.sp__files {
  display: grid;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
  overflow-wrap: anywhere;
}
.sp__danger {
  color: rgb(var(--v-theme-error));
}
</style>
