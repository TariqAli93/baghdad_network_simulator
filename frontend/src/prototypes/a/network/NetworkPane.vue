<script setup lang="ts">
/**
 * The network pane (start edge): everything of the network visible at once (issue 8). Stations as a dense, filterable,
 * groupable table with multi-selection (click, Shift for a range, Ctrl to toggle; arrow keys; a select-all box), each
 * row showing on which carriers the station transmits as a carrier matrix (the scenario colours) and how its carriers
 * are set (every selected carrier / its own / its own: none). Then the experiment's carriers (selecting one opens its
 * property sheet in the inspector), the map's layers, and the station sources. Nothing scientific is computed here.
 */
import { ChevronsDownUp, Eye, PanelLeftClose, Plus, Search } from '@lucide/vue'
import { computed, nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { usePlacement } from '@/features/studio/placement'
import StationSources from '@/features/studio/StationSources.vue'
import { onCarrier, useStudioStore, type StationRecord } from '@/features/studio/store'
import { ghz, mhz } from '@/lib/format'

import { useInstrument } from '../context'
import SheetSection from '../ui/SheetSection.vue'
import StationMark from '../ui/StationMark.vue'

defineProps<{ layers: string[]; candidates: number | null }>()
const emit = defineEmits<{ fold: [] }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const ia = useInstrument()
const placement = usePlacement()

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const siteColors = computed(() => d.presentation.data.value?.site_colors ?? ['#2a6f97'])
const colorOf = (s: StationRecord) => siteColors.value[studio.stations.indexOf(s) % siteColors.value.length]!

/** the carriers a station row shows: the selected ones and any carrier a station lists as its own */
const listed = computed(() => d.carriers.value.filter((c) => c.selected !== false || studio.stations.some((s) => (s.carriers ?? []).some((e) => e.carrier_id === c.id))))
type Mode = 'all' | 'explicit' | 'empty'
const modeOf = (s: StationRecord): Mode => (s.carriers == null ? 'all' : s.carriers.length ? 'explicit' : 'empty')
function cell(s: StationRecord, cid: string): 'on' | 'listed' | 'none' {
  if (onCarrier(s, cid) && studio.selectedCarriers.some((c) => c.id === cid)) return 'on'
  return (s.carriers ?? []).some((e) => e.carrier_id === cid) ? 'listed' : 'none'
}

const issueCount = computed(() => {
  const n = new Map<string, { e: number; w: number }>()
  for (const i of design.errors.value) if (i.station) n.set(i.station, { e: (n.get(i.station)?.e ?? 0) + 1, w: n.get(i.station)?.w ?? 0 })
  for (const i of design.warnings.value) if (i.station) n.set(i.station, { e: n.get(i.station)?.e ?? 0, w: (n.get(i.station)?.w ?? 0) + 1 })
  return n
})

// ------------------------------------------------------------------ filter and group (presentation only)
const query = ref('')
type Filter = 'all' | 'on' | 'off' | 'own' | 'issues'
const filter = ref<Filter>('all')
type Group = 'none' | 'mount' | 'mode'
const group = ref<Group>('none')
const shown = computed(() =>
  studio.stations.filter((s) => {
    if (query.value && !s.station_id.toLowerCase().includes(query.value.trim().toLowerCase())) return false
    if (filter.value === 'on') return s.enabled
    if (filter.value === 'off') return !s.enabled
    if (filter.value === 'own') return s.carriers != null
    if (filter.value === 'issues') return issueCount.value.has(s.station_id)
    return true
  }),
)
const groups = computed(() => {
  if (group.value === 'none') return [{ key: '', label: '', rows: shown.value }]
  const key = (s: StationRecord) => (group.value === 'mount' ? (s.mount === 'rooftop' ? 'rooftop' : 'hypothetical') : modeOf(s))
  const order = group.value === 'mount' ? ['rooftop', 'hypothetical'] : ['all', 'explicit', 'empty']
  return order
    .map((k) => ({ key: k, label: group.value === 'mount' ? t(`studio.station.mount.${k}`) : t(`protoA.net.mode.${k}`), rows: shown.value.filter((s) => key(s) === k) }))
    .filter((g) => g.rows.length)
})

// ------------------------------------------------------------------ selection
const allShownSelected = computed(() => shown.value.length > 0 && shown.value.every((s) => studio.selected.includes(s.station_id)))
const someSelected = computed(() => shown.value.some((s) => studio.selected.includes(s.station_id)))
function selectAll(on: boolean): void {
  if (!on) return studio.select(null)
  studio.select(null)
  for (const s of shown.value) studio.select(s.station_id, 'toggle')
}
function pick(id: string, e: MouseEvent | KeyboardEvent): void {
  ia.inspect(null)
  studio.select(id, e.shiftKey ? 'range' : e.ctrlKey || e.metaKey ? 'toggle' : 'replace')
}
const table = ref<HTMLElement | null>(null)
async function move(id: string, dir: 1 | -1, e: KeyboardEvent): Promise<void> {
  const order = groups.value.flatMap((g) => g.rows.map((r) => r.station_id))
  const next = order[order.indexOf(id) + dir]
  if (!next) return
  if (!e.ctrlKey && !e.metaKey) studio.select(next, e.shiftKey ? 'range' : 'replace')
  await nextTick()
  ;(table.value?.querySelector(`[data-station="${CSS.escape(next)}"]`) as HTMLElement | null)?.focus()
}
function context(id: string, e: MouseEvent): void {
  if (!studio.selected.includes(id)) studio.select(id)
  ia.menu.value = { kind: 'station', id, x: e.clientX, y: e.clientY }
}

// ------------------------------------------------------------------ adding by coordinates (the keyboard alternative to the map)
const at = ref({ lat: '', lon: '' })
async function addAt(): Promise<void> {
  const lat = Number(at.value.lat)
  const lon = Number(at.value.lon)
  if (at.value.lat !== '' && at.value.lon !== '' && Number.isFinite(lat) && Number.isFinite(lon)) await placement.add(lon, lat)
}

const transmitters = (id: string) => design.validation.value?.carriers.find((c) => c.carrier_id === id)?.transmitting_stations.length ?? null
const techById = computed(() => new Map((d.technologies.data.value ?? []).map((x) => [x.id, x])))
function toggleCarrier(id: string, on: boolean): void {
  studio.edit((draft) => {
    const row = draft.carriers.find((x) => x.id === id)
    if (row) row.selected = on
  })
}
const enabled = computed(() => studio.stations.filter((s) => s.enabled).length)
</script>

<template>
  <div class="np" data-testid="network-pane">
    <header class="np__head">
      <h2 class="title">{{ t('studio.panel.network') }}</h2>
      <bdi dir="ltr" class="q np__count">{{ enabled }}/{{ studio.stations.length }}</bdi>
      <span class="np__fill" />
      <button type="button" class="ibtn ibtn--sm" :aria-label="t('protoA.pane.fold')" :title="`${t('protoA.pane.fold')} ([)`" @click="emit('fold')"><PanelLeftClose :size="14" class="flip" /></button>
    </header>

    <div class="np__scroll">
      <SheetSection id="net-stations" :title="t('studio.panel.stations')" :count="`${shown.length}/${studio.stations.length}`" flush>
        <template #aside>
          <button type="button" class="ibtn ibtn--sm" :aria-pressed="group !== 'none'" :aria-label="t('protoA.net.groupBy')" :title="t('protoA.net.groupBy')" @click="group = group === 'none' ? 'mount' : group === 'mount' ? 'mode' : 'none'"><ChevronsDownUp :size="13" /></button>
        </template>
        <div class="np__tools">
          <label class="fld fld--text np__search">
            <Search :size="13" class="np__search-i" aria-hidden="true" />
            <input v-model="query" type="search" :placeholder="t('protoA.net.filter')" :aria-label="t('protoA.net.filter')" data-testid="station-filter" />
          </label>
          <div class="seg np__filters" role="radiogroup" :aria-label="t('protoA.net.show')">
            <button v-for="f in ['all', 'on', 'off', 'own', 'issues'] as const" :key="f" type="button" role="radio" :aria-checked="filter === f" @click="filter = f">{{ t(`protoA.net.filters.${f}`) }}</button>
          </div>
          <p v-if="group !== 'none'" class="caption np__grouped">{{ t('protoA.net.groupedBy', { by: t(`protoA.net.groups.${group}`) }) }}</p>
        </div>

        <table ref="table" class="tbl np__tbl" role="grid" :aria-label="t('studio.panel.stations')" aria-multiselectable="true" data-testid="station-list">
          <thead>
            <tr>
              <th class="np__c-sel">
                <input type="checkbox" class="np__chk" :checked="allShownSelected" :indeterminate="someSelected && !allShownSelected" :aria-label="t('protoA.net.selectAll')" @change="selectAll(($event.target as HTMLInputElement).checked)" />
              </th>
              <th>{{ t('protoA.net.station') }}</th>
              <th class="np__c-mx">
                <span class="np__mx">
                  <span v-for="c in listed" :key="c.id" class="np__mxh" :title="`${c.label ?? c.id} · ${ghz(c.frequency_hz)} GHz`" :style="{ background: colors[c.preset] ?? '#888' }" />
                </span>
              </th>
              <th>{{ t('protoA.net.carriersCol') }}</th>
              <th class="np__c-flag"><span class="tw:sr-only">{{ t('studio.check.title') }}</span></th>
            </tr>
          </thead>
          <tbody v-for="g in groups" :key="g.key">
            <tr v-if="g.key" class="np__grp"><td colspan="5"><span class="legend">{{ g.label }}</span> <bdi dir="ltr" class="q np__grp-n">{{ g.rows.length }}</bdi></td></tr>
            <tr
              v-for="s in g.rows"
              :key="s.station_id"
              class="np__row"
              :class="{ 'np__row--on': studio.selected.includes(s.station_id), 'np__row--primary': studio.primary === s.station_id, 'np__row--off': !s.enabled }"
              tabindex="0"
              :aria-selected="studio.selected.includes(s.station_id)"
              :data-station="s.station_id"
              @click="(e) => pick(s.station_id, e)"
              @contextmenu.prevent="(e) => context(s.station_id, e)"
              @keydown.enter.prevent="(e) => pick(s.station_id, e)"
              @keydown.space.prevent="(e) => studio.select(s.station_id, 'toggle')"
              @keydown.down.prevent="(e) => move(s.station_id, 1, e)"
              @keydown.up.prevent="(e) => move(s.station_id, -1, e)"
            >
              <td class="np__c-sel" @click.stop>
                <input type="checkbox" class="np__chk" :checked="studio.selected.includes(s.station_id)" :aria-label="s.station_id" tabindex="-1" @change="studio.select(s.station_id, 'toggle')" />
              </td>
              <td>
                <span class="np__id">
                  <StationMark :color="colorOf(s)" :hypothetical="s.mount !== 'rooftop'" :off="!s.enabled" />
                  <bdi dir="ltr" class="id">{{ s.station_id }}</bdi>
                </span>
              </td>
              <td class="np__c-mx">
                <span class="np__mx">
                  <span v-for="c in listed" :key="c.id" class="np__mxc" :class="`np__mxc--${cell(s, c.id)}`" :style="{ '--sc': colors[c.preset] ?? '#888' }" :title="`${c.label ?? c.id}: ${t(`protoA.net.cell.${cell(s, c.id)}`)}`" />
                </span>
              </td>
              <td><span class="np__mode" :class="`np__mode--${modeOf(s)}`">{{ t(`protoA.net.modeShort.${modeOf(s)}`) }}</span></td>
              <td class="np__c-flag">
                <span v-if="issueCount.get(s.station_id)?.e" class="np__flag np__flag--bad" :title="t('studio.check.errors', { n: issueCount.get(s.station_id)?.e })">{{ issueCount.get(s.station_id)?.e }}</span>
                <span v-else-if="issueCount.get(s.station_id)?.w" class="np__flag np__flag--warn" :title="t('studio.check.warnings', { n: issueCount.get(s.station_id)?.w })">{{ issueCount.get(s.station_id)?.w }}</span>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-if="!studio.stations.length" class="np__empty">
          <p>{{ studio.config ? t('protoA.net.emptyStations') : t('protoA.net.noExperiment') }}</p>
          <p v-if="studio.config" class="caption">{{ t('protoA.net.emptyHow') }}</p>
        </div>
        <p v-else-if="!shown.length" class="np__empty caption">{{ t('protoA.net.noMatch') }}</p>
        <p class="caption np__hint">{{ t('studio.station.selectHint') }}</p>

        <form class="np__add" :aria-label="t('studio.station.addAt')" @submit.prevent="addAt">
          <span class="fld"><input v-model="at.lat" :placeholder="t('studio.station.lat')" :aria-label="t('studio.station.lat')" inputmode="decimal" data-testid="add-lat" /></span>
          <span class="fld"><input v-model="at.lon" :placeholder="t('studio.station.lon')" :aria-label="t('studio.station.lon')" inputmode="decimal" data-testid="add-lon" /></span>
          <button type="submit" class="btn btn--sm" :disabled="!studio.config || placement.busy.value" :title="t('studio.station.addAt')" data-testid="add-at"><Plus :size="12" />{{ t('studio.station.add') }}</button>
        </form>
        <p v-if="placement.message.value" class="np__msg" role="alert" data-testid="placement-message">{{ placement.message.value }}</p>
      </SheetSection>

      <SheetSection id="net-carriers" :title="t('studio.panel.carriers')" :count="`${studio.selectedCarriers.length}/${d.carriers.value.length}`" flush>
        <ul class="np__carriers" data-testid="carriers-panel">
          <li
            v-for="c in d.carriers.value"
            :key="c.id"
            class="np__car"
            :class="{ 'np__car--on': ia.inspectCarrier.value === c.id, 'np__car--off': c.selected === false }"
            :data-carrier="c.id"
          >
            <input type="checkbox" class="np__chk" :checked="c.selected !== false" :aria-label="`${t('studio.carriers.on')} ${c.label ?? c.id}`" @change="toggleCarrier(c.id, ($event.target as HTMLInputElement).checked)" />
            <button type="button" class="np__car-main" :aria-pressed="ia.inspectCarrier.value === c.id" :title="t('protoA.net.inspectCarrier')" @click="ia.inspect(ia.inspectCarrier.value === c.id ? null : c.id)">
              <span class="np__car-l1">
                <span class="sw" :style="{ background: colors[c.preset] ?? '#888' }" />
                <bdi dir="auto" class="np__car-name">{{ c.label ?? c.id }}</bdi>
                <span v-if="c.custom" class="tag tag--custom">{{ t('studio.carriers.custom') }}</span>
                <span v-if="(design.validation.value?.candidate_6g ?? []).includes(c.id)" class="tag" :title="t('studio.carriers.candidate6g')">{{ t('studio.results.candidate') }}</span>
                <span v-else-if="techById.get(c.preset)?.status === 'assumed'" class="tag tag--warn" :title="t('studio.carriers.assumed')">{{ t('protoA.net.assumed') }}</span>
              </span>
              <span class="np__car-l2">
                <bdi dir="ltr" class="q">{{ ghz(c.frequency_hz) }}<span class="q__u">GHz</span></bdi>
                <bdi dir="ltr" class="q">{{ mhz(c.bandwidth_hz) }}<span class="q__u">MHz</span></bdi>
                <span v-if="c.selected !== false && transmitters(c.id) !== null" :title="t('studio.carriers.stations', { n: transmitters(c.id) })">{{ t('protoA.net.transmitting', { n: transmitters(c.id) }) }}</span>
              </span>
            </button>
            <button type="button" class="ibtn ibtn--sm" :class="{ 'is-on': studio.carrier === c.id }" :disabled="c.selected === false" :aria-label="t('protoA.net.showCarrier')" :title="t('protoA.net.showCarrier')" @click="studio.carrier = c.id"><Eye :size="13" /></button>
          </li>
        </ul>
      </SheetSection>

      <SheetSection id="net-layers" :title="t('protoA.net.layers')">
        <div class="np__layers" role="radiogroup" :aria-label="t('studio.layer')">
          <label v-for="l in layers" :key="l" class="np__layer">
            <input type="radio" name="pa-layer" :value="l" :checked="studio.layer === l" @change="studio.layer = l" />
            <span>{{ t(`studio.layers.${l}`) }}</span>
          </label>
          <p v-if="!layers.length" class="caption np__layer">{{ t('protoA.net.noLayers') }}</p>
        </div>
        <div class="np__opts">
          <label class="np__opt">
            <span>{{ t('studio.display.opacity') }}</span>
            <input v-model.number="studio.rasterOpacity" type="range" min="0.1" max="1" step="0.05" class="np__range" :aria-label="t('studio.display.opacity')" />
            <bdi dir="ltr" class="q">{{ Math.round(studio.rasterOpacity * 100) }}%</bdi>
          </label>
          <div class="np__opt">
            <span>{{ t('studio.display.range') }}</span>
            <div class="seg" role="radiogroup" :aria-label="t('studio.display.range')">
              <button type="button" role="radio" :aria-checked="studio.rangeMode === 'fixed'" @click="studio.rangeMode = 'fixed'">{{ t('protoA.net.rangeFixed') }}</button>
              <button type="button" role="radio" :aria-checked="studio.rangeMode === 'run'" @click="studio.rangeMode = 'run'">{{ t('protoA.net.rangeRun') }}</button>
            </div>
          </div>
          <div class="np__opt">
            <span>{{ t('studio.fill.label') }}</span>
            <div class="seg" role="radiogroup" :aria-label="t('studio.fill.label')">
              <button v-for="f in ['plain', 'height', 'category'] as const" :key="f" type="button" role="radio" :aria-checked="studio.fill === f" @click="studio.fill = f">{{ t(`protoA.net.fill.${f}`) }}</button>
            </div>
          </div>
          <label class="np__opt">
            <span>{{ t('studio.display.sectors') }}</span>
            <input v-model="studio.showSectors" type="checkbox" role="switch" class="tgl" />
          </label>
          <label class="np__opt">
            <span>{{ t('protoA.net.ruleRoofs') }} <bdi v-if="candidates !== null" dir="ltr" class="q np__muted">{{ candidates }}</bdi></span>
            <input v-model="studio.showCandidates" type="checkbox" role="switch" class="tgl" />
          </label>
          <p v-if="d.presentation.data.value?.antenna.half_power_beamwidth_deg" class="caption np__opt-note">{{ t('studio.display.beamwidth', { deg: d.presentation.data.value.antenna.half_power_beamwidth_deg }) }}</p>
        </div>
      </SheetSection>

      <SheetSection id="net-sources" :title="t('protoA.net.sources')" closed>
        <div class="np__sources"><StationSources /></div>
      </SheetSection>
    </div>
  </div>
</template>

<style scoped>
.np {
  display: flex;
  flex-direction: column;
  block-size: 100%;
  min-block-size: 0;
}
.np__head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
  block-size: 30px;
  padding-inline: 10px 4px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.np__count {
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.np__fill {
  flex: 1;
}
.flip:dir(rtl) {
  transform: scaleX(-1);
}
.np__scroll {
  flex: 1;
  min-block-size: 0;
  overflow: auto;
}
.np__tools {
  display: grid;
  gap: 6px;
  padding: 2px 10px 8px;
}
.np__search {
  block-size: 24px;
}
.np__search-i {
  flex: none;
  margin-inline-start: 6px;
  color: rgb(var(--v-theme-ink-3));
}
.np__filters {
  display: flex;
}
.np__filters > button {
  flex: 1;
  justify-content: center;
  padding-inline: 4px;
}
.np__grouped {
  margin: 0;
}
.np__tbl th,
.np__tbl td {
  padding-inline: 4px;
}
.np__tbl th:first-child,
.np__tbl td:first-child {
  padding-inline-start: 10px;
}
.np__c-sel {
  inline-size: 18px;
}
.np__c-flag {
  inline-size: 22px;
  padding-inline-end: 10px;
}
.np__chk {
  display: block;
  inline-size: 13px;
  block-size: 13px;
  margin: 0;
  accent-color: rgb(var(--v-theme-primary));
}
.np__row {
  cursor: pointer;
}
.np__row:hover td {
  background: color-mix(in srgb, rgb(var(--v-theme-ink)) 3.5%, transparent);
}
.np__row--on td {
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 10%, transparent);
}
.np__row--on:hover td {
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 14%, transparent);
}
.np__row--primary td:first-child {
  box-shadow: inset 2px 0 0 rgb(var(--v-theme-primary));
}
.np__row--primary td:first-child:dir(rtl) {
  box-shadow: inset -2px 0 0 rgb(var(--v-theme-primary));
}
.np__row--off .id {
  color: rgb(var(--v-theme-ink-3));
}
.np__row:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: -2px;
}
.np__id {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
}
.np__mx {
  display: inline-flex;
  gap: 2px;
  vertical-align: middle;
}
.np__mxh {
  inline-size: 9px;
  block-size: 3px;
  border-radius: 1px;
}
.np__mxc {
  inline-size: 9px;
  block-size: 9px;
  border-radius: 1px;
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.np__mxc--on {
  background: var(--sc);
  box-shadow: none;
}
.np__mxc--listed {
  box-shadow: inset 0 0 0 1.5px var(--sc);
}
.np__mode {
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.np__mode--explicit {
  color: rgb(var(--v-theme-ink));
  font-weight: 500;
}
.np__mode--empty {
  color: rgb(var(--v-theme-warning));
  font-weight: 500;
}
.np__flag {
  display: inline-grid;
  place-items: center;
  min-inline-size: 16px;
  block-size: 16px;
  padding-inline: 3px;
  border-radius: 2px;
  font-family: var(--ia-mono);
  font-size: 10.5px;
  font-weight: 600;
}
.np__flag--bad {
  color: rgb(var(--v-theme-error));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-error));
}
.np__flag--warn {
  color: rgb(var(--v-theme-warning));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-warning));
}
.np__grp td {
  block-size: 22px;
  background: rgb(var(--v-theme-surface-variant));
}
.np__grp-n {
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.np__empty {
  padding: 10px;
  color: rgb(var(--v-theme-ink-2));
}
.np__hint {
  padding: 6px 10px 0;
}
.np__add {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  gap: 4px;
  padding: 6px 10px 10px;
}
.np__add .fld > input {
  text-align: left;
}
.np__msg {
  margin: 0 10px 8px;
  color: rgb(var(--v-theme-error));
  font-size: var(--ia-fs-caption);
}
.np__carriers {
  padding-block: 0 4px;
}
.np__car {
  display: flex;
  align-items: center;
  gap: 6px;
  min-block-size: 40px;
  padding-inline: 10px 6px;
}
.np__car:hover {
  background: color-mix(in srgb, rgb(var(--v-theme-ink)) 3.5%, transparent);
}
.np__car--on {
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 10%, transparent);
}
.np__car--off .np__car-main {
  opacity: 0.55;
}
.np__car-main {
  display: grid;
  flex: 1;
  min-inline-size: 0;
  gap: 1px;
  padding-block: 4px;
  text-align: start;
}
.np__car-l1,
.np__car-l2 {
  display: flex;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
}
.np__car-l2 {
  gap: 10px;
  padding-inline-start: 14px;
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.np__car-l2 .q {
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-ink-2));
}
.np__car-name {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.np__layers {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 8px;
  padding: 0 10px 6px;
}
.np__layer {
  display: flex;
  align-items: center;
  gap: 6px;
  min-block-size: 24px;
  cursor: pointer;
}
.np__layer input {
  margin: 0;
  accent-color: rgb(var(--v-theme-primary));
}
.np__opts {
  display: grid;
  border-block-start: 1px solid color-mix(in srgb, rgb(var(--v-theme-border)) 70%, transparent);
}
.np__opt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-block-size: 28px;
  padding-inline: 10px;
  color: rgb(var(--v-theme-ink-2));
}
.np__opt-note {
  padding: 2px 10px 0;
}
.np__range {
  flex: 1;
  max-inline-size: 110px;
  accent-color: rgb(var(--v-theme-primary));
}
.np__muted {
  color: rgb(var(--v-theme-ink-3));
}
.np__sources {
  padding: 0 4px;
}
</style>
