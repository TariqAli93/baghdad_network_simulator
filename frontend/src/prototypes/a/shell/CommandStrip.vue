<script setup lang="ts">
/**
 * The command strip (issue 3): one structured row of engraved groups, Experiment · Tools · Carriers · View · Run, then
 * the palette, language and theme. Priorities decide what stays when the strip narrows (container queries on its own
 * width): the experiment, tools, carriers, the result layer and Simulate always stay; preview, rule roofs, sectors,
 * 2D/3D and fit move into the overflow menu, which always lists every view command. Every experiment action is the
 * studio's own lifecycle (features/studio/lifecycle.ts), every edit an undoable edit of the working copy.
 */
import { Box, ChevronDown, CircleDot, Command, FileText, Gauge, Maximize2, Moon, MousePointer2, Move, MoreHorizontal, Play, Redo2, RotateCcw, Ruler, Save, Square, Sun, TowerControl, Triangle, Undo2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListTemplates } from '@/api/generated/experiments/experiments'
import ExplainedAction from '@/components/ExplainedAction.vue'
import type { ExperimentTemplate, Job } from '@/api/generated/model'
import type { MapTool } from '@/features/map/StudioMap.vue'
import { useDesignActions } from '@/features/studio/actions'
import { changedElsewhere, deletedElsewhere, useStudioData } from '@/features/studio/data'
import { useStudioReasons } from '@/features/studio/useReasons'
import { useLifecycle } from '@/features/studio/lifecycle'
import NameDialog from '@/features/studio/NameDialog.vue'
import { useStudioStore } from '@/features/studio/store'
import { templateName, templateTitle } from '@/features/studio/templates'
import { ghz } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

import { useInstrument } from '../context'
import JobReadout from './JobReadout.vue'

defineProps<{ layers: string[]; canSimulate: boolean; runningJob: Job | null; candidates: number | null; previewOn: boolean }>()
const emit = defineEmits<{ simulate: []; fit: []; 'update:previewOn': [on: boolean] }>()
const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const d = useStudioData()
const life = useLifecycle()
const actions = useDesignActions()
const ia = useInstrument()

const tools: { id: MapTool; key: string; icon: typeof MousePointer2 }[] = [
  { id: 'select', key: 'V', icon: MousePointer2 },
  { id: 'add', key: 'A', icon: TowerControl },
  { id: 'move', key: 'G', icon: Move },
  { id: 'measure', key: 'M', icon: Ruler },
]
const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const experiment = computed(() => d.areaExperiments.value.find((e) => e.experiment_id === studio.experimentId) ?? null)
/** why an action is unavailable: the production reasons (features/studio/reasons.ts), shown by ExplainedAction */
const reasons = useStudioReasons()

