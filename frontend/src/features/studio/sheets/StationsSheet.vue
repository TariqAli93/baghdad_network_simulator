<script setup lang="ts">
/**
 * Stage 2, Stations (issue 8): the stations grouped by state (on air, switched off), filtered by name or building,
 * selected one at a time or several (checkbox or Ctrl: toggle; Shift: a range in the order shown). A row carries what
 * tells stations apart: the carriers it transmits on (scenario colours, the core's on-carrier rule), its power, own
 * carriers, hypothetical mount and open issues. Below: adding by coordinates (the keyboard alternative to the map; the
 * core places it) and the other sources of stations.
 */
import { Plus, Search, TowerControl } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import EngField from '@/components/EngField.vue'
import StateBlock from '@/components/StateBlock.vue'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import IssueList from '@/features/studio/IssueList.vue'
import { usePlacement } from '@/features/studio/placement'
import StationSources from '@/features/studio/sheets/StationSources.vue'
import { onCarrier, useStudioStore, type StationRecord } from '@/features/studio/store'
import { ghz } from '@/lib/format'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const placement = usePlacement()

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const siteColors = computed(() => d.presentation.data.value?.site_colors ?? ['#2a6f97'])
const filter = ref('')
const flagged = computed(() => {
  const m = new Map<string, { errors: number; warnings: number }>()
  for (const e of design.errors.value) if (e.station) m.set(e.station, { errors: (m.get(e.station)?.errors ?? 0) + 1, warnings: m.get(e.station)?.warnings ?? 0 })
  for (const w of design.warnings.value) if (w.station) m.set(w.station, { errors: m.get(w.station)?.errors ?? 0, warnings: (m.get(w.station)?.warnings ?? 0) + 1 })
  return m
})
const indexOf = computed(() => new Map(studio.stations.map((s, i) => [s.station_id, i])))
const query = computed(() => filter.value.trim().toLowerCase())
const matches = (s: StationRecord) => !query.value || s.station_id.toLowerCase().includes(query.value) || (s.building_id ?? '').toLowerCase().includes(query.value)
const groups = computed(() => {
  const shown = studio.stations.filter(matches)
  return [
    { id: 'on', title: t('studio.stations.onAir'), list: shown.filter((s) => s.enabled) },
    { id: 'off', title: t('studio.stations.offAir'), list: shown.filter((s) => !s.enabled) },
  ].filter((g) => g.list.length)
})
const order = computed(() => groups.value.flatMap((g) => g.list.map((s) => s.station_id)))

/** the carriers a row lists: the selected ones and any of the station's own (the inspector's rule) */
function carriersOf(s: StationRecord) {
  return d.carriers.value
    .filter((c) => c.selected !== false || (s.carriers ?? []).some((e) => e.carrier_id === c.id))
    .map((c) => ({ id: c.id, ghz: ghz(c.frequency_hz), color: colors.value[c.preset] ?? '#888', on: !!onCarrier(s, c.id) }))
}
function power(s: StationRecord): string {
  if (s.carriers == null) return `${s.tx_power_dbm}`
  const vals = [...new Set(s.carriers.filter((c) => c.enabled).map((c) => c.tx_power_dbm))]
  if (!vals.length) return '—'
  return vals.length === 1 ? `${vals[0]}` : `${Math.min(...vals)}–${Math.max(...vals)}`
}

function pick(id: string, e: MouseEvent | KeyboardEvent): void {
  if (e.shiftKey && studio.primary) {
    const a = order.value.indexOf(studio.primary)
    const b = order.value.indexOf(id)
    if (a >= 0 && b >= 0) {
      const span = order.value.slice(Math.min(a, b), Math.max(a, b) + 1)
      studio.selected = [...studio.selected.filter((x) => !span.includes(x)), ...(a <= b ? span : span.reverse())]
      return
    }
  }
  studio.select(id, e.ctrlKey || e.metaKey ? 'toggle' : 'replace')
}
/** arrow keys move between the rows in the order shown */
function onRowKey(e: KeyboardEvent): void {
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
  const rows = [...((e.currentTarget as HTMLElement).closest('[data-testid="station-list"]')?.querySelectorAll<HTMLElement>('[role="option"]') ?? [])]
  const i = rows.indexOf(e.currentTarget as HTMLElement)
  const next = rows[i + (e.key === 'ArrowDown' ? 1 : -1)]
  if (next) {
    e.preventDefault()
    next.focus()
  }
}

