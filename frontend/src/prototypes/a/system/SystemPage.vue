<script setup lang="ts">
/**
 * Direction A's design-system overview (/prototype/a/system): the colour tokens of both themes with their measured
 * contrast ratios (computed here from the token values, WCAG 2), the type scale in Arabic and English, spacing, radii
 * and elevation, every component in each interaction state, the classification badges, the legends and the chart
 * theme. Specimens that show data use real data from the API (the backend's ramps and scenario colours, a saved run's
 * CDF); nothing is invented.
 */
import { ArrowLeft, Box, Maximize2, MousePointer2, Play, Save, Square, TowerControl } from '@lucide/vue'
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetPresentation } from '@/api/generated/catalog/catalog'
import type { Distribution } from '@/api/generated/model'
import { useListRuns } from '@/api/generated/runs/runs'
import { api } from '@/api/http'
import { ghz } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

import ChartA, { type ChartOption } from '../results/ChartA.vue'
import { badgeContrast, contrast, groups, palettes, SURFACE_TOKENS, TEXT_TOKENS, type as typeScale, metrics, type InstrumentPalette } from '../tokens'
import ClassBadge from '../ui/ClassBadge.vue'
import IssueRows from '../ui/IssueRows.vue'
import Isolated from '../ui/Isolated.vue'
import NumField from '../ui/NumField.vue'
import SheetRow from '../ui/SheetRow.vue'
import SheetSection from '../ui/SheetSection.vue'
import StationMark from '../ui/StationMark.vue'
import Val from '../ui/Val.vue'

const { t } = useI18n()
const ui = useUiStore()
const presentation = useGetPresentation({ query: { staleTime: Infinity } })
const runs = useListRuns({ query: { staleTime: 60_000 } })

const themes = ['dark', 'light'] as const
const CLASSES = ['class-preliminary', 'class-custom', 'class-sensitivity', 'class-baseline', 'class-validated'] as const
type Key = keyof InstrumentPalette
const pairs = computed(() =>
  themes.map((th) => {
    const p = palettes[th]
    return {
      theme: th,
      rows: TEXT_TOKENS.map((name) => ({ name, hex: p[name], ratios: SURFACE_TOKENS.map((s) => contrast(p[name], p[s])) })),
      extra: [
        { label: 'on-primary / primary', ratio: contrast(p['on-primary'], p.primary), need: 4.5 },
        { label: 'field-line / field', ratio: contrast(p['field-line'], p.field), need: 3 },
        { label: 'field-line / surface', ratio: contrast(p['field-line'], p.surface), need: 3 },
        { label: 'focus / surface', ratio: contrast(p.focus, p.surface), need: 3 },
        { label: 'focus / map-background', ratio: contrast(p.focus, p['map-background']), need: 3 },
        { label: 'map-area / map-background', ratio: contrast(p['map-area'], p['map-background']), need: 3 },
        // classification badges: the class colour as text on its own 8 % tint, over the least favourable surface
        ...CLASSES.map((c) => ({ label: `${c} / own badge tint`, ratio: Math.min(...SURFACE_TOKENS.map((sf) => badgeContrast(p[c], p[sf]))), need: 4.5 })),
      ],
    }
  }),
)
const minRatio = computed(() => Math.min(...pairs.value.flatMap((x) => x.rows.flatMap((r) => r.ratios))))

const samples = {
  ar: { legend: 'التجربة · الأدوات · الحوامل', caption: 'يُعاد تقييمها من ذاكرة كسب المسار', body: 'التغطية على الحامل المعروض', value: '−10 dB', title: 'المحطة BS-04', readout: '96.3 %' },
  en: { legend: 'Experiment · Tools · Carriers', caption: 'Re-evaluated from the path-gain cache', body: 'Coverage on the shown carrier', value: '−10 dB', title: 'Station BS-04', readout: '96.3 %' },
}

