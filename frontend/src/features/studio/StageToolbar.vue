<script setup lang="ts">
/**
 * The command sheet's second row (Atlas, issue 3): only the current stage's actions, so the row holds at 1366 × 768.
 * The building styling, rule roofs and 2D/3D for the area; the map tools, adding at the centre and the approximate
 * preview while placing stations; the carriers' reset; the run's profile and backend with what a run would trace;
 * where results come from, the colour range and 2D/3D. Everything acts through the studio's store and actions; a row
 * that does not fit scrolls along the reading direction instead of hiding its end.
 */
import { CircleDot, Crosshair, Gauge, Maximize2, MousePointer2, Move, Ruler, RotateCcw, TowerControl } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import Segmented from '@/components/Segmented.vue'
import type { MapTool } from '@/features/map/StudioMap.vue'
import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { runViewReason } from '@/features/studio/reasons'
import type { StageId } from '@/features/studio/stages'
import { useStudioStore } from '@/features/studio/store'
import { minutes } from '@/features/studio/text'

defineProps<{ stage: StageId; candidates: number | null; candidateCount: number }>()
const preview = defineModel<boolean>('preview', { required: true })
const emit = defineEmits<{ fit: []; addCentre: [] }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()

const KEYS: Record<string, string> = { select: 'V', add: 'A', move: 'G', measure: 'M' }
const toolIcon = { select: MousePointer2, add: TowerControl, move: Move, measure: Ruler }
const tools = ['select', 'add', 'move', 'measure'] as const satisfies readonly MapTool[]
const fills = computed(() => (['plain', 'height', 'category'] as const).map((v) => ({ value: v, label: t(`studio.fill.${v}`) })))
const dims = computed(() => [
  { value: false, label: t('studio.view.2d'), title: `${t('studio.view.2d')} (P)` },
  { value: true, label: t('studio.view.3d'), title: `${t('studio.view.3d')} (P)` },
])
const runReason = computed(() => runViewReason(d.viewedRuns.value.length, t))
const sources = computed(() => [
  { value: 'design' as const, label: t('studio.result.design') },
  { value: 'run' as const, label: t('studio.result.run'), disabled: !!runReason.value, title: runReason.value ?? t('studio.result.run') },
])
const ranges = computed(() => [
  { value: 'fixed' as const, label: t('studio.display.rangeFixed') },
  { value: 'run' as const, label: t('studio.display.rangeRun') },
])
const profiles = computed(() => (['preview', 'standard', 'custom'] as const).map((p) => ({ value: p as string, label: t(`studio.settings.profiles.${p}`), title: t(`studio.settings.profileStatus.${p}`) })))
const backends = computed(() => [
  { value: 'cpu', label: t('studio.settings.backends.cpu') },
  { value: 'gpu', label: t('studio.settings.backends.gpu'), title: t('studio.settings.backendNote') },
])
const missing = computed(() => design.traces.value?.all?.missing ?? null)

/** another profile: preview and standard take their own cell size and ray count (the workspace's on_profile_change) */
function setProfile(p: string): void {
  const values = design.validation.value?.profiles?.[p]
  studio.edit((x) => {
    x.profile = p
    if (values) {
      x.cell_size_m = values.cell_size_m
      x.rays_per_site = values.rays_per_site
    }
  })
}
const runs = computed(() => d.viewedRuns.value.map((r) => ({ value: r.run_id, title: `${minutes(r.created_utc)} · ${r.profile ?? ''} · ${r.backend}` })))
const currentRun = computed(() => runs.value.find((o) => o.value === d.runId.value) ?? null)
</script>

