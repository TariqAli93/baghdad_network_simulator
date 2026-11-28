<script setup lang="ts">
/**
 * Exports of one run (Reports & Export; A5, A14). Every file is built by the backend from the run's records
 * (bns_studio.services.exports) and published as an artifact; this panel only asks for it and offers the download.
 * Recorded files download unchanged. GlobalBuildingAtlas runs: files holding per-building heights are listed with
 * the reason they are left out, never offered.
 */
import { Archive, Braces, Download, FileCode2, FileSpreadsheet, Globe, Grid3x3, Image, TriangleAlert } from '@lucide/vue'
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  exportRunFigure,
  exportRunGeotiff,
  exportRunReport,
  exportRunStations,
  exportRunStatistics,
  exportRunZip,
  useGetRunExports,
} from '@/api/generated/exports/exports'
import type { ArtifactOut } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { downloadArtifact, formatBytes, gridChoices, splitGrid } from '@/features/reports/exports'

const props = defineProps<{ runId: string; lang: 'ar' | 'en' }>()
const { t } = useI18n()

const catalog = useGetRunExports(computed(() => props.runId), { query: { enabled: computed(() => !!props.runId), staleTime: 30_000 } })
const grids = computed(() => gridChoices(catalog.data.value?.grids))
const figures = computed(() => catalog.data.value?.figures ?? [])
const grid = ref<string | null>(null)
const masked = ref(true)
const figure = ref<string | null>(null)
const figureFormat = ref<'svg' | 'png'>('svg')
const dpi = ref(300)
watch(
  () => props.runId,
  () => {
    grid.value = null
    figure.value = null
    for (const k of Object.keys(done)) delete done[k]
    for (const k of Object.keys(failed)) delete failed[k]
  },
)
watch(grids, (g) => {
  if (g.length && !g.some((x) => x.value === grid.value)) grid.value = (g.find((x) => x.layer === 'sinr_db') ?? g[0])!.value
}, { immediate: true })
watch(figures, (f) => {
  if (f.length && !f.some((x) => x.id === figure.value)) figure.value = f[0]!.id
}, { immediate: true })

const gridOptions = computed(() => grids.value.map((g) => ({ value: g.value, title: g.value, ltr: true })))
const figureOptions = computed(() => figures.value.map((f) => ({ value: f.id, title: f.id, subtitle: f.title, ltr: true })))

const busy = ref<string | null>(null)
const done = reactive<Record<string, ArtifactOut>>({})
const failed = reactive<Record<string, string>>({})

async function run(key: string, make: () => Promise<ArtifactOut>): Promise<void> {
  busy.value = key
  delete failed[key]
  try {
    done[key] = await make()
  } catch (e) {
    failed[key] = e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)
  } finally {
    busy.value = null
  }
}

const actions = computed(() => [
  { key: 'report', icon: FileCode2, make: () => exportRunReport(props.runId, { lang: props.lang }) },
  { key: 'zip', icon: Archive, make: () => exportRunZip(props.runId) },
  { key: 'csv', icon: FileSpreadsheet, make: () => exportRunStatistics(props.runId, { format: 'csv' }) },
  { key: 'json', icon: Braces, make: () => exportRunStatistics(props.runId, { format: 'json' }) },
  { key: 'geojson', icon: Globe, make: () => exportRunStations(props.runId) },
])

function exportGrid(): void {
  if (!grid.value) return
  const { carrier, layer } = splitGrid(grid.value)
  void run('geotiff', () => exportRunGeotiff(props.runId, carrier, layer, { masked: masked.value }))
}
function exportFigure(): void {
  if (!figure.value) return
  void run('figure', () => exportRunFigure(props.runId, figure.value!, { format: figureFormat.value, dpi: dpi.value }))
}
const catalogError = computed(() => {
  const e = catalog.error.value
  return e ? (e instanceof ApiError && e.offline ? t('common.offline') : String((e as Error).message ?? e)) : null
})
</script>

