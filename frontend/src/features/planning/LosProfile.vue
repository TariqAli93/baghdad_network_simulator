<script setup lang="ts">
/**
 * Elevation and line-of-sight profile between a station's antenna and a point (A11; bns.geospatial.profile through
 * POST /planning/profile): the ground and the buildings the straight line crosses, with their current heights and
 * height classes, the line itself, the first Fresnel zone and its 60 % boundary, and the worst point with its
 * knife-edge parameter. Geometry only: the received power comes from the ray tracer. Reusable: the planning drawer
 * mounts it with a plan's site and a clicked point, the Studio with a design station. It fills the container it is
 * given (two columns side by side; the chart keeps at least 180 px).
 *
 *   <LosProfile area="…" variant="…" :station="{ station_id, x, y, antenna_height_m } | { lon, lat, antenna_height_m }"
 *               :point="{ lon, lat } | { x, y }" :frequency-hz="3.5e9" />
 */
import { CircleCheck, CircleSlash, TriangleAlert } from '@lucide/vue'
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { losProfile } from '@/api/generated/analysis/analysis'
import type { ProfilePoint, ProfileStation } from '@/api/generated/model'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import Qty from '@/components/Qty.vue'
import StateBlock from '@/components/StateBlock.vue'
import { tooltip } from '@/features/analysis/chart'
import { blockers, profileSamples, profileSeries, profileVerdict } from '@/features/planning/profile'
import { errorMessage } from '@/lib/format'

const props = withDefaults(
  defineProps<{ area: string | null; variant: string | null; station: ProfileStation | null; point: ProfilePoint | null; frequencyHz: number | null; rxHeightM?: number | null }>(),
  { rxHeightM: null },
)
const { t } = useI18n()
const theme = useTheme()

const body = computed(() =>
  props.area && props.variant && props.station && props.point && props.frequencyHz
    ? { area: props.area, variant: props.variant, station: props.station, point: props.point, frequency_hz: props.frequencyHz, rx_height_m: props.rxHeightM }
    : null,
)
const q = useQuery({
  queryKey: ['losProfile', computed(() => JSON.stringify(body.value))],
  enabled: computed(() => !!body.value),
  staleTime: Infinity,
  retry: false,
  queryFn: ({ signal }) => losProfile(body.value!, signal),
})
const p = computed(() => (body.value ? (q.data.value ?? null) : null))
const error = computed(() => {
  const e = q.error.value
  return e ? errorMessage(e, t('common.offline')) : null
})
const verdict = computed(() => (p.value ? profileVerdict(p.value) : null))
const verdictIcon = computed(() => (verdict.value === 'clear' ? CircleCheck : verdict.value === 'fresnel' ? TriangleAlert : CircleSlash))
const crossed = computed(() => (p.value?.obstructions ?? []) as Record<string, unknown>[])
const blocking = computed(() => (p.value ? blockers(p.value).length : 0))
const ownRoofBlocks = computed(() => (p.value ? blockers(p.value).some((o) => (o as Record<string, unknown>).station_roof === true) : false))
const worst = computed(() => (p.value?.worst ?? null) as Record<string, number | string | null> | null)
const f1 = (v: unknown, d = 1) => (typeof v === 'number' ? v.toFixed(d) : null)

