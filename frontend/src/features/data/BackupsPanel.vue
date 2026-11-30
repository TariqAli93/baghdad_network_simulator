<script setup lang="ts">
/**
 * Backups: the database (online backup) and every experiment file, on demand, listed and verified. Restoring needs
 * the studio stopped, so it is a command: each backup's own restore command and the procedure as the server states
 * them (shown as recorded, in English; a command is never translated).
 */
import { ChevronRight, CircleCheck, CircleX, DatabaseBackup, LoaderCircle, ShieldCheck } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { createStudioBackup, getListStudioBackupsQueryKey, useListStudioBackups, verifyStudioBackup } from '@/api/generated/data/data'
import type { BackupCheck } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import StateBlock from '@/components/StateBlock.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { formatBytes } from '@/features/reports/exports'
import { stamp } from '@/lib/format'

const { t } = useI18n()
const qc = useQueryClient()
const list = useListStudioBackups({ query: { staleTime: 0 } })
const busy = ref<string | null>(null)
const failure = ref<string | null>(null)
const checks = reactive<Record<string, BackupCheck>>({})

async function run(key: string, fn: () => Promise<unknown>): Promise<void> {
  busy.value = key
  failure.value = null
  try {
    await fn()
  } catch (e) {
    failure.value = t('data.common.failed', { message: e instanceof ApiError ? e.message : String(e) })
  } finally {
    busy.value = null
    await qc.invalidateQueries({ queryKey: getListStudioBackupsQueryKey() })
  }
}
const makeBackup = () => run('make', () => createStudioBackup())
const verify = (name: string) => run(name, async () => (checks[name] = await verifyStudioBackup(name)))
</script>

<template>
  <div class="bp" data-testid="backups-panel">
    <div class="bp__act">
      <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="!!busy" :aria-busy="busy === 'make'" data-testid="backup-make" @click="makeBackup">
        <LoaderCircle v-if="busy === 'make'" :size="15" class="at-spin" aria-hidden="true" />
        <DatabaseBackup v-else :size="15" aria-hidden="true" />{{ t('data.backups.make') }}
      </button>
    </div>

    <section class="bp__sec" aria-labelledby="bk-list">
      <h3 id="bk-list" class="bp__title">{{ t('data.backups.list') }}</h3>
      <QueryState :loading="list.isLoading.value" :error="list.error.value" compact @retry="list.refetch()">
        <StateBlock v-if="!list.data.value?.backups.length" kind="empty" :title="t('data.backups.none')" plain />
        <ul v-else class="bp__rows">
          <li v-for="b in list.data.value?.backups ?? []" :key="b.name" class="bp__row" data-testid="backup-row">
            <div class="bp__line">
              <bdi dir="ltr" class="bp__name">{{ b.name }}</bdi>
              <span v-if="b.verified" class="at-tag at-tag--ok">{{ t('data.backups.verifiedTag') }}</span>
              <span class="bp__fill" />
              <button type="button" class="at-btn at-btn--quiet at-btn--sm" :disabled="!!busy" :aria-busy="busy === b.name" @click="verify(b.name)">
                <LoaderCircle v-if="busy === b.name" :size="14" class="at-spin" aria-hidden="true" />
                <ShieldCheck v-else :size="14" aria-hidden="true" />{{ t('data.backups.verify') }}
              </button>
            </div>
            <div class="bp__facts">
              <bdi dir="ltr" class="num">{{ stamp(b.created_utc) }}</bdi>
              <bdi dir="ltr" class="num">{{ b.database_bytes === null ? '—' : formatBytes(b.database_bytes) }}</bdi>
              <span>{{ t('data.backups.experiments', { n: b.experiments }) }}</span>
            </div>
            <p v-if="checks[b.name]" class="bp__check" :class="{ 'bp__check--bad': !checks[b.name]!.ok }" role="status">
              <component :is="checks[b.name]!.ok ? CircleCheck : CircleX" :size="14" aria-hidden="true" />
              {{ checks[b.name]!.ok ? t('data.backups.ok') : t('data.backups.bad', { problems: checks[b.name]!.problems.join('; ') }) }}
            </p>
            <details v-if="b.restore" class="bp__det">
              <summary><ChevronRight :size="14" class="bp__chev" aria-hidden="true" />{{ t('data.backups.restoreThis') }}</summary>
              <pre class="code bp__cmd" dir="ltr">{{ b.restore }}</pre>
            </details>
          </li>
        </ul>
      </QueryState>
    </section>

    <section class="bp__sec" aria-labelledby="bk-restore">
      <h3 id="bk-restore" class="bp__title">{{ t('data.backups.procedure') }}</h3>
      <p class="bp__proc" dir="ltr" lang="en">{{ list.data.value?.restore_procedure }}</p>
    </section>
    <p v-if="failure" class="at-note at-note--bad" role="alert">{{ failure }}</p>
  </div>
</template>

<style scoped>
.bp {
  display: grid;
  gap: 14px;
}
.bp__act {
  display: flex;
}
.bp__sec {
  display: grid;
  gap: 8px;
  padding-block-start: 14px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.bp__title {
  font-size: 0.9375rem;
  font-weight: 600;
}
.bp__rows {
  display: grid;
  margin: 0;
  padding: 0;
  list-style: none;
}
.bp__row {
  display: grid;
  gap: 4px;
  padding-block: 10px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.bp__line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
}
.bp__name {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.875rem;
  font-weight: 500;
}
.bp__fill {
  flex: 1;
}
.bp__facts {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.bp__check {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-success));
}
.bp__check--bad {
  color: rgb(var(--v-theme-error));
}
.bp__det summary {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 4px;
  margin-inline-start: -4px;
  border-radius: 6px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  cursor: pointer;
  list-style: none;
}
.bp__det summary::-webkit-details-marker {
  display: none;
}
.bp__det summary:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
[dir='rtl'] .bp__chev {
  rotate: 180deg;
}
.bp__det[open] .bp__chev {
  rotate: 90deg;
}
.bp__cmd {
  margin-block-start: 6px;
  padding: 8px 10px;
  border-radius: 8px;
  font-size: 0.75rem;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-sunken));
}
.bp__proc {
  font-size: 0.8125rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>
