<script setup lang="ts">
/**
 * Exports of one run (Reports & Export › Export; A5, A14). Every file is built by the backend from the run's records
 * (bns_studio.services.exports) and published as an artifact; this view only asks for it and offers the download:
 * the printable report as an HTML file, the run as a ZIP, the recorded statistics as CSV or JSON, the stations as
 * GeoJSON (WGS 84), one result grid as GeoTIFF, a publication figure as SVG or PNG (300 dpi by default), and the
 * run's recorded files unchanged. Every export carries the run's classification. GlobalBuildingAtlas runs: files
 * holding per-building heights are listed with the reason they are left out, never offered.
 */
import { Archive, Braces, Download, FileCode2, FileSpreadsheet, Globe, Grid3x3, Image } from '@lucide/vue'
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
import EngField from '@/components/EngField.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import Toggle from '@/components/Toggle.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { downloadArtifact, formatBytes, gridChoices, splitGrid } from '@/features/reports/exports'
import { busyReason, dpiReason, figureReason, geotiffReason } from '@/features/reports/reasons'
import { useIsolatedText } from '@/features/roadmap/useText'
import { errorMessage } from '@/lib/format'

const props = defineProps<{ runId: string; lang: 'ar' | 'en' }>()
const { t } = useI18n()
const ti = useIsolatedText()

const catalog = useGetRunExports(computed(() => props.runId), { query: { enabled: computed(() => !!props.runId), staleTime: 30_000 } })
const grids = computed(() => gridChoices(catalog.data.value?.grids))
const figures = computed(() => catalog.data.value?.figures ?? [])
const files = computed(() => catalog.data.value?.files ?? [])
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
watch(
  grids,
  (g) => {
    if (g.length && !g.some((x) => x.value === grid.value)) grid.value = (g.find((x) => x.layer === 'sinr_db') ?? g[0])!.value
  },
  { immediate: true },
)
watch(
  figures,
  (f) => {
    if (f.length && !f.some((x) => x.id === figure.value)) figure.value = f[0]!.id
  },
  { immediate: true },
)

const gridOptions = computed(() => grids.value.map((g) => ({ value: g.value, title: g.value, ltr: true as const })))
const figureOptions = computed(() => figures.value.map((f) => ({ value: f.id, title: f.id, subtitle: f.title, ltr: true as const })))
const formats = [
  { value: 'svg' as const, label: 'SVG', ltr: true },
  { value: 'png' as const, label: 'PNG', ltr: true },
]

const busy = ref<string | null>(null)
const done = reactive<Record<string, ArtifactOut>>({})
const failed = reactive<Record<string, string>>({})

async function run(key: string, make: () => Promise<ArtifactOut>): Promise<void> {
  busy.value = key
  delete failed[key]
  try {
    done[key] = await make()
  } catch (e) {
    failed[key] = errorMessage(e, t('common.offline'))
  } finally {
    busy.value = null
  }
}

const LANG_NAME = { ar: 'العربية', en: 'English' } as const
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
function setDpi(v: number | string): void {
  const n = Number(v)
  if (Number.isFinite(n)) dpi.value = Math.round(n)
}
const catalogError = computed(() => (catalog.error.value ? errorMessage(catalog.error.value, t('common.offline')) : null))
const label = (key: string) => t(`reports.export.${key}`)
</script>