const at = ref<{ lat: number | null; lon: number | null }>({ lat: null, lon: null })
const missingAt = ref(false)
const mount = ref<'auto' | 'rooftop' | 'hypothetical'>('auto')
const groundHeight = ref<number | null>(null)
const chosenCarriers = ref<string[]>([])
const explicitChoice = ref(false)
const carrierIds = computed(() => explicitChoice.value ? chosenCarriers.value.filter((id) => studio.selectedCarriers.some((c) => c.id === id)) : studio.selectedCarriers.filter((c) => c.id === studio.carrier).map((c) => c.id))
function toggleCarrier(id: string, on: boolean): void {
  chosenCarriers.value = on ? [...new Set([...carrierIds.value, id])] : carrierIds.value.filter((c) => c !== id)
  explicitChoice.value = true
}
async function addAt(): Promise<void> {
  missingAt.value = at.value.lat === null || at.value.lon === null
  if (!missingAt.value) await placement.add(at.value.lon!, at.value.lat!, { mount: mount.value, ground_height_m: groundHeight.value, carrier_ids: carrierIds.value })
}
</script>

<template>
  <div class="ss" data-testid="stations-sheet">
    <div class="ss__bar">
      <label class="ss__search">
        <Search :size="15" aria-hidden="true" />
        <input :value="filter" type="search" :placeholder="t('studio.stations.filter')" :aria-label="t('studio.stations.filter')" data-testid="station-filter" @input="filter = ($event.target as HTMLInputElement).value" />
      </label>
      <span v-if="studio.selected.length" class="ss__sel" role="status">
        {{ t('studio.stations.selected', { n: studio.selected.length }) }}
        <button type="button" class="at-link" @click="studio.select(null)">{{ t('studio.bulk.clear') }}</button>
      </span>
    </div>

    <StateBlock v-if="!studio.config" kind="loading" :title="t('common.loading')" compact class="ss__state" />
    <StateBlock v-else-if="!studio.stations.length" kind="empty" :title="t('studio.stations.empty')" :text="t('studio.stations.emptyText')" compact class="ss__state">
      <button type="button" class="at-btn at-btn--primary at-btn--sm" @click="studio.tool = 'add'"><TowerControl :size="15" aria-hidden="true" />{{ t('studio.tools.add') }}</button>
    </StateBlock>
    <p v-else-if="!groups.length" class="at-note ss__nomatch" role="status">{{ t('studio.stations.noMatch', { q: filter }) }}</p>

    <div class="ss__groups" data-testid="station-list">
      <div v-for="g in groups" :key="g.id" class="ss__group" :data-group="g.id">
        <h3 :id="`stations-${g.id}`" class="ss__gtitle">{{ g.title }} <span class="num">{{ g.list.length }}</span></h3>
        <ul role="listbox" aria-multiselectable="true" :aria-labelledby="`stations-${g.id}`" class="ss__list">
          <li
            v-for="s in g.list"
            :key="s.station_id"
            role="option"
            tabindex="0"
            class="row"
            :class="{ 'row--on': studio.selected.includes(s.station_id), 'row--primary': studio.primary === s.station_id, 'row--off': !s.enabled }"
            :aria-selected="studio.selected.includes(s.station_id)"
            :data-station="s.station_id"
            @click="(e) => pick(s.station_id, e)"
            @keydown.enter.prevent="(e) => pick(s.station_id, e)"
            @keydown.space.prevent="(e) => pick(s.station_id, e)"
            @keydown="onRowKey"
          >
            <input
              type="checkbox"
              class="row__check"
              :checked="studio.selected.includes(s.station_id)"
              :aria-label="t('studio.stations.toggle', { station: s.station_id })"
              tabindex="-1"
              @click.stop="studio.select(s.station_id, 'toggle')"
            />
            <span class="row__dot" :class="{ 'row__dot--hypo': s.mount !== 'rooftop', 'row__dot--off': !s.enabled }" :style="{ '--stn': siteColors[(indexOf.get(s.station_id) ?? 0) % siteColors.length] }" aria-hidden="true" />
            <span class="row__id-block">
              <bdi dir="ltr" class="row__id">{{ s.station_id }}</bdi>
              <bdi dir="ltr" class="row__power">{{ power(s) }}<span class="row__unit">dBm</span></bdi>
            </span>
            <span class="row__carriers">
              <span v-for="c in carriersOf(s)" :key="c.id" class="row__carrier" :class="{ 'row__carrier--off': !c.on }" :title="`${c.id}${c.on ? '' : ` · ${t('studio.stations.notOn')}`}`">
                <span class="row__sw" :style="{ background: c.on ? c.color : 'transparent', borderColor: c.color }" aria-hidden="true" /><bdi dir="ltr">{{ c.ghz }}</bdi>
              </span>
            </span>
            <span class="row__meta">
              <span v-if="s.carriers != null" class="at-tag" :title="s.carriers.length ? t('studio.station.modeExplicit') : t('studio.stations.explicitEmpty')">{{ s.carriers.length ? t('studio.stations.own') : t('studio.stations.noCarrier') }}</span>
              <span v-if="s.mount !== 'rooftop'" class="at-tag at-tag--warn">{{ t('studio.stations.hypo') }}</span>
              <span v-if="flagged.get(s.station_id)?.errors" class="row__flag row__flag--bad" :title="t('studio.stations.errors', { n: flagged.get(s.station_id)?.errors })" role="img" :aria-label="t('studio.stations.errors', { n: flagged.get(s.station_id)?.errors })">!</span>
              <span v-else-if="flagged.get(s.station_id)?.warnings" class="row__flag" :title="t('studio.stations.warnings', { n: flagged.get(s.station_id)?.warnings })" role="img" :aria-label="t('studio.stations.warnings', { n: flagged.get(s.station_id)?.warnings })">!</span>
            </span>
          </li>
        </ul>
      </div>
    </div>

    <section v-if="studio.config" class="at-sec">
      <h3 class="at-sec__title">{{ t('studio.station.addAt') }}</h3>
      <p class="at-note">{{ t('studio.manual.mapCarrier') }}</p>
      <form class="ss__add" @submit.prevent="addAt">
        <EngField :model-value="at.lat" :label="t('studio.station.lat')" unit="°N" :step="0.0001" testid="add-lat" @commit="(v) => (at.lat = Number(v))" />
        <EngField :model-value="at.lon" :label="t('studio.station.lon')" unit="°E" :step="0.0001" testid="add-lon" @commit="(v) => (at.lon = Number(v))" />
        <label class="at-note">{{ t('studio.manual.mount') }}
          <select v-model="mount" class="manual-select">
            <option value="auto">{{ t('studio.manual.auto') }}</option>
            <option value="rooftop">{{ t('studio.manual.roof') }}</option>
            <option value="hypothetical">{{ t('studio.manual.ground') }}</option>
          </select>
        </label>
        <EngField v-if="mount === 'hypothetical'" :model-value="groundHeight" :label="t('studio.manual.groundHeight')" unit="m" :step="0.5" @commit="(v) => (groundHeight = Number(v))" />
        <fieldset class="manual-carriers">
          <legend>{{ t('studio.manual.carrierMembership') }}</legend>
          <label v-for="c in studio.selectedCarriers" :key="c.id"><input type="checkbox" :checked="carrierIds.includes(c.id)" @change="toggleCarrier(c.id, ($event.target as HTMLInputElement).checked)" /> <bdi>{{ c.label ?? c.id }}</bdi> · {{ ghz(c.frequency_hz) }} GHz</label>
        </fieldset>
        <button type="submit" class="at-btn at-btn--secondary ss__addbtn" :disabled="placement.busy.value || (mount === 'hypothetical' && !(groundHeight && groundHeight > 0))" data-testid="add-at"><Plus :size="15" aria-hidden="true" />{{ t('studio.station.add') }}</button>
      </form>
      <p v-if="missingAt" class="at-note at-note--bad" role="alert">{{ t('studio.station.bothNeeded') }}</p>
      <p v-if="placement.message.value" class="at-note at-note--bad" role="alert" data-testid="placement-message">{{ placement.message.value }}</p>
      <p class="at-note">{{ t('studio.manual.requirementsNote') }}</p>
      <IssueList :errors="design.errors.value.filter((e) => !!e.station)" :warnings="design.warnings.value.filter((w) => !!w.station)" />
    </section>

    <StationSources v-if="studio.config" />
  </div>
