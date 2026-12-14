<script setup lang="ts">
/**
 * Where stations come from besides the map (the legacy workspace's "Stations"): the first N roofs of the site rule
 * (with its spacing), a saved run of the area opened as a new experiment (its design rebuilt by the core; refused with
 * the reason when its job keys are not reproduced), the hexagonal distribution of the Planning screen (a labelled
 * preview on the map, added as one edit), stations imported from a file (A4), and clearing the stations. Each is one
 * undoable edit, except opening a run, which creates a new saved experiment. Logic: actions.ts, reasons.ts.
 */
import { ChevronDown, FileUp, FolderOpen, Hexagon, LandPlot, Trash2 } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { checkFromRun } from '@/api/generated/experiments/experiments'
import type { ReopenAnswer } from '@/api/generated/model'
import EngField from '@/components/EngField.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import ObjectivePlanner from '@/features/planning/ObjectivePlanner.vue'
import DistributePanel from '@/features/planning/DistributePanel.vue'
import type { PreviewPoint } from '@/features/planning/distribute'
import { applyStations, refusalText, useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { useStudioLayout } from '@/features/studio/stages'
import { reopenReason, ruleRoofsReason } from '@/features/studio/reasons'
import StationImportDialog from '@/features/studio/StationImportDialog.vue'
import { signature, useStudioStore, type StationRecord } from '@/features/studio/store'
import { minutes } from '@/features/studio/text'
import { useStudioReasons } from '@/features/studio/useReasons'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()
const reasons = useStudioReasons()
const layout = useStudioLayout()
/** the distribution needs a chosen carrier: open the Carriers stage */
function openCarriers(): void {
  layout.stage = 'carriers'
  layout.stageOpen = true
}

const roofs = computed(() => design.validation.value?.dataset?.rule_roofs ?? null)
const count = ref(4)
const n = computed(() => Math.max(1, Math.min(Math.round(count.value || 1), roofs.value ?? 1)))

/** the area's network runs (multi-site runs and site plans), newest first */
const runs = computed(() => (d.runs.data.value ?? []).filter((r) => r.area === studio.config?.area && (r.kind === 'multi_site' || r.kind === 'site_plan')))
const runTitle = (r: { created_utc?: string | null; kind: string; profile?: string | null; stations?: number | null }) => `${minutes(r.created_utc)} · ${r.kind} · ${r.profile ?? ''} · ${r.stations ?? ''}`
const pick = ref<string | null>(null)
const picked = computed(() => runs.value.find((r) => r.run_id === pick.value) ?? null)
const check = ref<ReopenAnswer | null>(null)
watch(pick, async (id) => {
  check.value = null
  if (!id) return
  try {
    const c = await checkFromRun({ run_id: id })
    if (pick.value === id) check.value = c
  } catch {
    /* the check failed: opening reports the reason */
  }
})
const refused = computed(() => {
  const c = check.value
  if (!c || c.reopenable) return null
  const r = refusalText(c.code, c.values as Record<string, unknown>)
  return t(r.key, r.values)
})
/** where the reopened run's radio values come from (bns.app.reopen.run_radio): recorded, or today's baseline */
const radioNote = computed(() => {
  const r = (check.value?.check?.radio ?? null) as { from_today?: string[]; differs_from_baseline?: string[] } | null
  if (!r) return null
  const parts: string[] = []
  if (r.from_today?.length) parts.push(t('studio.reopen.fromToday', { fields: r.from_today.join(', ') }))
  if (r.differs_from_baseline?.length) parts.push(t('studio.reopen.differs', { fields: r.differs_from_baseline.join(', ') }))
  return parts.join(' ') || null
})
async function openRun(): Promise<void> {
  if (!pick.value) return
  if (await actions.openRun(pick.value, t('studio.reopen.name', { run: pick.value.slice(-16) }))) pick.value = null
}

// stations on the suggested roofs (the site rule's roofs), by distribution type: the tallest first (replaces the
// stations) or the hexagonal grid of the Planning screen (U5: a preview on the map, added to the stations as one
// undoable edit to the design it was computed for, applyStations); leaving the hexagonal grid clears its preview
const placeType = ref<'tallest' | 'hexagonal'>('tallest')
const distributing = computed(() => placeType.value === 'hexagonal')
const shownCarrier = computed(() => {
  const c = studio.selectedCarriers.find((x) => x.id === studio.carrier)
  return c ? (c.label ?? c.id) : '—'
})
const distributedFor = ref('')
const distributed = ref<{ ids: string[] } | { refused: string } | null>(null)
function onPreview(points: PreviewPoint[]): void {
  studio.planPreview = points
  distributedFor.value = points.length && studio.config ? signature(studio.config) : ''
}
function onDistributeAdd(stations: Record<string, unknown>[]): void {
  const out = applyStations(studio, distributedFor.value, stations as unknown as StationRecord[])
  distributed.value = out.ok ? { ids: out.added } : { refused: t(`studio.import.refused.${out.reason}`) }
  studio.planPreview = []
  distributedFor.value = ''
}
watch(distributing, (open) => {
  if (!open) studio.planPreview = []
})
// opened from another screen (Network Planning › Approximate placement): the stations sheet shows the distribution
const root = ref<HTMLElement | null>(null)
watch(
  () => studio.request,
  async (r) => {
    if (r !== 'distribute') return
    studio.request = null
    placeType.value = 'hexagonal'
    await nextTick()
    root.value?.querySelector('[data-testid="studio-distribute"]')?.scrollIntoView({ block: 'nearest' })
  },
  { immediate: true },
)

// stations from a file (A4): previewed and placed by the core, added as one undoable edit
const importing = ref(false)
const imported = ref<string[] | null>(null)

function clearStations(): void {
  studio.edit((x) => (x.stations = []))
  studio.select(null)
}
</script>

<template>
  <div ref="root" class="src" data-testid="station-sources">
    <section class="at-sec" data-testid="place-roofs">
      <h3 class="at-sec__title">{{ t('studio.place.roofs') }}</h3>
      <p class="at-note">{{ t('studio.stations.available', { n: roofs ?? '…' }) }}</p>
      <div class="src__types" role="radiogroup" :aria-label="t('studio.place.type')">
        <span class="src__type-label">{{ t('studio.place.type') }}</span>
        <button type="button" role="radio" class="at-tool" :aria-checked="placeType === 'tallest'" data-testid="place-type-tallest" @click="placeType = 'tallest'">{{ t('studio.place.tallest') }}</button>
        <button type="button" role="radio" class="at-tool" :aria-checked="placeType === 'hexagonal'" data-testid="distribute-open" @click="placeType = 'hexagonal'"><Hexagon :size="15" aria-hidden="true" />{{ t('studio.place.hexagonal') }}</button>
      </div>
      <template v-if="placeType === 'tallest'">
        <p class="at-note" data-testid="place-tallest-note">{{ t('studio.place.tallestNote', { spacing: design.validation.value?.dataset?.site_rule?.min_spacing_m ?? '—', k: studio.stations.length }) }}</p>
        <div class="src__row">
          <EngField :model-value="count" :label="t('studio.stations.count')" :step="1" integer testid="rule-count" @commit="(v) => (count = Math.max(1, Math.round(Number(v))))" />
          <ExplainedAction :reason="ruleRoofsReason(roofs, t)">
            <template #default="{ disabled }">
              <button type="button" class="at-btn at-btn--secondary" :disabled="disabled || actions.busy.value" data-testid="rule-place" @click="actions.ruleRoofs(n)">
                <LandPlot :size="15" aria-hidden="true" />{{ t('studio.stations.place') }}
              </button>
            </template>
          </ExplainedAction>
        </div>
      </template>
      <template v-else>
        <p class="at-note" data-testid="place-hexagonal-note">{{ t('studio.place.hexagonalNote', { carrier: shownCarrier, k: studio.stations.length }) }}</p>
        <div class="src__panel" data-testid="studio-distribute">
          <DistributePanel :config="(studio.config as Record<string, unknown> | null) ?? null" :carrier="studio.carrier" :disabled-reason="reasons.carrierTool.value" @add="onDistributeAdd" @preview="onPreview" @need-carrier="openCarriers" />
        </div>
        <p v-if="distributed && 'ids' in distributed" class="at-note src__ok" role="status" data-testid="distribute-done">{{ t('studio.distribute.done', { n: distributed.ids.length, stations: distributed.ids.join(', ') }) }}</p>
        <p v-else-if="distributed && 'refused' in distributed" class="at-note at-note--bad" role="alert" data-testid="distribute-refused">{{ distributed.refused }}</p>
      </template>
      <p v-if="actions.note.value" class="at-note" role="status" data-testid="sources-note">{{ actions.note.value }}</p>
      <p v-if="actions.error.value" class="at-note at-note--bad" role="alert" data-testid="sources-error">{{ actions.error.value }}</p>
    </section>

    <ObjectivePlanner />

    <section class="at-sec">
      <h3 class="at-sec__title">{{ t('studio.reopen.title') }}</h3>
      <v-menu location="bottom start" max-height="420">
        <template #activator="{ props: menu, isActive }">
          <button v-bind="menu" type="button" class="src__select" :class="{ 'src__select--open': isActive }" :aria-label="t('studio.reopen.pick')" data-testid="reopen-pick">
            <span class="src__select-label">{{ t('studio.reopen.pick') }}</span>
            <span class="src__select-row">
              <bdi v-if="picked" dir="ltr" class="src__select-value">{{ runTitle(picked) }}</bdi>
              <span v-else class="src__select-value src__select-value--empty">{{ runs.length ? t('studio.reopen.choose') : t('studio.reopen.none') }}</span>
              <ChevronDown :size="15" aria-hidden="true" class="src__chev" />
            </span>
          </button>
        </template>
        <div class="at-pop src__pop">
          <v-list density="compact" bg-color="transparent" :aria-label="t('studio.reopen.pick')">
            <v-list-item v-for="r in runs" :key="r.run_id" :active="r.run_id === pick" :data-run="r.run_id" @click="pick = r.run_id">
              <bdi dir="ltr" class="src__item">{{ runTitle(r) }}</bdi>
            </v-list-item>
            <v-list-item v-if="!runs.length" disabled :title="t('studio.reopen.none')" />
          </v-list>
        </div>
      </v-menu>
      <p v-if="check?.reopenable && check.check" class="at-note src__ok" data-testid="reopen-ok">{{ t('studio.reopen.exact', { n: check.check.recorded }) }}</p>
      <p v-if="radioNote" class="at-note at-note--warn" data-testid="reopen-radio">{{ radioNote }}</p>
      <p v-if="check?.classification" class="at-note" data-testid="reopen-class">{{ t('studio.reopen.classified', { label: check.classification.label }) }}</p>
      <p v-if="refused" class="at-note at-note--bad" role="alert" data-testid="reopen-refused">{{ refused }}</p>
      <p v-if="check?.invalid_reason" class="at-note at-note--warn">{{ t('studio.reopen.invalid', { reason: check.invalid_reason }) }}</p>
      <div class="src__actions">
        <ExplainedAction :reason="reopenReason(pick, refused, t)">
          <template #default="{ disabled }">
            <button type="button" class="at-btn at-btn--secondary" :disabled="disabled || actions.busy.value" data-testid="reopen-open" @click="openRun"><FolderOpen :size="15" aria-hidden="true" />{{ t('studio.reopen.open') }}</button>
          </template>
        </ExplainedAction>
      </div>
      <p class="at-note">{{ t('studio.reopen.note') }}</p>
    </section>

    <section class="at-sec">
      <h3 class="at-sec__title">{{ t('studio.stations.more') }}</h3>
      <div class="src__actions">
        <ExplainedAction :reason="reasons.stationImport.value">
          <template #default="{ disabled }">
            <button type="button" class="at-btn at-btn--secondary" :disabled="disabled" data-testid="station-import-open" @click="importing = true"><FileUp :size="15" aria-hidden="true" />{{ t('studio.import.open') }}</button>
          </template>
        </ExplainedAction>
      </div>
      <p v-if="imported" class="at-note src__ok" role="status" data-testid="station-import-done">{{ t('studio.import.done', { n: imported.length, stations: imported.join(', ') }) }}</p>
      <StationImportDialog v-model:open="importing" @imported="(ids) => (imported = ids)" />
      <div class="src__actions">
        <button type="button" class="at-btn at-btn--danger" :disabled="!studio.stations.length" data-testid="stations-clear" @click="clearStations"><Trash2 :size="15" aria-hidden="true" />{{ t('studio.stations.clear') }}</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.src {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
}
.src__row {
  display: grid;
  grid-template-columns: 7rem auto;
  justify-content: start;
  align-items: end;
  gap: 8px;
}
.src__types {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.src__type-label {
  margin-inline-end: 4px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.src__select-value--empty {
  color: rgb(var(--v-theme-ink-3));
}
.src__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.src__actions .at-btn {
  white-space: normal;
  block-size: auto;
  min-block-size: 34px;
  padding-block: 6px;
  text-align: start;
}
.src__ok {
  color: rgb(var(--v-theme-success));
}
.src__panel {
  padding: 12px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.src__select {
  display: grid;
  gap: 2px;
  inline-size: 100%;
  padding: 6px 10px;
  border-radius: 8px;
  text-align: start;
  background: rgb(var(--v-theme-surface-sunken));
  border: 1px solid rgb(var(--v-theme-field-border));
  transition: border-color 120ms ease-out;
}
.src__select:hover,
.src__select--open {
  border-color: rgb(var(--v-theme-ink-2));
}
.src__select-label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.src__select-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.src__select-value {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  font-size: 0.8125rem;
  white-space: nowrap;
  text-overflow: ellipsis;
  text-align: start;
  font-variant-numeric: tabular-nums;
}
.src__chev {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.src__item {
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
}
/* a long list scrolls inside its popover (it never runs past the window) */
.src__pop {
  max-block-size: min(420px, calc(100dvh - 96px));
  overflow: auto;
  overscroll-behavior: contain;
}
</style>
