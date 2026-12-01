<script setup lang="ts">
/**
 * Move a project to the trash, or delete its records permanently (project-driven Task 05). Before anything is done
 * the dialog shows the server's dependency preview: the database records that go, the run records that stay (never
 * deleted), and the files that stay — removing a project never deletes a file (scenes, run folders, snapshots,
 * experiment files). Moving to the trash is reversible; a permanent deletion needs the project's exact name and is
 * refused while its jobs run or while its areas hold field observations.
 */
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetProjectDependencies } from '@/api/generated/projects/projects'
import QueryState from '@/features/projects/QueryState.vue'

const props = defineProps<{ project: { id: string; name: string } | null; mode: 'trash' | 'purge'; busy?: boolean; error?: string | null }>()
const emit = defineEmits<{ close: []; confirm: [typed: string] }>()
const { t } = useI18n()
const id = useId()
const projectId = computed(() => props.project?.id ?? '')
const deps = useGetProjectDependencies(projectId, { query: { enabled: computed(() => !!props.project), staleTime: 0, gcTime: 0 } })
const typed = ref('')
watch(() => props.project, () => (typed.value = ''))

const d = computed(() => deps.data.value ?? null)
const blockers = computed(() => (props.mode === 'trash' ? d.value?.blockers : d.value?.purge_blockers) ?? [])
const allowed = computed(() => !!d.value && (props.mode === 'trash' ? d.value.can_trash : d.value.can_delete_permanently))
const ready = computed(() => allowed.value && (props.mode === 'trash' || typed.value === props.project?.name))
</script>

<template>
  <v-dialog :model-value="!!project" max-width="560" :aria-labelledby="`${id}-title`" @update:model-value="(v) => !v && emit('close')">
    <form v-if="project" class="at-dialog" :aria-labelledby="`${id}-title`" data-testid="project-remove-dialog" @submit.prevent="ready && emit('confirm', typed)">
      <h2 :id="`${id}-title`" class="at-dialog__title">{{ mode === 'trash' ? t('projects.lifecycle.trashTitle') : t('projects.lifecycle.purgeTitle') }}</h2>
      <p class="at-dialog__text">
        <bdi dir="auto" class="rd__name">{{ project.name }}</bdi> — {{ mode === 'trash' ? t('projects.lifecycle.trashText') : t('projects.lifecycle.purgeText') }}
      </p>
      <QueryState :loading="deps.isLoading.value" :error="deps.error.value" compact @retry="deps.refetch()">
        <template v-if="d">
          <dl class="rd" data-testid="project-dependencies">
            <div>
              <dt>{{ mode === 'trash' ? t('projects.lifecycle.recordsHidden') : t('projects.lifecycle.recordsRemoved') }}</dt>
              <dd>{{ t('projects.lifecycle.records', { areas: d.removed_records.study_areas, scenes: d.removed_records.scene_builds, experiments: d.removed_records.experiments }) }}</dd>
            </div>
            <div>
              <dt>{{ t('projects.lifecycle.recordsKept') }}</dt>
              <dd>{{ t('projects.lifecycle.runsKept', { n: d.kept_records.runs }) }}</dd>
            </div>
            <div>
              <dt>{{ t('projects.lifecycle.filesKept') }}</dt>
              <dd data-testid="project-files-kept">{{ t('projects.lifecycle.filesKeptText', { scenes: (d.files_untouched.scene_folders as string[]).length, runs: d.files_untouched.run_folders, experiments: d.files_untouched.experiment_files }) }}</dd>
            </div>
            <div v-if="d.shared_areas.length">
              <dt>{{ t('projects.lifecycle.shared') }}</dt>
              <dd>
                <span v-for="x in d.shared_areas" :key="`${x.project_id}-${x.area}`" class="rd__shared"><bdi dir="ltr">{{ x.area }}</bdi> · <bdi dir="auto">{{ x.project }}</bdi></span>
              </dd>
            </div>
          </dl>
          <ul v-if="blockers.length" class="rd__blockers" role="alert">
            <li v-for="b in blockers" :key="String(b.code)" class="at-note at-note--bad" :data-blocker="String(b.code)">{{ t(`projects.lifecycle.blockers.${String(b.code)}`, { n: Number(b.count ?? 0) }) }}</li>
          </ul>
          <div v-if="mode === 'purge' && allowed" class="rd__confirm">
            <label :for="`${id}-name`" class="rd__label">{{ t('projects.lifecycle.typeName') }}</label>
            <input :id="`${id}-name`" v-model="typed" class="rd__input" type="text" dir="auto" autocomplete="off" spellcheck="false" data-testid="project-purge-name" />
          </div>
        </template>
      </QueryState>
      <p v-if="error" class="at-note at-note--bad" role="alert">{{ error }}</p>
      <div class="at-dialog__actions">
        <button type="button" class="at-btn at-btn--quiet" @click="emit('close')">{{ t('common.cancel') }}</button>
        <button type="submit" class="at-btn at-btn--danger" :disabled="busy || !ready" :aria-busy="!!busy" data-testid="project-remove-confirm">
          {{ mode === 'trash' ? t('projects.lifecycle.trash') : t('projects.lifecycle.purge') }}
        </button>
      </div>
    </form>
  </v-dialog>
</template>

<style scoped>
.rd {
  display: grid;
  gap: 10px;
  margin: 0;
}
.rd > div {
  display: grid;
  gap: 2px;
}
.rd dt {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.rd dd {
  margin: 0;
  font-size: 0.875rem;
  color: rgb(var(--v-theme-ink));
}
.rd__name {
  font-weight: 600;
}
.rd__shared {
  display: block;
}
.rd__blockers {
  display: grid;
  gap: 4px;
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}
.rd__confirm {
  display: grid;
  gap: 4px;
  margin-block-start: 14px;
}
.rd__label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.rd__input {
  block-size: 36px;
  padding-inline: 10px;
  border-radius: 8px;
  border: 1px solid rgb(var(--v-theme-field-border));
  background: rgb(var(--v-theme-surface-sunken));
  color: rgb(var(--v-theme-ink));
  font: inherit;
  font-size: 0.875rem;
}
.rd__input:focus-visible {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
  outline: none;
}
</style>
