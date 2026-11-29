<script setup lang="ts">
/**
 * Atlas's command sheet, row 1: which experiment (switcher and its actions), its saved state, the stage rail
 * (Area → Stations → Carriers → Simulate → Results; done / current / stale / not started) and, at the end, the one
 * job status of the studio and the interface preferences. Nothing here repeats what a sheet shows (issue 11): the run
 * and its classification live in the results sheet, coordinates at the map.
 */
import { Check, ChevronDown, Clock3, FileText, Loader2, Moon, Palette, Redo2, RotateCcw, Save, Sun, Undo2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListJobs } from '@/api/generated/jobs/jobs'
import { changedElsewhere, deletedElsewhere, useStudioData } from '@/features/studio/data'
import { ACTIVE_JOB, useDesign } from '@/features/studio/design'
import { useLifecycle } from '@/features/studio/lifecycle'
import { useStudioStore } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

import EngField from '../ui/EngField.vue'
import { STAGES, type StageId, type StageState } from './layout'

const props = defineProps<{ stage: StageId; states: Record<StageId, StageState>; issues: Partial<Record<StageId, number>> }>()
const emit = defineEmits<{ stage: [id: StageId] }>()
const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const life = useLifecycle()

const jobs = useListJobs({ limit: 20 })
const active = computed(() => (jobs.data.value ?? []).find((j) => ACTIVE_JOB.has(j.state)) ?? null)
const blocked = computed(() => design.errors.value.length > 0)
const newestRun = computed(() => d.experimentRuns.value[0]?.run_id ?? null)
const reportHref = computed(() => (newestRun.value ? `/api/v1/runs/${encodeURIComponent(newestRun.value)}/report?lang=${ui.lang === 'en' ? 'en' : 'ar'}` : null))

const asking = ref(false)
const newName = ref('')
function askSaveAs(): void {
  newName.value = t('studio.lifecycle.copyOf', { name: studio.config?.name ?? '' })
  asking.value = true
}
async function saveAs(): Promise<void> {
  if (newName.value.trim() && (await life.saveAs(newName.value.trim()))) asking.value = false
}

function stageTitle(id: StageId): string {
  const s = props.states[id]
  const state = id === props.stage ? t('protoB.stage.current') : t(`protoB.stage.state.${s}`)
  return `${t(`protoB.stage.${id}`)} · ${state}`
}
</script>

