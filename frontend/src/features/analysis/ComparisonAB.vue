<script setup lang="ts">
/**
 * Comparison › two runs A/B. First what differs (the core's comparability check, the recorded configuration and the
 * grid metadata), then the two recorded grids side by side on one colour scale, and the difference layer B − A
 * computed by the core (bns.app.results.difference_map: outdoor cells with a value in both, symmetric colour limit at
 * the 99th percentile of |B − A|). The backend refuses the difference when the receiver grids differ (P4, A10).
 */
import type { Map as MlMap } from 'maplibre-gl'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useCompareRuns } from '@/api/generated/analysis/analysis'
import { useGetPresentation } from '@/api/generated/catalog/catalog'
import type { GridMeta, NetworkSummary, RunCarrier, RunDetail } from '@/api/generated/model'
import { useGetRun } from '@/api/generated/runs/runs'
import { useListBuildings, useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import { ApiError } from '@/api/http'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import WorkspaceLayout from '@/components/WorkspaceLayout.vue'
import AbMapPane from '@/features/analysis/AbMapPane.vue'
import AnalysisLegend from '@/features/analysis/AnalysisLegend.vue'
import { gridIssues, sharedRange, type GridField } from '@/features/analysis/compare'
import { useDifference } from '@/features/analysis/data'
import { configRows } from '@/features/analysis/runs'
import { useAnalysisStore } from '@/features/analysis/store'
import type { FeatureCollection } from '@/features/map/StudioMap.vue'
import { scaleFor, useRasterImage, type Scale } from '@/features/map/raster'
import { useGrid } from '@/features/studio/data'
import { ghz, mhz, stamp } from '@/lib/format'
import '@/features/analysis/sheet.css'

const props = defineProps<{ runA: string; runB: string }>()
const { t } = useI18n()
const store = useAnalysisStore()
const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }

const a = useGetRun(computed(() => props.runA), { query: { enabled: computed(() => !!props.runA), ...FOREVER } })
const b = useGetRun(computed(() => props.runB), { query: { enabled: computed(() => !!props.runB), ...FOREVER } })
const presentation = useGetPresentation({ query: FOREVER })
const areas = useListStudyAreas({ query: { staleTime: 5 * 60_000 } })

// ------------------------------------------------------------------ carriers and layer
const carriersA = computed(() => (a.data.value?.carriers ?? []).filter((c) => c.network))
const carriersB = computed(() => (b.data.value?.carriers ?? []).filter((c) => c.network))
const carrierA = computed(() => carriersA.value.find((c) => c.id === store.carrierA) ?? null)
const carrierB = computed(() => carriersB.value.find((c) => c.id === store.carrierB) ?? null)

function match(list: RunCarrier[], like: RunCarrier | null): string {
  return (list.find((c) => c.id === like?.id) ?? list.find((c) => like && c.preset === like.preset) ?? list[0]!).id
}
watch(
  [carriersA, carriersB],
  ([ca, cb]) => {
    if (ca.length && !carrierA.value) store.carrierA = (ca.find((c) => cb.some((x) => x.id === c.id)) ?? ca[0]!).id
    if (cb.length && !carrierB.value) store.carrierB = match(cb, carrierA.value)
  },
  { immediate: true },
)
/** choosing carrier A moves B to the same carrier when run B has it */
function pickA(id: string): void {
  store.carrierA = id
  if (carriersB.value.some((c) => c.id === id)) store.carrierB = id
}

const LAYERS: string[] = ['sinr_db', 'rx_power_dbm', 'rate_bps', 'rate_3gpp_bps', 'path_gain_db', 'interference_dbm']
const layers = computed(() => LAYERS.filter((l) => carrierA.value?.layers.includes(l) && carrierB.value?.layers.includes(l)))
watch(
  layers,
  (ls) => {
    if (ls.length && !ls.includes(store.layer)) store.layer = ls.includes('sinr_db') ? 'sinr_db' : ls[0]!
  },
  { immediate: true },
)
const layerName = computed(() => (layers.value.includes(store.layer) ? store.layer : null))
const spec = computed(() => presentation.data.value?.layers.find((l) => l.name === layerName.value))
const layerTitle = computed(() => (layerName.value ? t(`analysis.layers.${layerName.value}`) : ''))

