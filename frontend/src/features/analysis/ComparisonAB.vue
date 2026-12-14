<script setup lang="ts">
/**
 * Comparison › two runs A/B, in Atlas: on the limestone ground, a sheet of comparison facts at the reading start —
 * what is compared (runs, carriers, layer), whether the grids describe the same cells, the recorded configuration and
 * the core's comparability check, the recorded network summaries, the difference statistic and the inspected cell —
 * beside a plate of three synchronised maps: the two recorded grids on one colour scale and the difference layer
 * B − A computed by the core (bns.app.results.difference_map: outdoor cells with a value in both, symmetric colour
 * limit at the 99th percentile of |B − A|). The backend refuses the difference when the receiver grids differ (P4,
 * A10); the side-by-side maps stay. A click on any map inspects the same cell on all three.
 */
import { Columns2 } from '@lucide/vue'
import type { Map as MlMap } from 'maplibre-gl'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useCompareRuns } from '@/api/generated/analysis/analysis'
import { useGetPresentation } from '@/api/generated/catalog/catalog'
import type { GridMeta, NetworkSummary, RunCarrier, RunDetail, RunListItem } from '@/api/generated/model'
import { useGetRun } from '@/api/generated/runs/runs'
import { useListBuildings } from '@/api/generated/study-areas/study-areas'
import { ApiError } from '@/api/http'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Sheet from '@/components/Sheet.vue'
import { useSheetState } from '@/components/sheets'
import StateBlock from '@/components/StateBlock.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { useProjectAreas } from '@/features/projects/scope'
import AbMapPane from '@/features/analysis/AbMapPane.vue'
import AnalysisLegend from '@/features/analysis/AnalysisLegend.vue'
import AnSection from '@/features/analysis/AnSection.vue'
import { readCell, type CellReading } from '@/features/analysis/cell'
import { gridIssues, sharedRange, type GridField } from '@/features/analysis/compare'
import { useDifference } from '@/features/analysis/data'
import { configRows, criterion } from '@/features/analysis/runs'
import { useAnalysisStore } from '@/features/analysis/store'
import type { FeatureCollection } from '@/features/map/StudioMap.vue'
import { scaleFor, useRasterImage, type Scale } from '@/features/map/raster'
import { cellAt, useGrid } from '@/features/studio/data'
import { errorMessage, ghz, mhz, stamp } from '@/lib/format'

const props = withDefaults(defineProps<{ runA: string; runB: string; runs?: RunListItem[] }>(), { runs: () => [] })
const { t } = useI18n()
const store = useAnalysisStore()
const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }

const a = useGetRun(computed(() => props.runA), { query: { enabled: computed(() => !!props.runA), ...FOREVER } })
const b = useGetRun(computed(() => props.runB), { query: { enabled: computed(() => !!props.runB), ...FOREVER } })
const presentation = useGetPresentation({ query: FOREVER })
const areas = useProjectAreas()

// ------------------------------------------------------------------ runs, carriers and layer
const runOptions = computed(() => props.runs.map((r) => ({ value: r.run_id, title: `${stamp(r.created_utc)} · ${r.profile ?? '—'}`, subtitle: [r.variant ?? '—', t('analysis.carriersN', { n: r.carriers.length }), t('analysis.stationsN', { n: r.stations })].join(' · '), ltr: true })))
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
// the core's refusal in the interface language (its English stays available as the technical detail)
const refusalText = computed(() => (refusal.value?.code === 'grids_differ' ? t('analysis.ab.diff.gridsDiffer') : (refusal.value?.message ?? '')))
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