// ------------------------------------------------------------------ experiment actions (ExperimentBar's, unchanged)
const newestRun = computed(() => d.experimentRuns.value[0]?.run_id ?? null)
const reportHref = computed(() => (newestRun.value ? `/api/v1/runs/${encodeURIComponent(newestRun.value)}/report?lang=${ui.lang === 'en' ? 'en' : 'ar'}` : null))
type Ask = 'new' | 'saveAs' | 'rename' | 'duplicate' | 'duplicate6g' | 'template' | null
const ask = ref<Ask>(null)
const templateArea = computed(() => studio.config?.area ?? d.area.value?.name ?? '')
const templateList = useListTemplates(computed(() => ({ area: templateArea.value })), { query: { enabled: computed(() => !!templateArea.value), staleTime: 5 * 60_000 } })
const chosen = ref<ExperimentTemplate | null>(null)
const deleting = ref(false)
const name = computed(() => studio.config?.name ?? '')
const dialog = computed(() => {
  switch (ask.value) {
    case 'new':
      return { title: t('studio.lifecycle.newTitle'), note: t('studio.lifecycle.newNote'), initial: t('studio.lifecycle.new'), action: t('studio.lifecycle.create') }
    case 'saveAs':
      return { title: t('studio.lifecycle.saveAsTitle'), note: t('studio.lifecycle.saveAsNote'), initial: t('studio.lifecycle.copyOf', { name: name.value }), action: t('studio.lifecycle.save') }
    case 'rename':
      return { title: t('studio.lifecycle.renameTitle'), note: '', initial: name.value, action: t('studio.lifecycle.ok') }
    case 'duplicate':
      return { title: t('studio.lifecycle.duplicateTitle'), note: t('studio.lifecycle.duplicateNote'), initial: t('studio.lifecycle.copyOf', { name: name.value }), action: t('studio.lifecycle.create') }
    case 'duplicate6g':
      return { title: t('studio.lifecycle.duplicate6gTitle'), note: t('studio.lifecycle.duplicate6gNote'), initial: t('studio.lifecycle.copyOf6g', { name: name.value }), action: t('studio.lifecycle.create') }
    case 'template': {
      const tpl = chosen.value
      if (!tpl) return { title: '', note: '', initial: '', action: '' }
      const note = tpl.kind === 'baseline' ? t('studio.templates.baselineNote', { label: tpl.classification.label }) : t('studio.templates.sensitivityNote', { label: tpl.classification.label, source: tpl.source ?? '', recorded: tpl.recorded_in ?? '' })
      return { title: templateTitle(t, tpl), note, initial: templateName(t, tpl), action: t('studio.lifecycle.create') }
    }
    default:
      return { title: '', note: '', initial: '', action: '' }
  }
})
async function submit(value: string): Promise<void> {
  const what = ask.value
  const ok =
    what === 'new'
      ? await life.create(value)
      : what === 'saveAs'
        ? await life.saveAs(value)
        : what === 'rename'
          ? await life.rename(value)
          : what === 'duplicate'
            ? await life.duplicate(value)
            : what === 'duplicate6g'
              ? await actions.duplicate6g(value)
              : what === 'template' && chosen.value
                ? await life.create(value, templateArea.value, chosen.value.id)
                : false
  if (ok) ask.value = null
}
async function remove(): Promise<void> {
  if (await life.remove()) deleting.value = false
}
function pick(id: string): void {
  studio.experimentId = id
}
</script>