<template>
  <div class="xp" data-testid="export-panel">
    <p class="xp__intro">{{ ti('reports.export.note') }}</p>
    <p v-if="catalog.data.value?.gba_restricted" class="at-callout at-callout--warn" role="note" data-testid="gba-restricted">{{ ti('reports.export.gbaRestricted') }}</p>
    <StateBlock v-if="catalogError" kind="error" :title="t('reports.export.catalogFailed')" :text="catalogError" compact>
      <v-btn size="small" variant="outlined" @click="catalog.refetch()">{{ t('common.retry') }}</v-btn>
    </StateBlock>

    <!-- generated exports: one artifact each -->
    <section class="xp__sec" aria-labelledby="xp-generated">
      <h3 id="xp-generated" class="xp__title">{{ t('reports.export.generated') }}</h3>
      <ul class="xp__list">
        <li v-for="a in actions" :key="a.key" class="xp__row" :data-export="a.key">
          <span class="xp__icon" aria-hidden="true"><component :is="a.icon" :size="18" /></span>
          <div class="xp__what">
            <p class="xp__name">{{ label(a.key) }}</p>
            <p class="xp__desc">{{ ti(`reports.export.desc.${a.key}`, { lang: LANG_NAME[lang] }) }}</p>
          </div>
          <ExplainedAction :reason="busyReason(busy, a.key, t)" class="xp__do">
            <template #default="{ disabled }">
              <v-btn
                variant="outlined"
                size="small"
                :prepend-icon="Download"
                :loading="busy === a.key"
                :disabled="disabled"
                :aria-label="`${t('reports.export.make')}: ${label(a.key)}`"
                :data-testid="`export-${a.key}`"
                @click="run(a.key, a.make)"
              >
                {{ t('reports.export.make') }}
              </v-btn>
            </template>
          </ExplainedAction>
          <div v-if="done[a.key] || failed[a.key]" class="xp__result" aria-live="polite">
            <a v-if="done[a.key]" :href="done[a.key]!.url" :download="done[a.key]!.filename" class="xp__got" :data-testid="`download-${a.key}`" @click.prevent="downloadArtifact(done[a.key]!)">
              <Download :size="14" aria-hidden="true" /><bdi dir="ltr" class="xp__file">{{ done[a.key]!.filename }}</bdi>
              <bdi dir="ltr" class="xp__size">{{ formatBytes(done[a.key]!.bytes) }}</bdi>
            </a>
            <p v-if="failed[a.key]" class="at-note at-note--bad" role="alert">{{ failed[a.key] }}</p>
          </div>
        </li>
      </ul>
    </section>

    <!-- one result grid as GeoTIFF -->
    <section class="xp__sec" aria-labelledby="xp-geotiff">
      <h3 id="xp-geotiff" class="xp__title"><Grid3x3 :size="16" aria-hidden="true" class="xp__title-glyph" />{{ t('reports.export.geotiff') }}</h3>
      <div class="xp__form">
        <div class="xp__field">
          <span class="xp__label" aria-hidden="true">{{ t('reports.export.grid') }}</span>
          <ToolbarSelect v-if="gridOptions.length" v-model="grid" :options="gridOptions" :label="t('reports.export.grid')" compact max-width="22rem" />
          <span v-else class="xp__none">{{ t('reports.reasons.noGrid') }}</span>
        </div>
        <div class="xp__field">
          <span class="xp__label" aria-hidden="true">{{ t('reports.export.cells') }}</span>
          <Toggle v-model="masked" :label="t('reports.export.masked')" show-label testid="geotiff-masked" class="xp__toggle" />
        </div>
      </div>
      <div class="xp__actions">
        <ExplainedAction :reason="geotiffReason(busy, grid, grids.length, t)">
          <template #default="{ disabled }">
            <v-btn variant="outlined" size="small" :prepend-icon="Download" :loading="busy === 'geotiff'" :disabled="disabled" :aria-label="`${t('reports.export.make')}: ${t('reports.export.geotiff')}`" data-testid="export-geotiff" @click="exportGrid">
              {{ t('reports.export.make') }}
            </v-btn>
          </template>
        </ExplainedAction>
      </div>
      <div v-if="done.geotiff || failed.geotiff" class="xp__result xp__result--form" aria-live="polite">
        <a v-if="done.geotiff" :href="done.geotiff.url" class="xp__got" data-testid="download-geotiff" @click.prevent="downloadArtifact(done.geotiff)">
          <Download :size="14" aria-hidden="true" /><bdi dir="ltr" class="xp__file">{{ done.geotiff.filename }}</bdi>
          <bdi dir="ltr" class="xp__size">{{ formatBytes(done.geotiff.bytes) }}</bdi>
        </a>
        <p v-if="failed.geotiff" class="at-note at-note--bad" role="alert">{{ failed.geotiff }}</p>
      </div>
      <p class="xp__desc">{{ ti('reports.export.geotiffNote') }}</p>
    </section>

    <!-- a publication figure -->
    <section class="xp__sec" aria-labelledby="xp-figure">
      <h3 id="xp-figure" class="xp__title"><Image :size="16" aria-hidden="true" class="xp__title-glyph" />{{ t('reports.export.figures') }}</h3>
      <div class="xp__form">
        <div class="xp__field">
          <span class="xp__label" aria-hidden="true">{{ t('reports.export.figure') }}</span>
          <ToolbarSelect v-if="figureOptions.length" v-model="figure" :options="figureOptions" :label="t('reports.export.figure')" compact max-width="22rem" />
          <span v-else class="xp__none">{{ t('reports.reasons.noFigure') }}</span>
        </div>
        <div class="xp__field">
          <span class="xp__label" aria-hidden="true">{{ t('reports.export.format') }}</span>
          <Segmented v-model="figureFormat" :options="formats" :label="t('reports.export.format')" size="sm" testid="figure-format" />
        </div>
        <div class="xp__field xp__field--dpi">
          <EngField
            :model-value="dpi"
            :label="t('reports.export.dpi')"
            unit="dpi"
            :step="50"
            integer
            :disabled="figureFormat === 'svg'"
            :disabled-reason="dpiReason(figureFormat, t)"
            testid="figure-dpi"
            @commit="setDpi"
          />
        </div>
      </div>
      <div class="xp__actions">
        <ExplainedAction :reason="figureReason(busy, figure, figures.length, t)">
          <template #default="{ disabled }">
            <v-btn variant="outlined" size="small" :prepend-icon="Download" :loading="busy === 'figure'" :disabled="disabled" :aria-label="`${t('reports.export.make')}: ${t('reports.export.figures')}`" data-testid="export-figure" @click="exportFigure">
              {{ t('reports.export.make') }}
            </v-btn>
          </template>
        </ExplainedAction>
      </div>
      <div v-if="done.figure || failed.figure" class="xp__result xp__result--form" aria-live="polite">
        <a v-if="done.figure" :href="done.figure.url" class="xp__got" data-testid="download-figure" @click.prevent="downloadArtifact(done.figure)">
          <Download :size="14" aria-hidden="true" /><bdi dir="ltr" class="xp__file">{{ done.figure.filename }}</bdi>
          <bdi dir="ltr" class="xp__size">{{ formatBytes(done.figure.bytes) }}</bdi>
        </a>
        <p v-if="failed.figure" class="at-note at-note--bad" role="alert">{{ failed.figure }}</p>
      </div>
      <p class="xp__desc">{{ ti('reports.export.figuresNote') }}</p>
    </section>

    <!-- the run's recorded files, unchanged -->
    <section class="xp__sec" aria-labelledby="xp-recorded">
      <h3 id="xp-recorded" class="xp__title">{{ t('reports.export.recorded') }}</h3>
      <StateBlock v-if="catalog.isPending.value" kind="loading" :title="t('common.loading')" compact plain />
      <div v-else class="xp__scroll">
        <table class="at-table" data-testid="recorded-files">
          <thead>
            <tr>
              <th scope="col">{{ t('reports.export.file') }}</th>
              <th scope="col" class="num">{{ t('reports.export.size') }}</th>
              <th scope="col">{{ t('reports.export.state') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="f in files" :key="f.name" :data-exportable="f.exportable">
              <td>
                <a v-if="f.url" :href="f.url" :download="f.name" class="at-link"><bdi dir="ltr">{{ f.name }}</bdi></a>
                <span v-else class="xp__out"><bdi dir="ltr">{{ f.name }}</bdi></span>
              </td>
              <td class="num"><bdi dir="ltr" class="xp__size">{{ formatBytes(f.bytes) }}</bdi></td>
              <td>
                <span v-if="f.url" class="xp__state">{{ t('reports.export.unchanged') }}</span>
                <span v-else class="at-tag at-tag--warn" :title="f.left_out_reason ?? ''">{{ t('reports.export.leftOut') }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.xp {
  display: grid;
  gap: 28px;
}
.xp__intro {
  max-inline-size: 75ch;
  font-size: 0.8125rem;
  line-height: 1.55;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: pretty;
}
.xp__intro:lang(ar) {
  line-height: 1.7;
}
.xp__sec {
  display: grid;
  gap: 10px;
}
.xp__title {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-block-end: 8px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
  font-size: 0.9375rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.xp__title-glyph {
  color: rgb(var(--v-theme-ink-3));
}
.xp__list {
  display: grid;
  margin: 0;
  padding: 0;
  list-style: none;
}
.xp__row {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr) auto;
  align-items: center;
  gap: 4px 12px;
  padding-block: 10px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.xp__icon {
  display: grid;
  place-items: center;
  inline-size: 32px;
  block-size: 32px;
  border-radius: 8px;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-variant));
}
.xp__what {
  display: grid;
  gap: 2px;
  min-inline-size: 0;
}
.xp__name {
  font-size: 0.875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.xp__desc {
  max-inline-size: 80ch;
  font-size: 0.75rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-3));
  text-wrap: pretty;
}
.xp__desc:lang(ar) {
  line-height: 1.65;
}
.xp__result {
  grid-column: 2 / -1;
  display: grid;
  gap: 2px;
}
.xp__got {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  justify-self: start;
  max-inline-size: 100%;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
  text-decoration: underline;
  text-decoration-color: rgba(var(--v-theme-ink-3), 0.6);
  text-underline-offset: 3px;
  border-radius: 4px;
}
.xp__got:hover {
  text-decoration-color: rgb(var(--v-theme-ink));
}
.xp__file {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.xp__size {
  flex: none;
  font-weight: 400;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-3));
}
.xp__form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 12px 24px;
}
.xp__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.xp__field {
  display: grid;
  gap: 4px;
  min-inline-size: 0;
}
.xp__field--dpi {
  inline-size: 16rem;
}
.xp__label {
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.xp__none {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
}
.xp__toggle {
  min-block-size: 28px;
}
.xp__result--form {
  grid-column: auto;
}
.xp__scroll {
  overflow-x: auto;
}
.xp__out {
  color: rgb(var(--v-theme-ink-3));
  text-decoration: line-through;
  text-decoration-color: rgba(var(--v-theme-ink-3), 0.7);
}
.xp__state {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
</style>