<template>
  <section class="tw:pb-4" aria-labelledby="rep-export" data-testid="export-panel">
    <h2 id="rep-export" class="an-sect">{{ t('reports.export.title') }}</h2>
    <p v-if="catalogError" class="tw:px-4 tw:text-bad" role="alert">{{ catalogError }}</p>
    <p v-if="catalog.data.value?.gba_restricted" class="tw:mx-4 tw:mb-2 tw:flex tw:gap-1.5 tw:text-warn" role="note" data-testid="gba-restricted">
      <TriangleAlert :size="14" class="tw:mt-px tw:shrink-0" aria-hidden="true" />{{ t('reports.export.gbaRestricted') }}
    </p>

    <!-- generated exports: one artifact each -->
    <ul class="tw:m-0 tw:grid tw:list-none tw:gap-1 tw:px-4 tw:ps-4">
      <li v-for="a in actions" :key="a.key" class="exp-row">
        <v-btn variant="outlined" size="small" class="exp" :prepend-icon="a.icon" :loading="busy === a.key" :disabled="!!busy || !runId" :data-testid="`export-${a.key}`" @click="run(a.key, a.make)">
          {{ t(`reports.export.${a.key}`) }}
        </v-btn>
        <a v-if="done[a.key]" :href="done[a.key]!.url" :download="done[a.key]!.filename" class="got" :data-testid="`download-${a.key}`" @click.prevent="downloadArtifact(done[a.key]!)">
          <Download :size="12" aria-hidden="true" /><bdi dir="ltr" class="mono tw:truncate">{{ done[a.key]!.filename }}</bdi>
          <bdi dir="ltr" class="num tw:shrink-0 tw:text-ink-3">{{ formatBytes(done[a.key]!.bytes) }}</bdi>
        </a>
        <span v-if="failed[a.key]" class="tw:text-2xs tw:text-bad" role="alert">{{ failed[a.key] }}</span>
      </li>
    </ul>

    <!-- result grids as GeoTIFF -->
    <div class="tw:mt-3 tw:grid tw:gap-1.5 tw:px-4">
      <h3 class="sub"><Grid3x3 :size="13" aria-hidden="true" />{{ t('reports.export.geotiff') }}</h3>
      <ToolbarSelect v-if="gridOptions.length" v-model="grid" :options="gridOptions" :label="t('reports.export.grid')" mono compact max-width="100%" />
      <label class="tw:flex tw:items-center tw:gap-2 tw:text-2xs tw:text-ink-2"><input v-model="masked" type="checkbox" class="check" data-testid="geotiff-masked" />{{ t('reports.export.masked') }}</label>
      <div class="exp-row">
        <v-btn variant="outlined" size="small" class="exp" :prepend-icon="Grid3x3" :loading="busy === 'geotiff'" :disabled="!!busy || !grid" data-testid="export-geotiff" @click="exportGrid">{{ t('reports.export.make') }}</v-btn>
        <a v-if="done.geotiff" :href="done.geotiff.url" class="got" data-testid="download-geotiff" @click.prevent="downloadArtifact(done.geotiff)">
          <Download :size="12" aria-hidden="true" /><bdi dir="ltr" class="mono tw:truncate">{{ done.geotiff.filename }}</bdi>
          <bdi dir="ltr" class="num tw:shrink-0 tw:text-ink-3">{{ formatBytes(done.geotiff.bytes) }}</bdi>
        </a>
        <span v-if="failed.geotiff" class="tw:text-2xs tw:text-bad" role="alert">{{ failed.geotiff }}</span>
      </div>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('reports.export.geotiffNote') }}</p>
    </div>

    <!-- publication figures -->
    <div class="tw:mt-3 tw:grid tw:gap-1.5 tw:px-4">
      <h3 class="sub"><Image :size="13" aria-hidden="true" />{{ t('reports.export.figures') }}</h3>
      <ToolbarSelect v-if="figureOptions.length" v-model="figure" :options="figureOptions" :label="t('reports.export.figure')" mono compact max-width="100%" />
      <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
        <v-btn-toggle v-model="figureFormat" mandatory density="compact" :aria-label="t('reports.export.format')">
          <v-btn value="svg" height="26" class="tw:text-2xs">SVG</v-btn>
          <v-btn value="png" height="26" class="tw:text-2xs">PNG</v-btn>
        </v-btn-toggle>
        <label v-if="figureFormat === 'png'" class="tw:flex tw:items-center tw:gap-1 tw:text-2xs tw:text-ink-2">
          <input v-model.number="dpi" type="number" min="150" max="600" step="50" class="dpi num" :aria-label="t('reports.export.dpi')" />dpi
        </label>
      </div>
      <div class="exp-row">
        <v-btn variant="outlined" size="small" class="exp" :prepend-icon="Image" :loading="busy === 'figure'" :disabled="!!busy || !figure" data-testid="export-figure" @click="exportFigure">{{ t('reports.export.make') }}</v-btn>
        <a v-if="done.figure" :href="done.figure.url" class="got" data-testid="download-figure" @click.prevent="downloadArtifact(done.figure)">
          <Download :size="12" aria-hidden="true" /><bdi dir="ltr" class="mono tw:truncate">{{ done.figure.filename }}</bdi>
          <bdi dir="ltr" class="num tw:shrink-0 tw:text-ink-3">{{ formatBytes(done.figure.bytes) }}</bdi>
        </a>
        <span v-if="failed.figure" class="tw:text-2xs tw:text-bad" role="alert">{{ failed.figure }}</span>
      </div>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('reports.export.figuresNote') }}</p>
    </div>

    <!-- the run's recorded files, unchanged -->
    <div class="tw:mt-3 tw:px-4">
      <h3 class="sub">{{ t('reports.export.recorded') }}</h3>
      <ul class="tw:m-0 tw:grid tw:list-none tw:gap-0.5 tw:ps-0" data-testid="recorded-files">
        <li v-for="f in catalog.data.value?.files ?? []" :key="f.name" class="tw:flex tw:min-w-0 tw:items-center tw:gap-2 tw:text-2xs">
          <a v-if="f.url" :href="f.url" :download="f.name" class="tw:min-w-0 tw:truncate tw:text-primary"><bdi dir="ltr" class="mono">{{ f.name }}</bdi></a>
          <span v-else class="tw:min-w-0 tw:truncate tw:text-ink-3 tw:line-through" :title="f.left_out_reason ?? ''"><bdi dir="ltr" class="mono">{{ f.name }}</bdi></span>
          <bdi dir="ltr" class="num tw:ms-auto tw:shrink-0 tw:text-ink-3">{{ formatBytes(f.bytes) }}</bdi>
        </li>
      </ul>
      <p class="tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('reports.export.note') }}</p>
    </div>
  </section>
</template>

<style scoped>
.exp {
  justify-content: flex-start;
  text-transform: none;
  letter-spacing: normal;
}
.exp-row {
  display: grid;
  gap: 2px;
}
.got {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  font-size: 0.6875rem;
  color: rgb(var(--v-theme-primary));
}
.sub {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.6875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-2));
}
.check {
  accent-color: rgb(var(--v-theme-primary));
}
.dpi {
  inline-size: 4.5rem;
  padding: 1px 4px;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 3px;
  background: rgb(var(--v-theme-surface));
}
</style>
