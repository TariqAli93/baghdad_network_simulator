<script setup lang="ts">
/**
 * 5G site reuse at the upper mid-band (P13; docs/assumptions.md §14, provisional), from GET /roadmap/site-reuse
 * (bns.app.evidence.site_reuse over recorded runs): the 6G coverage and 5th-percentile rate reached from the 5G site
 * set, beside the 5G values, with the run's classification. Nothing is computed here; without a qualifying run the
 * panel says so.
 */
import { Recycle } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetSiteReuse } from '@/api/generated/catalog/catalog'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import { ghz, mbps, mhz, pct, stamp } from '@/features/analysis/runs'
import { pointsText, reuseView } from '@/features/roadmap/reuse'

const props = defineProps<{ evidenceRun: string | null }>()
const { t } = useI18n()
const q = useGetSiteReuse({ query: { staleTime: 60_000 } })
const view = computed(() => reuseView(q.data.value?.rows, props.evidenceRun))
const first = computed(() => view.value.rows[0] ?? null)
</script>

<template>
  <section class="tw:pb-4" aria-labelledby="rm-reuse" data-testid="site-reuse">
    <h2 id="rm-reuse" class="an-sect tw:flex tw:items-center tw:gap-1.5"><Recycle :size="13" aria-hidden="true" />{{ t('roadmap.reuse.title') }}</h2>
    <div class="tw:mx-4 tw:grid tw:gap-2 tw:rounded-control tw:border tw:border-line tw:p-3 tw:text-xs">
      <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
        <span class="an-tag an-tag--warn">{{ t('roadmap.reuse.status') }}</span>
        <ClassificationBadge v-if="first" :result="first.classification" :label="first.label" />
        <span v-if="first && !first.study_district" class="an-tag an-tag--note" data-testid="reuse-development" :title="first.area_role ?? ''">{{ t('roadmap.reuse.development') }}</span>
      </div>
      <p class="tw:leading-relaxed tw:text-ink-2">{{ t('roadmap.reuse.body') }}</p>
      <p v-if="q.isLoading.value" class="tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <p v-else-if="q.error.value" class="tw:text-bad" role="alert">{{ String((q.error.value as Error).message ?? q.error.value) }}</p>
      <p v-else-if="!view.rows.length" class="tw:font-medium tw:text-ink" data-testid="reuse-none">{{ t('roadmap.reuse.none') }}</p>
      <template v-else-if="first">
        <p class="tw:text-2xs tw:text-ink-3">
          {{ view.fromEvidenceRun ? t('roadmap.reuse.fromRun') : t('roadmap.reuse.fromBest') }}:
          <bdi dir="ltr" class="num">{{ stamp(first.created_utc) }}</bdi> · <bdi dir="ltr" class="mono">{{ first.area }} / {{ first.variant }}</bdi>
          · {{ t('roadmap.reuse.sites') }} <bdi dir="ltr" class="mono">{{ first.sites.join(', ') }}</bdi>
        </p>
        <div v-for="r in view.rows" :key="r.carrier_6g.id" class="tw:grid tw:gap-1 tw:border-t tw:border-line tw:pt-2" :data-testid="`reuse-${r.carrier_6g.id}`">
          <p class="tw:font-medium tw:text-ink">
            <Qty :value="ghz(r.carrier_6g.frequency_hz)" unit="GHz" /> / <Qty :value="mhz(r.carrier_6g.bandwidth_hz)" unit="MHz" />
            <span v-if="r.carrier_6g.custom" class="an-tag tw:ms-1">{{ t('roadmap.reuse.custom') }}</span>
          </p>
          <dl class="an-kv">
            <dt>{{ t('roadmap.reuse.coverage6') }}</dt>
            <dd class="tw:font-semibold"><Qty :value="pct(r.coverage_6g)" unit="%" /></dd>
            <dt>{{ t('roadmap.reuse.rate6') }}</dt>
            <dd class="tw:font-semibold"><Qty :value="mbps(r.rate_p5_6g_bps)" unit="Mbit/s" /> <span class="tw:text-2xs tw:text-ink-3">({{ t('roadmap.reuse.mapped') }} <Qty :value="mbps(r.rate_3gpp_p5_6g_bps)" unit="Mbit/s" />)</span></dd>
            <dt>{{ t('roadmap.reuse.coverage5') }}</dt>
            <dd><Qty :value="pct(r.coverage_5g)" unit="%" /> · <Qty :value="ghz(r.carrier_5g.frequency_hz)" unit="GHz" /></dd>
            <dt>{{ t('roadmap.reuse.rate5') }}</dt>
            <dd><Qty :value="mbps(r.rate_p5_5g_bps)" unit="Mbit/s" /></dd>
            <dt>{{ t('roadmap.reuse.change') }}</dt>
            <dd><Qty :value="pointsText(r.coverage_change)" :unit="t('roadmap.reuse.points')" /></dd>
          </dl>
          <p v-if="!r.same_antenna_settings" class="tw:text-2xs tw:text-warn">{{ t('roadmap.reuse.antennas') }}</p>
          <p v-if="!r.same_threshold" class="tw:text-2xs tw:text-warn">{{ t('roadmap.reuse.threshold') }}</p>
        </div>
        <p v-if="view.otherRuns" class="tw:text-2xs tw:text-ink-3">{{ t('roadmap.reuse.others', { n: view.otherRuns }) }}</p>
      </template>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('roadmap.reuse.shannon') }} {{ t('roadmap.reuse.assumption') }}</p>
    </div>
  </section>
</template>