<template>
  <div class="tb">
    <div class="tb__exp">
      <span class="tb__mark" aria-hidden="true" :data-theme="ui.theme">
        <svg viewBox="0 0 20 20" width="20" height="20"><circle cx="10" cy="10" r="3" fill="currentColor" /><path d="M10 10 L17 6 A8 8 0 0 1 17 14 Z" fill="currentColor" opacity=".35" /><circle cx="10" cy="10" r="8.5" fill="none" stroke="currentColor" stroke-width="1.5" /></svg>
      </span>
      <v-menu location="bottom start" max-height="520">
        <template #activator="{ props: menu, isActive }">
          <button v-bind="menu" type="button" class="tb__switch" :class="{ 'tb__switch--open': isActive }" :aria-label="t('studio.experiment')" data-testid="b-experiment">
            <bdi dir="auto" class="tb__name">{{ studio.config?.name ?? t('studio.noExperiment') }}</bdi>
            <ChevronDown :size="15" class="tb__chev" aria-hidden="true" />
          </button>
        </template>
        <div class="b-pop tb__menu">
          <p class="b-pop__head">{{ t('protoB.top.experiments', { area: d.area.value?.name ?? '' }) }}</p>
          <v-list density="compact" bg-color="transparent" :aria-label="t('studio.experiment')">
            <v-list-item
              v-for="e in d.areaExperiments.value"
              :key="e.experiment_id"
              :active="e.experiment_id === studio.experimentId"
              :data-experiment="e.experiment_id"
              @click="studio.experimentId = e.experiment_id"
            >
              <div class="tb__item">
                <bdi dir="auto" class="tb__item-name">{{ e.name }}</bdi>
                <span class="tb__item-meta">{{ t('protoB.top.experimentMeta', { stations: e.enabled_stations, runs: e.runs, profile: e.profile }) }}</span>
              </div>
            </v-list-item>
          </v-list>
          <div class="b-pop__sep" />
          <v-list density="compact" bg-color="transparent">
            <v-list-item :disabled="!studio.config || blocked" :prepend-icon="Save" :title="t('studio.lifecycle.saveAs')" @click="askSaveAs" />
            <v-list-item :disabled="!studio.dirty" :prepend-icon="RotateCcw" :title="t('studio.revert')" @click="studio.revert()" />
            <v-list-item :disabled="!reportHref" :prepend-icon="FileText" :title="newestRun ? t('studio.lifecycle.report') : t('studio.lifecycle.noRunYet')" :href="reportHref ?? undefined" target="_blank" rel="noopener" />
          </v-list>
        </div>
      </v-menu>
      <span class="tb__state" :class="{ 'tb__state--dirty': studio.dirty }" :title="studio.dirty ? t('studio.editedNote') : t('studio.lifecycle.savedState')" data-testid="b-dirty" :data-dirty="studio.dirty">
        <span class="tb__state-dot" aria-hidden="true" /><span class="tb__state-text">{{ studio.dirty ? t('studio.lifecycle.unsaved') : t('studio.lifecycle.savedState') }}</span>
      </span>
      <span v-if="changedElsewhere || deletedElsewhere" class="tb__alert" role="alert">{{ deletedElsewhere ? t('protoB.top.deletedElsewhere') : t('protoB.top.changedElsewhere') }}</span>
      <div class="tb__group" role="group" :aria-label="t('protoB.top.editing')">
        <button type="button" class="b-icon" :disabled="!studio.past.length" :aria-label="t('studio.undo')" :title="`${t('studio.undo')} (Ctrl+Z)`" @click="studio.undo()"><Undo2 :size="16" /></button>
        <button type="button" class="b-icon" :disabled="!studio.future.length" :aria-label="t('studio.redo')" :title="`${t('studio.redo')} (Ctrl+Y)`" @click="studio.redo()"><Redo2 :size="16" /></button>
        <button
          type="button"
          class="b-btn"
          :class="studio.dirty ? 'b-btn--primary' : 'b-btn--quiet'"
          :disabled="!studio.config || blocked || life.busy.value || !studio.dirty"
          :title="blocked ? t('studio.lifecycle.blocked') : `${t('studio.lifecycle.save')} (Ctrl+S)`"
          data-testid="b-save"
          @click="life.save()"
        >
          <Loader2 v-if="life.busy.value" :size="15" class="b-spin" /><Save v-else :size="15" />{{ t('studio.lifecycle.save') }}
        </button>
      </div>
    </div>

    <nav class="rail" :aria-label="t('protoB.stage.label')" data-testid="b-stage-rail">
      <ol class="rail__list">
        <li v-for="(id, i) in STAGES" :key="id" class="rail__item">
          <span v-if="i > 0" class="rail__link" :class="{ 'rail__link--done': states[STAGES[i - 1]!] === 'done' }" aria-hidden="true" />
          <button
            type="button"
            class="rail__step"
            :class="[`rail__step--${states[id]}`, { 'rail__step--current': id === stage }]"
            :aria-current="id === stage ? 'step' : undefined"
            :title="stageTitle(id)"
            :data-stage="id"
            :data-state="states[id]"
            @click="emit('stage', id)"
          >
            <span class="rail__mark" aria-hidden="true">
              <Check v-if="states[id] === 'done'" :size="12" :stroke-width="3" />
              <Clock3 v-else-if="states[id] === 'stale'" :size="12" :stroke-width="2.6" />
              <Loader2 v-else-if="states[id] === 'running'" :size="12" :stroke-width="2.6" class="b-spin" />
              <span v-else class="rail__num">{{ i + 1 }}</span>
            </span>
            <span class="rail__label">{{ t(`protoB.stage.${id}`) }}</span>
            <span v-if="issues[id]" class="rail__issues" :aria-label="t('protoB.stage.issues', { n: issues[id] })">{{ issues[id] }}</span>
            <span class="tw:sr-only">{{ id === stage ? t('protoB.stage.current') : t(`protoB.stage.state.${states[id]}`) }}</span>
          </button>
        </li>
      </ol>
    </nav>

    <div class="tb__end">
      <button type="button" class="tb__job" :class="{ 'tb__job--on': !!active }" :title="active ? t('job.traces', { done: active.done, total: active.total }) : t('job.idle')" data-testid="b-job" @click="emit('stage', 'simulate')">
        <Loader2 v-if="active" :size="15" class="b-spin" aria-hidden="true" />
        <span v-else class="tb__job-dot" aria-hidden="true" />
        <span class="tb__job-text">{{ active ? `${active.state === 'queued' ? t('job.queued') : t('job.running')} · ${t('job.traces', { done: active.done, total: active.total })}` : t('job.idle') }}</span>
      </button>
      <div class="tb__lang" role="radiogroup" :aria-label="t('settings.language')">
        <button type="button" role="radio" lang="ar" :aria-checked="ui.lang === 'ar'" :class="{ on: ui.lang === 'ar' }" @click="ui.lang = 'ar'">ع</button>
        <button type="button" role="radio" lang="en" :aria-checked="ui.lang === 'en'" :class="{ on: ui.lang === 'en' }" @click="ui.lang = 'en'">EN</button>
      </div>
      <button type="button" class="b-icon" :aria-label="t('palette.toggleTheme')" :title="t('palette.toggleTheme')" data-testid="b-theme" @click="ui.themePreference = ui.theme === 'dark' ? 'light' : 'dark'">
        <Sun v-if="ui.theme === 'dark'" :size="17" /><Moon v-else :size="17" />
      </button>
      <RouterLink to="/prototype/b/system" class="b-icon" :aria-label="t('protoB.system.open')" :title="t('protoB.system.open')"><Palette :size="17" /></RouterLink>
    </div>

    <v-dialog v-model="asking" max-width="440">
      <div class="b-dialog" role="document">
        <h2 class="b-dialog__title">{{ t('studio.lifecycle.saveAsTitle') }}</h2>
        <p class="b-dialog__text">{{ t('studio.lifecycle.saveAsNote') }}</p>
        <EngField :model-value="newName" :label="t('studio.lifecycle.name')" :numeric="false" @commit="(v) => (newName = String(v))" />
        <div class="b-dialog__actions">
          <button type="button" class="b-btn b-btn--quiet" @click="asking = false">{{ t('common.cancel') }}</button>
          <button type="button" class="b-btn b-btn--primary" :disabled="life.busy.value" @click="saveAs">{{ t('studio.lifecycle.save') }}</button>
        </div>
      </div>
    </v-dialog>
  </div>