</template>

<style scoped>
.manual-select { display: block; width: 100%; color: inherit; border: 1px solid rgb(var(--v-theme-border)); border-radius: 6px; padding: 6px; }
.manual-carriers { grid-column: 1 / -1; display: grid; gap: 5px; border: 1px solid rgb(var(--v-theme-border)); border-radius: 6px; padding: 8px; font-size: 0.75rem; }

.ss {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
}
.ss__bar {
  position: sticky;
  inset-block-start: 0;
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px 8px;
  background: rgb(var(--v-theme-surface));
}
.ss__search {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  block-size: 34px;
  padding-inline: 10px;
  border-radius: 8px;
  color: rgb(var(--v-theme-ink-3));
  background: rgb(var(--v-theme-surface-sunken));
  border: 1px solid rgb(var(--v-theme-field-border));
  transition: border-color 120ms ease-out, box-shadow 120ms ease-out;
}
.ss__search:hover {
  border-color: rgb(var(--v-theme-ink-2));
}
.ss__search:focus-within {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
}
.ss__search input {
  flex: 1;
  min-inline-size: 0;
  border: 0;
  outline: none;
  background: transparent;
  color: rgb(var(--v-theme-ink));
  font: inherit;
  font-size: 0.875rem;
}
.ss__search input:focus-visible {
  outline: none;
}
.ss__sel {
  display: inline-flex;
  flex: none;
  gap: 8px;
  font-size: 0.8125rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.ss__state {
  margin: 4px 16px 12px;
}
.ss__nomatch {
  padding-inline: 16px;
}
.ss__groups {
  display: grid;
  padding-block-end: 4px;
}
.ss__group {
  padding-inline: 8px;
}
.ss__gtitle {
  display: flex;
  align-items: baseline;
  gap: 6px;
  padding: 10px 8px 4px;
  font-size: 0.75rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-3));
}
.ss__list {
  display: grid;
  gap: 2px;
}
.row {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  min-block-size: 44px;
  padding-inline: 8px 10px;
  border-radius: 8px;
  cursor: pointer;
  transition: background-color 120ms ease-out;
}
.row:hover {
  background: rgba(var(--v-theme-ink), 0.045);
}
.row--on,
.row--on:hover {
  background: rgb(var(--v-theme-selected-bg));
}
.row--primary::before {
  content: '';
  position: absolute;
  inset-block: 8px;
  inset-inline-start: 0;
  inline-size: 3px;
  border-radius: 2px;
  background: rgb(var(--v-theme-ink));
}
.row:focus-visible {
  outline-offset: -2px;
}
.row__check {
  flex: none;
  inline-size: 16px;
  block-size: 16px;
  accent-color: rgb(var(--v-theme-ink));
  cursor: pointer;
}
.row__dot {
  flex: none;
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  background: var(--stn);
  box-shadow: 0 0 0 2px rgb(var(--v-theme-surface)), 0 0 0 3px rgb(var(--v-theme-border-strong));
}
.row__dot--hypo {
  background: transparent;
  border: 2px dashed var(--stn);
}
.row__dot--off {
  background: transparent;
  border: 2px solid rgb(var(--v-theme-ink-3));
}
.row__id-block {
  display: grid;
  flex: none;
  inline-size: 68px;
  line-height: 1.25;
}
.row__id {
  justify-self: start;
  max-inline-size: 100%;
  overflow: hidden;
  font-size: 0.875rem;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}
.row--off .row__id {
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.row__power {
  justify-self: start;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.row__unit {
  margin-inline-start: 2px;
  font-size: 0.6875rem;
  color: rgb(var(--v-theme-ink-3));
}
.row__carriers {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: 4px 7px;
  min-inline-size: 0;
}
.row__carrier {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
}
.row__carrier--off {
  color: rgb(var(--v-theme-ink-3));
  text-decoration: line-through;
}
.row__sw {
  flex: none;
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  border: 1.5px solid;
}
.row__meta {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
}
.row__flag {
  display: grid;
  place-items: center;
  inline-size: 18px;
  block-size: 18px;
  border-radius: 50%;
  font-size: 0.75rem;
  font-weight: 700;
  color: rgb(var(--v-theme-warning));
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-warning));
}
.row__flag--bad {
  color: rgb(var(--v-theme-error));
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-error));
}
.ss__add {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  align-items: end;
  gap: 8px;
}
.ss__addbtn {
  block-size: 34px;
}
</style>
