<script setup lang="ts">
/**
 * The experiment part of the Studio toolbar: which experiment, saved or unsaved (a real comparison with the saved
 * configuration), Save (Ctrl+S), the experiment menu (New, Save as, Rename, Duplicate, Delete) and undo/redo.
 * Every action is a backend write through bns.app.experiments (lifecycle.ts).
 */
import { ChevronDown, ChevronRight, FileText, Redo2, RotateCcw, Save, Undo2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListTemplates } from '@/api/generated/experiments/experiments'
import type { ExperimentTemplate } from '@/api/generated/model'
import ExplainedAction from '@/components/ExplainedAction.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { useDesignActions } from '@/features/studio/actions'
import { changedElsewhere, deletedElsewhere, useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { useLifecycle } from '@/features/studio/lifecycle'
import NameDialog from '@/features/studio/NameDialog.vue'
import { useStudioStore } from '@/features/studio/store'
import { reportReason } from '@/features/studio/reasons'
import { templateName, templateTitle } from '@/features/studio/templates'
import { useStudioReasons } from '@/features/studio/useReasons'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{ experiments: { experiment_id: string; name: string; profile: string; enabled_stations: number; runs: number }[] }>()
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

const options = computed(() => props.experiments.map((e) => ({ value: e.experiment_id, title: e.name, subtitle: `${e.enabled_stations} · ${e.profile} · ${e.runs}` })))
</script>

<template>
  <!-- never narrower than its controls (min-width: auto): only the experiment name truncates; a narrower box let the
       map tools paint over the menu and undo/redo (Phase 7 audit) -->
  <div class="tw:flex tw:items-center tw:gap-1.5">
    <div class="exp-select tw:flex">
      <ToolbarSelect v-model="studio.experimentId" :options="options" :label="t('studio.experiment')" :placeholder="t('studio.noExperiment')" max-width="15rem" compact />
    </div>
    <v-tooltip :text="studio.dirty ? t('studio.editedNote') : t('studio.lifecycle.savedState')" max-width="360">
      <template #activator="{ props: tip }">
        <v-chip v-bind="tip" :color="studio.dirty ? 'warning' : undefined" size="small" class="tw:shrink-0" data-testid="dirty-state" :data-dirty="studio.dirty">
          {{ studio.dirty ? t('studio.lifecycle.unsaved') : t('studio.lifecycle.savedState') }}
        </v-chip>
      </template>
    </v-tooltip>
    <v-tooltip v-if="deletedElsewhere" :text="t('studio.lifecycle.deletedElsewhere')" max-width="360">
      <template #activator="{ props: tip }">
        <v-btn v-bind="tip" size="small" color="error" variant="tonal" class="tw:shrink-0" data-testid="deleted-elsewhere" @click="ask = 'saveAs'">{{ t('studio.lifecycle.saveAsKeep') }}</v-btn>
      </template>
    </v-tooltip>
    <v-tooltip v-if="changedElsewhere" :text="t('studio.lifecycle.changedElsewhere')" max-width="360">
      <template #activator="{ props: tip }">
        <v-chip v-bind="tip" color="error" size="small" class="tw:shrink-0">!</v-chip>
      </template>
    </v-tooltip>
    <ExplainedAction :reason="reasons.save.value">
      <v-btn
        size="small"
        :variant="studio.dirty ? 'flat' : 'text'"
        :color="studio.dirty ? 'primary' : undefined"
        :prepend-icon="Save"
        :disabled="!studio.config || blocked || life.busy.value"
        :title="`${t('studio.lifecycle.save')} (Ctrl+S)`"
        :loading="life.busy.value"
        data-testid="save"
        @click="life.save()"
      >
        {{ t('studio.lifecycle.save') }}
      </v-btn>
    </ExplainedAction>
    <v-menu location="bottom start">
      <template #activator="{ props: menu }">
        <v-btn v-bind="menu" icon size="small" variant="text" :aria-label="t('studio.lifecycle.menu')" :title="t('studio.lifecycle.menu')" data-testid="experiment-menu"><ChevronDown :size="16" /></v-btn>
      </template>
      <v-list density="compact" class="tw:border tw:border-line tw:py-1" min-width="200">
        <v-list-item min-height="30" :title="t('studio.lifecycle.new')" data-testid="menu-new" @click="ask = 'new'" />
        <v-menu location="end" submenu>
          <template #activator="{ props: sub }">
            <v-list-item v-bind="sub" min-height="30" :title="t('studio.templates.from')" data-testid="menu-from-template">
              <template #append><ChevronRight :size="14" /></template>
            </v-list-item>
          </template>
          <v-list density="compact" class="tw:border tw:border-line tw:py-1" min-width="260" data-testid="template-list">
            <v-list-item
              v-for="tpl in templateList.data.value?.templates ?? []"
              :key="tpl.id"
              min-height="30"
              :title="templateTitle(t, tpl)"
              :subtitle="tpl.classification.label"
              :data-testid="`template-${tpl.id}`"
              @click="fromTemplate(tpl)"
            />
            <v-divider class="tw:my-1" />
            <v-list-item min-height="30" :title="t('studio.lifecycle.duplicate6g')" :subtitle="reasons.savedOnly.value ?? undefined" :disabled="!studio.saved" data-testid="menu-duplicate-6g" @click="ask = 'duplicate6g'" />
          </v-list>
        </v-menu>
        <v-list-item min-height="30" :title="t('studio.lifecycle.saveAs')" :subtitle="reasons.save.value ?? undefined" :disabled="!studio.config || blocked" data-testid="menu-save-as" @click="ask = 'saveAs'" />
        <v-list-item min-height="30" :title="t('studio.lifecycle.rename')" :subtitle="reasons.savedOnly.value ?? undefined" :disabled="!studio.saved" data-testid="menu-rename" @click="ask = 'rename'" />
        <v-list-item min-height="30" :title="t('studio.lifecycle.duplicate')" :subtitle="reasons.savedOnly.value ?? undefined" :disabled="!studio.saved" data-testid="menu-duplicate" @click="ask = 'duplicate'" />
        <v-divider class="tw:my-1" />
        <v-list-item min-height="30" :title="t('studio.lifecycle.delete')" :subtitle="reasons.savedOnly.value ?? undefined" :disabled="!studio.saved" base-color="error" data-testid="menu-delete" @click="deleting = true" />
      </v-list>
    </v-menu>
    <ExplainedAction :reason="reportReason(newestRun, t)">
      <v-btn
        icon
        size="small"
        variant="text"
        :disabled="!reportHref"
        :href="reportHref ?? undefined"
        target="_blank"
        rel="noopener"
        :aria-label="t('studio.lifecycle.report')"
        :title="newestRun ? t('studio.lifecycle.reportOf', { run: newestRun }) : t('studio.lifecycle.noRunYet')"
        data-testid="experiment-report"
      >
        <FileText :size="15" />
      </v-btn>
    </ExplainedAction>
    <div class="tw:flex tw:shrink-0 tw:items-center">
      <v-btn icon size="small" variant="text" :disabled="!studio.past.length" :aria-label="t('studio.undo')" :title="`${t('studio.undo')} (Ctrl+Z)`" @click="studio.undo()"><Undo2 :size="16" /></v-btn>
      <v-btn icon size="small" variant="text" :disabled="!studio.future.length" :aria-label="t('studio.redo')" :title="`${t('studio.redo')} (Ctrl+Y)`" @click="studio.redo()"><Redo2 :size="16" /></v-btn>
      <v-btn v-if="studio.dirty" icon size="small" variant="text" :aria-label="t('studio.revert')" :title="t('studio.revert')" @click="studio.revert()"><RotateCcw :size="15" /></v-btn>
    </div>

    <NameDialog :open="ask !== null" :title="dialog.title" :note="dialog.note" :initial="dialog.initial" :action="dialog.action" :busy="life.busy.value || actions.busy.value" @update:open="(v) => !v && (ask = null)" @submit="submit" />
    <span v-if="actions.error.value" class="tw:text-2xs tw:text-bad" role="alert">{{ actions.error.value }}</span>
    <v-dialog v-model="deleting" max-width="440">
      <v-card class="tw:border tw:border-line" data-testid="delete-dialog">
        <div class="tw:border-b tw:border-line tw:px-4 tw:py-2.5 tw:text-sm tw:font-semibold">{{ t('studio.lifecycle.deleteTitle') }}</div>
        <v-card-text class="tw:text-xs">{{ t('studio.lifecycle.deleteText', { name }) }}</v-card-text>
        <v-card-actions class="tw:justify-end tw:gap-2 tw:px-4 tw:pb-3">
          <v-btn variant="text" @click="deleting = false">{{ t('common.cancel') }}</v-btn>
          <v-btn color="error" :loading="life.busy.value" data-testid="delete-confirm" @click="remove">{{ t('studio.lifecycle.deleteConfirm') }}</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<style scoped>
/* the experiment name truncates to the window: wide enough to read, narrow enough to leave the map tools room */
.exp-select {
  inline-size: clamp(7rem, 11vw, 15rem);
}
</style>
