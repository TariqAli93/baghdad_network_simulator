<script setup lang="ts">
/**
 * A roadmap "result" item filled from saved records, as the legacy roadmap page does: band comparison and the
 * capacity trade-off from a saved network run (the evidence run chosen in the toolbar), site density from the saved
 * site plans, agreement with TR 38.901 from the latest comparison. Recorded values only, with their provenance.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetValidation, useListSitePlans } from '@/api/generated/analysis/analysis'
import { useGetPresentation, useListTechnologies } from '@/api/generated/catalog/catalog'
import type { RunCarrier, SitePlanRow } from '@/api/generated/model'
import { useGetRun } from '@/api/generated/runs/runs'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import { db, ghz, mbps, mhz, pct, stamp } from '@/features/analysis/runs'
import '@/features/analysis/sheet.css'

const props = defineProps<{ metric: string; runId: string }>()
const { t } = useI18n()
const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }
const needsRun = computed(() => props.metric === 'band_comparison' || props.metric === 'capacity_tradeoff')
const needsPlans = computed(() => props.metric === 'site_density' || props.metric === 'capacity_tradeoff')

const run = useGetRun(computed(() => props.runId), { query: { enabled: computed(() => needsRun.value && !!props.runId), ...FOREVER } })
const plans = useListSitePlans({ query: { enabled: needsPlans, staleTime: 60_000 } })
const validation = useGetValidation({ query: { enabled: computed(() => props.metric === 'validation'), staleTime: 60_000 } })
const presentation = useGetPresentation({ query: FOREVER })
const technologies = useListTechnologies({ query: FOREVER })

const colors = computed(() => (presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const color = (id: string) => colors.value[id] ?? '#888888'
const carriers = computed(() => (run.data.value?.carriers ?? []).filter((c) => c.network))
const statusKey = (s: string | null) => (s === 'deployed' || s === 'assumed' || s === 'candidate' ? s : null)

// ------------------------------------------------------------------ site plans: one column per saved plan
const planRows = computed(() => plans.data.value?.rows ?? [])
const planRuns = computed(() => {
  const ids = [...new Set(planRows.value.map((r) => r.run))]
  return ids.map((id) => {
    const variant = plans.data.value?.plans.find((p) => p.run_id === id)?.variant ?? id
    return { id, variant, short: variant.split('-')[0] ?? variant }
  })
})
const planBands = computed(() => {
  const seen = new Map<string, number>()
  for (const r of planRows.value) seen.set(r.scenario_id, r.frequency_ghz)
  return [...seen.entries()].sort((x, y) => x[1] - y[1]).map(([id, f]) => ({ id, f }))
})
const cell = (run: string, band: string): SitePlanRow | undefined => planRows.value.find((r) => r.run === run && r.scenario_id === band)
const uniq = <T,>(xs: T[]) => [...new Set(xs)]
const planFacts = computed(() => {
  const r = planRows.value.filter((x) => !x.overrides)
  const one = <T,>(xs: T[]) => (uniq(xs).length === 1 ? String(xs[0]) : '…')
  return {
    threshold: one(r.map((x) => x.threshold_db)).replace('-', '−'),
    load: one(r.map((x) => x.load)),
    target: one(r.map((x) => (x.target == null ? '—' : (x.target * 100).toFixed(0)))),
  }
})
const anySensitivity = computed(() => planRows.value.some((r) => r.overrides))
const planFor = (c: RunCarrier, run: string) => cell(run, c.preset ?? c.id) ?? cell(run, c.id)

// ------------------------------------------------------------------ validation: latest TR 38.901 comparison
const latest = computed(() => {
  const v = validation.data.value
  return v ? (v.tr38901.find((f) => f.folder === v.latest_tr38901) ?? v.tr38901[0] ?? null) : null
})
const models = computed(() => uniq(latest.value?.bands.map((b) => b.model) ?? []))
const bandFreq = (id: string) => technologies.data.value?.find((x) => x.id === id)?.frequency_hz ?? null
const valBands = computed(() => uniq(latest.value?.bands.map((b) => b.band) ?? []).sort((x, y) => (bandFreq(x) ?? 0) - (bandFreq(y) ?? 0)))
const valCell = (model: string, band: string) => latest.value?.bands.find((b) => b.model === model && b.band === band)
const bandText = (id: string) => {
  const f = bandFreq(id)
  return f ? ghz(f) : null
}
</script>

<template>
  <div class="res tw:mt-2 tw:overflow-hidden tw:rounded-control tw:border tw:border-line tw:bg-surface">
    <!-- band comparison -->
    <template v-if="metric === 'band_comparison'">
      <p v-if="!runId" class="tw:p-3 tw:text-xs tw:text-ink-3">{{ t('roadmap.result.noRun') }}</p>
      <p v-else-if="!run.data.value" class="tw:p-3 tw:text-xs tw:text-ink-3" role="status">{{ run.error.value ? (run.error.value as Error).message : t('common.loading') }}</p>
      <template v-else>
        <div class="tw:overflow-x-auto">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('roadmap.result.band') }}</th>
                <th>{{ t('roadmap.result.status') }}</th>
                <th class="an-num">{{ t('roadmap.result.coverage') }}</th>
                <th class="an-num">{{ t('roadmap.result.sinrMedian') }}</th>
                <th class="an-num">{{ t('roadmap.result.rateP5') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in carriers" :key="c.id">
                <td><span class="tw:flex tw:items-center tw:gap-2"><span class="an-swatch" :class="{ 'an-swatch--custom': c.custom }" :style="{ '--sw': color(c.preset ?? c.id) }" /><Qty :value="ghz(c.frequency_hz)" unit="GHz" /><bdi dir="ltr" class="tw:text-ink-3">{{ c.label }}</bdi></span></td>
                <td class="tw:text-ink-2">{{ statusKey(c.status) ? t(`analysis.status.${statusKey(c.status)}`) : (c.status ?? '—') }}</td>
                <td class="an-num"><Qty :value="pct(c.network?.coverage_fraction)" unit="%" /></td>
                <td class="an-num"><Qty :value="db(c.network?.sinr_db_median)" unit="dB" /></td>
                <td class="an-num tw:font-semibold"><Qty :value="mbps(c.network?.rate_p5_bps)" unit="Mbit/s" /></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="foot">
          <span>{{ t('roadmap.result.fromRun') }}</span>
          <bdi dir="ltr" class="num">{{ stamp(run.data.value.created_utc) }} · {{ (run.data.value.profile as Record<string, unknown>).name }}</bdi>
          <ClassificationBadge :result="run.data.value.classification.result" :label="run.data.value.classification.label" />
        </div>
      </template>
    </template>

    <!-- site density -->
    <template v-else-if="metric === 'site_density'">
      <p v-if="plans.isPending.value" class="tw:p-3 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <p v-else-if="!planRows.length" class="tw:p-3 tw:text-xs tw:text-ink-3">{{ t('roadmap.result.noPlan') }}</p>
      <template v-else>
        <div class="tw:overflow-x-auto">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('roadmap.result.band') }}</th>
                <th v-for="p in planRuns" :key="p.id" class="an-num" :title="p.variant"><bdi dir="ltr" class="mono">{{ p.short }}</bdi></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="b in planBands" :key="b.id">
                <td><span class="tw:flex tw:items-center tw:gap-2"><span class="an-swatch" :style="{ '--sw': color(b.id) }" /><Qty :value="ghz(b.f * 1e9)" unit="GHz" /></span></td>
                <td v-for="p in planRuns" :key="p.id" class="an-num" :title="cell(p.id, b.id)?.stopped_because ?? ''">
                  <template v-if="cell(p.id, b.id)">
                    <Qty :value="cell(p.id, b.id)!.site_density_per_km2?.toFixed(1) ?? null" unit="/km²" />
                    <span class="tw:ms-1.5 tw:text-2xs tw:text-ink-3"><Qty :value="pct(cell(p.id, b.id)!.coverage)" unit="%" /></span>
                    <span v-if="cell(p.id, b.id)!.overrides" class="tw:text-warn">*</span>
                  </template>
                  <span v-else class="tw:text-ink-3">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="foot">
          <span>{{ t('roadmap.result.plans', planFacts) }}</span>
          <span v-if="anySensitivity">{{ t('roadmap.result.sensitivity') }}</span>
        </div>
      </template>
    </template>

    <!-- capacity trade-off -->
    <template v-else-if="metric === 'capacity_tradeoff'">
      <p v-if="!runId" class="tw:p-3 tw:text-xs tw:text-ink-3">{{ t('roadmap.result.needsBoth') }}</p>
      <p v-else-if="!run.data.value || plans.isPending.value" class="tw:p-3 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <template v-else>
        <div class="tw:overflow-x-auto">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('roadmap.result.band') }}</th>
                <th class="an-num">{{ t('roadmap.result.bandwidth') }}</th>
                <th class="an-num">{{ t('roadmap.result.rateMedian') }}</th>
                <th class="an-num">{{ t('roadmap.result.rateP5') }}</th>
                <th v-for="p in planRuns" :key="p.id" class="an-num" :title="p.variant">{{ t('roadmap.result.sitesIn', { plan: p.short }) }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in carriers" :key="c.id">
                <td><span class="tw:flex tw:items-center tw:gap-2"><span class="an-swatch" :class="{ 'an-swatch--custom': c.custom }" :style="{ '--sw': color(c.preset ?? c.id) }" /><Qty :value="ghz(c.frequency_hz)" unit="GHz" /></span></td>
                <td class="an-num"><Qty :value="mhz(c.bandwidth_hz)" unit="MHz" /></td>
                <td class="an-num"><Qty :value="mbps(c.network?.rate_median_bps)" unit="Mbit/s" /></td>
                <td class="an-num"><Qty :value="mbps(c.network?.rate_p5_bps)" unit="Mbit/s" /></td>
                <td v-for="p in planRuns" :key="p.id" class="an-num"><span class="num">{{ planFor(c, p.id)?.sites ?? '—' }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="foot">
          <span>{{ t('roadmap.result.fromRun') }}</span>
          <bdi dir="ltr" class="num">{{ stamp(run.data.value.created_utc) }} · {{ (run.data.value.profile as Record<string, unknown>).name }}</bdi>
          <ClassificationBadge :result="run.data.value.classification.result" :label="run.data.value.classification.label" />
          <span v-if="!planRows.length">{{ t('roadmap.result.noPlan') }}</span>
        </div>
      </template>
    </template>

    <!-- validation -->
    <template v-else-if="metric === 'validation'">
      <p v-if="validation.isPending.value" class="tw:p-3 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <p v-else-if="!latest" class="tw:p-3 tw:text-xs tw:text-ink-3">{{ t('roadmap.result.noValidation') }}</p>
      <template v-else>
        <div class="tw:overflow-x-auto">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('roadmap.result.band') }}</th>
                <template v-for="m in models" :key="m">
                  <th class="an-num">{{ t('roadmap.result.rmse', { model: m, cls: 'LOS' }) }}</th>
                  <th class="an-num">{{ t('roadmap.result.rmse', { model: m, cls: 'NLOS' }) }}</th>
                </template>
              </tr>
            </thead>
            <tbody>
              <tr v-for="b in valBands" :key="b">
                <td><Qty v-if="bandText(b)" :value="bandText(b)" unit="GHz" /><bdi v-else dir="ltr" class="mono">{{ b }}</bdi></td>
                <template v-for="m in models" :key="m">
                  <td class="an-num"><Qty :value="db(valCell(m, b)?.los.rmse_db)" unit="dB" /></td>
                  <td class="an-num"><Qty :value="db(valCell(m, b)?.nlos.rmse_db)" unit="dB" /></td>
                </template>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="foot">
          <span>{{ t('roadmap.result.fromValidation') }}</span>
          <bdi dir="ltr" class="mono tw:truncate">{{ latest.folder }}</bdi>
        </div>
      </template>
    </template>

    <p v-else class="tw:p-3 tw:text-xs tw:text-ink-3">{{ t('roadmap.result.unknownMetric', { metric }) }}</p>
  </div>
</template>

<style scoped>
.foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 0.5rem;
  padding: 0.375rem 1rem;
  font-size: 0.6875rem;
  color: rgb(var(--v-theme-ink-3));
  border-block-start: 1px solid rgb(var(--v-theme-border));
  background: rgb(var(--v-theme-surface-variant));
}
</style>