<template>
  <header class="strip" data-testid="command-strip">
    <!-- Experiment -->
    <div class="grp grp--exp" role="group" :aria-label="t('protoA.strip.experiment')">
      <span class="legend grp__cap" aria-hidden="true">{{ t('protoA.strip.experiment') }}</span>
      <div class="grp__body">
        <v-menu location="bottom start" max-height="460">
          <template #activator="{ props: menu }">
            <button v-bind="menu" type="button" class="exp" :title="name" data-testid="experiment-picker">
              <bdi dir="auto" class="exp__name">{{ name || t('studio.noExperiment') }}</bdi>
              <ChevronDown :size="13" class="exp__chev" />
            </button>
          </template>
          <div class="ia pop" role="menu" :aria-label="t('studio.experiment')">
            <div class="legend pop__head">{{ t('protoA.strip.experimentsOf', { area: d.area.value?.name ?? '' }) }}</div>
            <button v-for="e in d.areaExperiments.value" :key="e.experiment_id" type="button" role="menuitemradio" :aria-checked="e.experiment_id === studio.experimentId" class="pop__item" @click="pick(e.experiment_id)">
              <span class="pop__mark" aria-hidden="true" />
              <bdi dir="auto" class="pop__main">{{ e.name }}</bdi>
              <span class="pop__meta"><bdi dir="ltr" class="q">{{ e.enabled_stations }}</bdi> {{ t('protoA.strip.stationsShort') }} · <bdi dir="ltr" class="id">{{ e.profile }}</bdi> · <bdi dir="ltr" class="q">{{ e.runs }}</bdi> {{ t('protoA.strip.runsShort') }}</span>
            </button>
          </div>
        </v-menu>
        <span class="state" :class="{ 'state--dirty': studio.dirty }" :title="studio.dirty ? t('studio.editedNote') : t('studio.lifecycle.savedState')" data-testid="dirty-state" :data-dirty="studio.dirty">
          <span class="state__dot" aria-hidden="true" />{{ studio.dirty ? t('studio.lifecycle.unsaved') : t('studio.lifecycle.savedState') }}
        </span>
        <ExplainedAction :reason="reasons.save.value" data-testid="save-explained">
          <template #default="{ disabled }">
            <button
              type="button"
              class="ibtn"
              :class="{ 'is-on': studio.dirty }"
              :disabled="disabled || life.busy.value"
              :aria-label="t('studio.lifecycle.save')"
              :title="disabled ? undefined : `${t('studio.lifecycle.save')} (Ctrl+S)`"
              data-testid="save"
              @click="life.save()"
            >
              <Save :size="15" />
            </button>
          </template>
        </ExplainedAction>
        <button type="button" class="ibtn" :disabled="!studio.past.length" :aria-label="t('studio.undo')" :title="`${t('studio.undo')} (Ctrl+Z)`" @click="studio.undo()"><Undo2 :size="15" /></button>
        <button type="button" class="ibtn" :disabled="!studio.future.length" :aria-label="t('studio.redo')" :title="`${t('studio.redo')} (Ctrl+Y)`" @click="studio.redo()"><Redo2 :size="15" /></button>
        <v-menu location="bottom start">
          <template #activator="{ props: menu }">
            <button v-bind="menu" type="button" class="ibtn" :aria-label="t('studio.lifecycle.menu')" :title="t('studio.lifecycle.menu')" data-testid="experiment-menu"><MoreHorizontal :size="15" /></button>
          </template>
          <div class="ia pop" role="menu">
            <button type="button" role="menuitem" class="pop__item" @click="ask = 'new'"><span class="pop__main">{{ t('studio.lifecycle.new') }}</span></button>
            <div class="legend pop__head">{{ t('studio.templates.from') }}</div>
            <button v-for="tpl in templateList.data.value?.templates ?? []" :key="tpl.id" type="button" role="menuitem" class="pop__item" @click="((chosen = tpl), (ask = 'template'))">
              <span class="pop__main">{{ templateTitle(t, tpl) }}</span><span class="pop__meta" dir="ltr">{{ tpl.classification.label }}</span>
            </button>
            <button type="button" role="menuitem" class="pop__item" :disabled="!!reasons.savedOnly.value" @click="ask = 'duplicate6g'"><span class="pop__main">{{ t('studio.lifecycle.duplicate6g') }}</span><span v-if="reasons.savedOnly.value" class="pop__why">{{ reasons.savedOnly.value }}</span></button>
            <hr class="pop__rule" />
            <button type="button" role="menuitem" class="pop__item" :disabled="!!reasons.save.value" @click="ask = 'saveAs'"><span class="pop__main">{{ t('studio.lifecycle.saveAs') }}</span><span v-if="reasons.save.value" class="pop__why">{{ reasons.save.value }}</span></button>
            <button type="button" role="menuitem" class="pop__item" :disabled="!!reasons.savedOnly.value" @click="ask = 'rename'"><span class="pop__main">{{ t('studio.lifecycle.rename') }}</span><span v-if="reasons.savedOnly.value" class="pop__why">{{ reasons.savedOnly.value }}</span></button>
            <button type="button" role="menuitem" class="pop__item" :disabled="!!reasons.savedOnly.value" @click="ask = 'duplicate'"><span class="pop__main">{{ t('studio.lifecycle.duplicate') }}</span><span v-if="reasons.savedOnly.value" class="pop__why">{{ reasons.savedOnly.value }}</span></button>
            <button type="button" role="menuitem" class="pop__item" :disabled="!studio.dirty" @click="studio.revert()"><RotateCcw :size="13" /><span class="pop__main">{{ t('studio.revert') }}</span></button>
            <a role="menuitem" class="pop__item" :class="{ 'is-disabled': !reportHref }" :href="reportHref ?? undefined" target="_blank" rel="noopener" :aria-disabled="!reportHref"><FileText :size="13" /><span class="pop__main">{{ newestRun ? t('studio.lifecycle.reportOf', { run: '' }).trim() : t('studio.lifecycle.noRunYet') }}</span></a>
            <hr class="pop__rule" />
            <button type="button" role="menuitem" class="pop__item pop__item--danger" :disabled="!!reasons.savedOnly.value" @click="deleting = true"><span class="pop__main">{{ t('studio.lifecycle.delete') }}</span><span v-if="reasons.savedOnly.value" class="pop__why">{{ reasons.savedOnly.value }}</span></button>
          </div>
        </v-menu>
        <span v-if="deletedElsewhere" class="tag tag--bad" :title="t('studio.lifecycle.deletedElsewhere')">{{ t('protoA.strip.deletedElsewhere') }}</span>
        <span v-else-if="changedElsewhere" class="tag tag--bad" :title="t('studio.lifecycle.changedElsewhere')">{{ t('protoA.strip.changedElsewhere') }}</span>
      </div>
    </div>

    <!-- Tools -->
    <div class="grp" role="group" :aria-label="t('protoA.strip.tools')">
      <span class="legend grp__cap" aria-hidden="true">{{ t('protoA.strip.tools') }}</span>
      <div class="grp__body">
        <div class="seg seg--icons" role="radiogroup" :aria-label="t('studio.tools.label')">
          <button v-for="tool in tools" :key="tool.id" type="button" role="radio" :aria-checked="studio.tool === tool.id" :aria-label="t(`studio.tools.${tool.id}`)" :title="`${t(`studio.tools.${tool.id}`)} (${tool.key})`" :data-testid="`tool-${tool.id}`" @click="studio.tool = tool.id">
            <component :is="tool.icon" :size="15" />
          </button>
        </div>
      </div>
    </div>

    <!-- Carriers -->
    <div class="grp grp--carriers" role="group" :aria-label="t('protoA.strip.carriers')">
      <span class="legend grp__cap" aria-hidden="true">{{ t('protoA.strip.carriers') }} <bdi dir="ltr">GHz</bdi></span>
      <div class="grp__body bands" role="radiogroup" :aria-label="t('studio.carrier')">
        <button
          v-for="(c, i) in studio.selectedCarriers"
          :key="c.id"
          type="button"
          role="radio"
          class="band"
          :aria-checked="studio.carrier === c.id"
          :style="{ '--band': colors[c.preset] ?? '#888' }"
          :title="`${c.label ?? c.id} · ${i + 1}`"
          :data-carrier="c.id"
          @click="studio.carrier = c.id"
        >
          <span class="band__sw" aria-hidden="true" />
          <bdi dir="ltr" class="q">{{ ghz(c.frequency_hz) }}</bdi>
          <span v-if="c.custom" class="band__custom" :title="t('studio.carriers.custom')" aria-hidden="true" />
        </button>
        <span v-if="!studio.selectedCarriers.length" class="caption">{{ t('studio.carriers.none') }}</span>
      </div>
    </div>

    <!-- View -->
    <div class="grp grp--view" role="group" :aria-label="t('protoA.strip.view')">
      <span class="legend grp__cap" aria-hidden="true">{{ t('protoA.strip.view') }}</span>
      <div class="grp__body">
        <ExplainedAction :reason="layers.length ? null : t('protoA.net.noLayers')">
          <template #default="{ disabled }">
            <v-menu location="bottom start" :disabled="disabled">
              <template #activator="{ props: menu }">
                <button v-bind="menu" type="button" class="sel" :disabled="disabled" :title="disabled ? undefined : t('studio.layer')" data-testid="layer-select">
                  <span class="sel__v">{{ layers.includes(studio.layer) ? t(`studio.layers.${studio.layer}`) : t('studio.layers.none') }}</span>
                  <ChevronDown :size="13" />
                </button>
              </template>
              <div class="ia pop" role="menu" :aria-label="t('studio.layer')">
                <button v-for="l in layers" :key="l" type="button" role="menuitemradio" :aria-checked="studio.layer === l" class="pop__item" @click="studio.layer = l">
                  <span class="pop__mark" aria-hidden="true" /><span class="pop__main">{{ t(`studio.layers.${l}`) }}</span>
                </button>
              </div>
            </v-menu>
          </template>
        </ExplainedAction>
        <button type="button" class="ibtn opt opt--1" :aria-pressed="previewOn" :aria-label="t('preview.badge')" :title="t('preview.note')" data-testid="preview-toggle" @click="emit('update:previewOn', !previewOn)"><Gauge :size="15" /></button>
        <button type="button" class="ibtn opt opt--1" :aria-pressed="studio.showCandidates" :aria-label="t('studio.tools.candidatesLabel')" :title="`${t('studio.tools.candidates', { n: candidates ?? '…' })} (C)`" data-testid="toggle-candidates" @click="studio.showCandidates = !studio.showCandidates"><CircleDot :size="15" /></button>
        <button type="button" class="ibtn opt opt--2" :aria-pressed="studio.showSectors" :aria-label="t('studio.display.sectors')" :title="t('studio.display.sectors')" @click="studio.showSectors = !studio.showSectors"><Triangle :size="14" /></button>
        <div class="seg seg--icons opt opt--2" role="radiogroup" :aria-label="t('studio.view.toggle')">
          <button type="button" role="radio" :aria-checked="!studio.view3d" :aria-label="t('studio.view.2d')" :title="`${t('studio.view.2d')} (P)`" @click="studio.view3d = false"><Square :size="14" /></button>
          <button type="button" role="radio" :aria-checked="studio.view3d" :aria-label="t('studio.view.3d')" :title="`${t('studio.view.3d')} (P)`" @click="studio.view3d = true"><Box :size="14" /></button>
        </div>
        <button type="button" class="ibtn opt opt--2" :aria-label="t('studio.tools.fit')" :title="`${t('studio.tools.fit')} (F)`" data-testid="tool-fit" @click="emit('fit')"><Maximize2 :size="14" /></button>
        <v-menu location="bottom end">
          <template #activator="{ props: menu }">
            <button v-bind="menu" type="button" class="ibtn" :aria-label="t('protoA.strip.more')" :title="t('protoA.strip.more')" data-testid="strip-overflow"><ChevronDown :size="15" /></button>
          </template>
          <div class="ia pop" role="menu">
            <div class="legend pop__head">{{ t('protoA.strip.view') }}</div>
            <button type="button" role="menuitemcheckbox" :aria-checked="previewOn" class="pop__item" @click="emit('update:previewOn', !previewOn)"><Gauge :size="13" /><span class="pop__main">{{ t('preview.badge') }}</span><span class="pop__meta">{{ t('preview.detail') }}</span></button>
            <button type="button" role="menuitemcheckbox" :aria-checked="studio.showCandidates" class="pop__item" @click="studio.showCandidates = !studio.showCandidates"><CircleDot :size="13" /><span class="pop__main">{{ t('studio.tools.candidatesLabel') }}</span><kbd>C</kbd></button>
            <button type="button" role="menuitemcheckbox" :aria-checked="studio.showSectors" class="pop__item" @click="studio.showSectors = !studio.showSectors"><Triangle :size="13" /><span class="pop__main">{{ t('studio.display.sectors') }}</span></button>
            <button type="button" role="menuitemcheckbox" :aria-checked="studio.view3d" class="pop__item" @click="studio.view3d = !studio.view3d"><Box :size="13" /><span class="pop__main">{{ t('studio.view.toggle') }}</span><kbd>P</kbd></button>
            <button type="button" role="menuitem" class="pop__item" @click="emit('fit')"><Maximize2 :size="13" /><span class="pop__main">{{ t('studio.tools.fit') }}</span><kbd>F</kbd></button>
            <hr class="pop__rule" />
            <div class="legend pop__head">{{ t('studio.fill.label') }}</div>
            <button v-for="f in ['plain', 'height', 'category'] as const" :key="f" type="button" role="menuitemradio" :aria-checked="studio.fill === f" class="pop__item" @click="studio.fill = f">
              <span class="pop__mark" aria-hidden="true" /><span class="pop__main">{{ t(`studio.fill.${f}`) }}</span>
            </button>
          </div>
        </v-menu>
      </div>
    </div>

    <div class="strip__fill" />

    <!-- Run -->
    <div class="grp grp--run" role="group" :aria-label="t('protoA.strip.run')">
      <span class="legend grp__cap" aria-hidden="true">{{ t('protoA.strip.run') }}</span>
      <div class="grp__body">
        <JobReadout />
        <ExplainedAction :reason="reasons.simulate.value" data-testid="simulate-explained">
          <template #default="{ disabled }">
            <button type="button" class="btn btn--primary" :disabled="disabled || !canSimulate" :title="disabled ? undefined : `${t('studio.run.button')} (Ctrl+Enter)`" data-testid="simulate" @click="emit('simulate')">
              <Play :size="14" />{{ t('studio.run.button') }}
            </button>
          </template>
        </ExplainedAction>
        <span v-if="reasons.simulate.value" class="why" aria-hidden="true" data-testid="simulate-why">{{ reasons.simulate.value }}</span>
      </div>
    </div>

    <div class="grp grp--util">
      <span class="legend grp__cap" aria-hidden="true">&#8203;</span>
      <div class="grp__body">
        <button type="button" class="palette" :title="t('protoA.palette.title')" data-testid="palette-open" @click="ia.paletteOpen.value = true">
          <Command :size="13" /><span class="palette__t">{{ t('protoA.palette.short') }}</span><kbd>Ctrl K</kbd>
        </button>
        <div class="seg" role="radiogroup" :aria-label="t('settings.language')">
          <button type="button" role="radio" lang="ar" :aria-checked="ui.lang === 'ar'" @click="ui.lang = 'ar'">ع</button>
          <button type="button" role="radio" lang="en" :aria-checked="ui.lang === 'en'" @click="ui.lang = 'en'">EN</button>
        </div>
        <button type="button" class="ibtn" :aria-label="t('palette.toggleTheme')" :title="t('palette.toggleTheme')" @click="ui.themePreference = ui.theme === 'dark' ? 'light' : 'dark'">
          <Sun v-if="ui.theme === 'dark'" :size="15" /><Moon v-else :size="15" />
        </button>
      </div>
    </div>

    <NameDialog :open="ask !== null" :title="dialog.title" :note="dialog.note" :initial="dialog.initial" :action="dialog.action" :busy="life.busy.value || actions.busy.value" @update:open="(v) => !v && (ask = null)" @submit="submit" />
    <v-dialog v-model="deleting" max-width="440">
      <div class="ia dlg" data-testid="delete-dialog">
        <div class="title dlg__head">{{ t('studio.lifecycle.deleteTitle') }}</div>
        <p class="dlg__body">{{ t('studio.lifecycle.deleteText', { name }) }}</p>
        <div class="dlg__actions">
          <button type="button" class="btn btn--ghost" @click="deleting = false">{{ t('common.cancel') }}</button>
          <button type="button" class="btn btn--danger" :disabled="life.busy.value" data-testid="delete-confirm" @click="remove">{{ t('studio.lifecycle.deleteConfirm') }}</button>
        </div>
      </div>
    </v-dialog>
    <span v-if="experiment === null && studio.config" class="tw:sr-only">{{ name }}</span>
  </header>