// ------------------------------------------------------------------ per-cell inspection (the same point on every map)
const point = ref<{ lon: number; lat: number } | null>(null)
watch([() => props.runA, () => props.runB, layerName], () => (point.value = null))
function readAt(grid: { meta: GridMeta; values: Float32Array } | undefined | null, scale: Scale | null): { reading: CellReading; outline: [number, number][] } | null {
  const p = point.value
  if (!p || !grid || !scale) return null
  const c = cellAt(grid.meta, p.lon, p.lat)
  return c ? { reading: readCell(grid.values[c.index], scale), outline: c.outline } : { reading: { kind: 'outside' }, outline: [] }
}
const cellA = computed(() => readAt(gridA.data.value, shared.value))
const cellB = computed(() => readAt(gridB.data.value, shared.value))
const cellD = computed(() => readAt(difference.data.value, diffScale.value))
const outlineA = computed(() => (cellA.value?.outline.length ? cellA.value.outline : null))
const outlineB = computed(() => (cellB.value?.outline.length ? cellB.value.outline : null))
const outlineD = computed(() => (cellD.value?.outline.length ? cellD.value.outline : null))
function cellText(r: CellReading | undefined, signed = false): string {
  if (!r) return '—'
  if (r.kind === 'value') return `${signed && !r.text.startsWith('−') && r.text !== '0.0' ? '+' : ''}${r.text} ${r.unit}`.trim()
  if (r.kind === 'category') return r.label
  if (r.kind === 'binary') return r.on ? t('common.yes') : t('common.no')
  return t(`analysis.ab.cell.${r.kind}`)
}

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
const fmt = (v: number | null | undefined, m: Metric) => (v == null ? '—' : (v * m.scale).toFixed(m.digits).replace('-', '−'))
const summary = computed(() =>
  METRICS.map((m) => {
    const va = carrierA.value?.network ? m.get(carrierA.value.network) : null
    const vb = carrierB.value?.network ? m.get(carrierB.value.network) : null
    const delta = va != null && vb != null ? (vb - va) * m.scale : null
    const deltaText = delta == null ? '—' : `${delta > 0 ? '+' : delta < 0 ? '−' : ''}${Math.abs(delta).toFixed(m.digits)}`
    return { ...m, a: fmt(va, m), b: fmt(vb, m), delta, deltaText }
  }),
)
const criterionDiffers = computed(() => {
  const na = carrierA.value?.network
  const nb = carrierB.value?.network
  // the full criterion too: a received-power or combined criterion carries thresholds beyond coverage_threshold
  return !!na && !!nb && (na.coverage_definition !== nb.coverage_definition || na.coverage_threshold !== nb.coverage_threshold || criterion(na) !== criterion(nb))
})

const carrierOptions = (list: RunCarrier[]) => list.map((c) => ({ value: c.id, title: `${ghz(c.frequency_hz)} GHz · ${mhz(c.bandwidth_hz)} MHz`, subtitle: c.label ?? c.id, ltr: true }))
const carrierText = (c: RunCarrier | null) => (c ? `${ghz(c.frequency_hz)} GHz · ${mhz(c.bandwidth_hz)} MHz` : '—')
const sameGrid = computed(() => props.runA === props.runB && carrierA.value?.id === carrierB.value?.id)
const loadError = computed(() => {
  const e = a.error.value ?? b.error.value
  return e ? errorMessage(e, t('common.offline')) : null
})

// the facts sheet: resizable, folds into a pill so the maps take the whole plate
const facts = useSheetState('analysis.ab', { size: 352, collapsed: false })
const factsMeta = computed(() => (compatible.value ? t('analysis.ab.meta.same') : refusal.value ? t('analysis.ab.meta.refused') : layerTitle.value))
</script>

