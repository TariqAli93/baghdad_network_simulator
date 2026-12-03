<script setup lang="ts">
import { computed, shallowRef, useId, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";

import type {
  ProjectDependencies,
  ProjectTrashPurgeIn,
} from "@/api/generated/model";
import { useTrashPurgePreview } from "@/api/generated/projects/projects";
import QueryState from "@/features/projects/QueryState.vue";

const props = defineProps<{
  open: boolean;
  busy?: boolean;
  error?: string | null;
}>();
const emit = defineEmits<{ close: []; confirm: [body: ProjectTrashPurgeIn] }>();
const { t, te } = useI18n();
const id = useId();
const preview = useTrashPurgePreview({
  query: { enabled: computed(() => props.open), staleTime: 0 },
});
const projects = computed(() => preview.data.value ?? []);
const projectIds = computed(() =>
  projects.value.flatMap((project) => {
    const projectId = project.project.id;
    return typeof projectId === "string" && projectId.length ? [projectId] : [];
  }),
);
const validSnapshot = computed(
  () => projectIds.value.length === projects.value.length,
);
const blocked = computed(() =>
  projects.value.some((project) => !project.can_delete_permanently),
);
const typedCount = shallowRef("");
const countError = shallowRef(false);
const countInput = useTemplateRef<HTMLInputElement>("countInput");

watch(
  () => props.open,
  () => {
    typedCount.value = "";
    countError.value = false;
  },
);
watch(typedCount, () => (countError.value = false));

function normalizeDigits(value: string): string {
  return value
    .replace(/[٠-٩]/g, (digit) => String(digit.charCodeAt(0) - 0x660))
    .replace(/[۰-۹]/g, (digit) => String(digit.charCodeAt(0) - 0x6f0))
    .trim();
}

function blockerText(
  blocker: ProjectDependencies["purge_blockers"][number],
): string {
  const key = `projects.lifecycle.blockers.${String(blocker.code)}`;
  return te(key)
    ? t(key, { n: Number(blocker.count ?? 0) })
    : String(blocker.code);
}

function sceneFolderCount(project: ProjectDependencies): number {
  const folders = project.files_untouched.scene_folders;
  return Array.isArray(folders) ? folders.length : 0;
}

function submit(): void {
  if (
    !projects.value.length ||
    !validSnapshot.value ||
    blocked.value ||
    props.busy
  )
    return;
  if (normalizeDigits(typedCount.value) !== String(projects.value.length)) {
    countError.value = true;
    countInput.value?.focus();
    return;
  }
  emit("confirm", {
    project_ids: projectIds.value,
    confirm_count: Number(normalizeDigits(typedCount.value)),
  });
}
</script>

<template>
  <v-dialog
    :model-value="open"
    max-width="640"
    :aria-labelledby="`${id}-title`"
    @update:model-value="(value) => !value && emit('close')"
  >
    <form
      class="at-dialog"
      :aria-labelledby="`${id}-title`"
      @submit.prevent="submit"
    >
      <h2 :id="`${id}-title`" class="at-dialog__title">
        {{ t("projects.lifecycle.emptyTrashTitle") }}
      </h2>
      <p v-if="projects.length" class="at-dialog__text">
        {{
          t("projects.lifecycle.emptyTrashWarning", { count: projects.length })
        }}
      </p>
      <QueryState
        :loading="preview.isLoading.value"
        :error="preview.error.value"
        :empty="preview.isSuccess.value && !projects.length"
        :empty-text="t('projects.lifecycle.emptyTrashNoProjects')"
        compact
        @retry="preview.refetch()"
      >
        <ul class="ep__projects">
          <li
            v-for="project in projects"
            :key="project.project.id"
            class="ep__project"
          >
            <bdi dir="auto" class="ep__name">{{ project.project.name }}</bdi>
            <p class="ep__detail">
              {{
                t("projects.lifecycle.records", {
                  areas: project.removed_records.study_areas ?? 0,
                  scenes: project.removed_records.scene_builds ?? 0,
                  experiments: project.removed_records.experiments ?? 0,
                })
              }}
            </p>
            <p class="ep__detail">
              {{
                t("projects.lifecycle.runsKept", {
                  n: project.kept_records.runs ?? 0,
                })
              }}
            </p>
            <p class="ep__detail">
              {{
                t("projects.lifecycle.filesKeptText", {
                  scenes: sceneFolderCount(project),
                  runs: Number(project.files_untouched.run_folders ?? 0),
                  experiments: Number(
                    project.files_untouched.experiment_files ?? 0,
                  ),
                })
              }}
            </p>
            <ul v-if="project.purge_blockers.length" class="ep__blockers">
              <li
                v-for="(blocker, index) in project.purge_blockers"
                :key="`${project.project.id}-${index}`"
              >
                {{ blockerText(blocker) }}
              </li>
            </ul>
          </li>
        </ul>
      </QueryState>
      <p v-if="projects.length && !validSnapshot" class="at-note at-note--bad">
        {{ t("projects.lifecycle.emptyTrashInvalidPreview") }}
      </p>
      <div v-if="projects.length && !blocked" class="ep__confirm">
        <label :for="`${id}-count`" class="ep__label">
          {{
            t("projects.lifecycle.emptyTrashConfirmCount", {
              count: projects.length,
            })
          }}
        </label>
        <input
          :id="`${id}-count`"
          ref="countInput"
          v-model="typedCount"
          class="ep__input"
          name="project-count-confirmation"
          type="text"
          inputmode="numeric"
          autocomplete="off"
          :aria-invalid="countError || undefined"
          :aria-describedby="countError ? `${id}-count-error` : undefined"
        />
        <p
          v-if="countError"
          :id="`${id}-count-error`"
          class="at-note at-note--bad"
        >
          {{ t("projects.lifecycle.emptyTrashCountMismatch") }}
        </p>
      </div>
      <p v-if="error" class="at-note at-note--bad" role="alert">{{ error }}</p>
      <div class="at-dialog__actions">
        <button
          type="button"
          class="at-btn at-btn--quiet"
          @click="emit('close')"
        >
          {{ t("common.cancel") }}
        </button>
        <button
          type="submit"
          class="at-btn at-btn--danger"
          :disabled="
            busy ||
            preview.isLoading.value ||
            !projects.length ||
            !validSnapshot ||
            blocked
          "
          :aria-busy="!!busy"
        >
          {{ t("projects.lifecycle.emptyTrash") }}
        </button>
      </div>
    </form>
  </v-dialog>
</template>

<style scoped>
.ep__projects {
  display: grid;
  gap: 10px;
  max-block-size: 40vh;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}
.ep__project {
  display: grid;
  gap: 3px;
  padding-block-end: 10px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.ep__name {
  font-weight: 600;
}
.ep__detail,
.ep__label {
  margin: 0;
  font-size: 0.8rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-2));
  overflow-wrap: anywhere;
}
.ep__blockers {
  display: grid;
  gap: 4px;
  margin: 4px 0 0;
  padding: 0;
  list-style: none;
}
.ep__confirm {
  display: grid;
  gap: 4px;
  margin-block-start: 14px;
}
.ep__input {
  block-size: 36px;
  padding-inline: 10px;
  border: 1px solid rgb(var(--v-theme-field-border));
  border-radius: 8px;
  background: rgb(var(--v-theme-surface-sunken));
  color: rgb(var(--v-theme-ink));
  font: inherit;
}
.ep__input:focus-visible {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
  outline: none;
}
</style>