// the chart theme on real data: a saved run's SINR CDF (the demonstration experiment's newest run)
const demoRun = computed(() => (runs.data.value ?? []).find((r) => r.experiment_id === 'demo-research-baseline-network' && !r.invalid) ?? null)
const dist = useQuery({
  queryKey: ['proto-a-system-cdf', computed(() => demoRun.value?.run_id)],
  enabled: computed(() => !!demoRun.value),
  staleTime: Infinity,
  retry: false,
  queryFn: ({ signal }) => api.get<Distribution>(`/api/v1/runs/${encodeURIComponent(demoRun.value!.run_id)}/distributions/${encodeURIComponent(demoRun.value!.carriers[0]!.id)}/sinr_db`, undefined, signal),
})
const scenarioColor = computed(() => ((presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)[demoRun.value?.carriers[0]?.id ?? ''] ?? '#888')
const chart = computed<ChartOption>(() => ({
  grid: { left: 40, right: 10, top: 16, bottom: 30 },
  xAxis: { type: 'value', name: 'dB', nameLocation: 'end', nameGap: 4, scale: true },
  yAxis: { type: 'value', min: 0, max: 1, name: 'F', splitNumber: 4 },
  tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? v.toFixed(3) : String(v)) },
  series: dist.data.value ? [{ type: 'line', name: 'SINR', showSymbol: false, step: 'end', lineStyle: { width: 2, color: scenarioColor.value }, itemStyle: { color: scenarioColor.value }, data: dist.data.value.x.map((x, k) => [x, dist.data.value!.f[k]!]) }] : [],
}))
const lut = computed(() => presentation.data.value?.colormaps.sequential ?? [])
const gradient = computed(() => (lut.value.length ? `linear-gradient(to right, ${Array.from({ length: 11 }, (_, i) => `${lut.value[Math.round(((lut.value.length - 1) * i) / 10)]} ${i * 10}%`).join(', ')})` : 'none'))
const rampEnds = computed(() => {
  const l = lut.value
  if (!l.length) return null
  return themes.map((th) => ({ theme: th, low: contrast(l[0]!, palettes[th]['map-background']), high: contrast(l[l.length - 1]!, palettes[th]['map-background']) }))
})
const scenario = computed(() => Object.entries((presentation.data.value?.scenario_colors ?? {}) as Record<string, string>))
const states = ['default', 'hover', 'active', 'focus', 'disabled'] as const
const CODES = ['Preliminary Simulation', 'Custom Experiment', 'Sensitivity Analysis', 'Research Baseline · Validation Pending', 'Validated Research Results', 'Simulation Results']
const spacing = [4, 8, 12, 16, 24, 32]
const shortcuts = [
  ['Ctrl K', 'protoA.system.keys.palette'],
  ['V A G M', 'protoA.system.keys.tools'],
  ['1–6', 'protoA.system.keys.carriers'],
  ['[  ]  B', 'protoA.system.keys.panes'],
  ['Ctrl S', 'protoA.system.keys.save'],
  ['Ctrl Z / Ctrl Y', 'protoA.system.keys.undo'],
  ['Ctrl Enter', 'protoA.system.keys.run'],
  ['Ctrl A · Del', 'protoA.system.keys.select'],
  ['Shift+A · I', 'protoA.system.keys.centre'],
  ['F · P · C', 'protoA.system.keys.view'],
  ['↑ ↓ · Enter', 'protoA.system.keys.fields'],
  ['Shift F10', 'protoA.system.keys.context'],
] as const
const fmt = (r: number) => r.toFixed(2)
/** the label on a swatch: whichever of the two inks reads better on it */
const swatchText = (th: 'dark' | 'light', name: Key) => {
  const a = palettes.dark.ink
  const b = palettes.light.ink
  return contrast(a, palettes[th][name]) >= contrast(b, palettes[th][name]) ? a : b
}
</script>