<template>
  <div class="ab" data-testid="analysis-ab">
    <div class="ab__facts" :class="{ 'ab__facts--folded': facts.collapsed }" :style="facts.collapsed ? undefined : { inlineSize: `${facts.size}px` }">
      <Sheet
        :title="t('analysis.ab.title')"
        :icon="Columns2"
        :meta="factsMeta"
        :size="facts.size"
        :collapsed="facts.collapsed"
        resize="inline-end"
        :min="300"
        :max="520"
        :class="{ ab__fill: !facts.collapsed }"
        testid="ab-facts"
        @update:size="(v) => (facts.size = v)"
        @update:collapsed="(v) => (facts.collapsed = v)"
      >
        <template #meta><span /></template>
        <!-- what is compared -->
        <AnSection id="ab-selection" :title="t('analysis.ab.selection')" dense>
          <div class="ab__pick">
            <span class="ab__letter" aria-hidden="true">A</span>
            <div class="ab__pick-fields">
              <ToolbarSelect :model-value="store.runA ?? ''" :options="runOptions" :label="t('analysis.ab.runA')" max-width="100%" mono @update:model-value="(v) => (store.runA = v || null)" />
              <ToolbarSelect :model-value="store.carrierA ?? ''" :options="carrierOptions(carriersA)" :label="t('analysis.ab.carrierA')" max-width="100%" @update:model-value="pickA" />
            </div>
          </div>
          <div class="ab__pick">
            <span class="ab__letter" aria-hidden="true">B</span>
            <div class="ab__pick-fields">
              <ToolbarSelect :model-value="store.runB ?? ''" :options="runOptions" :label="t('analysis.ab.runB')" max-width="100%" mono @update:model-value="(v) => (store.runB = v || null)" />
              <ToolbarSelect v-model="store.carrierB" :options="carrierOptions(carriersB)" :label="t('analysis.ab.carrierB')" max-width="100%" />
            </div>
          </div>
          <ToolbarSelect v-model="store.layer" :options="layers.map((l) => ({ value: l, title: t(`analysis.layers.${l}`) }))" :label="t('analysis.ab.layer')" :placeholder="t('analysis.ab.noLayer')" max-width="100%" />
          <p v-if="sameGrid" class="at-note at-note--warn">{{ t('analysis.ab.sameRun') }}</p>
        </AnSection>

        <StateBlock v-if="!runA || !runB" kind="empty" :title="t('analysis.ab.pickTwo')" compact class="ab__state" />
        <StateBlock v-else-if="loadError" kind="error" :title="t('analysis.state.runFailed')" :text="loadError" compact class="ab__state">
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="(a.refetch(), b.refetch())">{{ t('common.retry') }}</button>
        </StateBlock>
        <template v-else>
          <!-- grid compatibility -->
          <AnSection id="ab-grid" :title="t('analysis.ab.grid.title')" dense>
            <p v-if="gridError" class="at-callout at-callout--bad" role="alert">{{ t('analysis.loadFailed', { message: gridError }) }}</p>
            <p v-else-if="!issues" class="at-note" role="status">{{ layerName ? t('analysis.ab.grid.waiting') : t('analysis.ab.noLayer') }}</p>
            <template v-else>
              <p class="ab__verdict" :class="compatible ? 'ab__verdict--ok' : 'ab__verdict--warn'" role="status" data-testid="ab-grid-state" :data-compatible="compatible">
                <span aria-hidden="true">{{ compatible ? '✓' : '✕' }}</span>
                <span>{{ compatible ? t('analysis.ab.grid.ok') : refusal ? t('analysis.ab.grid.refusedBy', { message: refusalText }) : t('analysis.ab.grid.waiting') }}</span>
              </p>
              <dl class="ab__rows">
                <div v-for="f in FIELDS" :key="f">
                  <dt>{{ t(`analysis.ab.grid.${f}`) }}</dt>
                  <dd v-if="!issueOf(f)" class="ab__same">{{ t('analysis.ab.same') }}</dd>
                  <dd v-else class="ab__diff">
                    <bdi dir="ltr" :title="issueOf(f)!.a">A {{ issueOf(f)!.a }}</bdi>
                    <bdi dir="ltr" :title="issueOf(f)!.b">B {{ issueOf(f)!.b }}</bdi>
                  </dd>
                </div>
              </dl>
            </template>
          </AnSection>

          <!-- recorded configuration -->
          <AnSection id="ab-config" :title="t('analysis.ab.config.title')" dense>
            <dl class="ab__rows">
              <div v-for="r in config" :key="r.key">
                <dt>{{ t(`analysis.ab.config.${r.key}`) }}</dt>
                <dd v-if="r.same"><bdi dir="ltr" class="ab__value" :title="r.a">{{ r.a }}</bdi></dd>
                <dd v-else class="ab__diff">
                  <bdi dir="ltr" :title="r.a">A {{ r.a }}</bdi>
                  <bdi dir="ltr" :title="r.b">B {{ r.b }}</bdi>
                </dd>
              </div>
            </dl>
            <p class="ab__core" :class="coreDifferences?.length ? 'ab__core--warn' : ''" data-testid="ab-core-differences">
              <template v-if="coreDifferences">{{ coreDifferences.length ? t('analysis.ab.config.coreDiffer', { items: coreDifferences.join(', ') }) : t('analysis.ab.config.coreSame') }}</template>
              <template v-else>{{ configDiffers.length ? t('analysis.ab.config.differ', { n: configDiffers.length }) : t('analysis.ab.config.allSame') }}</template>
            </p>
          </AnSection>

          <!-- recorded network summaries -->
          <AnSection id="ab-summary" :title="t('analysis.ab.summary.title')" dense>
            <table class="at-table at-table--compact">
              <caption class="tw:sr-only">{{ t('analysis.ab.summary.title') }}</caption>
              <thead>
                <tr>
                  <th scope="col">{{ t('analysis.ab.summary.metric') }}</th>
                  <th scope="col" class="num">A</th>
                  <th scope="col" class="num">B</th>
                  <th scope="col" class="num"><abbr :title="t('analysis.ab.summary.delta')" class="ab__abbr">Δ</abbr></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="m in summary" :key="m.key">
                  <th scope="row" class="ab__metric">{{ t(`analysis.ab.summary.${m.key}`) }} <bdi dir="ltr" class="ab__unit">{{ m.unit }}</bdi></th>
                  <td class="num"><bdi dir="ltr">{{ m.a }}</bdi></td>
                  <td class="num"><bdi dir="ltr">{{ m.b }}</bdi></td>
                  <td class="num ab__strong"><bdi dir="ltr">{{ m.deltaText }}{{ m.delta != null && m.deltaUnit !== m.unit ? ` ${m.deltaUnit}` : "" }}</bdi></td>
                </tr>
              </tbody>
            </table>
            <p v-if="criterionDiffers" class="at-callout at-callout--warn">{{ t('analysis.ab.summary.criterionDiffers') }}</p>
            <template #notes><p>{{ t('analysis.ab.summary.note') }}</p></template>
          </AnSection>

          <!-- difference statistic -->
          <AnSection id="ab-diff" :title="t('analysis.ab.diff.statistic')" dense>
            <p v-if="!info" class="at-note">{{ refusal ? t('analysis.ab.diff.notDrawn') : layerName && !DIFF_LAYERS.includes(layerName) ? t('analysis.ab.diff.notDb') : t('analysis.ab.grid.waiting') }}</p>
            <dl v-else class="ab__rows" data-testid="ab-diff-info">
              <div><dt>{{ t('analysis.ab.diff.cells') }}</dt><dd class="num">{{ info.finite }}</dd></div>
              <div><dt>{{ t('analysis.ab.diff.noPath') }}</dt><dd class="num">{{ info.no_path }}</dd></div>
              <div><dt>{{ t('analysis.ab.diff.onlyOne') }}</dt><dd class="num">{{ info.only_one }}</dd></div>
              <div><dt>{{ t('analysis.ab.diff.limit') }}</dt><dd><bdi dir="ltr" class="num">± {{ info.limit.toFixed(2) }} dB</bdi></dd></div>
              <div><dt>{{ t('analysis.ab.diff.sites') }}</dt><dd class="ab__regular">{{ info.same_sites ? t('analysis.ab.diff.sitesSame') : t('analysis.ab.diff.sitesDiffer') }}</dd></div>
            </dl>
            <template v-if="info" #notes><p>{{ t('analysis.ab.diff.note') }}</p></template>
          </AnSection>

          <!-- the inspected cell -->
          <AnSection id="ab-cell" :title="t('analysis.ab.cell.title')" dense testid="ab-cell">
            <p v-if="!point" class="at-note">{{ t('analysis.ab.cell.how') }}</p>
            <dl v-else class="ab__rows">
              <div><dt>A</dt><dd><bdi dir="ltr" class="num">{{ cellText(cellA?.reading) }}</bdi></dd></div>
              <div><dt>B</dt><dd><bdi dir="ltr" class="num">{{ cellText(cellB?.reading) }}</bdi></dd></div>
              <div v-if="compatible"><dt>{{ t('analysis.ab.diff.legend') }}</dt><dd><bdi dir="ltr" class="num">{{ cellText(cellD?.reading, true) }}</bdi></dd></div>
            </dl>
          </AnSection>
        </template>
      </Sheet>
    </div>

    <!-- maps: A | B | B − A -->
    <div class="ab__plate">
      <AbMapPane
        view-key="analysis-a"
        :label="t('analysis.ab.map.a')"
        :buildings="footprints(fpA)"
        :area="areaOf(a.data.value)"
        :raster="rasterA"
        :cell-outline="outlineA"
        :attribution="attribution(a.data.value)"
        testid="ab-map-a"
        @ready="onReady"
        @inspect="(lon, lat) => (point = { lon, lat })"
      >
        <template #header>
          <span class="ab__letter ab__letter--sm" aria-hidden="true">A</span>
          <bdi dir="ltr" class="num ab__strong ab__nowrap">{{ carrierText(carrierA) }}</bdi>
          <bdi dir="ltr" class="num ab__quiet ab__trunc">{{ stamp(a.data.value?.created_utc) }}</bdi>
          <ClassificationBadge v-if="a.data.value" :result="a.data.value.classification.result" :label="a.data.value.classification.label" compact />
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
          <StateBlock v-else-if="gridA.isFetching.value" kind="loading" :title="t('analysis.ab.grid.waiting')" compact plain class="ab__legend-state" />
        </template>
      </AbMapPane>

      <AbMapPane
        view-key="analysis-b"
        :label="t('analysis.ab.map.b')"
        :buildings="footprints(fpB)"
        :area="areaOf(b.data.value)"
        :raster="rasterB"
        :cell-outline="outlineB"
        :attribution="attribution(b.data.value)"
        testid="ab-map-b"
        @ready="onReady"
        @inspect="(lon, lat) => (point = { lon, lat })"
      >
        <template #header>
          <span class="ab__letter ab__letter--sm" aria-hidden="true">B</span>
          <bdi dir="ltr" class="num ab__strong ab__nowrap">{{ carrierText(carrierB) }}</bdi>
          <bdi dir="ltr" class="num ab__quiet ab__trunc">{{ stamp(b.data.value?.created_utc) }}</bdi>
          <ClassificationBadge v-if="b.data.value" :result="b.data.value.classification.result" :label="b.data.value.classification.label" compact />
        </template>
        <template #legend>
          <p class="ab__legend-note">{{ t('analysis.ab.map.sameScale') }}</p>
        </template>
      </AbMapPane>

      <AbMapPane
        v-if="compatible"
        view-key="analysis-diff"
        :label="t('analysis.ab.diff.title')"
        :buildings="footprints(fpA)"
        :area="areaOf(a.data.value)"
        :raster="rasterD"
        :cell-outline="outlineD"
        :attribution="attribution(a.data.value)"
        testid="ab-map-diff"
        @ready="onReady"
        @inspect="(lon, lat) => (point = { lon, lat })"
      >
        <template #header>
          <span class="ab__strong ab__nowrap ab__pad">{{ t('analysis.ab.diff.title') }}</span>
          <span class="ab__quiet ab__trunc">{{ layerTitle }}</span>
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
      <section v-else class="ab__nodiff" :aria-label="t('analysis.ab.diff.title')">
        <StateBlock v-if="layerName && !DIFF_LAYERS.includes(layerName)" kind="blocked" :title="t('analysis.ab.diff.title')" :text="t('analysis.ab.diff.notDb')" />
        <StateBlock v-else-if="!refusal" kind="loading" :title="layerName ? t('analysis.ab.grid.waiting') : t('analysis.ab.noLayer')" />
        <StateBlock v-else kind="blocked" :title="t('analysis.ab.diff.refusedTitle')">
          <div class="ab__refused">
            <p class="ab__refused-msg" data-testid="ab-diff-refused">{{ refusalText }}</p>
            <details v-if="refusalText !== refusal.message" class="ab__detail">
              <summary>{{ t('analysis.ab.diff.detail') }}</summary>
              <p lang="en" dir="ltr">{{ refusal.message }}</p>
            </details>
            <ul v-if="issues?.length" class="ab__issues">
              <li v-for="i in issues" :key="i.field">{{ t(`analysis.ab.grid.${i.field}`) }}</li>
            </ul>
            <p class="at-note">{{ t('analysis.ab.diff.refusedHint') }}</p>
          </div>
        </StateBlock>
      </section>
    </div>
  </div>
