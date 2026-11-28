<script setup lang="ts">
/** Backups: the database (online backup) and every experiment file, on demand, listed and verified. Restoring needs
 * the studio stopped, so it is a command; the procedure is shown as the server states it. */
import { DatabaseBackup, ShieldCheck } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { createStudioBackup, getListStudioBackupsQueryKey, useListStudioBackups, verifyStudioBackup } from '@/api/generated/data/data'
import type { BackupCheck } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { formatBytes } from '@/features/reports/exports'
import { stamp } from '@/features/analysis/runs'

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
  <div class="tw:grid tw:gap-3 tw:text-xs" data-testid="backups-panel">
    <div><v-btn color="primary" size="small" :prepend-icon="DatabaseBackup" :loading="busy === 'make'" :disabled="!!busy" data-testid="backup-make" @click="makeBackup">{{ t('data.backups.make') }}</v-btn></div>
    <h3 class="tw:font-semibold tw:text-ink">{{ t('data.backups.list') }}</h3>
    <p v-if="!list.data.value?.backups.length" class="tw:text-ink-3">{{ t('data.common.none') }}</p>
    <div v-for="b in list.data.value?.backups ?? []" :key="b.name" class="tw:flex tw:flex-wrap tw:items-center tw:gap-2" data-testid="backup-row">
      <bdi dir="ltr" class="mono">{{ b.name }}</bdi>
      <span class="tw:text-ink-3"><bdi dir="ltr" class="num">{{ stamp(b.created_utc) }} · {{ formatBytes(b.database_bytes) }}</bdi> · {{ t('data.backups.experiments', { n: b.experiments }) }}</span>
      <span v-if="b.verified" class="an-tag an-tag--ok">{{ t('data.backups.verifiedTag') }}</span>
      <v-btn size="x-small" variant="text" :prepend-icon="ShieldCheck" :disabled="!!busy" :loading="busy === b.name" @click="verify(b.name)">{{ t('data.backups.verify') }}</v-btn>
      <span v-if="checks[b.name]" :class="checks[b.name]!.ok ? 'tw:text-ok' : 'tw:text-bad'">{{ checks[b.name]!.ok ? t('data.backups.ok') : t('data.backups.bad', { problems: checks[b.name]!.problems.join('; ') }) }}</span>
    </div>
    <h3 class="tw:font-semibold tw:text-ink">{{ t('data.backups.procedure') }}</h3>
    <p class="tw:text-ink-2" dir="ltr" lang="en">{{ list.data.value?.restore_procedure }}</p>
    <p v-if="failure" class="tw:text-bad" role="alert">{{ failure }}</p>
  </div>
</template>
