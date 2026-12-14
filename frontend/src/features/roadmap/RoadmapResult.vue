<script setup lang="ts">
/**
 * A roadmap "result" item filled from saved records, as the legacy roadmap page does: band comparison and the
 * capacity trade-off from a saved network run (the evidence run chosen in the toolbar), site density from the saved
 * site plans, agreement with TR 38.901 from the latest comparison. Recorded values only, with their provenance in
 * the caption under the table (run and classification, the plans' rule, the comparison's folder). Shannon rates are
 * labelled as such, with the recorded mapped rate beside them (LTE, NR, the NR-based approximation marked ≈ for
 * candidate 6G); nothing here maps, derives or fills in a value.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetValidation, useListSitePlans } from '@/api/generated/analysis/analysis'
import { useGetPresentation, useListTechnologies } from '@/api/generated/catalog/catalog'
import type { RunCarrier, SitePlanRow } from '@/api/generated/model'
import { useGetRun } from '@/api/generated/runs/runs'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import StateBlock from '@/components/StateBlock.vue'
import '@/features/roadmap/atlasTexts'
import { useIsolatedText } from '@/features/roadmap/useText'
import { db, errorMessage, ghz, mbps, mhz, pct, stamp } from '@/lib/format'

const props = defineProps<{ metric: string; runId: string }>()
const { t } = useI18n()
const ti = useIsolatedText()
const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }
const needsRun = computed(() => props.metric === 'band_comparison' || props.metric === 'capacity_tradeoff')
const needsPlans = computed(() => props.metric === 'site_density' || props.metric === 'capacity_tradeoff')

const run = useGetRun(computed(() => props.runId), { query: { enabled: computed(() => needsRun.value && !!props.runId), ...FOREVER } })
const plans = useListSitePlans({ query: { enabled: needsPlans, staleTime: 60_000 } })
const validation = useGetValidation({ query: { enabled: computed(() => props.metric === 'validation'), staleTime: 60_000 } })
const presentation = useGetPresentation({ query: FOREVER })
const technologies = useListTechnologies({ query: FOREVER })

const colors = computed(() => (presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
/** the backend's scenario colour (bns.reporting.plotstyle); a carrier without one gets no swatch, never an invented colour */
const color = (id: string) => colors.value[id] ?? null
const carriers = computed(() => (run.data.value?.carriers ?? []).filter((c) => c.network))
const statusKey = (s: string | null) => (s === 'deployed' || s === 'assumed' || s === 'candidate' ? s : null)
const runError = computed(() => (run.error.value ? errorMessage(run.error.value, t('common.offline')) : null))
/** the capacity trade-off needs both the run and the plans; either failing shows one error with one Retry */
const tradeoffError = computed(() => {
  if (runError.value) return { title: t('roadmap.result.runFailed'), text: runError.value }
  if (plans.error.value) return { title: t('roadmap.result.plansFailed'), text: errorMessage(plans.error.value, t('common.offline')) }
  return null
})
function retryTradeoff(): void {
  void run.refetch()
  void plans.refetch()
}
const profileName = computed(() => String((run.data.value?.profile as Record<string, unknown> | undefined)?.name ?? '—'))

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
  <figure class="rr" :data-metric="metric" data-testid="roadmap-result">
    <!-- band comparison -->
    <template v-if="metric === 'band_comparison'">
      <StateBlock v-if="!runId" kind="empty" :title="t('roadmap.result.noRun')" :text="t('roadmap.result.noRunNext')" compact>
        <v-btn size="small" variant="outlined" to="/studio">{{ t('roadmap.result.goStudio') }}</v-btn>
      </StateBlock>
      <StateBlock v-else-if="runError" kind="error" :title="t('roadmap.result.runFailed')" :text="runError" compact>
        <v-btn size="small" variant="outlined" @click="run.refetch()">{{ t('common.retry') }}</v-btn>
      </StateBlock>
      <StateBlock v-else-if="!run.data.value" kind="loading" :title="t('common.loading')" compact plain />
      <template v-else>
        <div class="rr__scroll">
          <table class="at-table">
            <thead>
              <tr>
                <th scope="col">{{ t('roadmap.result.band') }}</th>
                <th scope="col">{{ t('roadmap.result.status') }}</th>
                <th scope="col" class="num">{{ t('roadmap.result.coverage') }}</th>
                <th scope="col" class="num">{{ t('roadmap.result.sinrMedian') }}</th>
                <th scope="col" class="num">{{ t('roadmap.result.rateP5') }}</th>
                <th scope="col" class="num">{{ t('roadmap.result.mappedP5') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in carriers" :key="c.id">
                <td>
                  <span class="rr__band">
                    <span v-if="color(c.preset ?? c.id)" class="rr__sw" :class="{ 'rr__sw--custom': c.custom }" :style="{ '--sw': color(c.preset ?? c.id)! }" aria-hidden="true" />
                    <Qty :value="ghz(c.frequency_hz)" unit="GHz" />
                    <bdi dir="ltr" class="rr__id">{{ c.label }}</bdi>
                  </span>
                </td>
                <td class="rr__muted">{{ statusKey(c.status) ? t(`roadmap.status.${statusKey(c.status)}`) : (c.status ?? '—') }}</td>
                <td class="num"><Qty :value="pct(c.network?.coverage_fraction)" unit="%" /></td>
                <td class="num"><Qty :value="db(c.network?.sinr_db_median)" unit="dB" /></td>
                <td class="num rr__strong"><Qty :value="mbps(c.network?.rate_p5_bps)" unit="Mbit/s" /></td>
                <td class="num" :title="c.network?.rate_3gpp_model ?? undefined" data-testid="roadmap-mapped">
                  <span v-if="c.network?.rate_3gpp_caveat" class="at-tag at-tag--warn rr__approx" :title="t('roadmap.result.approx')">≈</span>
                  <Qty :value="mbps(c.network?.rate_3gpp_p5_bps)" unit="Mbit/s" />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <figcaption class="rr__cap">
          <span>{{ t('roadmap.result.fromRun') }}</span>
          <bdi dir="ltr" class="rr__num">{{ stamp(run.data.value.created_utc) }} · {{ profileName }}</bdi>
          <ClassificationBadge :result="run.data.value.classification.result" :label="run.data.value.classification.label" compact />
          <span class="rr__cap-note">{{ t('roadmap.result.shannonNote') }}</span>
          <span class="rr__cap-note">{{ ti('roadmap.result.mappedNote') }}</span>
          <span v-if="carriers.some((c) => c.network?.rate_3gpp_caveat)" class="rr__cap-note"><span class="at-tag at-tag--warn rr__approx">≈</span> {{ ti('roadmap.result.approx') }}</span>
        </figcaption>
      </template>
    </template>

    <!-- site density -->
    <template v-else-if="metric === 'site_density'">
      <StateBlock v-if="plans.isPending.value" kind="loading" :title="t('common.loading')" compact plain />
      <StateBlock v-else-if="plans.error.value" kind="error" :title="t('roadmap.result.plansFailed')" :text="errorMessage(plans.error.value, t('common.offline'))" compact>
        <v-btn size="small" variant="outlined" @click="plans.refetch()">{{ t('common.retry') }}</v-btn>
      </StateBlock>
      <StateBlock v-else-if="!planRows.length" kind="empty" :title="t('roadmap.result.noPlan')" :text="t('roadmap.result.noPlanNext')" compact>
        <v-btn size="small" variant="outlined" to="/planning">{{ t('roadmap.result.goPlanning') }}</v-btn>
      </StateBlock>
      <template v-else>
        <div class="rr__scroll">
          <table class="at-table">
            <thead>
              <tr>
                <th scope="col">{{ t('roadmap.result.band') }}</th>
                <th v-for="p in planRuns" :key="p.id" scope="col" class="num" :title="p.variant"><bdi dir="ltr">{{ p.short }}</bdi></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="b in planBands" :key="b.id">
                <td>
                  <span class="rr__band">
                    <span v-if="color(b.id)" class="rr__sw" :style="{ '--sw': color(b.id)! }" aria-hidden="true" />
                    <Qty :value="ghz(b.f * 1e9)" unit="GHz" />
                  </span>
                </td>
                <td v-for="p in planRuns" :key="p.id" class="num" :title="cell(p.id, b.id)?.stopped_because ?? ''">
                  <template v-if="cell(p.id, b.id)">
                    <Qty :value="cell(p.id, b.id)!.site_density_per_km2?.toFixed(1) ?? null" unit="/km²" />
                    <span class="rr__sub"><Qty :value="pct(cell(p.id, b.id)!.coverage)" unit="%" /></span>
                    <span v-if="cell(p.id, b.id)!.overrides" class="rr__star" :title="t('roadmap.result.sensitivity')">*</span>
                  </template>
                  <span v-else class="rr__muted">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <figcaption class="rr__cap">
          <span>{{ ti('roadmap.result.plans', planFacts) }}</span>
          <span v-if="anySensitivity" class="rr__cap-warn">{{ ti('roadmap.result.sensitivity') }}</span>
        </figcaption>
      </template>
    </template>

    <!-- capacity trade-off -->
    <template v-else-if="metric === 'capacity_tradeoff'">
      <StateBlock v-if="!runId" kind="empty" :title="t('roadmap.result.needsBoth')" :text="t('roadmap.result.noRunNext')" compact>
        <v-btn size="small" variant="outlined" to="/studio">{{ t('roadmap.result.goStudio') }}</v-btn>
      </StateBlock>
      <!-- the trade-off reads the run and the plans: one error state and one Retry that reloads both -->
      <StateBlock v-else-if="tradeoffError" kind="error" :title="tradeoffError.title" :text="tradeoffError.text" compact>
        <v-btn size="small" variant="outlined" @click="retryTradeoff">{{ t('common.retry') }}</v-btn>
      </StateBlock>
      <StateBlock v-else-if="!run.data.value || plans.isPending.value" kind="loading" :title="t('common.loading')" compact plain />
      <template v-else>
        <div class="rr__scroll">
          <table class="at-table">
            <thead>
              <tr>
                <th scope="col">{{ t('roadmap.result.band') }}</th>
                <th scope="col" class="num">{{ t('roadmap.result.bandwidth') }}</th>
                <th scope="col" class="num">{{ t('roadmap.result.rateMedian') }}</th>
                <th scope="col" class="num">{{ t('roadmap.result.rateP5') }}</th>
                <th scope="col" class="num">{{ t('roadmap.result.mappedP5') }}</th>
                <th v-for="p in planRuns" :key="p.id" scope="col" class="num" :title="p.variant">{{ ti('roadmap.result.sitesIn', { plan: p.short }) }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in carriers" :key="c.id">
                <td>
                  <span class="rr__band">
                    <span v-if="color(c.preset ?? c.id)" class="rr__sw" :class="{ 'rr__sw--custom': c.custom }" :style="{ '--sw': color(c.preset ?? c.id)! }" aria-hidden="true" />
                    <Qty :value="ghz(c.frequency_hz)" unit="GHz" />
                  </span>
                </td>
                <td class="num"><Qty :value="mhz(c.bandwidth_hz)" unit="MHz" /></td>
                <td class="num"><Qty :value="mbps(c.network?.rate_median_bps)" unit="Mbit/s" /></td>
                <td class="num rr__strong"><Qty :value="mbps(c.network?.rate_p5_bps)" unit="Mbit/s" /></td>
                <td class="num" :title="c.network?.rate_3gpp_model ?? undefined" data-testid="roadmap-mapped">
                  <span v-if="c.network?.rate_3gpp_caveat" class="at-tag at-tag--warn rr__approx" :title="t('roadmap.result.approx')">≈</span>
                  <Qty :value="mbps(c.network?.rate_3gpp_p5_bps)" unit="Mbit/s" />
                </td>
                <td v-for="p in planRuns" :key="p.id" class="num"><Qty :value="planFor(c, p.id)?.sites ?? null" /></td>
              </tr>
            </tbody>
          </table>
        </div>
        <figcaption class="rr__cap">
          <span>{{ t('roadmap.result.fromRun') }}</span>
          <bdi dir="ltr" class="rr__num">{{ stamp(run.data.value.created_utc) }} · {{ profileName }}</bdi>
          <ClassificationBadge :result="run.data.value.classification.result" :label="run.data.value.classification.label" compact />
          <span v-if="!planRows.length">{{ t('roadmap.result.noPlan') }}</span>
          <span class="rr__cap-note">{{ t('roadmap.result.shannonNote') }}</span>
          <span class="rr__cap-note">{{ ti('roadmap.result.mappedNote') }}</span>
          <span v-if="carriers.some((c) => c.network?.rate_3gpp_caveat)" class="rr__cap-note"><span class="at-tag at-tag--warn rr__approx">≈</span> {{ ti('roadmap.result.approx') }}</span>
        </figcaption>
      </template>
    </template>

    <!-- validation -->
    <template v-else-if="metric === 'validation'">
      <StateBlock v-if="validation.isPending.value" kind="loading" :title="t('common.loading')" compact plain />
      <StateBlock v-else-if="validation.error.value" kind="error" :title="t('roadmap.result.validationFailed')" :text="errorMessage(validation.error.value, t('common.offline'))" compact>
        <v-btn size="small" variant="outlined" @click="validation.refetch()">{{ t('common.retry') }}</v-btn>
      </StateBlock>
      <StateBlock v-else-if="!latest" kind="empty" :title="t('roadmap.result.noValidation')" :text="ti('roadmap.result.noValidationNext')" compact>
        <v-btn size="small" variant="outlined" to="/analysis/validation">{{ t('roadmap.result.goValidation') }}</v-btn>
      </StateBlock>
      <template v-else>
        <div class="rr__scroll">
          <table class="at-table">
            <thead>
              <tr>
                <th scope="col">{{ t('roadmap.result.band') }}</th>
                <template v-for="m in models" :key="m">
                  <th scope="col" class="num"><bdi dir="ltr">{{ t('roadmap.result.rmse', { model: m, cls: 'LOS' }) }}</bdi></th>
                  <th scope="col" class="num"><bdi dir="ltr">{{ t('roadmap.result.rmse', { model: m, cls: 'NLOS' }) }}</bdi></th>
                </template>
              </tr>
            </thead>
            <tbody>
              <tr v-for="b in valBands" :key="b">
                <td><Qty v-if="bandText(b)" :value="bandText(b)" unit="GHz" /><bdi v-else dir="ltr" class="rr__id">{{ b }}</bdi></td>
                <template v-for="m in models" :key="m">
                  <td class="num"><Qty :value="db(valCell(m, b)?.los.rmse_db)" unit="dB" /></td>
                  <td class="num"><Qty :value="db(valCell(m, b)?.nlos.rmse_db)" unit="dB" /></td>
                </template>
              </tr>
            </tbody>
          </table>
        </div>
        <figcaption class="rr__cap">
          <span>{{ ti('roadmap.result.fromValidation') }}</span>
          <bdi dir="ltr" class="rr__id rr__folder" :title="latest.folder">{{ latest.folder }}</bdi>
        </figcaption>
      </template>
    </template>

    <StateBlock v-else kind="blocked" :title="t('roadmap.result.unknownTitle')" :text="ti('roadmap.result.unknownMetric', { metric })" compact />
  </figure>
</template>

<style scoped>
.rr {
  display: grid;
  gap: 0;
  margin: 4px 0 0;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
  overflow: hidden;
}
.rr__scroll {
  overflow-x: auto;
}
.rr__scroll .at-table th {
  background: rgb(var(--v-theme-surface-variant));
}
.rr__scroll .at-table tbody tr:last-child td {
  border-block-end: 0;
}
.rr__band {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}
.rr__sw {
  flex: none;
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
  background: var(--sw);
}
.rr__sw--custom {
  background: transparent;
  box-shadow: inset 0 0 0 2px var(--sw);
}
.rr__id {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
.rr__muted {
  color: rgb(var(--v-theme-ink-2));
}
.rr__strong {
  font-weight: 600;
}
.rr__approx {
  margin-inline-end: 4px;
}
.rr__sub {
  margin-inline-start: 6px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.rr__star {
  margin-inline-start: 2px;
  font-weight: 600;
  color: rgb(var(--v-theme-warning));
}
.rr__cap {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  padding: 8px 12px;
  font-size: 0.75rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-3));
  background: rgb(var(--v-theme-surface-variant));
  border-block-start: 1px solid rgb(var(--v-theme-border));
  text-wrap: pretty;
}
.rr__num {
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
}
.rr__cap-note {
  flex-basis: 100%;
}
.rr__cap-warn {
  flex-basis: 100%;
  color: rgb(var(--v-theme-warning));
}
.rr__folder {
  min-inline-size: 0;
  max-inline-size: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
