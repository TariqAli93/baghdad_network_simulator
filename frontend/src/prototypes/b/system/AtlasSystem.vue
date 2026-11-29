<script setup lang="ts">
/**
 * Direction B — "Atlas": the design-system overview (/prototype/b/system). Every token of both themes with the
 * measured contrast of each text colour on each surface, the type scale in Arabic and English, spacing, radii and the
 * two elevation levels, every component in each interaction state, the classification badges by exact code, the
 * legends with the backend's ramps and colours, and the chart theme on a real CDF of a saved run. Contrast ratios are
 * computed here from the token values (WCAG 2 formula); the scientific numbers shown are the API's.
 */
import { useQueries } from '@tanstack/vue-query'
import { ArrowLeft, Play, Save, TowerControl } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetPresentation } from '@/api/generated/catalog/catalog'
import type { Distribution } from '@/api/generated/model'
import { useGetRun, useListRuns } from '@/api/generated/runs/runs'
import { api } from '@/api/http'
import type { ChartOption } from '@/components/Chart.vue'
import { db, ghz, mbps, pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

import AtlasChart from '../ui/AtlasChart.vue'
import ClassBadge from '../ui/ClassBadge.vue'
import EngField from '../ui/EngField.vue'
import KeyFigure from '../ui/KeyFigure.vue'
import Segmented from '../ui/Segmented.vue'
import StateBlock from '../ui/StateBlock.vue'
import Toggle from '../ui/Toggle.vue'
import { atlasElevation, atlasFonts, atlasPalettes, atlasRadius, atlasSpace, atlasType, contrast, over, type AtlasPalette } from '../tokens'

const { t } = useI18n()
const ui = useUiStore()
const presentation = useGetPresentation({ query: { staleTime: Infinity } })
const runs = useListRuns({ query: { staleTime: 60_000 } })
/** the demonstration's newest saved run (a real record: its summary and its CDF) */
const demoRun = computed(() => (runs.data.value ?? []).find((r) => r.experiment_id === 'demo-research-baseline-network' && !r.invalid)?.run_id ?? '')
const run = useGetRun(demoRun, { query: { enabled: computed(() => !!demoRun.value), staleTime: Infinity } })
const runCarriers = computed(() => (run.data.value?.carriers ?? []).filter((c) => c.network))
const cdf = useQueries({
  queries: computed(() =>
    runCarriers.value.map((c) => ({
      queryKey: ['distribution', `/api/v1/runs/${encodeURIComponent(demoRun.value)}/distributions/${encodeURIComponent(c.id)}`, 'sinr_db'],
      staleTime: Infinity,
      retry: false,
      queryFn: ({ signal }: { signal: AbortSignal }) => api.get<Distribution>(`/api/v1/runs/${encodeURIComponent(demoRun.value)}/distributions/${encodeURIComponent(c.id)}/sinr_db`, undefined, signal),
    })),
  ),
})
const colors = computed(() => (presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const cdfOption = computed<ChartOption>(() => ({
  grid: { left: 46, right: 18, top: 34, bottom: 30 },
  xAxis: { type: 'value', name: 'dB', nameLocation: 'end', nameGap: 6, scale: true },
  yAxis: { type: 'value', min: 0, max: 1, name: 'F', splitNumber: 4 },
  tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? v.toFixed(3) : String(v)) },
  series: cdf.value.flatMap((r, i) => {
    const c = runCarriers.value[i]
    if (!r.data || !c) return []
    const col = colors.value[c.preset ?? c.id] ?? '#888'
    return [{ type: 'line' as const, name: `${ghz(c.frequency_hz)} GHz`, showSymbol: false, step: 'end' as const, lineStyle: { width: 2, color: col }, itemStyle: { color: col }, data: r.data.x.map((x, k) => [x, r.data!.f[k]!]) }]
  }),
}))
const first = computed(() => runCarriers.value[0] ?? null)

// ------------------------------------------------------------------ tokens and their measured contrast
const TEXT: (keyof AtlasPalette)[] = ['ink', 'ink-2', 'ink-3', 'success', 'warning', 'error', 'info', 'stale', 'class-preliminary', 'class-custom', 'class-sensitivity', 'class-baseline', 'class-validated']
const SURFACES: (keyof AtlasPalette)[] = ['surface', 'surface-bright', 'surface-variant', 'surface-sunken', 'selected-bg', 'map-background']
const OTHER: (keyof AtlasPalette)[] = ['background', 'border', 'border-strong', 'field-border', 'primary', 'on-primary', 'focus', 'map-building', 'map-building-line', 'map-building-plate', 'map-building-plate-line', 'map-halo', 'map-area']
function rows(theme: 'light' | 'dark') {
  const p = atlasPalettes[theme]
  return TEXT.map((k) => ({ name: k, hex: p[k], ratios: SURFACES.map((s) => ({ s, r: contrast(p[k], p[s]) })) }))
}
const light = computed(() => rows('light'))
const dark = computed(() => rows('dark'))
/** non-text pairs that carry meaning (WCAG 1.4.11: 3:1) */
function nonText(theme: 'light' | 'dark') {
  const p = atlasPalettes[theme]
  return [
    { pair: 'field-border / surface-sunken', r: contrast(p['field-border'], p['surface-sunken']) },
    { pair: 'field-border / surface', r: contrast(p['field-border'], p.surface) },
    { pair: 'focus / surface', r: contrast(p.focus, p.surface) },
    { pair: 'primary / surface (filled button)', r: contrast(p.primary, p.surface) },
    { pair: 'on-primary / primary (button text)', r: contrast(p['on-primary'], p.primary) },
    { pair: 'ink / map-halo (station label)', r: contrast(p.ink, p['map-halo']) },
  ]
}
/** a classification badge's text on its own tint over the sheet (the rendered pair) */
function badgeRatio(theme: 'light' | 'dark', key: keyof AtlasPalette): number {
  const p = atlasPalettes[theme]
  return contrast(p[key], over(p[key], p.surface, 0.1))
}
const BADGES = ['Validated Research Results', 'Research Baseline · Validation Pending', 'Sensitivity Analysis', 'Custom Experiment', 'Simulation Results', 'Preliminary Simulation', 'not recorded']
const BADGE_TOKEN: Record<string, keyof AtlasPalette> = {
  'Validated Research Results': 'class-validated',
  'Research Baseline · Validation Pending': 'class-baseline',
  'Sensitivity Analysis': 'class-sensitivity',
  'Custom Experiment': 'class-custom',
  'Simulation Results': 'class-preliminary',
  'Preliminary Simulation': 'class-preliminary',
  'not recorded': 'class-preliminary',
}
const ratio = (r: number) => r.toFixed(2)

// ------------------------------------------------------------------ specimens
const typeRoles = Object.entries(atlasType) as [keyof typeof atlasType, { size: number; line: number; weight: number }][]
/** a mixed run the right way (issue 14): Arabic words, each quantity its own left-to-right run */
const arParts: { text?: string; qty?: string }[] = [{ text: 'تغطية الشبكة عند ' }, { qty: '3.5 GHz' }, { text: ' بلغت ' }, { qty: '94.2 %' }, { text: ' في منطقة الدراسة' }]
const enSample = 'Network coverage at 3.5 GHz reached 94.2 % in the study area'
const seg = ref<'a' | 'b' | 'c'>('a')
const on = ref(true)
const off = ref(false)
const lut = computed(() => presentation.data.value?.colormaps.sequential ?? [])
const div = computed(() => presentation.data.value?.colormaps.diverging ?? [])
const gradient = (l: string[]) => (l.length ? `linear-gradient(to right, ${Array.from({ length: 9 }, (_, i) => `${l[Math.round(((l.length - 1) * i) / 8)]} ${(i / 8) * 100}%`).join(', ')})` : 'none')
const markStates = [
  { cls: '', label: 'on air' },
  { cls: 'b-stn--selected', label: 'selected' },
  { cls: 'b-stn--off', label: 'switched off' },
  { cls: 'b-stn--hypo', label: 'hypothetical' },
  { cls: 'b-stn--nolabel', label: 'label hidden (collision)' },
]
</script>

<template>
  <div class="bsys" data-testid="b-system">
    <header class="bsys__top">
      <RouterLink to="/prototype/b" class="b-btn b-btn--secondary"><ArrowLeft :size="15" class="bsys__back" />{{ t('protoB.sys.back') }}</RouterLink>
      <div>
        <h1 class="bsys__title">{{ t('protoB.sys.title') }}</h1>
        <p class="bsys__lead">{{ t('protoB.sys.lead') }}</p>
      </div>
      <span class="tw:flex-1" />
      <Segmented :model-value="ui.lang" :options="[{ value: 'ar', label: 'العربية' }, { value: 'en', label: 'English' }]" :label="t('settings.language')" @update:model-value="(v) => (ui.lang = v as 'ar' | 'en')" />
      <Segmented :model-value="ui.theme" :options="[{ value: 'light', label: t('settings.themeLight') }, { value: 'dark', label: t('settings.themeDark') }]" :label="t('settings.theme')" @update:model-value="(v) => (ui.themePreference = v as 'light' | 'dark')" />
    </header>

    <main class="bsys__grid">
      <!-- colour -->
      <section class="bsys__card bsys__wide">
        <h2 class="bsys__h">{{ t('protoB.sys.colour') }}</h2>
        <p class="bsys__p">{{ t('protoB.sys.colourNote') }}</p>
        <div class="bsys__themes">
          <div v-for="(theme, ti) in (['light', 'dark'] as const)" :key="theme" class="bsys__theme" :style="{ background: atlasPalettes[theme].surface, color: atlasPalettes[theme].ink }">
            <h3 class="bsys__h3">{{ theme === 'light' ? t('settings.themeLight') : t('settings.themeDark') }}</h3>
            <table class="bsys__tokens" dir="ltr">
              <thead>
                <tr>
                  <th>token</th>
                  <th v-for="s in SURFACES" :key="s" class="num">
                    <span class="bsys__surf" :style="{ background: atlasPalettes[theme][s], boxShadow: `inset 0 0 0 1px ${atlasPalettes[theme]['border-strong']}` }" />{{ s.replace('surface-', '').replace('map-background', 'map') }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in (ti === 0 ? light : dark)" :key="r.name">
                  <td><span class="bsys__sw" :style="{ background: r.hex }" />{{ r.name }} <span class="bsys__hex">{{ r.hex }}</span></td>
                  <td v-for="x in r.ratios" :key="x.s" class="num" :style="{ background: atlasPalettes[theme][x.s], color: r.hex }" :class="{ fail: x.r < 4.5 }">{{ ratio(x.r) }}</td>
                </tr>
              </tbody>
            </table>
            <div class="bsys__chips" dir="ltr">
              <span v-for="k in OTHER" :key="k" class="bsys__chip"><span class="bsys__sw" :style="{ background: atlasPalettes[theme][k], boxShadow: `0 0 0 1px ${atlasPalettes[theme]['border-strong']}` }" />{{ k }} <span class="bsys__hex">{{ atlasPalettes[theme][k] }}</span></span>
            </div>
            <ul class="bsys__nt" dir="ltr">
              <li v-for="n in nonText(theme)" :key="n.pair" :class="{ fail: n.r < 3 }">{{ n.pair }}: <strong>{{ ratio(n.r) }}</strong></li>
            </ul>
          </div>
        </div>
      </section>

      <!-- science colours -->
      <section class="bsys__card bsys__wide">
        <h2 class="bsys__h">{{ t('protoB.sys.science') }}</h2>
        <p class="bsys__p">{{ t('protoB.sys.scienceNote') }}</p>
        <div class="bsys__science" dir="ltr">
          <div v-for="(c, id) in colors" :key="id" class="bsys__chip"><span class="bsys__sw bsys__sw--lg" :style="{ background: c }" />{{ id }} <span class="bsys__hex">{{ c }}</span></div>
        </div>
        <div class="bsys__ramps" dir="ltr">
          <div><span class="bsys__label">sequential</span><div class="bsys__ramp" :style="{ background: gradient(lut) }" /></div>
          <div><span class="bsys__label">diverging</span><div class="bsys__ramp" :style="{ background: gradient(div) }" /></div>
          <div class="bsys__plates">
            <span v-for="theme in (['light', 'dark'] as const)" :key="theme" class="bsys__plate" :style="{ background: atlasPalettes[theme]['map-background'] }">
              <span class="bsys__plate-b" :style="{ background: atlasPalettes[theme]['map-building-plate'], boxShadow: `inset 0 0 0 1px ${atlasPalettes[theme]['map-building-plate-line']}` }" />
              <span v-for="i in [0, 64, 128, 192, 255]" :key="i" class="bsys__plate-c" :style="{ background: lut[i] }" />
              <span class="bsys__plate-c" :style="{ background: presentation.data.value?.colormaps.sequential_bad }" />
              <span class="bsys__label" :style="{ color: atlasPalettes[theme].ink }">{{ theme }}: plate · ramp 0/64/128/192/255 · no path</span>
            </span>
          </div>
        </div>
      </section>

      <!-- type -->
      <section class="bsys__card bsys__wide">
        <h2 class="bsys__h">{{ t('protoB.sys.type') }}</h2>
        <p class="bsys__p">{{ t('protoB.sys.typeNote', { text: atlasFonts.text }) }}</p>
        <div class="bsys__type">
          <div v-for="[role, v] in typeRoles" :key="role" class="bsys__typerow">
            <span class="bsys__label" dir="ltr">{{ role }} · {{ v.size }}/{{ v.line }} · {{ v.weight }}</span>
            <p lang="ar" dir="rtl" :style="{ fontSize: `${v.size}px`, lineHeight: Math.max(v.line, 1.5), fontWeight: v.weight, fontFamily: role.startsWith('figure') || role === 'heading' ? 'var(--b-font-display)' : 'var(--b-font-text)' }"><bdi v-if="role.startsWith('figure')" dir="ltr">94.2 %</bdi><template v-for="(part, k) in arParts" v-else :key="k"><bdi v-if="part.qty" dir="ltr">{{ part.qty }}</bdi><template v-else>{{ part.text }}</template></template></p>
            <p lang="en" dir="ltr" :style="{ fontSize: `${v.size}px`, lineHeight: v.line, fontWeight: v.weight, fontFamily: role.startsWith('figure') || role === 'heading' ? 'var(--b-font-display)' : 'var(--b-font-text)' }">{{ role.startsWith('figure') ? '−1.7 dB' : enSample }}</p>
          </div>
        </div>
      </section>

      <!-- space, radius, elevation -->
      <section class="bsys__card">
        <h2 class="bsys__h">{{ t('protoB.sys.space') }}</h2>
        <div class="bsys__space" dir="ltr">
          <span v-for="s in atlasSpace" :key="s" class="bsys__step"><span class="bsys__bar" :style="{ inlineSize: `${s * 2}px` }" />{{ s }}</span>
        </div>
        <div class="bsys__radii" dir="ltr">
          <span v-for="(r, k) in atlasRadius" :key="k" class="bsys__radius" :style="{ borderRadius: `${Math.min(r, 28)}px` }">{{ k }} {{ r === 999 ? 'pill' : `${r}px` }}</span>
        </div>
        <div class="bsys__elev">
          <div v-for="lvl in [1, 2] as const" :key="lvl" class="bsys__lvl" :style="{ boxShadow: atlasElevation[ui.theme][lvl], background: lvl === 1 ? 'rgb(var(--v-theme-surface))' : 'rgb(var(--v-theme-surface-bright))' }">
            {{ t(`protoB.sys.level${lvl}`) }}
          </div>
        </div>
      </section>

      <!-- controls and states -->
      <section class="bsys__card">
        <h2 class="bsys__h">{{ t('protoB.sys.controls') }}</h2>
        <div class="bsys__states">
          <span class="bsys__label">{{ t('protoB.sys.statesRow') }}</span>
          <div class="bsys__row">
            <button type="button" class="b-btn b-btn--primary"><Play :size="15" />{{ t('studio.run.button') }}</button>
            <button type="button" class="b-btn b-btn--primary is-hover"><Play :size="15" />hover</button>
            <button type="button" class="b-btn b-btn--primary is-focus"><Play :size="15" />focus</button>
            <button type="button" class="b-btn b-btn--primary is-active"><Play :size="15" />active</button>
            <button type="button" class="b-btn b-btn--primary" disabled :title="t('studio.run.blocked')"><Play :size="15" />{{ t('studio.run.button') }}</button>
          </div>
          <p class="b-note">{{ t('protoB.sys.disabledReason') }}: {{ t('studio.run.blocked') }}</p>
          <div class="bsys__row">
            <button type="button" class="b-btn b-btn--secondary"><TowerControl :size="15" />{{ t('studio.tools.add') }}</button>
            <button type="button" class="b-btn b-btn--secondary is-hover">hover</button>
            <button type="button" class="b-btn b-btn--quiet">{{ t('common.cancel') }}</button>
            <button type="button" class="b-btn b-btn--danger">{{ t('studio.station.remove') }}</button>
            <button type="button" class="b-btn b-btn--secondary" disabled><span class="b-spin bsys__spin" />{{ t('common.loading') }}</button>
          </div>
          <div class="bsys__row">
            <button type="button" class="b-tool">{{ t('studio.tools.select') }}</button>
            <button type="button" class="b-tool" aria-pressed="true">{{ t('studio.tools.add') }}</button>
            <button type="button" class="b-tool b-tool--preview" aria-pressed="true">{{ t('protoB.toolbar.preview') }}</button>
            <button type="button" class="b-icon" :aria-label="t('studio.lifecycle.save')"><Save :size="16" /></button>
          </div>
          <Segmented v-model="seg" :options="[{ value: 'a', label: t('studio.result.design') }, { value: 'b', label: t('studio.result.run') }, { value: 'c', label: t('protoB.sys.disabledOption'), disabled: true, title: t('studio.results.noRun') }]" :label="t('protoB.sys.segmented')" />
          <div class="bsys__row">
            <Toggle v-model="on" :label="t('studio.station.enabled')" show-label />
            <Toggle v-model="off" :label="t('studio.display.sectors')" show-label />
            <Toggle :model-value="false" :label="t('protoB.sys.disabledOption')" show-label disabled />
          </div>
          <div class="b-grid2">
            <EngField :model-value="46" :label="t('studio.station.power')" unit="dBm" />
            <EngField :model-value="0" :label="t('studio.station.bearing')" unit="°" class="is-focus-field" />
            <EngField :model-value="140" :label="t('studio.station.downtilt')" unit="°" :error="t('protoB.sys.rangeError')" />
            <EngField :model-value="3" :label="t('studio.station.sectors')" disabled :disabled-reason="t('protoB.card.isoReason')" />
            <EngField :model-value="null" mixed :label="t('studio.station.power')" unit="dBm" :hint="t('studio.bulk.note')" />
          </div>
        </div>
      </section>

      <!-- map marks -->
      <section class="bsys__card">
        <h2 class="bsys__h">{{ t('protoB.sys.marks') }}</h2>
        <p class="bsys__p">{{ t('protoB.sys.marksNote') }}</p>
        <div class="bsys__marks" dir="ltr">
          <div v-for="(m, i) in markStates" :key="m.label" class="bsys__mark" :style="{ background: 'rgb(var(--v-theme-map-background))' }">
            <span class="b-stn b-stn--e" :class="m.cls" :style="{ '--stn': ['#2a6f97', '#c0504d', '#5b8c3a', '#8064a2', '#d08c2b'][i], position: 'relative' }"><span class="b-stn__dot" /><span class="b-stn__label">S{{ i + 1 }}</span></span>
            <span class="bsys__label">{{ m.label }}</span>
          </div>
          <div class="bsys__mark" :style="{ background: 'rgb(var(--v-theme-map-background))' }" :data-theme="ui.theme">
            <span class="b-handle" style="position: relative"><span class="b-handle__knob" /><span class="b-handle__angle">132°</span></span>
            <span class="bsys__label">bearing handle</span>
          </div>
        </div>
      </section>

      <!-- classification -->
      <section class="bsys__card">
        <h2 class="bsys__h">{{ t('protoB.sys.badges') }}</h2>
        <p class="bsys__p">{{ t('protoB.sys.badgesNote') }}</p>
        <ul class="bsys__badges">
          <li v-for="b in BADGES" :key="b">
            <ClassBadge :result="b === 'not recorded' ? 'Configuration not recorded' : b" :label="b" />
            <span class="bsys__code" dir="ltr">{{ b }}</span>
            <span class="bsys__code" dir="ltr">{{ ratio(badgeRatio('light', BADGE_TOKEN[b]!)) }} / {{ ratio(badgeRatio('dark', BADGE_TOKEN[b]!)) }}</span>
          </li>
        </ul>
      </section>

      <!-- states -->
      <section class="bsys__card">
        <h2 class="bsys__h">{{ t('protoB.sys.statesTitle') }}</h2>
        <div class="bsys__blocks">
          <StateBlock kind="loading" :title="t('protoB.map.loading')" compact />
          <StateBlock kind="empty" :title="t('protoB.stations.none')" :text="t('protoB.stations.noneText')" compact />
          <StateBlock kind="error" :title="t('protoB.empty.failed')" :text="t('common.offline')" compact><button type="button" class="b-btn b-btn--secondary b-btn--sm">{{ t('common.retry') }}</button></StateBlock>
          <StateBlock kind="stale" :title="t('protoB.status.stale')" :text="t('studio.result.staleNote')" compact />
          <StateBlock kind="blocked" :title="t('studio.result.invalid')" compact />
        </div>
        <div class="bsys__chiprow">
          <span class="bsys__statechip"><span class="bsys__dot" style="background: rgb(var(--v-theme-success))" /><strong>{{ t('studio.result.current') }}</strong> {{ t('studio.result.cache') }}</span>
          <span class="bsys__statechip bsys__statechip--stale"><span class="bsys__dot" style="background: rgb(var(--v-theme-stale))" /><strong>{{ t('protoB.status.stale') }}</strong></span>
          <span class="bsys__statechip bsys__statechip--approx"><span class="bsys__hatch" /><strong>{{ t('preview.badge') }}</strong> {{ t('protoB.status.notRayTraced') }}</span>
        </div>
      </section>

      <!-- results: key figures, legend, chart theme -->
      <section class="bsys__card bsys__wide">
        <h2 class="bsys__h">{{ t('protoB.sys.results') }}</h2>
        <p class="bsys__p">{{ t('protoB.sys.resultsNote') }} <bdi dir="ltr" class="bsys__code">{{ demoRun || '—' }}</bdi></p>
        <div v-if="first?.network" class="bsys__figures">
          <KeyFigure :label="t('studio.results.coverage')" :value="pct(first.network.coverage_fraction)" unit="%" :note="`${ghz(first.frequency_hz)} GHz`" />
          <KeyFigure :label="t('studio.results.sinrP5')" :value="db(first.network.sinr_db_p5)" unit="dB" />
          <KeyFigure :label="t('studio.results.sinrMedian')" :value="db(first.network.sinr_db_median)" unit="dB" />
          <KeyFigure :label="t('studio.results.rateP5')" :value="mbps(first.network.rate_p5_bps)" unit="Mbit/s" />
          <KeyFigure :label="t('studio.results.rateMedian')" :value="mbps(first.network.rate_median_bps)" unit="Mbit/s" dim />
          <ClassBadge v-if="run.data.value?.classification" :result="run.data.value.classification.result" :label="run.data.value.classification.label" />
        </div>
        <StateBlock v-else-if="run.isPending.value" kind="loading" :title="t('common.loading')" compact />
        <div class="bsys__resrow">
          <div class="bsys__legend">
            <div class="bsys__lghead"><strong>SINR</strong> <span dir="ltr" class="bsys__unit">dB</span></div>
            <div dir="ltr"><div class="bsys__lgbar" :style="{ background: gradient(lut) }" /><div class="bsys__ticks"><span>−10</span><span>2.5</span><span>15</span><span>28</span><span>40</span></div></div>
            <div class="bsys__nodata"><span><span class="bsys__sq" :style="{ background: presentation.data.value?.colormaps.sequential_bad }" />{{ t('studio.results.legendNoPath') }}</span><span><span class="bsys__sq bsys__sq--clear" />{{ t('studio.results.legendIndoor') }}</span></div>
            <div class="bsys__lghead"><strong>{{ t('studio.layers.serving_station') }}</strong></div>
            <ul class="bsys__cats" dir="ltr"><li v-for="(c, i) in (presentation.data.value?.site_colors ?? []).slice(0, 4)" :key="c"><span class="bsys__sq" :style="{ background: c }" />S{{ i + 1 }}</li></ul>
          </div>
          <figure class="bsys__chart">
            <figcaption>{{ t('studio.results.cdfSinr') }}</figcaption>
            <AtlasChart :option="cdfOption" height="260px" export-name="atlas-cdf" :label="t('studio.results.cdfSinr')" />
          </figure>
        </div>
      </section>
    </main>
  </div>
</template>

<style scoped>
.bsys h1,
.bsys h2,
.bsys h3,
.bsys p,
.bsys figure {
  margin: 0;
}
.bsys {
  min-block-size: 100dvh;
  block-size: 100dvh;
  overflow: auto;
  background: rgb(var(--v-theme-background));
  color: rgb(var(--v-theme-ink));
  padding: 20px 24px 40px;
}
.bsys__top {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-block-end: 20px;
}
[dir='rtl'] .bsys__back {
  scale: -1 1;
}
.bsys__title {
  font-family: var(--b-font-display);
  font-size: 26px;
  font-weight: 600;
  letter-spacing: -0.01em;
}
.bsys__lead {
  font-size: 14px;
  color: rgb(var(--v-theme-ink-2));
}
.bsys__grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.bsys__card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 18px 20px;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
  min-inline-size: 0;
}
.bsys__wide {
  grid-column: 1 / -1;
}
.bsys__h {
  font-size: 17px;
  font-weight: 600;
}
.bsys__h3 {
  font-size: 14px;
  font-weight: 600;
  margin-block-end: 8px;
}
.bsys__p {
  font-size: 13px;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: pretty;
}
.bsys__label {
  font-size: 12px;
  color: rgb(var(--v-theme-ink-3));
}
.bsys__themes {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.bsys__theme {
  padding: 14px;
  border-radius: 10px;
  box-shadow: 0 0 0 1px rgb(var(--v-theme-border));
}
.bsys__tokens {
  inline-size: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.bsys__tokens th {
  padding: 4px 6px;
  font-weight: 600;
  text-align: start;
  white-space: nowrap;
  opacity: 0.8;
}
.bsys__tokens td {
  padding: 3px 6px;
  white-space: nowrap;
}
.bsys__tokens .num {
  text-align: end;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}
.bsys__tokens .fail {
  outline: 2px solid #d11;
}
.bsys__surf {
  display: inline-block;
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
  margin-inline-end: 4px;
  vertical-align: -1px;
}
.bsys__sw {
  display: inline-block;
  inline-size: 12px;
  block-size: 12px;
  border-radius: 3px;
  margin-inline-end: 6px;
  vertical-align: -2px;
}
.bsys__sw--lg {
  inline-size: 18px;
  block-size: 18px;
}
.bsys__hex {
  opacity: 0.7;
  font-variant-numeric: tabular-nums;
}
.bsys__chips,
.bsys__science {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin-block-start: 10px;
  font-size: 12px;
}
.bsys__nt {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin-block-start: 10px;
  font-size: 12px;
}
.bsys__nt .fail {
  color: #d11;
}
.bsys__ramps {
  display: grid;
  gap: 10px;
}
.bsys__ramp {
  block-size: 14px;
  border-radius: 3px;
  margin-block-start: 4px;
}
.bsys__plates {
  display: flex;
  gap: 12px;
}
.bsys__plate {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px;
  border-radius: 8px;
}
.bsys__plate-b {
  inline-size: 28px;
  block-size: 20px;
  border-radius: 2px;
}
.bsys__plate-c {
  inline-size: 20px;
  block-size: 20px;
}
.bsys__type {
  display: grid;
  gap: 10px;
}
.bsys__typerow {
  display: grid;
  grid-template-columns: 180px 1fr 1fr;
  align-items: baseline;
  gap: 16px;
  padding-block: 6px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.bsys__space {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 12px;
  color: rgb(var(--v-theme-ink-2));
}
.bsys__step {
  display: grid;
  gap: 4px;
}
.bsys__bar {
  display: block;
  block-size: 10px;
  background: rgb(var(--v-theme-ink-2));
  border-radius: 2px;
}
.bsys__radii {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.bsys__radius {
  display: grid;
  place-items: center;
  inline-size: 84px;
  block-size: 52px;
  font-size: 12px;
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.bsys__elev {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  padding: 16px;
  border-radius: 10px;
  background: rgb(var(--v-theme-map-background));
}
.bsys__lvl {
  display: grid;
  place-items: center;
  block-size: 72px;
  border-radius: 12px;
  font-size: 13px;
  text-align: center;
  padding: 8px;
}
.bsys__states {
  display: grid;
  gap: 12px;
}
.bsys__row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.bsys__spin {
  inline-size: 14px;
  block-size: 14px;
  border-radius: 50%;
  border: 2px solid rgb(var(--v-theme-ink-3));
  border-block-start-color: transparent;
}
.bsys :deep(.is-hover.b-btn--primary) {
  background: rgb(var(--v-theme-ink-2));
}
.bsys :deep(.is-hover.b-btn--secondary) {
  background: rgb(var(--v-theme-selected-bg));
}
.bsys :deep(.is-focus) {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: 2px;
}
.bsys :deep(.is-active) {
  scale: 0.96;
}
.bsys :deep(.is-focus-field .ef__box) {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
}
.bsys__marks {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}
.bsys__mark {
  display: grid;
  gap: 10px;
  justify-items: start;
  padding: 16px 14px 10px 24px;
  border-radius: 8px;
}
.bsys__badges {
  display: grid;
  gap: 8px;
}
.bsys__badges li {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 10px;
}
.bsys__code {
  font-size: 11px;
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
.bsys__blocks {
  display: grid;
  gap: 8px;
}
.bsys__chiprow {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.bsys__statechip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  border-radius: 999px;
  font-size: 13px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
}
.bsys__statechip--stale {
  box-shadow: var(--b-elev-1), inset 0 0 0 1.5px rgb(var(--v-theme-stale));
}
.bsys__statechip--stale strong {
  color: rgb(var(--v-theme-stale));
}
.bsys__statechip--approx {
  border: 1.5px dashed rgb(var(--v-theme-warning));
}
.bsys__dot {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
}
.bsys__hatch {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 3px;
  background: repeating-linear-gradient(45deg, rgb(var(--v-theme-warning)) 0 2px, transparent 2px 4px);
}
.bsys__figures {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 28px;
  padding: 14px 16px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
}
.bsys__resrow {
  display: grid;
  grid-template-columns: 300px 1fr;
  gap: 24px;
  align-items: start;
}
.bsys__legend {
  display: grid;
  gap: 8px;
  padding: 12px;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
}
.bsys__lghead {
  display: flex;
  gap: 6px;
  align-items: baseline;
  font-size: 15px;
}
.bsys__unit {
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
}
.bsys__lgbar {
  block-size: 12px;
  border-radius: 3px;
}
.bsys__ticks {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
  margin-block-start: 4px;
}
.bsys__nodata,
.bsys__cats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  font-size: 12px;
  color: rgb(var(--v-theme-ink-2));
}
.bsys__nodata > span,
.bsys__cats li {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.bsys__sq {
  inline-size: 11px;
  block-size: 11px;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.18);
}
.bsys__sq--clear {
  background: repeating-linear-gradient(45deg, transparent 0 2px, rgb(var(--v-theme-ink-3)) 2px 3px);
}
.bsys__chart figcaption {
  font-size: 14px;
  font-weight: 600;
}
</style>
