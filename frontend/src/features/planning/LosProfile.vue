<script setup lang="ts">
/**
 * Elevation and line-of-sight profile between a station's antenna and a point (A11; bns.geospatial.profile through
 * POST /planning/profile): the ground and the buildings the straight line crosses, with their current heights and
 * height classes, the line itself, the first Fresnel zone and its 60 % boundary, and the worst point with its
 * knife-edge parameter. Geometry only: the received power comes from the ray tracer. Reusable: the planning drawer
 * mounts it with a plan's site and a clicked point, the Studio with a design station.
 *
 *   <LosProfile area="…" variant="…" :station="{ station_id, x, y, antenna_height_m } | { lon, lat, antenna_height_m }"
 *               :point="{ lon, lat } | { x, y }" :frequency-hz="3.5e9" />
 */
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { losProfile } from '@/api/generated/analysis/analysis'
import type { ProfilePoint, ProfileStation } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import Qty from '@/components/Qty.vue'
import { blockers, profileSamples, profileSeries, profileVerdict } from '@/features/planning/profile'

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
  return e ? (e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)) : null
})
const verdict = computed(() => (p.value ? profileVerdict(p.value) : null))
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
    grid: { left: 46, right: 18, top: 44, bottom: 36 },
    legend: { top: 0, type: 'scroll' },
    xAxis: { type: 'value', name: t('planning.profile.xAxis'), nameLocation: 'middle', nameGap: 22, min: 0 },
    yAxis: { type: 'value', name: t('planning.profile.yAxis'), nameGap: 8, min: 0 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? `${v.toFixed(1)} m` : String(v)) },
    series: s
      ? [
          { type: 'line' as const, name: t('planning.profile.surface'), data: s.surface, showSymbol: false, lineStyle: { width: 1, color: c['ink-2'] }, itemStyle: { color: c['ink-2'] }, areaStyle: { color: c['ink-3'], opacity: 0.35 } },
          { type: 'line' as const, name: t('planning.profile.line'), data: s.line, showSymbol: false, lineStyle: { width: 2, color: c.primary }, itemStyle: { color: c.primary } },
          { type: 'line' as const, name: t('planning.profile.fresnelZone'), data: s.upper, showSymbol: false, lineStyle: faint, itemStyle: { color: c['ink-3'] } },
          { type: 'line' as const, name: t('planning.profile.fresnelZone'), data: s.lower, showSymbol: false, lineStyle: faint, itemStyle: { color: c['ink-3'] } },
          { type: 'line' as const, name: t('planning.profile.clear60'), data: s.clear60, showSymbol: false, lineStyle: { width: 1, type: 'dotted' as const, color: c.warning }, itemStyle: { color: c.warning } },
        ]
      : [],
  }
})
</script>