// ------------------------------------------------------------------ grids, scales, images
const gridA = useGrid(computed(() => props.runA), computed(() => carrierA.value?.id ?? null), layerName)
const gridB = useGrid(computed(() => props.runB), computed(() => carrierB.value?.id ?? null), layerName)
const metaA = computed<GridMeta | null>(() => gridA.data.value?.meta ?? null)
const metaB = computed<GridMeta | null>(() => gridB.data.value?.meta ?? null)
const gridError = computed(() => {
  const e = gridA.error.value ?? gridB.error.value
  return e ? (e instanceof Error ? e.message : String(e)) : null
})

const issues = computed(() => (metaA.value && metaB.value ? gridIssues(metaA.value, metaB.value) : null))

// the difference layer from the core; the backend decides whether the two grids can be compared cell by cell
const DIFF_LAYERS = ['sinr_db', 'rx_power_dbm', 'path_gain_db', 'interference_dbm']
const diffQuery = computed(() =>
  layerName.value && DIFF_LAYERS.includes(layerName.value) && carrierA.value && carrierB.value
    ? { a: props.runA, b: props.runB, carrier_a: carrierA.value.id, carrier_b: carrierB.value.id, layer: layerName.value }
    : null,
)
const difference = useDifference(diffQuery)
const refusal = computed(() => {
  const e = difference.error.value
  return e instanceof ApiError ? { code: e.code, message: e.message } : e ? { code: 'error', message: String(e) } : null
})
const compatible = computed(() => !!difference.data.value)
const pair = useCompareRuns(
  computed(() => ({ runs: `${props.runA},${props.runB}` })),
  { query: { enabled: computed(() => !!props.runA && !!props.runB && props.runA !== props.runB), staleTime: 60_000, retry: false } },
)
const coreDifferences = computed(() => pair.data.value?.pairs[0]?.differences ?? null)
const FIELDS: GridField[] = ['layer', 'unit', 'shape', 'cell', 'crs', 'corners', 'masked']
const issueOf = (f: GridField) => issues.value?.find((i) => i.field === f) ?? null

const shared = computed<Scale | null>(() => {
  const p = presentation.data.value
  if (!p || !metaA.value || !metaB.value) return null
  return scaleFor(spec.value, { ...metaA.value, value_range: sharedRange(metaA.value.value_range, metaB.value.value_range) }, p)
})
const opacity = ref(1)
const noPath = computed(() => presentation.data.value?.colormaps.sequential_bad ?? '#e9e8e3')
const imgA = useRasterImage(computed(() => gridA.data.value ?? null), shared, noPath, opacity)
const imgB = useRasterImage(computed(() => gridB.data.value ?? null), shared, noPath, opacity)

const info = computed(() => difference.data.value?.info ?? null)
const diffScale = computed<Scale | null>(() => {
  const p = presentation.data.value
  const i = info.value
  if (!i || !p) return null
  return { kind: 'seq', vmin: -i.limit, vmax: i.limit, scale: spec.value?.display_scale ?? 1, unit: spec.value?.unit ?? metaA.value?.unit ?? '', lut: p.colormaps.diverging, categories: [] }
})
const diffNoPath = computed(() => presentation.data.value?.colormaps.diverging_bad ?? '#e9e8e3')
const imgD = useRasterImage(computed(() => (difference.data.value ? { meta: difference.data.value.meta, values: difference.data.value.values } : null)), diffScale, diffNoPath, opacity)

