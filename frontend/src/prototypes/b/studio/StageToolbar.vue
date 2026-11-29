<script setup lang="ts">
/**
 * Atlas's command sheet, row 2: the current stage's actions only (issue 3), so the row holds at 1366 × 768. Map
 * tools while placing stations, building styling for the area, the carriers' bulk operations, the run's profile and
 * Simulate, the results' source. Everything acts through the studio's store and actions.
 */
import { CircleDot, Crosshair, Gauge, Maximize2, MousePointer2, Move, Play, Ruler, TowerControl } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { useStudioStore } from '@/features/studio/store'
import type { MapTool } from '@/features/map/StudioMap.vue'

import Segmented from '../ui/Segmented.vue'
import type { StageId } from './layout'

defineProps<{ stage: StageId; preview: boolean; candidates: number | null; canSimulate: boolean; running: boolean }>()
const emit = defineEmits<{ 'update:preview': [on: boolean]; fit: []; addCentre: []; simulate: [] }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()

const tools = computed(() =>
  (['select', 'add', 'move', 'measure'] as MapTool[]).map((id) => ({ value: id, label: t(`studio.tools.${id}`), title: `${t(`studio.tools.${id}`)} (${{ select: 'V', add: 'A', move: 'G', measure: 'M', draw: '' }[id]})` })),
)
const toolIcon = { select: MousePointer2, add: TowerControl, move: Move, measure: Ruler, draw: MousePointer2 }
const fills = computed(() => (['plain', 'height', 'category'] as const).map((v) => ({ value: v, label: t(`studio.fill.${v}`) })))
const views = computed(() => [
  { value: 'design' as const, label: t('studio.result.design') },
  { value: 'run' as const, label: t('studio.result.run'), disabled: !d.viewedRuns.value.length, title: d.viewedRuns.value.length ? t('studio.result.run') : t('studio.results.noRun') },
])
const profiles = computed(() => (['preview', 'standard'] as const).map((p) => ({ value: p as string, label: t(`studio.settings.profiles.${p}`), title: t(`studio.settings.profileStatus.${p}`) })))
const backends = computed(() => [
  { value: 'cpu', label: t('studio.settings.backends.cpu') },
  { value: 'gpu', label: t('studio.settings.backends.gpu'), title: t('studio.settings.backendNote') },
])
const missing = computed(() => design.traces.value?.all?.missing ?? null)
const blockedReason = computed(() => (design.errors.value.length ? t('studio.run.blocked') : !studio.selectedCarriers.length ? t('studio.result.noCarrier') : !studio.stations.some((s) => s.enabled) ? t('studio.result.empty') : null))

function setProfile(p: string): void {
  const values = design.validation.value?.profiles?.[p as 'preview' | 'standard']
  studio.edit((x) => {
    x.profile = p
    if (values) {
      x.cell_size_m = values.cell_size_m
      x.rays_per_site = values.rays_per_site
    }
  })
}
const runOptions = computed(() => d.viewedRuns.value.map((r) => ({ value: r.run_id, title: `${(r.created_utc ?? '').slice(0, 16).replace('T', ' ')} · ${r.profile ?? ''} · ${r.backend}` })))
const currentRun = computed(() => runOptions.value.find((o) => o.value === d.runId.value))
</script>