const option = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const s = p.value ? profileSeries(profileSamples(p.value)) : null
  const faint = { width: 1, type: 'dashed' as const, color: c['ink-3'] }
  return {
    grid: { left: 44, right: 16, top: 36, bottom: 40 },
    legend: { type: 'scroll' },
    xAxis: { type: 'value', name: t('planning.profile.xAxis'), nameLocation: 'middle', nameGap: 24, min: 0 },
    yAxis: { type: 'value', name: t('planning.profile.yAxis'), nameGap: 8, min: 0 },
    tooltip: tooltip(c, { trigger: 'axis', valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(1)} m` : String(v)) }),
    series: s
      ? [
          { type: 'line' as const, name: t('planning.profile.surface'), data: s.surface, showSymbol: false, lineStyle: { width: 1, color: c['ink-2'] }, itemStyle: { color: c['ink-2'] }, areaStyle: { color: c['ink-3'], opacity: 0.3 } },
          { type: 'line' as const, name: t('planning.profile.line'), data: s.line, showSymbol: false, lineStyle: { width: 2, color: c.ink }, itemStyle: { color: c.ink } },
          { type: 'line' as const, name: t('planning.profile.fresnelZone'), data: s.upper, showSymbol: false, lineStyle: faint, itemStyle: { color: c['ink-3'] } },
          { type: 'line' as const, name: t('planning.profile.fresnelZone'), data: s.lower, showSymbol: false, lineStyle: faint, itemStyle: { color: c['ink-3'] } },
          { type: 'line' as const, name: t('planning.profile.clear60'), data: s.clear60, showSymbol: false, lineStyle: { width: 1.5, type: 'dotted' as const, color: c.warning }, itemStyle: { color: c.warning } },
        ]
      : [],
  }
})
</script>

<template>
  <section class="lp" data-testid="los-profile" :data-verdict="verdict ?? 'none'" :aria-label="t('planning.profile.title')">
    <div class="lp__grid">
      <figure class="lp__fig">
        <figcaption class="lp__cap">
          <span class="lp__title">{{ t('planning.profile.title') }}</span>
          <span v-if="p" class="lp__quiet"><Qty :value="f1(p.distance_m, 0)" unit="m" /> · <Qty :value="f1(p.frequency_hz / 1e9, 1)" unit="GHz" /></span>
        </figcaption>
        <StateBlock v-if="!station" kind="empty" :title="t('planning.profile.noStation')" :text="t('planning.profile.pick')" compact plain data-testid="los-profile-empty" />
        <StateBlock v-else-if="!point" kind="empty" :title="t('planning.profile.noPoint')" :text="t('planning.profile.pointHow')" compact plain data-testid="los-profile-empty" />
        <StateBlock v-else-if="error" kind="error" :title="t('planning.profile.failedTitle')" :text="t('planning.profile.failed', { message: error })" compact data-testid="los-profile-error">
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="q.refetch()">{{ t('common.retry') }}</button>
        </StateBlock>
        <StateBlock v-else-if="!p" kind="loading" :title="t('planning.profile.loading')" compact plain />
        <Chart v-else :option="option" class="lp__chart" export-name="los-profile" :label="t('planning.profile.title')" />
      </figure>

      <div class="lp__side">
        <template v-if="p">
          <p class="lp__verdict" :class="`lp__verdict--${verdict}`" data-testid="los-profile-verdict">
            <component :is="verdictIcon" :size="16" aria-hidden="true" />
            <span>{{ t(`planning.profile.${verdict}`) }}</span>
          </p>
          <p class="lp__facts">
            {{ t('planning.profile.antenna') }} <Qty :value="f1(p.tx[2])" unit="m" /> · {{ t('planning.profile.receiver') }} <Qty :value="f1(p.rx_height_m)" unit="m" />
          </p>
          <p v-if="p.point_inside" class="at-note at-note--warn">{{ t('planning.profile.inside', { id: p.point_inside }) }}</p>
          <p v-if="ownRoofBlocks" class="at-callout at-callout--warn" data-testid="los-profile-own-roof">{{ t('planning.profile.ownRoofShadow') }}</p>

          <h4 class="lp__h">{{ t('planning.profile.obstructions') }}</h4>
          <p v-if="!crossed.length" class="at-note">{{ t('planning.profile.none') }}</p>
          <div v-else class="lp__scroll">
            <table class="at-table at-table--compact" data-testid="los-profile-obstructions" :data-blocking="blocking">
              <caption class="tw:sr-only">{{ t('planning.profile.obstructions') }}</caption>
              <thead>
                <tr>
                  <th scope="col">{{ t('planning.profile.building') }}</th>
                  <th scope="col" class="num">{{ t('planning.profile.from') }} <span class="lp__unit">m</span></th>
                  <th scope="col" class="num">{{ t('planning.profile.to') }} <span class="lp__unit">m</span></th>
                  <th scope="col" class="num">{{ t('planning.profile.height') }} <span class="lp__unit">m</span></th>
                  <th scope="col">{{ t('planning.profile.category') }}</th>
                  <th scope="col">{{ t('planning.profile.blocks') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(o, i) in crossed" :key="i" :class="{ 'lp__row--block': o.blocks === true }">
                  <td>
                    <bdi dir="ltr" class="lp__id">{{ o.building_id }}</bdi>
                    <span v-if="o.station_roof === true" class="lp__quiet"> ({{ t('planning.profile.ownRoof') }})</span>
                  </td>
                  <td class="num">{{ f1(o.start_m, 0) ?? '—' }}</td>
                  <td class="num">{{ f1(o.end_m, 0) ?? '—' }}</td>
                  <td class="num">{{ f1(o.height_m) ?? '—' }}</td>
                  <td><bdi dir="ltr">{{ o.height_category }}</bdi></td>
                  <td>{{ o.blocks === true ? t('planning.profile.yes') : t('planning.profile.no') }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <template v-if="worst">
            <h4 class="lp__h">{{ t('planning.profile.worst') }}</h4>
            <dl class="at-rows lp__rows" data-testid="los-profile-worst">
              <div><dt>{{ t('planning.profile.at') }}</dt><dd><Qty :value="f1(worst.d_m, 0)" unit="m" /></dd></div>
              <div><dt>{{ t('planning.profile.clearance') }}</dt><dd><Qty :value="f1(worst.clearance_m)" unit="m" /></dd></div>
              <div><dt>{{ t('planning.profile.ratio') }}</dt><dd class="num">{{ f1(worst.fresnel_ratio, 2) ?? '—' }}</dd></div>
              <div><dt>{{ t('planning.profile.nu') }}</dt><dd class="num">{{ f1(worst.nu, 2) ?? '—' }}</dd></div>
              <div><dt>{{ t('planning.profile.loss') }}</dt><dd><Qty :value="f1(worst.knife_edge_loss_db_indicative)" unit="dB" /></dd></div>
            </dl>
          </template>
          <p class="at-note">{{ t('planning.profile.indicative') }}</p>
          <details class="lp__details">
            <summary>{{ t('planning.profile.assumptions') }}</summary>
            <ul class="lp__list">
              <li v-for="(a, i) in p.assumptions" :key="i"><bdi dir="ltr">{{ a }}</bdi></li>
            </ul>
          </details>
        </template>
        <StateBlock v-else-if="!station || !point" kind="empty" :title="t('planning.profile.pick')" :text="t('planning.profile.keyboard')" compact plain />
      </div>
    </div>
  </section>
</template>

<style scoped>
/* the profile fills the container it is given; a narrow one (a Studio sheet) stacks the chart above the facts */
.lp {
  container-type: inline-size;
  display: flex;
  flex-direction: column;
  min-block-size: 0;
  font-size: 0.8125rem;
}
.lp__grid {
  display: grid;
  flex: 1;
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
  min-block-size: 0;
}
@container (max-width: 640px) {
  .lp__grid {
    grid-template-columns: minmax(0, 1fr);
    overflow: auto;
  }
  .lp__fig {
    border-inline-end: 0;
    border-block-end: 1px solid rgb(var(--v-theme-border));
  }
  .lp__side {
    overflow: visible;
  }
}
.lp__fig {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-block-size: 180px;
  min-inline-size: 0;
  margin: 0;
  padding: 10px 12px 8px;
  border-inline-end: 1px solid rgb(var(--v-theme-border));
}
.lp__cap {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
}
.lp__title {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.lp__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.lp__chart {
  flex: 1;
  min-block-size: 150px;
}
.lp__side {
  display: grid;
  align-content: start;
  gap: 8px;
  min-block-size: 0;
  min-inline-size: 0;
  padding: 12px 14px 16px;
  overflow: auto;
}
.lp__verdict {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  font-weight: 600;
  line-height: 1.4;
}
.lp__verdict > svg {
  flex: none;
}
.lp__verdict--clear {
  color: rgb(var(--v-theme-success));
  background: rgba(var(--v-theme-success), 0.08);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-success), 0.35);
}
.lp__verdict--fresnel {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-warning), 0.08);
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-warning));
}
.lp__verdict--fresnel > svg {
  color: rgb(var(--v-theme-warning));
}
.lp__verdict--blocked {
  color: rgb(var(--v-theme-error));
  background: rgba(var(--v-theme-error), 0.07);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-error), 0.35);
}
.lp__facts {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.lp__h {
  margin-block-start: 4px;
  font-size: 0.8125rem;
  font-weight: 600;
}
.lp__scroll {
  overflow-x: auto;
}
.lp__unit {
  font-weight: 500;
}
.lp__id {
  font-weight: 500;
}
.lp__row--block td {
  color: rgb(var(--v-theme-error));
}
.lp__rows > div {
  grid-template-columns: minmax(100px, 50%) minmax(0, 1fr);
}
.lp__details summary {
  cursor: pointer;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.lp__list {
  display: grid;
  gap: 2px;
  margin-block-start: 4px;
  padding-inline-start: 18px;
  list-style: disc;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
</style>