<template>
  <div class="ia sys" data-testid="system-a">
    <header class="sys__head">
      <div>
        <div class="legend">{{ t('protoA.system.kicker') }}</div>
        <h1 class="sys__h1">{{ t('protoA.system.title') }}</h1>
        <p class="sys__lead">{{ t('protoA.system.lead') }}</p>
      </div>
      <div class="sys__tools">
        <router-link class="btn" to="/prototype/a"><ArrowLeft :size="14" class="flip" />{{ t('protoA.system.back') }}</router-link>
        <div class="seg" role="radiogroup" :aria-label="t('settings.language')">
          <button type="button" role="radio" :aria-checked="ui.lang === 'ar'" @click="ui.lang = 'ar'">ع</button>
          <button type="button" role="radio" :aria-checked="ui.lang === 'en'" @click="ui.lang = 'en'">EN</button>
        </div>
        <div class="seg" role="radiogroup" :aria-label="t('settings.theme')">
          <button type="button" role="radio" :aria-checked="ui.theme === 'dark'" @click="ui.themePreference = 'dark'">{{ t('settings.themeDark') }}</button>
          <button type="button" role="radio" :aria-checked="ui.theme === 'light'" @click="ui.themePreference = 'light'">{{ t('settings.themeLight') }}</button>
        </div>
      </div>
    </header>

    <!-- principles -->
    <section class="sys__sec">
      <h2 class="sys__h2"><span class="sys__n">01</span>{{ t('protoA.system.principles') }}</h2>
      <ol class="sys__principles">
        <li v-for="k in ['docked', 'tools', 'sheet', 'quantities', 'surfaces', 'colour']" :key="k"><strong>{{ t(`protoA.system.p.${k}.t`) }}</strong><span>{{ t(`protoA.system.p.${k}.d`) }}</span></li>
      </ol>
    </section>

    <!-- colour -->
    <section class="sys__sec">
      <h2 class="sys__h2"><span class="sys__n">02</span>{{ t('protoA.system.colour') }}</h2>
      <p class="caption sys__note"><Isolated :text="t('protoA.system.colourNote', { min: fmt(minRatio) })" /></p>
      <div class="sys__themes">
        <div v-for="th in themes" :key="th" class="tok" :style="{ background: palettes[th].background, color: palettes[th].ink, borderColor: palettes[th]['border-strong'] }" :data-theme-specimen="th">
          <div class="tok__title">{{ th === 'dark' ? t('protoA.system.dark') : t('protoA.system.light') }}</div>
          <div v-for="g in groups" :key="g.id" class="tok__group">
            <div class="tok__gname" :style="{ color: palettes[th]['ink-3'] }">{{ t(`protoA.system.groups.${g.id}`) }}</div>
            <div class="tok__swatches">
              <div v-for="name in g.names" :key="name" class="tok__sw" :style="{ background: palettes[th][name], color: swatchText(th, name), borderColor: palettes[th].border }">
                <span class="tok__name">{{ name }}</span>
                <bdi dir="ltr" class="tok__hex">{{ palettes[th][name] }}</bdi>
              </div>
            </div>
          </div>
        </div>
      </div>

      <h3 class="sys__h3">{{ t('protoA.system.contrast') }}</h3>
      <div class="sys__themes">
        <div v-for="x in pairs" :key="x.theme" class="ct">
          <table class="tbl ct__tbl" dir="ltr">
            <thead>
              <tr>
                <th>{{ x.theme }}</th>
                <th v-for="s in SURFACE_TOKENS" :key="s" class="n">{{ s }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in x.rows" :key="r.name">
                <td><span class="ct__chip" :style="{ background: r.hex }" />{{ r.name }}</td>
                <td v-for="(v, i) in r.ratios" :key="i" class="n" :class="{ 'ct__bad': v < 4.5 }"><span class="q">{{ fmt(v) }}</span></td>
              </tr>
            </tbody>
          </table>
          <ul class="ct__extra" dir="ltr">
            <li v-for="e in x.extra" :key="e.label"><span>{{ e.label }}</span><span class="q" :class="{ 'ct__bad': e.ratio < e.need }">{{ fmt(e.ratio) }} <span class="q__u">≥ {{ e.need }}</span></span></li>
          </ul>
        </div>
      </div>

      <h3 class="sys__h3">{{ t('protoA.system.data') }}</h3>
      <div class="data">
        <div class="data__row">
          <span class="legend data__k">{{ t('protoA.system.scenario') }}</span>
          <span v-for="[id, c] in scenario" :key="id" class="data__sc"><span class="sw" :style="{ background: c }" /><bdi dir="ltr" class="id">{{ id }}</bdi></span>
        </div>
        <div class="data__row">
          <span class="legend data__k">{{ t('protoA.system.ramp') }}</span>
          <span class="data__ramp" :style="{ background: gradient }" />
          <span v-if="rampEnds" class="caption" dir="ltr">
            <template v-for="r in rampEnds" :key="r.theme">{{ r.theme }}: low {{ fmt(r.low) }} · high {{ fmt(r.high) }}:1 vs map-background &nbsp; </template>
          </span>
        </div>
        <p class="caption"><Isolated :text="t('protoA.system.dataNote')" /></p>
      </div>
    </section>

    <!-- type -->
    <section class="sys__sec">
      <h2 class="sys__h2"><span class="sys__n">03</span>{{ t('protoA.system.type') }}</h2>
      <p class="caption sys__note"><Isolated :text="t('protoA.system.typeNote')" /></p>
      <table class="tbl ty">
        <thead>
          <tr>
            <th>{{ t('protoA.system.role') }}</th>
            <th class="n">EN / AR px</th>
            <th>العربية</th>
            <th>English</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in typeScale.scale" :key="s.id">
            <td><bdi dir="ltr" class="id">{{ s.id }}</bdi><div class="caption">{{ s.use }}</div></td>
            <td class="n"><bdi dir="ltr" class="q">{{ s.en }} / {{ s.ar }} · {{ s.weight }} · {{ s.line }}</bdi></td>
            <td lang="ar" dir="rtl" :class="`ty__${s.id}`" :style="{ fontSize: `${s.ar}px`, fontWeight: s.weight, lineHeight: s.line }">
              <span v-if="s.id === 'value' || s.id === 'readout'" class="q ty__mono">{{ samples.ar[s.id] }}</span><span v-else>{{ samples.ar[s.id] }}</span>
            </td>
            <td lang="en" dir="ltr" :class="`ty__${s.id}`" :style="{ fontSize: `${s.en}px`, fontWeight: s.weight, lineHeight: s.line }">
              <span v-if="s.id === 'value' || s.id === 'readout'" class="q ty__mono">{{ samples.en[s.id] }}</span><span v-else>{{ samples.en[s.id] }}</span>
            </td>
          </tr>
        </tbody>
      </table>
      <div class="mixed">
        <div class="legend">{{ t('protoA.system.mixedRuns') }}</div>
        <p lang="ar" dir="rtl" class="mixed__ar">التغطية <Val value="96.3" unit="%" /> عند <bdi dir="ltr" class="q">SINR ≥ −10 dB</bdi> على الحامل <Val value="3.55" unit="GHz" /> من المحطات <bdi dir="ltr" class="id">BS-02 BS-03</bdi>.</p>
        <p lang="en" dir="ltr">Coverage <Val value="96.3" unit="%" /> at <bdi dir="ltr" class="q">SINR ≥ −10 dB</bdi> on <Val value="3.55" unit="GHz" /> from <bdi dir="ltr" class="id">BS-02 BS-03</bdi>.</p>
      </div>
    </section>

    <!-- space -->
    <section class="sys__sec">
      <h2 class="sys__h2"><span class="sys__n">04</span>{{ t('protoA.system.space') }}</h2>
      <div class="space">
        <div>
          <div class="legend">{{ t('protoA.system.spacing') }}</div>
          <div v-for="s in spacing" :key="s" class="space__row"><span class="space__bar" :style="{ inlineSize: `${s * 4}px` }" /><bdi dir="ltr" class="q">{{ s }} px</bdi></div>
        </div>
        <div>
          <div class="legend">{{ t('protoA.system.radius') }}</div>
          <div class="space__radii">
            <div v-for="(r, k) in metrics.radius" :key="k" class="space__r" :style="{ borderRadius: `${r}px` }"><bdi dir="ltr" class="q">{{ k }} · {{ r }} px</bdi></div>
          </div>
        </div>
        <div>
          <div class="legend">{{ t('protoA.system.elevation') }}</div>
          <div class="elev">
            <div class="elev__l elev__l--0">
              <span class="caption">background</span>
              <div class="elev__l elev__l--1">
                <span class="caption">surface · {{ t('protoA.system.panes') }}</span>
                <div class="elev__l elev__l--2"><span class="caption">surface-bright · {{ t('protoA.system.menus') }}</span></div>
              </div>
            </div>
          </div>
          <p class="caption">{{ t('protoA.system.elevationNote') }}</p>
        </div>
        <div>
          <div class="legend">{{ t('protoA.system.rows') }}</div>
          <ul class="space__list">
            <li v-for="(v, k) in metrics.rows" :key="k"><bdi dir="ltr" class="id">{{ k }}</bdi><bdi dir="ltr" class="q">{{ v }} px</bdi></li>
          </ul>
        </div>
      </div>
    </section>

    <!-- components -->
    <section class="sys__sec">
      <h2 class="sys__h2"><span class="sys__n">05</span>{{ t('protoA.system.components') }}</h2>
      <div class="cmp">
        <div class="cmp__card">
          <div class="legend">{{ t('protoA.system.buttons') }}</div>
          <table class="cmp__grid">
            <thead><tr><th /><th v-for="s in states" :key="s" class="caption">{{ t(`protoA.system.states.${s}`) }}</th></tr></thead>
            <tbody>
              <tr v-for="v in ['btn--primary', '', 'btn--ghost', 'btn--danger']" :key="v">
                <td class="caption"><bdi dir="ltr" class="id">{{ v || 'btn' }}</bdi></td>
                <td v-for="s in states" :key="s">
                  <button type="button" class="btn btn--sm" :class="[v, s === 'hover' ? 'is-hover' : '', s === 'active' ? 'is-active' : '', s === 'focus' ? 'is-focus-ring' : '']" :disabled="s === 'disabled'">
                    <Play v-if="v === 'btn--primary'" :size="12" /><Save v-else-if="!v" :size="12" />{{ v === 'btn--primary' ? t('studio.run.button') : v === 'btn--danger' ? t('studio.lifecycle.deleteConfirm') : t('studio.lifecycle.save') }}
                  </button>
                </td>
              </tr>
              <tr>
                <td class="caption"><bdi dir="ltr" class="id">ibtn</bdi></td>
                <td><button type="button" class="ibtn" :aria-label="t('studio.tools.select')"><MousePointer2 :size="15" /></button></td>
                <td><button type="button" class="ibtn is-hover" :aria-label="t('studio.tools.select')"><MousePointer2 :size="15" /></button></td>
                <td><button type="button" class="ibtn is-on" :aria-label="t('studio.tools.select')"><MousePointer2 :size="15" /></button></td>
                <td><button type="button" class="ibtn is-focus-ring" :aria-label="t('studio.tools.select')"><MousePointer2 :size="15" /></button></td>
                <td><button type="button" class="ibtn" disabled :aria-label="t('studio.tools.select')"><MousePointer2 :size="15" /></button></td>
              </tr>
            </tbody>
          </table>
          <p class="caption">{{ t('protoA.system.disabledNote') }}</p>
        </div>

        <div class="cmp__card">
          <div class="legend">{{ t('protoA.system.fields') }}</div>
          <div class="cmp__sheet">
            <SheetRow :label="t('protoA.system.f.default')"><NumField :model-value="46" unit="dBm" /></SheetRow>
            <SheetRow :label="t('protoA.system.f.hover')"><span class="nf-wrap"><span class="fld is-hover"><input value="46" readonly aria-label="hover" /><span class="fld__unit">dBm</span></span></span></SheetRow>
            <SheetRow :label="t('protoA.system.f.focus')"><span class="nf-wrap"><span class="fld is-focus"><input value="46" readonly aria-label="focus" /><span class="fld__unit">dBm</span></span></span></SheetRow>
            <SheetRow :label="t('protoA.system.f.invalid')" :message="t('protoA.system.f.invalidMessage')"><span class="nf-wrap"><span class="fld is-invalid"><input value="95" readonly aria-label="invalid" /><span class="fld__unit">dBm</span></span></span></SheetRow>
            <SheetRow :label="t('protoA.system.f.mixed')"><NumField :model-value="null" mixed unit="°" /></SheetRow>
            <SheetRow :label="t('protoA.system.f.disabled')"><NumField :model-value="0" unit="°" disabled :reason="t('protoA.sheet.isoReason')" /></SheetRow>
            <SheetRow :label="t('protoA.system.f.readonly')"><Val :value="21.0" :digits="1" unit="m" /></SheetRow>
            <SheetRow :label="t('protoA.system.f.toggle')">
              <input type="checkbox" role="switch" class="tgl" checked :aria-label="t('protoA.sheet.on')" />
              <input type="checkbox" role="switch" class="tgl" :aria-label="t('protoA.sheet.off')" />
              <input type="checkbox" role="switch" class="tgl" :indeterminate="true" :aria-label="t('protoA.field.mixed')" />
              <input type="checkbox" role="switch" class="tgl" disabled :aria-label="t('protoA.system.states.disabled')" />
            </SheetRow>
            <SheetRow :label="t('protoA.system.f.segmented')">
              <div class="seg"><button type="button" role="radio" aria-checked="false">{{ t('studio.settings.profiles.preview') }}</button><button type="button" role="radio" aria-checked="true">{{ t('studio.settings.profiles.standard') }}</button><button type="button" role="radio" aria-checked="false" disabled>{{ t('studio.settings.profiles.custom') }}</button></div>
            </SheetRow>
          </div>
        </div>

        <div class="cmp__card">
          <div class="legend">{{ t('protoA.system.sheet') }}</div>
          <div class="cmp__sheet">
            <SheetSection :title="t('protoA.sheet.radio')" :count="4">
              <template #aside><span class="tag tag--ok">{{ t('studio.settings.instant') }}</span></template>
              <SheetRow :label="t('studio.station.power')"><NumField :model-value="43" unit="dBm" /></SheetRow>
              <SheetRow :label="t('studio.station.sectors')"><NumField :model-value="3" /></SheetRow>
            </SheetSection>
            <SheetSection :title="t('studio.station.checks')" :count="2" tone="warn">
              <div class="cmp__pad">
                <IssueRows :errors="[{ code: 'value_range', message: 'tx_power_dbm = 95 is outside its allowed range.', station: 'BS-04', carrier: null, field: null, values: { parameter: 'tx_power_dbm', value: 95 } }]" :warnings="[{ code: 'spacing', message: 'spacing', station: 'BS-02', carrier: null, field: null, values: { distance_m: 41, min_spacing_m: 50 } }]" />
                <p class="caption">{{ t('protoA.system.issuesNote') }}</p>
              </div>
            </SheetSection>
          </div>
        </div>

        <div class="cmp__card">
          <div class="legend">{{ t('protoA.system.tabsTables') }}</div>
          <div class="tabs cmp__tabs" role="tablist">
            <button type="button" role="tab" class="tab" aria-selected="true">{{ t('protoA.results.tabs.summary') }}</button>
            <button type="button" role="tab" class="tab" aria-selected="false">{{ t('protoA.results.tabs.cdf') }}</button>
            <button type="button" role="tab" class="tab" aria-selected="false" disabled>{{ t('protoA.results.tabs.log') }}</button>
          </div>
          <table class="tbl cmp__tbl">
            <thead><tr><th>{{ t('protoA.system.rowState') }}</th><th class="n">{{ t('studio.results.coverage') }}</th></tr></thead>
            <tbody>
              <tr><td>{{ t('protoA.system.states.default') }}</td><td class="n"><Val value="96.5" unit="%" /></td></tr>
              <tr class="cmp__hover"><td>{{ t('protoA.system.states.hover') }}</td><td class="n"><Val value="96.5" unit="%" /></td></tr>
              <tr class="cmp__sel"><td>{{ t('protoA.system.states.selected') }}</td><td class="n"><Val value="96.5" unit="%" /></td></tr>
              <tr class="cmp__stale"><td>{{ t('protoA.system.states.stale') }}</td><td class="n"><Val value="96.5" unit="%" /></td></tr>
            </tbody>
          </table>
          <p class="caption">{{ t('protoA.system.tableNote') }}</p>
        </div>

        <div class="cmp__card">
          <div class="legend">{{ t('protoA.system.marks') }}</div>
          <div class="marks">
            <div class="marks__m"><StationMark color="#2a6f97" :size="22" /><span class="caption">{{ t('studio.station.mount.rooftop') }}</span></div>
            <div class="marks__m"><StationMark color="#c0504d" hypothetical :size="22" /><span class="caption">{{ t('studio.station.mount.hypothetical') }}</span></div>
            <div class="marks__m"><StationMark color="#5b8c3a" off :size="22" /><span class="caption">{{ t('protoA.system.offCarrier') }}</span></div>
            <div class="marks__m"><span class="marks__sel"><StationMark color="#8064a2" :size="22" /></span><span class="caption">{{ t('protoA.system.states.selected') }}</span></div>
            <div class="marks__m"><span class="marks__label">S2</span><span class="marks__label marks__label--sel">S3</span><span class="marks__label marks__label--primary">S4</span><span class="caption">{{ t('protoA.system.labels') }}</span></div>
          </div>
          <p class="caption">{{ t('protoA.system.marksNote') }}</p>
          <div class="legend cmp__sub">{{ t('protoA.system.bands') }}</div>
          <div class="bands-demo">
            <span v-for="([id, c], i) in scenario" :key="id" class="band-demo" :class="{ 'band-demo--on': i === 1 }" :style="{ '--band': c }"><span class="sw" :style="{ background: c }" /><bdi dir="ltr" class="q">{{ id === 'lte_1800' ? '1.8' : id === 'nr_3500' ? '3.5' : id === 'c6g_8000' ? '8.0' : id === 'c6g_15000' ? '15.0' : '28.0' }}</bdi></span>
          </div>
        </div>

        <div class="cmp__card">
          <div class="legend">{{ t('protoA.system.classification') }}</div>
          <div class="cls">
            <ClassBadge v-for="c in CODES" :key="c" :result="c" :label="c" />
            <ClassBadge result="(an unknown recorded code)" />
          </div>
          <p class="caption">{{ t('protoA.system.classificationNote') }}</p>
          <div class="legend cmp__sub">{{ t('protoA.system.resultStates') }}</div>
          <div class="rs">
            <span v-for="s in ['ok', 'stale', 'run', 'bad', 'idle']" :key="s" class="rs__s" :class="`rs__s--${s}`"><span class="rs__dot" />{{ t(`protoA.system.rs.${s}`) }}</span>
            <span class="rs__s rs__s--preview"><span class="rs__hatch" />{{ t('preview.badge') }} · {{ t('preview.detail') }}</span>
          </div>
        </div>

        <div class="cmp__card">
          <div class="legend">{{ t('protoA.system.strip') }}</div>
          <div class="stripdemo">
            <div class="stripdemo__g"><span class="legend">{{ t('protoA.strip.tools') }}</span><div class="seg seg--icons"><button type="button" role="radio" aria-checked="true" :aria-label="t('studio.tools.select')"><MousePointer2 :size="14" /></button><button type="button" role="radio" aria-checked="false" :aria-label="t('studio.tools.add')"><TowerControl :size="14" /></button></div></div>
            <div class="stripdemo__g"><span class="legend">{{ t('protoA.strip.view') }}</span><span class="stripdemo__row"><span class="seg seg--icons"><button type="button" role="radio" aria-checked="true" :aria-label="t('studio.view.2d')"><Square :size="13" /></button><button type="button" role="radio" aria-checked="false" :aria-label="t('studio.view.3d')"><Box :size="13" /></button></span><button type="button" class="ibtn" :aria-label="t('studio.tools.fit')"><Maximize2 :size="13" /></button></span></div>
          </div>
          <p class="caption">{{ t('protoA.system.stripNote') }}</p>
        </div>

        <div class="cmp__card cmp__card--wide">
          <div class="legend">{{ t('protoA.system.legends') }}</div>
          <div class="lgd">
            <span class="legend">SINR</span><bdi dir="ltr" class="q q__u">dB</bdi>
            <div dir="ltr" class="lgd__scale"><div class="lgd__bar" :style="{ background: gradient }" /><div class="lgd__ticks"><span>−10</span><span>2.5</span><span>15</span><span>27.5</span><span>40</span></div></div>
            <span class="lgd__sep" />
            <span class="lgd__key"><span class="lgd__sw" :style="{ background: presentation.data.value?.colormaps.sequential_bad ?? 'transparent' }" />{{ t('studio.results.legendNoPath') }}</span>
            <span class="lgd__key"><span class="lgd__sw lgd__sw--clear" />{{ t('studio.results.legendIndoor') }}</span>
          </div>
          <div class="lgd">
            <span class="legend">{{ t('studio.layers.serving_station') }}</span>
            <span v-for="(c, i) in (presentation.data.value?.site_colors ?? []).slice(0, 6)" :key="c" class="lgd__key"><span class="lgd__sw" :style="{ background: c }" /><bdi dir="ltr" class="id">#{{ i + 1 }}</bdi></span>
          </div>
          <p class="caption">{{ t('protoA.system.legendNote') }}</p>
        </div>

        <div class="cmp__card cmp__card--wide">
          <div class="legend">{{ t('protoA.system.chart') }}</div>
          <figure class="chartspec" data-testid="system-cdf">
            <figcaption class="caption"><Isolated :text="t('protoA.system.chartNote', { run: demoRun?.run_id ?? '—', carrier: demoRun ? `${ghz(demoRun.carriers[0]!.frequency_hz)} GHz` : '—' })" /></figcaption>
            <ChartA v-if="dist.data.value" :option="chart" class="chartspec__c" export-name="system-cdf" />
            <p v-else-if="dist.isError.value" class="caption">{{ t('protoA.results.cdfFailed') }}</p>
            <p v-else class="caption">{{ t('common.loading') }}</p>
          </figure>
        </div>

        <div class="cmp__card">
          <div class="legend">{{ t('protoA.system.statesEmpty') }}</div>
          <div class="empties">
            <div class="es"><span class="es__bar" /><span class="caption">{{ t('protoA.map.loadingExperiment') }}</span></div>
            <div class="es"><span class="title">{{ t('studio.inspect.empty') }}</span><span class="caption">{{ t('protoA.sheet.experimentHint') }}</span></div>
            <div class="es es--bad" role="alert"><span class="title">{{ t('protoA.map.offlineTitle') }}</span><span class="caption">{{ t('common.offline') }}</span><button type="button" class="btn btn--sm">{{ t('common.retry') }}</button></div>
          </div>
        </div>

        <div class="cmp__card cmp__card--full">
          <div class="legend">{{ t('protoA.system.keyboard') }}</div>
          <ul class="keys">
            <li v-for="[k, label] in shortcuts" :key="k"><kbd>{{ k }}</kbd><span>{{ t(label) }}</span></li>
          </ul>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.sys {
  block-size: 100dvh;
  overflow: auto;
  padding: 28px 40px 60px;
}
.flip:dir(rtl) {
  transform: scaleX(-1);
}
.sys__head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  padding-block-end: 20px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.sys__h1 {
  margin: 4px 0 6px;
  font-size: 1.846rem;
  font-weight: 600;
  line-height: 1.15;
  letter-spacing: -0.01em;
}
.sys__lead {
  max-inline-size: 78ch;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: pretty;
}
.sys__tools {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sys__tools a.btn {
  text-decoration: none;
}
.sys__sec {
  padding-block: 26px 8px;
}
.sys__h2 {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin: 0 0 10px;
  font-size: 1.231rem;
  font-weight: 600;
}
.sys__n {
  font-family: var(--ia-mono);
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-primary));
}
.sys__h3 {
  margin: 18px 0 8px;
  font-size: var(--ia-fs-title);
  font-weight: 600;
}
.sys__note {
  margin-block-end: 10px;
  max-inline-size: 110ch;
}
.sys__principles {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 1px;
  border: 1px solid rgb(var(--v-theme-border));
  background: rgb(var(--v-theme-border));
  list-style: none;
}
.sys__principles li {
  display: grid;
  gap: 4px;
  padding: 12px 14px;
  background: rgb(var(--v-theme-surface));
}
.sys__principles span {
  color: rgb(var(--v-theme-ink-2));
  font-size: var(--ia-fs-caption);
  line-height: 1.5;
  text-wrap: pretty;
}
.sys__themes {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.tok {
  padding: 12px 14px 14px;
  border: 1px solid;
  border-radius: 3px;
}
.tok__title {
  margin-block-end: 8px;
  font-weight: 600;
}
.tok__group + .tok__group {
  margin-block-start: 10px;
}
.tok__gname {
  margin-block-end: 4px;
  font-size: var(--ia-fs-legend);
  font-weight: 500;
}
.tok__swatches {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 4px;
}
.tok__sw {
  display: grid;
  gap: 1px;
  padding: 6px 8px;
  border: 1px solid;
  border-radius: 2px;
  min-block-size: 44px;
}
.tok__name {
  font-family: var(--ia-mono);
  font-size: 10.5px;
  direction: ltr;
  text-align: left;
}
.tok__hex {
  font-family: var(--ia-mono);
  font-size: 10.5px;
  opacity: 0.85;
  text-align: left;
}
.ct {
  display: grid;
  gap: 8px;
  align-content: start;
}
.ct__tbl th,
.ct__tbl td {
  padding-inline: 6px;
  font-size: var(--ia-fs-caption);
}
.ct__tbl td:first-child {
  font-family: var(--ia-mono);
}
.ct__chip {
  display: inline-block;
  inline-size: 10px;
  block-size: 10px;
  margin-inline-end: 6px;
  vertical-align: -1px;
  border-radius: 1px;
}
.ct__bad {
  color: rgb(var(--v-theme-error));
  font-weight: 600;
}
.ct__extra {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 2px 16px;
  font-size: var(--ia-fs-caption);
  font-family: var(--ia-mono);
}
.ct__extra li {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding-block: 2px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.data {
  display: grid;
  gap: 8px;
}
.data__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
}
.data__k {
  min-inline-size: 140px;
}
.data__sc {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.data__ramp {
  inline-size: 360px;
  block-size: 12px;
  border-radius: 1px;
  box-shadow: inset 0 0 0 1px color-mix(in srgb, rgb(var(--v-theme-ink)) 12%, transparent);
}
.ty td {
  vertical-align: middle;
  block-size: auto;
  padding-block: 8px;
}
.ty__mono {
  font-size: inherit;
}
.ty__legend:lang(en) {
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: rgb(var(--v-theme-ink-3));
}
.ty__legend:lang(ar),
.ty__caption {
  color: rgb(var(--v-theme-ink-3));
}
.mixed {
  display: grid;
  gap: 6px;
  margin-block-start: 14px;
  padding: 12px 14px;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 3px;
  background: rgb(var(--v-theme-surface));
}
.mixed__ar {
  font-family: 'IBM Plex Sans Arabic', 'IBM Plex Sans', system-ui, sans-serif;
  font-size: 13px;
  line-height: 1.6;
}
.space {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 24px;
}
.space__row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-block: 6px;
}
.space__bar {
  block-size: 8px;
  background: rgb(var(--v-theme-primary));
}
.space__radii {
  display: flex;
  gap: 10px;
  margin-block-start: 8px;
}
.space__r {
  display: grid;
  place-items: center;
  inline-size: 112px;
  block-size: 56px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  background: rgb(var(--v-theme-surface));
}
.space__list {
  display: grid;
  gap: 2px;
  margin-block-start: 8px;
}
.space__list li {
  display: flex;
  justify-content: space-between;
  border-block-end: 1px solid rgb(var(--v-theme-border));
  padding-block: 2px;
}
.elev {
  margin-block: 8px;
}
.elev__l {
  display: grid;
  gap: 8px;
  padding: 10px;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 3px;
}
.elev__l--0 {
  background: rgb(var(--v-theme-background));
}
.elev__l--1 {
  background: rgb(var(--v-theme-surface));
}
.elev__l--2 {
  background: rgb(var(--v-theme-surface-bright));
  border-color: rgb(var(--v-theme-border-strong));
}
.cmp {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.cmp__card {
  display: grid;
  align-content: start;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 3px;
  background: rgb(var(--v-theme-surface));
}
.cmp__card--wide {
  grid-column: span 2;
}
.cmp__card--full {
  grid-column: 1 / -1;
}
.cmp__sub {
  margin-block-start: 6px;
}
.cmp__grid {
  border-collapse: separate;
  border-spacing: 4px 6px;
}
.cmp__grid th {
  font-weight: 400;
  text-align: start;
}
.cmp__sheet {
  margin-inline: -14px;
}
.cmp__pad {
  display: grid;
  gap: 6px;
  padding: 0 10px;
}
.cmp__tabs {
  block-size: 30px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.cmp__hover td {
  background: color-mix(in srgb, rgb(var(--v-theme-ink)) 3.5%, transparent);
}
.cmp__sel td {
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 10%, transparent);
}
.cmp__sel td:first-child {
  box-shadow: inset 2px 0 0 rgb(var(--v-theme-primary));
}
.cmp__sel td:first-child:dir(rtl) {
  box-shadow: inset -2px 0 0 rgb(var(--v-theme-primary));
}
.cmp__stale td {
  opacity: 0.55;
}
.nf-wrap {
  display: grid;
  flex: 1;
}
.is-focus-ring {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: 1px;
}
.marks {
  display: flex;
  flex-wrap: wrap;
  gap: 14px 18px;
  align-items: center;
  padding: 10px;
  border-radius: 2px;
  background: rgb(var(--v-theme-map-background));
}
.marks__m {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.marks__sel {
  display: inline-grid;
  place-items: center;
  border-radius: 50%;
  box-shadow: 0 0 0 2px rgb(var(--v-theme-primary));
}
.marks__label {
  padding: 1px 4px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 2px;
  background: color-mix(in srgb, rgb(var(--v-theme-surface)) 92%, transparent);
  font: 500 10.5px/14px 'IBM Plex Mono', ui-monospace, monospace;
}
.marks__label--sel {
  border-color: rgb(var(--v-theme-primary));
  color: rgb(var(--v-theme-primary));
}
.marks__label--primary {
  border-color: rgb(var(--v-theme-primary));
  background: rgb(var(--v-theme-primary));
  color: rgb(var(--v-theme-on-primary));
}
.bands-demo {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
}
.band-demo {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  block-size: 26px;
  padding-inline: 6px 7px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 2px;
  color: rgb(var(--v-theme-ink-2));
}
.band-demo--on {
  color: rgb(var(--v-theme-ink));
  border-color: var(--band);
  box-shadow: inset 0 -2px 0 var(--band);
}
.cls {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.rs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.rs__s {
  --c: var(--v-theme-ink-3);
  display: inline-flex;
  align-items: center;
  gap: 6px;
  block-size: 24px;
  padding-inline: 8px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-inline-start: 3px solid rgb(var(--c));
  border-radius: 2px;
  font-size: var(--ia-fs-caption);
}
.rs__s--ok {
  --c: var(--v-theme-success);
}
.rs__s--stale {
  --c: var(--v-theme-stale);
}
.rs__s--run {
  --c: var(--v-theme-primary);
}
.rs__s--bad {
  --c: var(--v-theme-error);
}
.rs__s--preview {
  --c: var(--v-theme-warning);
  background: repeating-linear-gradient(135deg, color-mix(in srgb, rgb(var(--v-theme-warning)) 14%, transparent) 0 6px, transparent 6px 12px);
}
.rs__dot {
  inline-size: 7px;
  block-size: 7px;
  border-radius: 50%;
  background: rgb(var(--c));
}
.rs__s--stale .rs__dot {
  background: transparent;
  box-shadow: inset 0 0 0 1.5px rgb(var(--c));
}
.rs__hatch {
  inline-size: 10px;
  block-size: 10px;
  border: 1px solid rgb(var(--c));
  background: repeating-linear-gradient(45deg, rgb(var(--c)) 0 2px, transparent 2px 4px);
}
.lgd {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 6px 10px;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 2px;
}
.lgd__scale {
  inline-size: 300px;
}
.lgd__bar {
  block-size: 8px;
  border-radius: 1px;
}
.lgd__ticks {
  display: flex;
  justify-content: space-between;
  font-family: var(--ia-mono);
  font-size: 10px;
  color: rgb(var(--v-theme-ink-2));
}
.lgd__sep {
  inline-size: 1px;
  block-size: 16px;
  background: rgb(var(--v-theme-border));
}
.lgd__key {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-ink-2));
}
.lgd__sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 1px;
  box-shadow: inset 0 0 0 1px color-mix(in srgb, rgb(var(--v-theme-ink)) 20%, transparent);
}
.lgd__sw--clear {
  background: repeating-linear-gradient(45deg, transparent 0 2px, rgb(var(--v-theme-ink-3)) 2px 3px);
}
.chartspec {
  display: grid;
  gap: 4px;
}
.chartspec__c {
  block-size: 220px;
}
.empties {
  display: grid;
  gap: 8px;
}
.es {
  display: grid;
  justify-items: center;
  gap: 4px;
  padding: 12px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 3px;
  text-align: center;
}
.es--bad {
  border-color: rgb(var(--v-theme-error));
}
.es__bar {
  inline-size: 120px;
  block-size: 2px;
  background: linear-gradient(90deg, transparent, rgb(var(--v-theme-primary)), transparent) 30px 0 / 50% 100% no-repeat rgb(var(--v-theme-border));
}
.stripdemo {
  display: flex;
  gap: 0;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 2px;
}
.stripdemo__g {
  display: grid;
  gap: 2px;
  padding: 4px 10px;
}
.stripdemo__g + .stripdemo__g {
  border-inline-start: 1px solid rgb(var(--v-theme-border));
}
.stripdemo__g .seg {
  inline-size: max-content;
}
.stripdemo__row {
  display: flex;
  align-items: center;
  gap: 2px;
}
.keys {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 4px 24px;
}
.keys li {
  display: grid;
  grid-template-columns: 150px 1fr;
  gap: 10px;
  align-items: baseline;
  font-size: var(--ia-fs-caption);
}
.keys kbd {
  justify-self: start;
}
</style>