<template>
  <div class="st" role="toolbar" :aria-label="t('protoB.toolbar.label', { stage: t(`protoB.stage.${stage}`) })" data-testid="b-stage-toolbar" :data-stage="stage">
    <template v-if="stage === 'area'">
      <span class="st__label">{{ t('studio.fill.label') }}</span>
      <Segmented v-model="studio.fill" :options="fills" :label="t('studio.fill.label')" size="sm" />
      <span class="st__sep" />
      <button type="button" class="b-tool" :aria-pressed="studio.showCandidates" @click="studio.showCandidates = !studio.showCandidates">
        <CircleDot :size="15" />{{ t('protoB.toolbar.ruleRoofs', { n: candidates ?? '…' }) }}
      </button>
      <span class="st__sep" />
      <Segmented
        :model-value="studio.view3d"
        :options="[{ value: false, label: t('studio.view.2d') }, { value: true, label: t('studio.view.3d') }]"
        :label="t('studio.view.toggle')"
        size="sm"
        @update:model-value="(v) => (studio.view3d = v)"
      />
      <button type="button" class="b-tool" @click="emit('fit')"><Maximize2 :size="15" />{{ t('protoB.toolbar.fit') }}</button>
    </template>

    <template v-else-if="stage === 'stations'">
      <div class="st__tools" role="radiogroup" :aria-label="t('studio.tools.label')">
        <button
          v-for="tool in tools"
          :key="tool.value"
          type="button"
          role="radio"
          class="b-tool"
          :aria-checked="studio.tool === tool.value"
          :title="tool.title"
          :data-testid="`b-tool-${tool.value}`"
          @click="studio.tool = tool.value"
        >
          <component :is="toolIcon[tool.value]" :size="15" />{{ tool.label }}
        </button>
      </div>
      <span class="st__sep" />
      <button type="button" class="b-tool" :title="`${t('studio.keyboard.addCentre')} (Shift+A)`" @click="emit('addCentre')"><Crosshair :size="15" />{{ t('protoB.toolbar.addCentre') }}</button>
      <button type="button" class="b-tool" :aria-pressed="studio.showCandidates" @click="studio.showCandidates = !studio.showCandidates"><CircleDot :size="15" />{{ t('protoB.toolbar.ruleRoofs', { n: candidates ?? '…' }) }}</button>
      <span class="st__sep" />
      <button type="button" class="b-tool b-tool--preview" :aria-pressed="preview" :title="t('preview.note')" data-testid="b-preview" @click="emit('update:preview', !preview)"><Gauge :size="15" />{{ t('protoB.toolbar.preview') }}</button>
    </template>

    <template v-else-if="stage === 'carriers'">
      <span class="st__label">{{ t('protoB.toolbar.carriersOn', { n: studio.selectedCarriers.length, total: d.carriers.value.length }) }}</span>
      <span class="st__sep" />
      <button type="button" class="b-tool" :disabled="actions.busy.value" @click="actions.resetCarriers()">{{ t('studio.carriers.reset') }}</button>
      <span class="st__note">{{ t('studio.carriers.traceTag') }}</span>
    </template>

    <template v-else-if="stage === 'simulate'">
      <span class="st__label">{{ t('studio.settings.profile') }}</span>
      <Segmented :model-value="studio.config?.profile ?? 'preview'" :options="profiles" :label="t('studio.settings.profile')" size="sm" @update:model-value="setProfile" />
      <Segmented :model-value="studio.config?.backend ?? 'cpu'" :options="backends" :label="t('studio.settings.backend')" size="sm" @update:model-value="(v) => studio.edit((x) => (x.backend = String(v)))" />
      <span class="st__sep" />
      <span class="st__note st__note--strong" data-testid="b-trace-count">{{ missing === null ? t('studio.result.checking') : missing ? t('protoB.toolbar.toTrace', { n: missing }) : t('protoB.toolbar.allCached') }}</span>
      <span class="st__grow" />
      <span v-if="blockedReason" class="st__note">{{ blockedReason }}</span>
      <button type="button" class="b-btn b-btn--primary" :disabled="!canSimulate || running" :title="blockedReason ?? `${t('studio.run.button')} (Ctrl+Enter)`" data-testid="b-simulate" @click="emit('simulate')">
        <Play :size="15" />{{ t('studio.run.button') }}
      </button>
    </template>

    <template v-else>
      <Segmented v-model="studio.view" :options="views" :label="t('studio.results.from')" size="sm" testid="b-view" />
      <v-menu v-if="studio.view === 'run' && runOptions.length" location="bottom start" max-height="420">
        <template #activator="{ props: menu }">
          <button v-bind="menu" type="button" class="b-tool b-tool--select" :aria-label="t('studio.results.from')"><bdi dir="ltr">{{ currentRun?.title ?? '—' }}</bdi></button>
        </template>
        <div class="b-pop">
          <v-list density="compact" bg-color="transparent">
            <v-list-item v-for="o in runOptions" :key="o.value" :active="o.value === d.runId.value" @click="studio.runId = o.value">
              <bdi dir="ltr" class="tw:text-sm">{{ o.title }}</bdi>
            </v-list-item>
          </v-list>
        </div>
      </v-menu>
      <span class="st__sep" />
      <span class="st__label">{{ t('studio.display.range') }}</span>
      <Segmented
        v-model="studio.rangeMode"
        :options="[{ value: 'fixed', label: t('studio.display.rangeFixed') }, { value: 'run', label: t('studio.display.rangeRun') }]"
        :label="t('studio.display.range')"
        size="sm"
      />
      <span class="st__sep" />
      <Segmented
        :model-value="studio.view3d"
        :options="[{ value: false, label: t('studio.view.2d') }, { value: true, label: t('studio.view.3d') }]"
        :label="t('studio.view.toggle')"
        size="sm"
        @update:model-value="(v) => (studio.view3d = v)"
      />
    </template>
    <span v-if="stage !== 'simulate'" class="st__grow" />
    <button v-if="stage !== 'area' && stage !== 'simulate'" type="button" class="b-icon" :aria-label="t('studio.tools.fit')" :title="`${t('studio.tools.fit')} (F)`" @click="emit('fit')"><Maximize2 :size="15" /></button>
  </div>
</template>

<style scoped>
.st {
  display: flex;
  align-items: center;
  gap: 6px;
  block-size: 44px;
  padding-inline: 10px;
  min-inline-size: 0;
  /* a row that does not fit (a narrower window, longer texts) scrolls along the reading direction instead of hiding
     its end: every action stays reachable, and keyboard focus scrolls it into view */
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
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
  padding-inline-start: 4px;
}
.st__note {
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-inline-size: 0;
}
.st__note--strong {
  color: rgb(var(--v-theme-ink-2));
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
.st__sep {
  inline-size: 1px;
  block-size: 20px;
  margin-inline: 4px;
  background: rgb(var(--v-theme-border));
  flex: none;
}
.st__grow {
  flex: 1 1 0;
  min-inline-size: 0;
}
</style>
