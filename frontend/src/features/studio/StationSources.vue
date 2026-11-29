<script setup lang="ts">
/**
 * Where stations come from besides the map (legacy workspace, "Stations"): place on the first N roofs of the site rule
 * (with its spacing), open a saved run of the area as a new experiment (its design rebuilt by the core; refused with
 * the reason when its job keys are not reproduced), or clear the stations. Each is one undoable edit, except opening a
 * run, which creates a new saved experiment.
 */
import { FileUp, FolderOpen, Hexagon, LandPlot, Trash2 } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { checkFromRun } from '@/api/generated/experiments/experiments'
import type { ReopenAnswer } from '@/api/generated/model'
import ExplainedAction from '@/components/ExplainedAction.vue'
import DistributePanel from '@/features/planning/DistributePanel.vue'
import type { PreviewPoint } from '@/features/planning/distribute'
import { applyStations, refusalText, useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { reopenReason, ruleRoofsReason } from '@/features/studio/reasons'
import StationImportDialog from '@/features/studio/StationImportDialog.vue'
import { signature, useStudioStore, type StationRecord } from '@/features/studio/store'
import { useStudioReasons } from '@/features/studio/useReasons'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()
const ui = useUiStore()
const reasons = useStudioReasons()

const roofs = computed(() => design.validation.value?.dataset?.rule_roofs ?? null)
const count = ref('4')
const n = computed(() => Math.max(1, Math.min(Math.round(Number(count.value) || 1), roofs.value ?? 1)))

/** the area's network runs (multi-site runs and site plans), newest first */
const runs = computed(() => (d.runs.data.value ?? []).filter((r) => r.area === studio.config?.area && (r.kind === 'multi_site' || r.kind === 'site_plan')))
const pick = ref<string | null>(null)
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

// distribute stations (U5, the Planning screen's panel): a suggestion drawn as a preview on the map, added as one
// undoable edit to the design it was computed for (applyStations); closing it clears the preview
const distributing = ref(false)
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
// opened from another screen (Network Planning › Approximate placement): the left panel shows the distribution
const root = ref<HTMLElement | null>(null)
watch(
  () => studio.request,
  async (r) => {
    if (r !== 'distribute') return
    studio.request = null
    distributing.value = true
    ui.panel('studio', 'left').collapsed = false
    await nextTick()
    root.value?.querySelector('[data-testid="studio-distribute"]')?.scrollIntoView({ block: 'nearest' })
  },
  { immediate: true },
)

// stations from a file (A4): previewed and placed by the core, added as one undoable edit
const importing = ref(false)
const imported = ref<string[] | null>(null)

async function openRun(): Promise<void> {
  if (!pick.value) return
  if (await actions.openRun(pick.value, t('studio.reopen.name', { run: pick.value.slice(-16) }))) pick.value = null
}
</script>

<template>
  <section ref="root" class="tw:mx-3 tw:mb-3 tw:grid tw:gap-2 tw:border-t tw:border-line tw:pt-3" data-testid="station-sources">
    <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.stations.sources') }}</h3>
    <div class="tw:grid tw:grid-cols-[5rem_1fr] tw:items-end tw:gap-1.5">
      <v-text-field v-model="count" type="number" :label="t('studio.stations.count')" :min="1" :max="roofs ?? undefined" dir="ltr" data-testid="rule-count" />
      <ExplainedAction :reason="ruleRoofsReason(roofs, t)" block>
        <v-btn variant="outlined" height="36" class="tw:flex-1" :prepend-icon="LandPlot" :disabled="!roofs || actions.busy.value" :loading="actions.busy.value" data-testid="rule-place" @click="actions.ruleRoofs(n)">
          {{ t('studio.stations.ruleRoofs', { n: roofs ?? 0 }) }}
        </v-btn>
      </ExplainedAction>
    </div>
    <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.stations.ruleNote', { spacing: design.validation.value?.dataset?.site_rule?.min_spacing_m ?? '—' }) }}</p>

    <v-select
      v-model="pick"
      :items="runs.map((r) => ({ value: r.run_id, title: `${(r.created_utc ?? '').slice(0, 16).replace('T', ' ')} · ${r.kind} · ${r.profile ?? ''} · ${r.stations}` }))"
      :label="t('studio.reopen.pick')"
      :no-data-text="t('studio.reopen.none')"
      clearable
      dir="ltr"
      data-testid="reopen-pick"
    />
    <p v-if="check?.reopenable && check.check" class="tw:text-2xs tw:text-ok" data-testid="reopen-ok">{{ t('studio.reopen.exact', { n: check.check.recorded }) }}</p>
    <p v-if="radioNote" class="tw:text-2xs tw:text-warn" data-testid="reopen-radio">{{ radioNote }}</p>
    <p v-if="check?.classification" class="tw:text-2xs tw:text-ink-2" data-testid="reopen-class">{{ t('studio.reopen.classified', { label: check.classification.label }) }}</p>
    <p v-if="refused" class="tw:text-2xs tw:text-bad" role="alert" data-testid="reopen-refused">{{ refused }}</p>
    <p v-if="check?.invalid_reason" class="tw:text-2xs tw:text-warn">{{ t('studio.reopen.invalid', { reason: check.invalid_reason }) }}</p>
    <ExplainedAction :reason="reopenReason(pick, refused, t)" block>
      <v-btn variant="outlined" class="tw:flex-1" :prepend-icon="FolderOpen" :disabled="!pick || !!refused || actions.busy.value" :loading="actions.busy.value" data-testid="reopen-open" @click="openRun">
        {{ t('studio.reopen.open') }}
      </v-btn>
    </ExplainedAction>
    <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.reopen.note') }}</p>

    <v-btn variant="outlined" :prepend-icon="Hexagon" :aria-expanded="distributing" data-testid="distribute-open" @click="distributing = !distributing">
      {{ distributing ? t('studio.distribute.close') : t('studio.distribute.open') }}
    </v-btn>
    <div v-if="distributing" class="tw:rounded-control tw:border tw:border-line tw:p-2" data-testid="studio-distribute">
      <DistributePanel :config="(studio.config as Record<string, unknown> | null) ?? null" :carrier="studio.carrier" :disabled-reason="reasons.carrierTool.value" @add="onDistributeAdd" @preview="onPreview" />
    </div>
    <p v-if="distributed && 'ids' in distributed" class="tw:text-2xs tw:text-ok" role="status" data-testid="distribute-done">{{ t('studio.distribute.done', { n: distributed.ids.length, stations: distributed.ids.join(', ') }) }}</p>
    <p v-else-if="distributed && 'refused' in distributed" class="tw:text-2xs tw:text-bad" role="alert" data-testid="distribute-refused">{{ distributed.refused }}</p>

    <ExplainedAction :reason="reasons.stationImport.value" block>
      <v-btn variant="outlined" class="tw:flex-1" :prepend-icon="FileUp" :disabled="!studio.config || !studio.experimentId" data-testid="station-import-open" @click="importing = true">
        {{ t('studio.import.open') }}
      </v-btn>
    </ExplainedAction>
    <p v-if="imported" class="tw:text-2xs tw:text-ok" role="status" data-testid="station-import-done">{{ t('studio.import.done', { n: imported.length, stations: imported.join(', ') }) }}</p>
    <StationImportDialog v-model:open="importing" @imported="(ids) => (imported = ids)" />

    <v-btn variant="text" color="error" :prepend-icon="Trash2" :disabled="!studio.stations.length" data-testid="stations-clear" @click="studio.edit((x) => (x.stations = [])); studio.select(null)">
      {{ t('studio.stations.clear') }}
    </v-btn>
    <p v-if="actions.note.value" class="tw:text-2xs tw:text-ink-2" role="status" data-testid="sources-note">{{ actions.note.value }}</p>
    <p v-if="actions.error.value" class="tw:text-2xs tw:text-bad" role="alert" data-testid="sources-error">{{ actions.error.value }}</p>
  </section>
</template>