</template>

<style scoped>
.ab {
  display: flex;
  gap: 12px;
  block-size: 100%;
  min-block-size: 0;
  padding: 12px;
  background: rgb(var(--v-theme-background));
}
.ab__facts {
  flex: none;
  display: flex;
  flex-direction: column;
  min-block-size: 0;
  max-inline-size: 42%;
}
.ab__facts--folded {
  align-items: flex-start;
}
.ab__fill {
  block-size: 100%;
}
.ab__plate {
  display: grid;
  flex: 1;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  min-inline-size: 0;
  min-block-size: 0;
  overflow: hidden;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}
.ab__plate > * + * {
  border-inline-start: 1px solid rgb(var(--v-theme-border));
}
.ab__state {
  margin: 12px 16px;
}
.ab__pick {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}
.ab__pick-fields {
  display: grid;
  flex: 1;
  gap: 2px;
  min-inline-size: 0;
}
.ab__letter {
  display: inline-grid;
  place-items: center;
  flex: none;
  inline-size: 22px;
  block-size: 22px;
  margin-block-start: 3px;
  border-radius: 6px;
  font-size: 0.75rem;
  font-weight: 700;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
}
.ab__letter--sm {
  margin: 0;
  border-radius: 999px;
}
.ab__verdict {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  font-weight: 500;
  line-height: 1.45;
}
.ab__verdict--ok {
  color: rgb(var(--v-theme-success));
  background: rgba(var(--v-theme-success), 0.07);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-success), 0.35);
}
.ab__verdict--warn {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-warning), 0.08);
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-warning));
}
.ab__rows {
  display: grid;
  gap: 6px;
}
.ab__rows > div {
  display: grid;
  grid-template-columns: minmax(96px, 38%) minmax(0, 1fr);
  gap: 10px;
  font-size: 0.8125rem;
  line-height: 1.45;
}
.ab__rows dt {
  color: rgb(var(--v-theme-ink-3));
}
.ab__rows dd {
  min-inline-size: 0;
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
}
.ab__rows dd.ab__same {
  color: rgb(var(--v-theme-ink-2));
  font-weight: 400;
}
.ab__value {
  display: block;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.ab__rows dd.ab__diff {
  display: grid;
  color: rgb(var(--v-theme-warning));
}
.ab__diff > bdi {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.ab__core {
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-3));
}
.ab__core--warn {
  color: rgb(var(--v-theme-warning));
}
.ab__abbr {
  text-decoration: none;
}
.ab__metric {
  position: static;
  font-size: 0.8125rem;
  font-weight: 400;
  white-space: normal;
  color: rgb(var(--v-theme-ink-2));
  background: transparent;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.ab__unit {
  color: rgb(var(--v-theme-ink-3));
}
.ab__strong {
  font-weight: 600;
}
.ab__regular {
  font-weight: 400;
}
.ab__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.ab__nowrap {
  flex: none;
  white-space: nowrap;
}
.ab__trunc {
  min-inline-size: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.ab__pad {
  padding-inline-start: 6px;
}
.ab__legend-note {
  padding: 12px 14px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.ab__legend-state {
  padding: 8px 14px;
}
.ab__nodiff {
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgb(var(--v-theme-surface-sunken));
}
.ab__refused {
  display: grid;
  gap: 6px;
}
.ab__refused-msg {
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-warning));
}
.ab__detail {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.ab__detail summary {
  cursor: pointer;
}
.ab__issues {
  display: grid;
  gap: 2px;
  padding-inline-start: 18px;
  list-style: disc;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
</style>