</template>

<style scoped>
.tb {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  block-size: 52px;
  padding-inline: 10px;
}
.tb__exp {
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
}
.tb__mark {
  display: grid;
  place-items: center;
  flex: none;
  inline-size: 32px;
  block-size: 32px;
  border-radius: 9px;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
}
.tb__switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
  max-inline-size: 300px;
  block-size: 36px;
  padding-inline: 10px 8px;
  border-radius: 8px;
}
.tb__switch:hover,
.tb__switch--open {
  background: rgba(var(--v-theme-ink), 0.06);
}
.tb__name {
  font-size: 15px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tb__chev {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.tb__menu {
  inline-size: 380px;
}
.tb__item {
  display: grid;
  gap: 1px;
  padding-block: 4px;
}
.tb__item-name {
  font-size: 14px;
  font-weight: 500;
}
.tb__item-meta {
  font-size: 12px;
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
.tb__state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
}
.tb__state-dot {
  inline-size: 7px;
  block-size: 7px;
  border-radius: 50%;
  background: rgb(var(--v-theme-success));
}
.tb__state--dirty {
  color: rgb(var(--v-theme-warning));
  font-weight: 600;
}
.tb__state--dirty .tb__state-dot {
  background: rgb(var(--v-theme-warning));
}
.tb__alert {
  font-size: 12px;
  font-weight: 600;
  color: rgb(var(--v-theme-error));
  white-space: nowrap;
}
.tb__group {
  display: flex;
  align-items: center;
  gap: 2px;
  flex: none;
}
.rail__list {
  display: flex;
  align-items: center;
}
.rail__item {
  display: flex;
  align-items: center;
}
.rail__link {
  inline-size: 14px;
  block-size: 2px;
  border-radius: 1px;
  background: rgb(var(--v-theme-border-strong));
}
.rail__link--done {
  background: rgb(var(--v-theme-ink-2));
}
.rail__step {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  block-size: 36px;
  padding-inline: 8px 12px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  white-space: nowrap;
  transition: background-color 120ms ease-out;
}
.rail__step:hover {
  background: rgba(var(--v-theme-ink), 0.06);
  color: rgb(var(--v-theme-ink));
}
.rail__mark {
  display: grid;
  place-items: center;
  inline-size: 22px;
  block-size: 22px;
  border-radius: 50%;
  flex: none;
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-border-strong));
  color: rgb(var(--v-theme-ink-3));
}
.rail__num {
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.rail__step--done .rail__mark {
  box-shadow: none;
  background: rgb(var(--v-theme-ink-2));
  color: rgb(var(--v-theme-surface));
}
.rail__step--stale .rail__mark {
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-stale));
  background: rgba(var(--v-theme-stale), 0.12);
  color: rgb(var(--v-theme-stale));
}
.rail__step--running .rail__mark {
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-info));
  color: rgb(var(--v-theme-info));
}
.rail__step--current {
  background: rgb(var(--v-theme-ink));
  color: rgb(var(--v-theme-surface));
  font-weight: 600;
}
.rail__step--current:hover {
  background: rgb(var(--v-theme-ink));
  color: rgb(var(--v-theme-surface));
}
.rail__step--current .rail__mark {
  box-shadow: inset 0 0 0 1.5px rgba(var(--v-theme-surface), 0.7);
  background: transparent;
  color: rgb(var(--v-theme-surface));
}
.rail__step--current.rail__step--done .rail__mark {
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-ink));
}
.rail__step--current.rail__step--stale .rail__mark {
  background: rgb(var(--v-theme-stale));
  color: rgb(var(--v-theme-ink));
  box-shadow: none;
}
.rail__issues {
  display: grid;
  place-items: center;
  min-inline-size: 18px;
  block-size: 18px;
  padding-inline: 5px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-error));
}
.rail__step:focus-visible,
.tb__switch:focus-visible,
.tb__job:focus-visible,
.tb__lang button:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: 2px;
}
.tb__end {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  min-inline-size: 0;
}
.tb__job {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  block-size: 32px;
  padding-inline: 10px;
  border-radius: 8px;
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
}
.tb__job:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.tb__job--on {
  color: rgb(var(--v-theme-info));
  font-weight: 600;
}
.tb__job-dot {
  inline-size: 7px;
  block-size: 7px;
  border-radius: 50%;
  flex: none;
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-ink-3));
}
.tb__job-text {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}
.tb__lang {
  display: inline-flex;
  padding: 2px;
  border-radius: 8px;
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
  flex: none;
}
.tb__lang button {
  min-inline-size: 30px;
  block-size: 26px;
  border-radius: 6px;
  font-size: 13px;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-2));
}
.tb__lang button.on {
  background: rgb(var(--v-theme-surface-bright));
  color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgba(var(--v-theme-border-strong), 0.6);
}
@media (max-width: 1500px) {
  .tb__state-text {
    position: absolute;
    inline-size: 1px;
    block-size: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
  .tb__state-dot {
    inline-size: 9px;
    block-size: 9px;
  }
  .tb__switch {
    max-inline-size: 220px;
  }
  .rail__step {
    padding-inline: 6px 10px;
    font-size: 13px;
  }
  .rail__link {
    inline-size: 8px;
  }
}
</style>
