<script setup lang="ts">
/**
 * The experiment the Studio works on, in the top bar (Atlas: where you are): the switcher (the area's experiments, then
 * New, From template, Save as, Rename, Duplicate, Delete, discard edits and the newest run's report), the saved state
 * (a real comparison with the saved configuration), saved or deleted elsewhere, undo and redo, and Save (Ctrl+S).
 * Every action is a backend write through bns.app.experiments (lifecycle.ts, actions.ts); unavailable ones say why
 * (reasons.ts).
 */
import { Check, ChevronDown, ChevronRight, FileText, FilePlus2, Files, PenLine, Redo2, RotateCcw, Save, Sparkles, Trash2, TriangleAlert, Undo2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListTemplates } from '@/api/generated/experiments/experiments'
import type { ExperimentTemplate } from '@/api/generated/model'
import ExplainedAction from '@/components/ExplainedAction.vue'
import { useDesignActions } from '@/features/studio/actions'
import { changedElsewhere, deletedElsewhere, useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { useLifecycle } from '@/features/studio/lifecycle'
import NameDialog from '@/features/studio/NameDialog.vue'
import { reportReason } from '@/features/studio/reasons'
import { useStudioStore } from '@/features/studio/store'
import { templateName, templateTitle } from '@/features/studio/templates'
import { useStudioReasons } from '@/features/studio/useReasons'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const studio = useStudioStore()
const life = useLifecycle()
const design = useDesign()
const actions = useDesignActions()
const d = useStudioData()
const ui = useUiStore()
const reasons = useStudioReasons()

/** the printable report of this experiment's newest run (GET /runs/{id}/report, in the interface language) */
const newestRun = computed(() => d.experimentRuns.value[0]?.run_id ?? null)
const reportHref = computed(() => (newestRun.value ? `/api/v1/runs/${encodeURIComponent(newestRun.value)}/report?lang=${ui.lang === 'en' ? 'en' : 'ar'}` : null))

type Ask = 'new' | 'saveAs' | 'rename' | 'duplicate' | 'duplicate6g' | 'template' | null
const ask = ref<Ask>(null)
/** templates of a new experiment (A13): the research baseline and the recorded sensitivity cases, classified by bns */
const templateArea = computed(() => studio.config?.area ?? d.area.value?.name ?? '')
const templateList = useListTemplates(computed(() => ({ area: templateArea.value })), { query: { enabled: computed(() => !!templateArea.value), staleTime: 5 * 60_000 } })
const chosen = ref<ExperimentTemplate | null>(null)
function fromTemplate(tpl: ExperimentTemplate): void {
  chosen.value = tpl
  ask.value = 'template'
}
const deleting = ref(false)
const name = computed(() => studio.config?.name ?? '')
const blocked = computed(() => design.errors.value.length > 0)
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
      const note =
        tpl.kind === 'baseline'
          ? t('studio.templates.baselineNote', { label: tpl.classification.label })
          : t('studio.templates.sensitivityNote', { label: tpl.classification.label, source: tpl.source ?? '', recorded: tpl.recorded_in ?? '' })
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
</script>

<template>
  <div class="xb" data-testid="experiment-bar">
    <v-menu location="bottom start" max-height="560" :close-on-content-click="true">
      <template #activator="{ props: menu, isActive }">
        <button
          v-bind="menu"
          type="button"
          class="xb__switch"
          :class="{ 'xb__switch--open': isActive }"
          :aria-label="`${t('studio.experiment')}: ${studio.config?.name ?? t('studio.noExperiment')} · ${t('studio.lifecycle.menu')}`"
          :title="t('studio.lifecycle.menu')"
          data-testid="experiment-menu"
        >
          <bdi dir="auto" class="xb__name">{{ studio.config?.name ?? t('studio.noExperiment') }}</bdi>
          <ChevronDown :size="15" class="xb__chev" aria-hidden="true" />
        </button>
      </template>
      <div class="at-pop xb__menu">
        <p class="at-pop__head">{{ t('studio.lifecycle.experimentsOf', { area: d.area.value?.name ?? '' }) }}</p>
        <v-list density="compact" bg-color="transparent" class="xb__list" :aria-label="t('studio.experiment')">
          <v-list-item
            v-for="e in d.areaExperiments.value"
            :key="e.experiment_id"
            :active="e.experiment_id === studio.experimentId"
            :data-experiment="e.experiment_id"
            @click="studio.experimentId = e.experiment_id"
          >
            <div class="xb__item">
              <bdi dir="auto" class="xb__item-name">{{ e.name }}</bdi>
              <span class="xb__item-meta">{{ t('studio.lifecycle.experimentMeta', { stations: e.enabled_stations, runs: e.runs, profile: e.profile }) }}</span>
            </div>
            <template v-if="e.experiment_id === studio.experimentId" #append><Check :size="15" aria-hidden="true" /></template>
          </v-list-item>
          <v-list-item v-if="!d.areaExperiments.value.length" disabled :title="t('studio.noExperiment')" />
        </v-list>
        <div class="at-pop__sep" />
        <v-list density="compact" bg-color="transparent" class="xb__actions">
          <v-list-item :prepend-icon="FilePlus2" :title="t('studio.lifecycle.new')" data-testid="menu-new" @click="ask = 'new'" />
          <v-menu location="end" submenu>
            <template #activator="{ props: sub }">
              <v-list-item v-bind="sub" :prepend-icon="Sparkles" :title="t('studio.templates.from')" data-testid="menu-from-template">
                <template #append><ChevronRight :size="15" class="xb__sub" aria-hidden="true" /></template>
              </v-list-item>
            </template>
            <div class="at-pop xb__menu xb__sub-menu">
              <v-list density="compact" bg-color="transparent" data-testid="template-list">
                <v-list-item
                  v-for="tpl in templateList.data.value?.templates ?? []"
                  :key="tpl.id"
                  :title="templateTitle(t, tpl)"
                  :subtitle="tpl.classification.label"
                  :data-testid="`template-${tpl.id}`"
                  @click="fromTemplate(tpl)"
                />
                <div class="at-pop__sep" />
                <v-list-item :title="t('studio.lifecycle.duplicate6g')" :subtitle="reasons.savedOnly.value ?? undefined" :disabled="!studio.saved" data-testid="menu-duplicate-6g" @click="ask = 'duplicate6g'" />
              </v-list>
            </div>
          </v-menu>
          <v-list-item :prepend-icon="Save" :title="t('studio.lifecycle.saveAs')" :subtitle="reasons.save.value ?? undefined" :disabled="!studio.config || blocked" data-testid="menu-save-as" @click="ask = 'saveAs'" />
          <v-list-item :prepend-icon="PenLine" :title="t('studio.lifecycle.rename')" :subtitle="reasons.savedOnly.value ?? undefined" :disabled="!studio.saved" data-testid="menu-rename" @click="ask = 'rename'" />
          <v-list-item :prepend-icon="Files" :title="t('studio.lifecycle.duplicate')" :subtitle="reasons.savedOnly.value ?? undefined" :disabled="!studio.saved" data-testid="menu-duplicate" @click="ask = 'duplicate'" />
          <v-list-item :prepend-icon="RotateCcw" :title="t('studio.revert')" :subtitle="studio.dirty ? undefined : t('studio.lifecycle.nothingToRevert')" :disabled="!studio.dirty" data-testid="menu-revert" @click="studio.revert()" />
          <div class="at-pop__sep" />
          <v-list-item :prepend-icon="Trash2" :title="t('studio.lifecycle.delete')" :subtitle="reasons.savedOnly.value ?? undefined" :disabled="!studio.saved" base-color="error" data-testid="menu-delete" @click="deleting = true" />
        </v-list>
      </div>
    </v-menu>

    <v-tooltip :text="studio.dirty ? t('studio.editedNote') : t('studio.lifecycle.savedState')" max-width="360" location="bottom">
      <template #activator="{ props: tip }">
        <span v-bind="tip" class="xb__state" :class="{ 'xb__state--dirty': studio.dirty }" role="status" data-testid="dirty-state" :data-dirty="studio.dirty">
          <span class="xb__dot" aria-hidden="true" /><span class="xb__state-text">{{ studio.dirty ? t('studio.lifecycle.unsaved') : t('studio.lifecycle.savedState') }}</span>
        </span>
      </template>
    </v-tooltip>
    <v-tooltip v-if="deletedElsewhere" :text="t('studio.lifecycle.deletedElsewhere')" max-width="360" location="bottom">
      <template #activator="{ props: tip }">
        <button v-bind="tip" type="button" class="at-btn at-btn--sm at-btn--danger xb__alert" data-testid="deleted-elsewhere" @click="ask = 'saveAs'"><TriangleAlert :size="14" aria-hidden="true" />{{ t('studio.lifecycle.saveAsKeep') }}</button>
      </template>
    </v-tooltip>
    <v-tooltip v-if="changedElsewhere" :text="t('studio.lifecycle.changedElsewhere')" max-width="360" location="bottom">
      <template #activator="{ props: tip }">
        <span v-bind="tip" class="at-tag at-tag--bad" tabindex="0" role="status" data-testid="changed-elsewhere">{{ t('studio.lifecycle.changedShort') }}</span>
      </template>
    </v-tooltip>

    <span class="xb__sep" aria-hidden="true" />
    <div class="xb__group" role="group" :aria-label="t('studio.lifecycle.editing')">
      <button type="button" class="at-icon" :disabled="!studio.past.length" :aria-label="t('studio.undo')" :title="`${t('studio.undo')} (Ctrl+Z)`" data-testid="undo-edit" @click="studio.undo()"><Undo2 :size="17" /></button>
      <button type="button" class="at-icon" :disabled="!studio.future.length" :aria-label="t('studio.redo')" :title="`${t('studio.redo')} (Ctrl+Y)`" data-testid="redo-edit" @click="studio.redo()"><Redo2 :size="17" /></button>
      <ExplainedAction :reason="reasons.save.value">
        <template #default="{ disabled }">
          <button
            type="button"
            class="at-btn at-btn--sm"
            :class="studio.dirty ? 'at-btn--primary' : 'at-btn--quiet'"
            :disabled="disabled || life.busy.value"
            :title="`${t('studio.lifecycle.save')} (Ctrl+S)`"
            data-testid="save"
            @click="life.save()"
          >
            <span v-if="life.busy.value" class="xb__spin at-spin" aria-hidden="true" /><Save v-else :size="15" aria-hidden="true" />{{ t('studio.lifecycle.save') }}
          </button>
        </template>
      </ExplainedAction>
      <ExplainedAction :reason="reportReason(newestRun, t)">
        <template #default="{ disabled }">
          <a
            v-if="!disabled && reportHref"
            class="at-icon"
            :href="reportHref"
            target="_blank"
            rel="noopener"
            :aria-label="t('studio.lifecycle.report')"
            :title="t('studio.lifecycle.reportOf', { run: newestRun })"
            data-testid="experiment-report"
          ><FileText :size="16" /></a>
          <button v-else type="button" class="at-icon" disabled :aria-label="t('studio.lifecycle.report')" data-testid="experiment-report"><FileText :size="16" /></button>
        </template>
      </ExplainedAction>
    </div>

    <p v-if="actions.error.value" class="at-note at-note--bad xb__error" role="alert">{{ actions.error.value }}</p>

    <NameDialog :open="ask !== null" :title="dialog.title" :note="dialog.note" :initial="dialog.initial" :action="dialog.action" :busy="life.busy.value || actions.busy.value" @update:open="(v) => !v && (ask = null)" @submit="submit" />
    <v-dialog v-model="deleting" max-width="460">
      <div class="at-dialog" role="alertdialog" aria-labelledby="studio-delete-title" data-testid="delete-dialog">
        <h2 id="studio-delete-title" class="at-dialog__title">{{ t('studio.lifecycle.deleteTitle') }}</h2>
        <p class="at-dialog__text">{{ t('studio.lifecycle.deleteText', { name }) }}</p>
        <div class="at-dialog__actions">
          <button type="button" class="at-btn at-btn--quiet" @click="deleting = false">{{ t('common.cancel') }}</button>
          <button type="button" class="at-btn at-btn--secondary xb__danger" :disabled="life.busy.value" data-testid="delete-confirm" @click="remove"><Trash2 :size="15" aria-hidden="true" />{{ t('studio.lifecycle.deleteConfirm') }}</button>
        </div>
      </div>
    </v-dialog>
  </div>
</template>

<style scoped>
.xb {
  display: flex;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
}
.xb__switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
  max-inline-size: clamp(8rem, 16vw, 18rem);
  block-size: 34px;
  padding-inline: 10px 8px;
  border-radius: 8px;
  color: rgb(var(--v-theme-ink));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
  background: rgb(var(--v-theme-surface));
  transition: box-shadow 120ms ease-out, background-color 120ms ease-out;
}
.xb__switch:hover,
.xb__switch--open {
  background: rgb(var(--v-theme-selected-bg));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-ink-2));
}
.xb__name {
  overflow: hidden;
  font-size: 0.875rem;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.xb__chev {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.xb__menu {
  display: flex;
  flex-direction: column;
  inline-size: 380px;
  max-inline-size: calc(100vw - 32px);
  max-block-size: calc(100dvh - 72px);
}
/* the area's experiments scroll in their own part; the actions below always stay in view */
.xb__list {
  flex: 0 1 auto;
  min-block-size: 96px;
  overflow: auto;
  overscroll-behavior: contain;
}
.xb__actions {
  flex: none;
}
.xb__sub-menu {
  overflow: auto;
  overscroll-behavior: contain;
}
.xb__item {
  display: grid;
  gap: 1px;
  padding-block: 4px;
}
.xb__item-name {
  font-size: 0.875rem;
  font-weight: 500;
}
.xb__item-meta {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
.xb__sub {
  color: rgb(var(--v-theme-ink-3));
}
[dir='rtl'] .xb__sub {
  scale: -1 1;
}
.xb__state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
  padding-inline: 4px;
  border-radius: 6px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
}
.xb__dot {
  flex: none;
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  background: rgb(var(--v-theme-success));
}
.xb__state--dirty {
  font-weight: 600;
  color: rgb(var(--v-theme-warning));
}
.xb__state--dirty .xb__dot {
  background: rgb(var(--v-theme-warning));
}
.xb__alert {
  flex: none;
}
.xb__sep {
  flex: none;
  inline-size: 1px;
  block-size: 22px;
  margin-inline: 2px;
  background: rgb(var(--v-theme-border));
}
.xb__group {
  display: flex;
  flex: none;
  align-items: center;
  gap: 2px;
}
.xb__spin {
  display: inline-block;
  inline-size: 14px;
  block-size: 14px;
  border: 2px solid currentColor;
  border-inline-end-color: transparent;
  border-radius: 50%;
}
.xb__error {
  max-inline-size: 18rem;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.xb__danger {
  color: rgb(var(--v-theme-error));
}
/* narrower windows: the saved state keeps its dot and its announced text, the name the room */
@media (max-width: 1499.98px) {
  .xb__state-text {
    position: absolute;
    inline-size: 1px;
    block-size: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
  .xb__dot {
    inline-size: 10px;
    block-size: 10px;
  }
}
</style>