<template>
  <section class="tw:grid tw:min-h-0 tw:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)] tw:text-xs" data-testid="los-profile" :data-verdict="verdict ?? 'none'" :aria-label="t('planning.profile.title')">
    <figure class="tw:m-0 tw:flex tw:min-h-[180px] tw:min-w-0 tw:flex-col tw:border-e tw:border-line tw:p-2">
      <figcaption class="tw:flex tw:items-baseline tw:gap-2 tw:px-1 tw:text-2xs">
        <span class="tw:font-semibold tw:text-ink-2">{{ t('planning.profile.title') }}</span>
        <span v-if="p" class="tw:text-ink-3"><Qty :value="f1(p.distance_m, 0)" unit="m" /> · <Qty :value="f1(p.frequency_hz / 1e9, 1)" unit="GHz" /></span>
      </figcaption>
      <p v-if="!station" class="tw:p-3 tw:text-ink-3" data-testid="los-profile-empty">{{ t('planning.profile.noStation') }}</p>
      <p v-else-if="!point" class="tw:p-3 tw:text-ink-3" data-testid="los-profile-empty">{{ t('planning.profile.noPoint') }}</p>
      <p v-else-if="error" class="tw:p-3 tw:text-bad" role="alert" data-testid="los-profile-error">{{ t('planning.profile.failed', { message: error }) }}</p>
      <p v-else-if="!p" class="tw:p-3 tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <Chart v-else :option="option" class="tw:min-h-0 tw:flex-1" export-name="los-profile" />
    </figure>

    <div class="tw:grid tw:min-h-0 tw:content-start tw:gap-1.5 tw:overflow-auto tw:p-3">
      <template v-if="p">
        <p
          class="tw:rounded-control tw:px-2 tw:py-1 tw:font-medium"
          :class="verdict === 'clear' ? 'tw:bg-ok/10 tw:text-ok' : verdict === 'fresnel' ? 'tw:bg-warn/10 tw:text-ink' : 'tw:bg-bad/10 tw:text-bad'"
          data-testid="los-profile-verdict"
        >
          {{ t(`planning.profile.${verdict}`) }}
        </p>
        <p class="tw:text-2xs tw:text-ink-3">
          {{ t('planning.profile.antenna') }} <Qty :value="f1(p.tx[2])" unit="m" /> · {{ t('planning.profile.receiver') }} <Qty :value="f1(p.rx_height_m)" unit="m" />
        </p>
        <p v-if="p.point_inside" class="tw:text-2xs tw:text-warn">{{ t('planning.profile.inside', { id: p.point_inside }) }}</p>
        <p v-if="ownRoofBlocks" class="tw:text-2xs tw:text-warn" data-testid="los-profile-own-roof">{{ t('planning.profile.ownRoofShadow') }}</p>

        <h4 class="tw:mt-1 tw:font-semibold tw:text-ink-2">{{ t('planning.profile.obstructions') }}</h4>
        <p v-if="!crossed.length" class="tw:text-ink-3">{{ t('planning.profile.none') }}</p>
        <table v-else class="tbl tw:w-full" data-testid="los-profile-obstructions" :data-blocking="blocking">
          <thead class="tw:text-ink-3">
            <tr>
              <th class="tw:text-start tw:font-medium">{{ t('planning.profile.building') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.profile.from') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.profile.to') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.profile.height') }}</th>
              <th class="tw:text-start tw:font-medium">{{ t('planning.profile.category') }}</th>
              <th class="tw:text-start tw:font-medium">{{ t('planning.profile.blocks') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(o, i) in crossed" :key="i" :class="{ 'tw:text-bad': o.blocks === true }">
              <td>
                <bdi dir="ltr" class="mono tw:text-2xs!">{{ o.building_id }}</bdi>
                <span v-if="o.station_roof === true" class="tw:ms-1 tw:text-2xs tw:text-ink-3">({{ t('planning.profile.ownRoof') }})</span>
              </td>
              <td class="tw:text-end"><Qty :value="f1(o.start_m, 0)" unit="m" /></td>
              <td class="tw:text-end"><Qty :value="f1(o.end_m, 0)" unit="m" /></td>
              <td class="tw:text-end"><Qty :value="f1(o.height_m)" unit="m" /></td>
              <td><bdi dir="ltr">{{ o.height_category }}</bdi></td>
              <td>{{ o.blocks === true ? t('planning.profile.yes') : t('planning.profile.no') }}</td>
            </tr>
          </tbody>
        </table>

        <template v-if="worst">
          <h4 class="tw:mt-1 tw:font-semibold tw:text-ink-2">{{ t('planning.profile.worst') }}</h4>
          <dl class="tw:grid tw:grid-cols-[auto_1fr] tw:gap-x-3 tw:gap-y-0.5" data-testid="los-profile-worst">
            <dt class="tw:text-ink-3">{{ t('planning.profile.at') }}</dt><dd><Qty :value="f1(worst.d_m, 0)" unit="m" /></dd>
            <dt class="tw:text-ink-3">{{ t('planning.profile.clearance') }}</dt><dd><Qty :value="f1(worst.clearance_m)" unit="m" /></dd>
            <dt class="tw:text-ink-3">{{ t('planning.profile.ratio') }}</dt><dd><span class="num">{{ f1(worst.fresnel_ratio, 2) }}</span></dd>
            <dt class="tw:text-ink-3">{{ t('planning.profile.nu') }}</dt><dd><span class="num">{{ f1(worst.nu, 2) }}</span></dd>
            <dt class="tw:text-ink-3">{{ t('planning.profile.loss') }}</dt><dd><Qty :value="f1(worst.knife_edge_loss_db_indicative)" unit="dB" /></dd>
          </dl>
        </template>
        <p class="tw:text-2xs tw:text-ink-3">{{ t('planning.profile.indicative') }}</p>
        <details class="tw:text-2xs tw:text-ink-3">
          <summary class="tw:cursor-pointer">{{ t('planning.profile.assumptions') }}</summary>
          <ul class="tw:mt-1 tw:ps-4">
            <li v-for="(a, i) in p.assumptions" :key="i"><bdi dir="ltr">{{ a }}</bdi></li>
          </ul>
        </details>
      </template>
      <p v-else-if="!station || !point" class="tw:text-ink-3">{{ t('planning.profile.pick') }}</p>
    </div>
  </section>
</template>

<style scoped>
.tbl td,
.tbl th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  padding: 1px 4px;
  white-space: nowrap;
}
</style>
