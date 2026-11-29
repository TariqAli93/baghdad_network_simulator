<script setup lang="ts">
/**
 * Stage 2, Stations (issue 8): the stations grouped by state (on air, switched off), filtered by name, selected one
 * at a time or several (checkbox or Ctrl: toggle; Shift: a range in the order shown). A row carries what tells the
 * stations apart: the carriers it transmits on (scenario colours, from the core's on-carrier rule), its power, own
 * carriers, open issues. Below: adding by coordinates (the keyboard alternative to the map; the core places it) and
 * placing on the site rule's roofs.
 */
import { Plus, Search, TowerControl } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { usePlacement } from '@/features/studio/placement'
import { onCarrier, useStudioStore, type StationRecord } from '@/features/studio/store'
import { ghz } from '@/lib/format'

import EngField from '../ui/EngField.vue'
import IssueList from '../ui/Issues.vue'
import StateBlock from '../ui/StateBlock.vue'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()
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
const matches = (s: StationRecord) => !filter.value.trim() || s.station_id.toLowerCase().includes(filter.value.trim().toLowerCase()) || (s.building_id ?? '').toLowerCase().includes(filter.value.trim().toLowerCase())
const groups = computed(() => {
  const shown = studio.stations.filter(matches)
  return [
    { id: 'on', title: t('protoB.stations.onAir'), list: shown.filter((s) => s.enabled) },
    { id: 'off', title: t('protoB.stations.off'), list: shown.filter((s) => !s.enabled) },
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

const at = ref<{ lat: number | null; lon: number | null }>({ lat: null, lon: null })
async function addAt(): Promise<void> {
  if (at.value.lat !== null && at.value.lon !== null) await placement.add(at.value.lon, at.value.lat)
}
const roofs = computed(() => design.validation.value?.dataset?.rule_roofs ?? null)
const count = ref<number>(4)
</script>

<template>
  <div class="ss" data-testid="b-stations-sheet">
    <div class="ss__bar">
      <label class="b-search">
        <Search :size="15" aria-hidden="true" />
        <input :value="filter" type="search" :placeholder="t('protoB.stations.filter')" :aria-label="t('protoB.stations.filter')" @input="filter = ($event.target as HTMLInputElement).value" />
      </label>
      <span v-if="studio.selected.length" class="ss__sel">
        {{ t('protoB.stations.selected', { n: studio.selected.length }) }}
        <button type="button" class="b-link" @click="studio.select(null)">{{ t('studio.bulk.clear') }}</button>
      </span>
    </div>

    <StateBlock v-if="!studio.config" kind="loading" :title="t('common.loading')" compact class="tw:mx-4" />
    <StateBlock v-else-if="!studio.stations.length" kind="empty" :title="t('protoB.stations.none')" :text="t('protoB.stations.noneText')" class="tw:mx-4">
      <button type="button" class="b-btn b-btn--primary" @click="studio.tool = 'add'"><TowerControl :size="15" />{{ t('studio.tools.add') }}</button>
    </StateBlock>
    <p v-else-if="!groups.length" class="b-note tw:px-4">{{ t('protoB.stations.noMatch', { q: filter }) }}</p>

    <div v-for="g in groups" :key="g.id" class="ss__group" :data-group="g.id">
      <h3 class="ss__gtitle">{{ g.title }} <span class="b-num">{{ g.list.length }}</span></h3>
      <ul role="listbox" aria-multiselectable="true" :aria-label="g.title" class="ss__list" data-testid="b-station-list">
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
        >
          <input
            type="checkbox"
            class="row__check"
            :checked="studio.selected.includes(s.station_id)"
            :aria-label="t('protoB.stations.toggle', { station: s.station_id })"
            tabindex="-1"
            @click.stop="studio.select(s.station_id, 'toggle')"
          />
          <span class="row__dot" :class="{ 'row__dot--hypo': s.mount !== 'rooftop', 'row__dot--off': !s.enabled }" :style="{ '--stn': siteColors[(indexOf.get(s.station_id) ?? 0) % siteColors.length] }" aria-hidden="true" />
          <span class="row__idblock">
            <bdi dir="ltr" class="row__id">{{ s.station_id }}</bdi>
            <bdi dir="ltr" class="row__power">{{ power(s) }}<span class="row__unit">dBm</span></bdi>
          </span>
          <span class="row__carriers">
            <span v-for="c in carriersOf(s)" :key="c.id" class="row__carrier" :class="{ 'row__carrier--off': !c.on }" :title="`${c.id}${c.on ? '' : ` · ${t('protoB.stations.notOn')}`}`">
              <span class="row__sw" :style="{ background: c.on ? c.color : 'transparent', borderColor: c.color }" aria-hidden="true" /><bdi dir="ltr">{{ c.ghz }}</bdi>
            </span>
          </span>
          <span class="row__meta">
            <span v-if="s.carriers != null" class="b-tag" :title="s.carriers.length ? t('studio.station.modeExplicit') : t('protoB.stations.explicitEmpty')">{{ s.carriers.length ? t('protoB.stations.own') : t('protoB.stations.none0') }}</span>
            <span v-if="s.mount !== 'rooftop'" class="b-tag b-tag--warn">{{ t('protoB.stations.hypo') }}</span>
            <span v-if="flagged.get(s.station_id)?.errors" class="row__flag row__flag--bad" :title="t('protoB.stations.errors', { n: flagged.get(s.station_id)?.errors })">!</span>
            <span v-else-if="flagged.get(s.station_id)?.warnings" class="row__flag" :title="t('protoB.stations.warnings', { n: flagged.get(s.station_id)?.warnings })">!</span>
          </span>
        </li>
      </ul>
    </div>

    <section class="b-sec">
      <h3 class="b-sec__title">{{ t('studio.station.addAt') }}</h3>
      <form class="ss__add" @submit.prevent="addAt">
        <EngField :model-value="at.lat" :label="t('studio.station.lat')" unit="°N" :step="0.0001" testid="b-add-lat" @commit="(v) => (at.lat = Number(v))" />
        <EngField :model-value="at.lon" :label="t('studio.station.lon')" unit="°E" :step="0.0001" testid="b-add-lon" @commit="(v) => (at.lon = Number(v))" />
        <button type="submit" class="b-btn b-btn--secondary ss__addbtn" :disabled="placement.busy.value || at.lat === null || at.lon === null"><Plus :size="15" />{{ t('studio.station.add') }}</button>
      </form>
      <p v-if="placement.message.value" class="b-note b-note--bad" role="alert">{{ placement.message.value }}</p>
    </section>

    <section class="b-sec">
      <h3 class="b-sec__title">{{ t('protoB.stations.rule') }}</h3>
      <div class="ss__add">
        <EngField :model-value="count" :label="t('studio.stations.count')" :step="1" integer @commit="(v) => (count = Math.max(1, Math.round(Number(v))))" />
        <span />
        <button type="button" class="b-btn b-btn--secondary ss__addbtn" :disabled="actions.busy.value || !roofs" @click="actions.ruleRoofs(Math.min(count, roofs ?? count))">{{ t('studio.stations.ruleRoofs', { n: roofs ?? '…' }) }}</button>
      </div>
      <p class="b-note">{{ t('protoB.stations.ruleNote') }}</p>
      <p v-if="actions.note.value" class="b-note b-note--warn" role="status">{{ actions.note.value }}</p>
      <IssueList :errors="design.errors.value.filter((e) => !!e.station)" :warnings="[]" />
    </section>
  </div>
</template>

<style scoped>
.ss {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
  padding-block-end: 8px;
}
.ss__bar {
  position: sticky;
  inset-block-start: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px 8px;
  background: rgb(var(--v-theme-surface));
}
.ss__sel {
  display: inline-flex;
  gap: 8px;
  flex: none;
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.ss__group {
  padding-inline: 8px;
}
.ss__gtitle {
  display: flex;
  align-items: baseline;
  gap: 6px;
  padding: 10px 8px 4px;
  font-size: 12px;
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
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: -2px;
}
.row__check {
  inline-size: 16px;
  block-size: 16px;
  accent-color: rgb(var(--v-theme-ink));
  flex: none;
  cursor: pointer;
}
.row__dot {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  flex: none;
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
.row__idblock {
  display: grid;
  inline-size: 64px;
  flex: none;
  line-height: 1.25;
}
.row__id {
  justify-self: start;
  max-inline-size: 100%;
  font-size: 14px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.row--off .row__id {
  color: rgb(var(--v-theme-ink-2));
  font-weight: 500;
}
.row__carriers {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 7px;
  flex: 1;
  min-inline-size: 0;
}
.row__carrier {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
}
.row__carrier--off {
  color: rgb(var(--v-theme-ink-3));
  text-decoration: line-through;
}
.row__sw {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  border: 1.5px solid;
  flex: none;
}
.row__meta {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
}
.row__power {
  justify-self: start;
  font-size: 12px;
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.row__unit {
  margin-inline-start: 2px;
  font-size: 11px;
  color: rgb(var(--v-theme-ink-3));
}
.row__flag {
  display: grid;
  place-items: center;
  inline-size: 18px;
  block-size: 18px;
  border-radius: 50%;
  font-size: 12px;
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
  grid-template-columns: 1fr 1fr auto;
  align-items: end;
  gap: 8px;
}
.ss__addbtn {
  block-size: 34px;
}
</style>