</template>

<style scoped>
.strip {
  container-type: inline-size;
  display: flex;
  align-items: stretch;
  min-inline-size: 0;
  block-size: 50px;
  padding-inline: 6px;
  background: rgb(var(--v-theme-surface));
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
/* groups keep their size; only the experiment's name gives way (it truncates), then priorities apply */
.grp {
  display: flex;
  flex: none;
  flex-direction: column;
  justify-content: center;
  gap: 2px;
  min-inline-size: 0;
  padding-inline: 8px;
}
.grp + .grp {
  border-inline-start: 1px solid rgb(var(--v-theme-border));
}
.strip__fill + .grp {
  border-inline-start: 0;
}
.grp__cap {
  padding-inline-start: 2px;
  white-space: nowrap;
  overflow: hidden;
}
.grp__body {
  display: flex;
  align-items: center;
  gap: 2px;
  min-inline-size: 0;
}
.grp--exp {
  flex: 0 1 auto;
}
.grp--exp .grp__body > * {
  flex: none;
}
.grp--exp .grp__body > .exp {
  flex: 0 1 auto;
}
.strip__fill {
  flex: 1 1 0;
}
.grp--util .grp__body {
  gap: 6px;
}

.exp {
  display: flex;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
  max-inline-size: 360px;
  block-size: 28px;
  padding-inline: 6px 4px;
  border-radius: 2px;
  font-size: var(--ia-fs-title);
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.exp:hover,
.sel:hover:not(:disabled) {
  background: color-mix(in srgb, rgb(var(--v-theme-ink)) 6%, transparent);
}
.exp__name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.exp__chev {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.state {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-inline: 2px 6px;
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
  white-space: nowrap;
}
.state__dot {
  inline-size: 6px;
  block-size: 6px;
  border-radius: 50%;
  background: rgb(var(--v-theme-success));
}
.state--dirty {
  color: rgb(var(--v-theme-warning));
  font-weight: 600;
}
.state--dirty .state__dot {
  background: rgb(var(--v-theme-warning));
}

.bands {
  gap: 3px;
}
.band {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  block-size: 26px;
  padding-inline: 6px 7px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 2px;
  color: rgb(var(--v-theme-ink-2));
}
.band:hover {
  border-color: rgb(var(--v-theme-field-line));
  color: rgb(var(--v-theme-ink));
}
.band[aria-checked='true'] {
  color: rgb(var(--v-theme-ink));
  border-color: var(--band);
  box-shadow: inset 0 -2px 0 var(--band);
  background: color-mix(in srgb, rgb(var(--v-theme-ink)) 4%, transparent);
}
.band__sw {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 1px;
  background: var(--band);
}
.band__custom {
  position: absolute;
  inset-block-start: -1px;
  inset-inline-end: -1px;
  inline-size: 0;
  block-size: 0;
  border-block-start: 6px solid rgb(var(--v-theme-class-custom));
  border-inline-start: 6px solid transparent;
}

.sel {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  block-size: 28px;
  min-inline-size: 104px;
  padding-inline: 8px 6px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 2px;
  color: rgb(var(--v-theme-ink));
  font-weight: 500;
}
.sel__v {
  flex: 1;
  text-align: start;
  white-space: nowrap;
}
.sel:disabled {
  color: rgb(var(--v-theme-ink-3));
}

/* a disabled Simulate also says why beside itself (the wrapper gives the same text on hover, focus and to screen readers) */
.why {
  max-inline-size: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.palette {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  block-size: 28px;
  padding-inline: 8px;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 2px;
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.palette:hover {
  border-color: rgb(var(--v-theme-border-strong));
  color: rgb(var(--v-theme-ink-2));
}

/* priorities: secondary view commands leave first (they stay in the overflow menu) */
@container (max-width: 1500px) {
  .opt--2,
  .palette__t {
    display: none;
  }
}
@container (max-width: 1440px) {
  .opt--1,
  .why,
  .palette kbd,
  .grp--run :deep(.jr__txt) {
    display: none;
  }
  .exp {
    max-inline-size: 240px;
  }
  .grp {
    padding-inline: 6px;
  }
}
@container (max-width: 1240px) {
  .exp {
    max-inline-size: 170px;
  }
  .state {
    font-size: 0;
    gap: 0;
  }
}

</style>
