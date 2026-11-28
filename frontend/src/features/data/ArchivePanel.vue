<script setup lang="ts">
/**
 * Project archives (.bnsproj): export one study area (published as an artifact, then downloaded) and import an
 * archive after checking it (every security check and the plan: what would be written, what is already here, the
 * conflicts). An import with a conflict is refused by the server; nothing is overwritten.
 */
import { Download, FileArchive, Import, SearchCheck } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { exportArchive } from '@/api/generated/data/data'
import type { ArchiveExport, ArchiveImport } from '@/api/generated/model'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import { ApiError } from '@/api/http'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { importArchive, inspectArchive } from '@/features/data/api'
import type { ArchivePlan } from '@/features/data/schemas'
import { downloadArtifact, formatBytes } from '@/features/reports/exports'

const { t } = useI18n()
const areas = useListStudyAreas({ query: { staleTime: 60_000 } })
const area = ref<string | null>(null)
watch(
  () => areas.data.value,
  (list) => {
    if (list?.length && !area.value) area.value = (list.find((a) => a.role === 'study district') ?? list[0])!.name
  },
  { immediate: true },
)
const areaOptions = computed(() => (areas.data.value ?? []).map((a) => ({ value: a.name, title: a.name, ltr: true })))
const includeCache = ref(true)
const includeScenes = ref(true)
const built = ref<ArchiveExport | null>(null)
const file = ref<File | null>(null)
const plan = ref<ArchivePlan | null>(null)
const result = ref<ArchiveImport | null>(null)
const busy = ref<string | null>(null)
const failure = ref<string | null>(null)

function errorText(e: unknown): string {
  return e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String((e as Error).message ?? e)
}
async function run<T>(key: string, fn: () => Promise<T>): Promise<T | null> {
  busy.value = key
  failure.value = null
  try {
    return await fn()
  } catch (e) {
    failure.value = t('data.common.failed', { message: errorText(e) })
    return null
  } finally {
    busy.value = null
  }
}
async function doExport(): Promise<void> {
  if (!area.value) return
  built.value = await run('export', () => exportArchive({ area: area.value!, include_cache: includeCache.value, include_scenes: includeScenes.value }))
}
function onFile(e: Event): void {
  file.value = (e.target as HTMLInputElement).files?.[0] ?? null
  plan.value = null
  result.value = null
}
async function inspect(): Promise<void> {
  if (file.value) plan.value = await run('inspect', () => inspectArchive(file.value!))
}
async function doImport(): Promise<void> {
  if (file.value) result.value = await run('import', () => importArchive(file.value!))
}
</script>

<template>
  <div class="tw:grid tw:gap-4 tw:text-xs" data-testid="archive-panel">
    <section class="tw:grid tw:gap-2" aria-labelledby="ar-exp">
      <h3 id="ar-exp" class="tw:font-semibold tw:text-ink">{{ t('data.archives.export') }}</h3>
      <ToolbarSelect v-if="areaOptions.length" v-model="area" :options="areaOptions" :label="t('data.archives.area')" mono max-width="100%" />
      <label class="tw:flex tw:items-center tw:gap-2"><input v-model="includeCache" type="checkbox" />{{ t('data.archives.includeCache') }}</label>
      <label class="tw:flex tw:items-center tw:gap-2"><input v-model="includeScenes" type="checkbox" />{{ t('data.archives.includeScenes') }}</label>
      <div><v-btn color="primary" size="small" :prepend-icon="FileArchive" :disabled="!area || !!busy" :loading="busy === 'export'" data-testid="archive-export" @click="doExport">{{ t('data.archives.make') }}</v-btn></div>
      <div v-if="built" class="tw:flex tw:flex-wrap tw:items-center tw:gap-2" data-testid="archive-built">
        <span>{{ t('data.archives.built', { runs: built.runs, experiments: built.experiments, files: built.files, size: formatBytes(built.artifact.bytes) }) }}</span>
        <a :href="built.artifact.url" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-primary" @click.prevent="downloadArtifact(built.artifact)"><Download :size="12" /><bdi dir="ltr" class="mono">{{ built.artifact.filename }}</bdi></a>
      </div>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('data.archives.gba') }}</p>
    </section>

    <section class="tw:grid tw:gap-2" aria-labelledby="ar-imp">
      <h3 id="ar-imp" class="tw:font-semibold tw:text-ink">{{ t('data.archives.import') }}</h3>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('data.archives.rules') }}</p>
      <label class="tw:grid tw:gap-1"><span class="tw:text-2xs tw:text-ink-3">{{ t('data.archives.choose') }}</span><input type="file" accept=".bnsproj,.zip" data-testid="archive-file" @change="onFile" /></label>
      <div><v-btn size="small" variant="outlined" :prepend-icon="SearchCheck" :disabled="!file || !!busy" :loading="busy === 'inspect'" data-testid="archive-inspect" @click="inspect">{{ t('data.archives.inspect') }}</v-btn></div>
      <template v-if="plan">
        <p data-testid="archive-plan">{{ t('data.archives.plan', { area: plan.area, runs: plan.runs.length, experiments: plan.experiments.length, write: plan.write, skip: plan.skip, obs: plan.observations_new }) }}</p>
        <template v-if="plan.conflicts.length">
          <p class="tw:text-bad">{{ t('data.archives.conflicts') }}</p>
          <ul class="tw:m-0 tw:list-none tw:ps-0"><li v-for="c in plan.conflicts" :key="c.item"><bdi dir="ltr" class="mono">{{ c.item }}</bdi> — <span dir="ltr" lang="en">{{ c.reason }}</span></li></ul>
        </template>
        <div><v-btn color="primary" size="small" :prepend-icon="Import" :disabled="!!plan.conflicts.length || !!busy" :loading="busy === 'import'" data-testid="archive-import" @click="doImport">{{ t('data.archives.doImport') }}</v-btn></div>
      </template>
      <p v-if="result" class="tw:text-ok" data-testid="archive-imported">{{ t('data.archives.imported', { written: result.written, skipped: result.skipped, obs: result.observations_added }) }}</p>
    </section>
    <p v-if="failure" class="tw:text-bad" role="alert">{{ failure }}</p>
  </div>
</template>