<template>
  <div class="st" role="toolbar" :aria-label="t('studio.toolbar.label', { stage: t(`studio.stage.${stage}`) })" data-testid="stage-toolbar" :data-stage="stage">
    <template v-if="stage === 'area'">
      <span class="st__label">{{ t('studio.fill.label') }}</span>
      <Segmented v-model="studio.fill" :options="fills" :label="t('studio.fill.label')" size="sm" testid="fill-mode" />
      <span class="st__sep" aria-hidden="true" />
      <button type="button" class="at-tool" :aria-pressed="studio.showCandidates" :title="`${t('studio.tools.candidatesLabel')} (C)`" data-testid="toggle-candidates" :data-count="candidateCount" @click="studio.showCandidates = !studio.showCandidates">
        <CircleDot :size="15" aria-hidden="true" />{{ t('studio.toolbar.ruleRoofs', { n: candidates ?? '…' }) }}
      </button>
      <span class="st__sep" aria-hidden="true" />
      <Segmented :model-value="studio.view3d" :options="dims" :label="t('studio.view.toggle')" size="sm" @update:model-value="(v) => (studio.view3d = v)" />
    </template>

    <template v-else-if="stage === 'stations'">
      <div class="st__tools" role="radiogroup" :aria-label="t('studio.tools.label')">
        <button
          v-for="tool in tools"
          :key="tool"
          type="button"
          role="radio"
          class="at-tool"
          :aria-checked="studio.tool === tool"
          :title="`${t(`studio.tools.${tool}`)} (${KEYS[tool]})`"
          :data-testid="`tool-${tool}`"
          @click="studio.tool = tool"
        >
          <component :is="toolIcon[tool]" :size="15" aria-hidden="true" />{{ t(`studio.tools.${tool}`) }}
        </button>
      </div>
      <span class="st__sep" aria-hidden="true" />
      <button type="button" class="at-tool" :title="`${t('studio.keyboard.addCentre')} (Shift+A)`" data-testid="add-centre" @click="emit('addCentre')"><Crosshair :size="15" aria-hidden="true" />{{ t('studio.toolbar.addCentre') }}</button>
      <button type="button" class="at-tool" :aria-pressed="studio.showCandidates" :title="`${t('studio.tools.candidatesLabel')} (C)`" data-testid="toggle-candidates" :data-count="candidateCount" @click="studio.showCandidates = !studio.showCandidates">
        <CircleDot :size="15" aria-hidden="true" />{{ t('studio.toolbar.ruleRoofs', { n: candidates ?? '…' }) }}
      </button>
      <span class="st__sep" aria-hidden="true" />
      <button type="button" class="at-tool st__preview" :aria-pressed="preview" :title="t('preview.note')" data-testid="preview-toggle" @click="preview = !preview"><Gauge :size="15" aria-hidden="true" />{{ t('preview.badge') }}</button>
    </template>

    <template v-else-if="stage === 'carriers'">
      <span class="st__label">{{ t('studio.toolbar.carriersOn', { n: studio.selectedCarriers.length, total: d.carriers.value.length }) }}</span>
      <span class="st__sep" aria-hidden="true" />
      <button type="button" class="at-tool" :disabled="actions.busy.value || !studio.config" data-testid="carriers-reset" @click="actions.resetCarriers()"><RotateCcw :size="15" aria-hidden="true" />{{ t('studio.carriers.reset') }}</button>
      <span class="st__note">{{ t('studio.toolbar.carriersNote') }}</span>
      <p v-if="actions.error.value" class="at-note at-note--bad" role="alert">{{ actions.error.value }}</p>
    </template>

    <template v-else-if="stage === 'simulate'">
      <span class="st__label">{{ t('studio.settings.profile') }}</span>
      <Segmented :model-value="studio.config?.profile ?? 'preview'" :options="profiles" :label="t('studio.settings.profile')" size="sm" testid="profile-switch" @update:model-value="setProfile" />
      <span class="st__label">{{ t('studio.settings.backend') }}</span>
      <Segmented :model-value="studio.config?.backend ?? 'cpu'" :options="backends" :label="t('studio.settings.backend')" size="sm" testid="backend-switch" @update:model-value="(v) => studio.edit((x) => (x.backend = String(v)))" />
      <span class="st__sep" aria-hidden="true" />
      <span class="st__note st__note--strong" data-testid="trace-count" :data-missing="missing ?? ''">{{ missing === null ? t('studio.result.checking') : missing ? t('studio.toolbar.toTrace', { n: missing }) : t('studio.toolbar.allCached') }}</span>
    </template>

    <template v-else>
      <Segmented v-model="studio.view" :options="sources" :label="t('studio.results.source')" size="sm" testid="results-source" />
      <v-menu v-if="studio.view === 'run' && runs.length" location="bottom start" max-height="420">
        <template #activator="{ props: menu }">
          <button v-bind="menu" type="button" class="at-tool st__run" :aria-label="t('studio.results.pickRun')" data-testid="run-pick"><bdi dir="ltr">{{ currentRun?.title ?? '—' }}</bdi></button>
        </template>
        <div class="at-pop st__pop">
          <v-list density="compact" bg-color="transparent" :aria-label="t('studio.results.pickRun')">
            <v-list-item v-for="o in runs" :key="o.value" :active="o.value === d.runId.value" :data-run="o.value" @click="studio.runId = o.value">
              <bdi dir="ltr" class="st__runitem">{{ o.title }}</bdi>
              <v-list-item-subtitle><bdi dir="ltr">{{ o.value }}</bdi></v-list-item-subtitle>
            </v-list-item>
          </v-list>
        </div>
      </v-menu>
      <span class="st__sep" aria-hidden="true" />
      <span class="st__label">{{ t('studio.display.range') }}</span>
      <Segmented v-model="studio.rangeMode" :options="ranges" :label="t('studio.display.range')" size="sm" testid="range-mode" />
      <span class="st__sep" aria-hidden="true" />
      <Segmented :model-value="studio.view3d" :options="dims" :label="t('studio.view.toggle')" size="sm" @update:model-value="(v) => (studio.view3d = v)" />
    </template>
    <span class="st__grow" />
    <button type="button" class="at-icon" :aria-label="t('studio.tools.fit')" :title="`${t('studio.tools.fit')} (F)`" data-testid="tool-fit" @click="emit('fit')"><Maximize2 :size="16" /></button>
  </div>
