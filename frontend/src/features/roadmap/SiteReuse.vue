<script setup lang="ts">
/**
 * 5G site reuse at the upper mid-band (P13; docs/assumptions.md §14, provisional), from GET /roadmap/site-reuse
 * (bns.app.evidence.site_reuse over recorded runs): the 6G coverage and 5th-percentile Shannon rate reached from the
 * 5G site set as key figures, the 5G values beside them, the mapped rates (labelled: NR for 5G, the NR-based
 * approximation for candidate 6G) beside the Shannon rates, never instead, and the run's classification. Nothing is
 * computed here; without a qualifying run the panel says so.
 */
import { Recycle } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetSiteReuse } from '@/api/generated/catalog/catalog'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import KeyFigure from '@/components/KeyFigure.vue'
import Qty from '@/components/Qty.vue'
import StateBlock from '@/components/StateBlock.vue'
import { counted } from '@/lib/plural'
import { errorMessage, ghz, mbps, mhz, pct, stamp } from '@/lib/format'
import { pointsText, reuseView } from '@/features/roadmap/reuse'
import { useIsolatedText } from '@/features/roadmap/useText'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{ evidenceRun: string | null }>()
const { t } = useI18n()
const ui = useUiStore()
const ti = useIsolatedText()
const q = useGetSiteReuse({ query: { staleTime: 60_000 } })
const view = computed(() => reuseView(q.data.value?.rows, props.evidenceRun))
const first = computed(() => view.value.rows[0] ?? null)
const failure = computed(() => (q.error.value ? errorMessage(q.error.value, t('common.offline')) : null))
</script>

<template>
  <section class="at-sec sr" aria-labelledby="rm-reuse" data-testid="site-reuse">
    <h2 id="rm-reuse" class="at-sec__title"><Recycle :size="15" aria-hidden="true" class="sr__glyph" />{{ t('roadmap.reuse.title') }}</h2>
    <div class="sr__tags">
      <span class="at-tag at-tag--warn">{{ t('roadmap.reuse.status') }}</span>
      <ClassificationBadge v-if="first" :result="first.classification" :label="first.label" compact />
      <span v-if="first && !first.study_district" class="at-tag at-tag--info" data-testid="reuse-development" :title="first.area_role ?? ''">{{ t('roadmap.reuse.development') }}</span>
    </div>
    <p class="sr__body">{{ ti('roadmap.reuse.body') }}</p>

    <StateBlock v-if="q.isLoading.value" kind="loading" :title="t('common.loading')" compact plain />
    <StateBlock v-else-if="failure" kind="error" :title="t('roadmap.reuse.failed')" :text="failure" compact>
      <v-btn size="small" variant="outlined" @click="q.refetch()">{{ t('common.retry') }}</v-btn>
    </StateBlock>
    <StateBlock v-else-if="!view.rows.length" kind="empty" :title="t('roadmap.reuse.none')" :text="ti('roadmap.reuse.noneNext')" compact data-testid="reuse-none">
      <v-btn size="small" variant="outlined" to="/studio">{{ t('roadmap.result.goStudio') }}</v-btn>
    </StateBlock>

    <template v-else-if="first">
      <p class="at-note sr__from">
        {{ view.fromEvidenceRun ? t('roadmap.reuse.fromRun') : t('roadmap.reuse.fromBest') }}:
        <bdi dir="ltr" class="sr__num">{{ stamp(first.created_utc) }}</bdi> ·
        <bdi dir="ltr">{{ first.area }} / {{ first.variant }}</bdi> · {{ t('roadmap.reuse.sites') }}
        <bdi dir="ltr">{{ first.sites.join(', ') }}</bdi>
      </p>

      <article v-for="r in view.rows" :key="r.carrier_6g.id" class="sr__row" :data-testid="`reuse-${r.carrier_6g.id}`" :aria-label="`${ghz(r.carrier_6g.frequency_hz)} GHz`">
        <h3 class="sr__carrier">
          <Qty :value="ghz(r.carrier_6g.frequency_hz)" unit="GHz" />
          <span class="sr__sep" aria-hidden="true">/</span>
          <Qty :value="mhz(r.carrier_6g.bandwidth_hz)" unit="MHz" />
          <span v-if="r.carrier_6g.custom" class="at-tag at-tag--custom">{{ t('roadmap.reuse.custom') }}</span>
        </h3>
        <div class="sr__figures">
          <KeyFigure :label="t('roadmap.reuse.coverage6')" :value="pct(r.coverage_6g)" unit="%" size="md">
            <template #note>{{ t('roadmap.reuse.vs5g') }} <Qty :value="pct(r.coverage_5g)" unit="%" /></template>
          </KeyFigure>
          <KeyFigure :label="t('roadmap.reuse.rate6')" :value="mbps(r.rate_p5_6g_bps)" unit="Mbit/s" size="md">
            <template #note>{{ t('roadmap.reuse.vs5g') }} <Qty :value="mbps(r.rate_p5_5g_bps)" unit="Mbit/s" /></template>
          </KeyFigure>
        </div>
        <dl class="at-rows sr__rows">
          <div>
            <dt>{{ t('roadmap.reuse.change') }}</dt>
            <dd><Qty :value="pointsText(r.coverage_change)" :unit="t('roadmap.reuse.points')" /></dd>
          </div>
          <div>
            <dt>{{ t('roadmap.reuse.coverage5') }}</dt>
            <dd><Qty :value="pct(r.coverage_5g)" unit="%" /> · <Qty :value="ghz(r.carrier_5g.frequency_hz)" unit="GHz" /></dd>
          </div>
          <div>
            <dt>{{ t('roadmap.reuse.rate5') }}</dt>
            <dd><Qty :value="mbps(r.rate_p5_5g_bps)" unit="Mbit/s" /></dd>
          </div>
          <div>
            <dt>{{ t('roadmap.reuse.mapped') }}</dt>
            <dd><Qty :value="mbps(r.rate_3gpp_p5_6g_bps)" unit="Mbit/s" /></dd>
          </div>
          <div>
            <dt>{{ t('roadmap.reuse.mapped5') }}</dt>
            <dd><Qty :value="mbps(r.rate_3gpp_p5_5g_bps)" unit="Mbit/s" /></dd>
          </div>
        </dl>
        <p v-if="!r.same_antenna_settings" class="at-note at-note--warn">{{ t('roadmap.reuse.antennas') }}</p>
        <p v-if="!r.same_threshold" class="at-note at-note--warn">{{ t('roadmap.reuse.threshold') }}</p>
      </article>
      <p v-if="view.otherRuns" class="at-note">{{ counted(t, ui.lang, 'roadmap.reuse.othersN', view.otherRuns) }}</p>
    </template>

    <p class="at-note">{{ ti('roadmap.reuse.shannon') }} {{ ti('roadmap.reuse.assumption') }}</p>
  </section>
</template>

<style scoped>
.sr__glyph {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.sr__tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.sr__body {
  font-size: 0.8125rem;
  line-height: 1.55;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: pretty;
}
.sr__body:lang(ar) {
  line-height: 1.7;
}
.sr__num {
  font-variant-numeric: tabular-nums;
}
.sr__row {
  display: grid;
  gap: 10px;
  padding-block-start: 12px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.sr__carrier {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 0.875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.sr__sep {
  color: rgb(var(--v-theme-ink-3));
  font-weight: 400;
}
.sr__figures {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.sr__rows > div {
  grid-template-columns: minmax(0, 1fr) auto;
}
.sr__rows dd {
  text-align: end;
}
</style>