function image(url: string | null, meta: GridMeta | null) {
  return url && meta ? { url, corners: meta.corners_wgs84 as [number, number][], opacity: 1 } : null
}
const rasterA = computed(() => image(imgA.url.value, metaA.value))
const rasterB = computed(() => image(imgB.url.value, metaB.value))
const rasterD = computed(() => image(imgD.url.value, difference.data.value?.meta ?? null))

// ------------------------------------------------------------------ map context (footprints, study area)
function useFootprints(run: () => RunDetail | undefined) {
  const area = computed(() => run()?.area.name ?? '')
  const variant = computed(() => run()?.area.variant ?? '')
  return useListBuildings(area, variant, { query: { enabled: computed(() => !!area.value && !!variant.value), ...FOREVER } })
}
const fpA = useFootprints(() => a.data.value)
const fpB = useFootprints(() => b.data.value)
const footprints = (q: typeof fpA) => (q.data.value ?? null) as unknown as FeatureCollection | null
const areaOf = (r: RunDetail | undefined) => areas.data.value?.find((x) => x.name === r?.area.name) ?? null
const attribution = (r: RunDetail | undefined) =>
  (r?.area.variant ?? '').includes('3d_globfp') ? '© OpenStreetMap contributors (ODbL) · 3D-GloBFP (CC BY 4.0)' : '© OpenStreetMap contributors (ODbL)'

// the maps move together
const maps = new Set<MlMap>()
let syncing = false
function follow(src: MlMap): void {
  if (syncing) return
  syncing = true
  try {
    for (const m of maps) {
      if (m === src) continue
      if (!m.getContainer().isConnected) {
        maps.delete(m)
        continue
      }
      m.jumpTo({ center: src.getCenter(), zoom: src.getZoom(), bearing: src.getBearing(), pitch: src.getPitch() })
    }
  } finally {
    syncing = false
  }
}
function onReady(m: MlMap): void {
  const leader = [...maps].find((x) => x.getContainer().isConnected)
  maps.add(m)
  m.on('move', () => follow(m))
  if (leader) {
    syncing = true
    m.jumpTo({ center: leader.getCenter(), zoom: leader.getZoom(), bearing: leader.getBearing(), pitch: leader.getPitch() })
    syncing = false
  }
}

// ------------------------------------------------------------------ recorded summaries
const config = computed(() => (a.data.value && b.data.value ? configRows(a.data.value, b.data.value) : []))
const configDiffers = computed(() => config.value.filter((r) => !r.same))

interface Metric {
  key: string
  unit: string
  deltaUnit: string
  scale: number
  digits: number
  get: (n: NetworkSummary) => number | null | undefined
}
const METRICS: Metric[] = [
  { key: 'coverage', unit: '%', deltaUnit: 'pp', scale: 100, digits: 1, get: (n) => n.coverage_fraction },
  { key: 'sinrMedian', unit: 'dB', deltaUnit: 'dB', scale: 1, digits: 1, get: (n) => n.sinr_db_median },
  { key: 'sinrP5', unit: 'dB', deltaUnit: 'dB', scale: 1, digits: 1, get: (n) => n.sinr_db_p5 },
  { key: 'rxMedian', unit: 'dBm', deltaUnit: 'dB', scale: 1, digits: 1, get: (n) => n.rx_power_dbm_median },
  { key: 'rateMedian', unit: 'Mbit/s', deltaUnit: 'Mbit/s', scale: 1e-6, digits: 1, get: (n) => n.rate_median_bps },
  { key: 'rateP5', unit: 'Mbit/s', deltaUnit: 'Mbit/s', scale: 1e-6, digits: 1, get: (n) => n.rate_p5_bps },
  { key: 'rate3gppP5', unit: 'Mbit/s', deltaUnit: 'Mbit/s', scale: 1e-6, digits: 1, get: (n) => n.rate_3gpp_p5_bps },
]
const summary = computed(() =>
  METRICS.map((m) => {
    const va = carrierA.value?.network ? m.get(carrierA.value.network) : null
    const vb = carrierB.value?.network ? m.get(carrierB.value.network) : null
    const fmt = (v: number | null | undefined) => (v == null ? null : (v * m.scale).toFixed(m.digits))
    const delta = va != null && vb != null ? (vb - va) * m.scale : null
    return { ...m, a: fmt(va), b: fmt(vb), delta }
  }),
)
const criterionDiffers = computed(() => {
  const na = carrierA.value?.network
  const nb = carrierB.value?.network
  return !!na && !!nb && (na.coverage_definition !== nb.coverage_definition || na.coverage_threshold !== nb.coverage_threshold)
})