</template>

<style scoped>
.st {
  display: flex;
  align-items: center;
  gap: 6px;
  block-size: 44px;
  min-inline-size: 0;
  padding-inline: 10px;
  /* a row that does not fit scrolls along the reading direction instead of hiding its end: every action stays
     reachable, and keyboard focus scrolls it into view */
  overflow-x: auto;
  overflow-y: hidden;
  overscroll-behavior-inline: contain;
  scroll-padding-inline: 10px;
  scrollbar-width: thin;
}
.st > * {
  flex-shrink: 0;
}
.st__tools {
  display: flex;
  gap: 2px;
}
.st__label {
  padding-inline-start: 4px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
}
.st__note {
  min-inline-size: 0;
  overflow: hidden;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
  text-overflow: ellipsis;
}
.st__note--strong {
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
}
.st__sep {
  flex: none;
  inline-size: 1px;
  block-size: 20px;
  margin-inline: 4px;
  background: rgb(var(--v-theme-border));
}
.st__grow {
  flex: 1 1 0;
  min-inline-size: 0;
}
/* the approximate preview pressed: a warning tint, never the ink of a result (it is not ray-traced) */
.st__preview[aria-pressed='true'] {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-warning), 0.14);
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-warning));
}
.st__run {
  max-inline-size: 22rem;
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
  font-variant-numeric: tabular-nums;
}
.st__runitem {
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
}
/* a long list scrolls inside its popover (it never runs past the window) */
.st__pop {
  max-block-size: min(420px, calc(100dvh - 96px));
  overflow: auto;
  overscroll-behavior: contain;
}
</style>