const carrierOptions = (list: RunCarrier[]) => list.map((c) => ({ value: c.id, title: `${ghz(c.frequency_hz)} GHz · ${mhz(c.bandwidth_hz)} MHz`, subtitle: c.label ?? c.id, ltr: true }))
const carrierText = (c: RunCarrier | null) => (c ? `${ghz(c.frequency_hz)} GHz · ${mhz(c.bandwidth_hz)} MHz` : '—')
const sameGrid = computed(() => props.runA === props.runB && carrierA.value?.id === carrierB.value?.id)
const loadError = computed(() => {
  const e = a.error.value ?? b.error.value
  return e ? (e instanceof Error ? e.message : String(e)) : null
})
</script>

<template>
  <div class="tw:h-full">
    <p v-if="!runA || !runB" class="tw:p-6 tw:text-xs tw:text-ink-3">{{ t('analysis.ab.pickTwo') }}</p>
    <div v-else-if="loadError" class="tw:flex tw:items-center tw:gap-3 tw:p-6 tw:text-xs" role="alert">
      <span class="tw:text-bad">{{ t('analysis.loadFailed', { message: loadError }) }}</span>
      <v-btn size="small" variant="outlined" @click="(a.refetch(), b.refetch())">{{ t('common.retry') }}</v-btn>
    </div>
    <WorkspaceLayout v-else screen="analysis-ab" :end="false" :bottom="false">
      <!-- comparison sheet: what is compared, and whether it can be -->
      <template #start>
        <div class="tw:h-full tw:overflow-auto tw:text-xs">
          <section class="tw:grid tw:gap-2 tw:border-b tw:border-line tw:p-3" :aria-label="t('analysis.ab.selection')">
            <div class="tw:flex tw:items-center tw:gap-2">
              <span class="letter" aria-hidden="true">A</span>
              <ToolbarSelect :model-value="store.carrierA ?? ''" :options="carrierOptions(carriersA)" :label="t('analysis.ab.carrierA')" compact max-width="100%" @update:model-value="pickA" />
            </div>
            <div class="tw:flex tw:items-center tw:gap-2">
              <span class="letter" aria-hidden="true">B</span>
              <ToolbarSelect v-model="store.carrierB" :options="carrierOptions(carriersB)" :label="t('analysis.ab.carrierB')" compact max-width="100%" />
            </div>
            <div class="tw:flex tw:items-center tw:gap-2">
              <ToolbarSelect v-model="store.layer" :options="layers.map((l) => ({ value: l, title: t(`analysis.layers.${l}`) }))" :label="t('analysis.ab.layer')" :placeholder="t('analysis.ab.noLayer')" max-width="100%" />
            </div>
            <p v-if="sameGrid" class="tw:text-2xs tw:text-warn">{{ t('analysis.ab.sameRun') }}</p>
          </section>

          <!-- grid compatibility -->
          <section class="tw:border-b tw:border-line tw:pb-3" aria-labelledby="ab-grid">
            <h2 id="ab-grid" class="an-sect">{{ t('analysis.ab.grid.title') }}</h2>
            <p v-if="gridError" class="tw:px-3 tw:text-bad" role="alert">{{ t('analysis.loadFailed', { message: gridError }) }}</p>
            <p v-else-if="!issues" class="tw:px-3 tw:text-ink-3" role="status">{{ layerName ? t('analysis.ab.grid.waiting') : t('analysis.ab.noLayer') }}</p>
            <template v-else>
              <p class="tw:mx-3 tw:mb-2 tw:flex tw:items-start tw:gap-1.5" :class="compatible ? 'tw:text-ok' : 'tw:text-warn'" role="status" data-testid="ab-grid-state" :data-compatible="compatible">
                <span aria-hidden="true">{{ compatible ? '✓' : '✕' }}</span>
                <span>{{ compatible ? t('analysis.ab.grid.ok') : refusal ? t('analysis.ab.grid.refusedBy', { message: refusal.message }) : t('analysis.ab.grid.waiting') }}</span>
              </p>
              <ul class="tw:list-none tw:grid tw:gap-1 tw:px-3">
                <li v-for="f in FIELDS" :key="f" class="tw:grid tw:grid-cols-[6.5rem_minmax(0,1fr)] tw:gap-2">
                  <span class="tw:text-ink-3">{{ t(`analysis.ab.grid.${f}`) }}</span>
                  <span v-if="!issueOf(f)" class="tw:text-ink-2">{{ t('analysis.ab.same') }}</span>
                  <span v-else class="tw:grid tw:min-w-0 tw:text-warn">
                    <bdi dir="ltr" class="mono tw:truncate" :title="issueOf(f)!.a">A {{ issueOf(f)!.a }}</bdi>
                    <bdi dir="ltr" class="mono tw:truncate" :title="issueOf(f)!.b">B {{ issueOf(f)!.b }}</bdi>
                  </span>
                </li>
              </ul>
            </template>
          </section>

          <!-- recorded configuration -->
          <section class="tw:border-b tw:border-line tw:pb-3" aria-labelledby="ab-config">
            <h2 id="ab-config" class="an-sect">{{ t('analysis.ab.config.title') }}</h2>
            <ul class="tw:list-none tw:grid tw:gap-1 tw:px-3">
              <li v-for="r in config" :key="r.key" class="tw:grid tw:grid-cols-[6.5rem_minmax(0,1fr)] tw:gap-2">
                <span class="tw:text-ink-3">{{ t(`analysis.ab.config.${r.key}`) }}</span>
                <bdi v-if="r.same" dir="ltr" class="mono tw:truncate tw:text-ink-2" :title="r.a">{{ r.a }}</bdi>
                <span v-else class="tw:grid tw:min-w-0 tw:text-warn">
                  <bdi dir="ltr" class="mono tw:truncate" :title="r.a">A {{ r.a }}</bdi>
                  <bdi dir="ltr" class="mono tw:truncate" :title="r.b">B {{ r.b }}</bdi>
                </span>
              </li>
            </ul>
            <p class="tw:px-3 tw:pt-2 tw:text-2xs" :class="coreDifferences?.length ? 'tw:text-warn' : 'tw:text-ink-3'" data-testid="ab-core-differences">
              <template v-if="coreDifferences">{{ coreDifferences.length ? t('analysis.ab.config.coreDiffer', { items: coreDifferences.join(', ') }) : t('analysis.ab.config.coreSame') }}</template>
              <template v-else>{{ configDiffers.length ? t('analysis.ab.config.differ', { n: configDiffers.length }) : t('analysis.ab.config.allSame') }}</template>
            </p>
          </section>

          <!-- recorded network summaries -->
          <section class="tw:border-b tw:border-line tw:pb-3" aria-labelledby="ab-summary">
            <h2 id="ab-summary" class="an-sect">{{ t('analysis.ab.summary.title') }}</h2>
            <table class="an-table tw:text-2xs">
              <thead>
                <tr>
                  <th class="tw:ps-3 tw:pe-1">{{ t('analysis.ab.summary.metric') }}</th>
                  <th class="an-num tw:px-1">A</th>
                  <th class="an-num tw:px-1">B</th>
                  <th class="an-num tw:ps-1 tw:pe-3" :title="t('analysis.ab.summary.delta')"><abbr :title="t('analysis.ab.summary.delta')" class="tw:no-underline">Δ</abbr></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="m in summary" :key="m.key">
                  <td class="tw:whitespace-normal tw:ps-3 tw:pe-1 tw:text-ink-2">
                    {{ t(`analysis.ab.summary.${m.key}`) }} <bdi dir="ltr" class="tw:text-ink-3">{{ m.unit }}</bdi>
                  </td>
                  <td class="an-num tw:px-1"><Qty :value="m.a" /></td>
                  <td class="an-num tw:px-1"><Qty :value="m.b" /></td>
                  <td class="an-num tw:ps-1 tw:pe-3 tw:font-medium"><Qty :value="m.delta" :digits="m.digits" :unit="m.deltaUnit === m.unit ? '' : m.deltaUnit" signed /></td>
                </tr>
              </tbody>
            </table>
            <p v-if="criterionDiffers" class="tw:px-3 tw:pt-2 tw:text-2xs tw:text-warn">{{ t('analysis.ab.summary.criterionDiffers') }}</p>
            <p class="tw:px-3 tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.ab.summary.note') }}</p>
          </section>

          <!-- difference statistic -->
          <section class="tw:pb-4" aria-labelledby="ab-diff">
            <h2 id="ab-diff" class="an-sect">{{ t('analysis.ab.diff.statistic') }}</h2>
            <p v-if="!info" class="tw:px-3 tw:text-ink-3">{{ refusal ? t('analysis.ab.diff.notDrawn') : layerName && !DIFF_LAYERS.includes(layerName) ? t('analysis.ab.diff.notDb') : t('analysis.ab.grid.waiting') }}</p>
            <dl v-else class="an-kv tw:px-3" data-testid="ab-diff-info">
              <dt>{{ t('analysis.ab.diff.cells') }}</dt>
              <dd class="num">{{ info.finite }}</dd>
              <dt>{{ t('analysis.ab.diff.noPath') }}</dt>
              <dd class="num">{{ info.no_path }}</dd>
              <dt>{{ t('analysis.ab.diff.onlyOne') }}</dt>
              <dd class="num">{{ info.only_one }}</dd>
              <dt>{{ t('analysis.ab.diff.limit') }}</dt>
              <dd><Qty :value="info.limit.toFixed(2)" unit="dB" /></dd>
              <dt>{{ t('analysis.ab.diff.sites') }}</dt>
              <dd>{{ info.same_sites ? t('analysis.ab.diff.sitesSame') : t('analysis.ab.diff.sitesDiffer') }}</dd>
            </dl>
            <p v-if="info" class="tw:px-3 tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.ab.diff.note') }}</p>
          </section>
        </div>
      </template>

      <!-- maps: A | B | B − A -->
      <div class="maps tw:grid tw:h-full tw:min-h-0" :style="{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }">
        <AbMapPane
          view-key="analysis-a"
          :label="t('analysis.ab.map.a')"
          :buildings="footprints(fpA)"
          :area="areaOf(a.data.value)"
          :raster="rasterA"
          :attribution="attribution(a.data.value)"
          @ready="onReady"
        >
          <template #header>
            <span class="letter" aria-hidden="true">A</span>
            <bdi dir="ltr" class="num tw:shrink-0">{{ carrierText(carrierA) }}</bdi>
            <bdi dir="ltr" class="num tw:truncate tw:text-ink-3">{{ stamp(a.data.value?.created_utc) }}</bdi>
            <ClassificationBadge v-if="a.data.value" :result="a.data.value.classification.result" :label="a.data.value.classification.label" />
          </template>
          <template #legend>
            <AnalysisLegend
              v-if="shared && layerName"
              flat
              :title="layerTitle"
              :unit="shared.unit"
              :lut="shared.lut"
              :vmin="shared.vmin"
              :vmax="shared.vmax"
              :scale="shared.scale"
              :no-path="noPath"
              :note="t('analysis.ab.map.shared')"
              :clamped="imgA.clamped.value.low + imgA.clamped.value.high > 0"
            />
          </template>
        </AbMapPane>

        <AbMapPane
          class="tw:border-s tw:border-line"
          view-key="analysis-b"
          :label="t('analysis.ab.map.b')"
          :buildings="footprints(fpB)"
          :area="areaOf(b.data.value)"
          :raster="rasterB"
          :attribution="attribution(b.data.value)"
          @ready="onReady"
        >
          <template #header>
            <span class="letter" aria-hidden="true">B</span>
            <bdi dir="ltr" class="num tw:shrink-0">{{ carrierText(carrierB) }}</bdi>
            <bdi dir="ltr" class="num tw:truncate tw:text-ink-3">{{ stamp(b.data.value?.created_utc) }}</bdi>
            <ClassificationBadge v-if="b.data.value" :result="b.data.value.classification.result" :label="b.data.value.classification.label" />
          </template>
          <template #legend>
            <p class="tw:px-3 tw:py-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.ab.map.sameScale') }}</p>
          </template>
        </AbMapPane>

        <AbMapPane
          v-if="compatible"
          class="tw:border-s tw:border-line"
          view-key="analysis-diff"
          :label="t('analysis.ab.diff.title')"
          :buildings="footprints(fpA)"
          :area="areaOf(a.data.value)"
          :raster="rasterD"
          :attribution="attribution(a.data.value)"
          @ready="onReady"
        >
          <template #header>
            <span class="tw:font-semibold">{{ t('analysis.ab.diff.title') }}</span>
            <bdi dir="ltr" class="tw:truncate tw:text-ink-3">{{ layerTitle }}</bdi>
          </template>
          <template #legend>
            <AnalysisLegend
              v-if="diffScale"
              flat
              signed
              :title="t('analysis.ab.diff.legend')"
              :unit="diffScale.unit"
              :lut="diffScale.lut"
              :vmin="diffScale.vmin"
              :vmax="diffScale.vmax"
              :scale="diffScale.scale"
              :no-path="diffNoPath"
              :no-path-label="t('analysis.ab.diff.noPathLegend')"
              :note="t('analysis.ab.diff.range')"
            />
          </template>
        </AbMapPane>
        <section v-else class="tw:flex tw:min-w-0 tw:flex-col tw:justify-center tw:gap-2 tw:border-s tw:border-line tw:bg-surface-sunken tw:p-5 tw:text-xs" :aria-label="t('analysis.ab.diff.title')">
          <h2 class="tw:font-semibold tw:text-ink-2">{{ t('analysis.ab.diff.title') }}</h2>
          <p v-if="layerName && !DIFF_LAYERS.includes(layerName)" class="tw:text-ink-3">{{ t('analysis.ab.diff.notDb') }}</p>
          <p v-else-if="!refusal" class="tw:text-ink-3" role="status">{{ layerName ? t('analysis.ab.grid.waiting') : t('analysis.ab.noLayer') }}</p>
          <template v-else>
            <p class="tw:text-warn" data-testid="ab-diff-refused">{{ refusal.message }}</p>
            <ul v-if="issues?.length" class="tw:m-0 tw:grid tw:list-none tw:gap-0.5 tw:p-0 tw:text-ink-2">
              <li v-for="i in issues" :key="i.field">{{ t(`analysis.ab.grid.${i.field}`) }}</li>
            </ul>
            <p class="tw:text-2xs tw:text-ink-3">{{ t('analysis.ab.diff.refusedHint') }}</p>
          </template>
        </section>
      </div>
    </WorkspaceLayout>
  </div>
</template>

<style scoped>
.letter {
  display: inline-grid;
  place-items: center;
  inline-size: 18px;
  block-size: 18px;
  flex: none;
  border-radius: 3px;
  font: 600 11px/1 var(--font-mono);
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink-2));
}
</style>
