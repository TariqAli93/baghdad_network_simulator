<script setup lang="ts">
/**
 * New project / Edit project (project-driven Task 04): a name and an optional description, nothing else. A project
 * needs no study area, dataset, scene, station or technology; they are added inside it afterwards. The server's
 * refusal (name taken, changed elsewhere, too long) is shown in the dialog, which stays open.
 */
import { ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ open: boolean; mode: 'create' | 'edit'; initialName?: string; initialDescription?: string; busy?: boolean; error?: string | null }>()
const emit = defineEmits<{ 'update:open': [open: boolean]; submit: [value: { name: string; description: string }] }>()
const { t } = useI18n()
const id = useId()
const name = ref('')
const description = ref('')
// the name is where typing starts: focused once the dialog has opened (v-dialog would focus its container, and
// `autofocus` only acts on page load)
const nameField = ref<HTMLInputElement | null>(null)
watch(
  () => props.open,
  (open) => {
    if (!open) return
    name.value = props.initialName ?? ''
    description.value = props.initialDescription ?? ''
  },
  { immediate: true },
)

function submit(): void {
  if (name.value.trim() && !props.busy) emit('submit', { name: name.value.trim(), description: description.value.trim() })
}
</script>

<template>
  <v-dialog :model-value="open" max-width="520" :aria-labelledby="`${id}-title`" @update:model-value="(v) => emit('update:open', v)" @after-enter="nameField?.focus()">
    <form class="at-dialog" :aria-labelledby="`${id}-title`" data-testid="project-form" @submit.prevent="submit">
      <h2 :id="`${id}-title`" class="at-dialog__title">{{ mode === 'create' ? t('projects.form.createTitle') : t('projects.form.editTitle') }}</h2>
      <p v-if="mode === 'create'" class="at-dialog__text">{{ t('projects.form.createNote') }}</p>
      <div class="pf__field">
        <label :for="`${id}-name`" class="pf__label">{{ t('projects.form.name') }}</label>
        <input :id="`${id}-name`" ref="nameField" v-model="name" class="pf__input" type="text" dir="auto" maxlength="200" autocomplete="off" data-testid="project-form-name" />
      </div>
      <div class="pf__field">
        <label :for="`${id}-desc`" class="pf__label">{{ t('projects.form.description') }}</label>
        <textarea :id="`${id}-desc`" v-model="description" class="pf__input pf__area" dir="auto" rows="3" maxlength="4000" data-testid="project-form-description" />
      </div>
      <p v-if="error" class="at-note at-note--bad" role="alert" data-testid="project-form-error">{{ error }}</p>
      <div class="at-dialog__actions">
        <button type="button" class="at-btn at-btn--quiet" @click="emit('update:open', false)">{{ t('common.cancel') }}</button>
        <button type="submit" class="at-btn at-btn--primary" :disabled="busy || !name.trim()" :aria-busy="!!busy" data-testid="project-form-submit">
          {{ mode === 'create' ? t('projects.form.create') : t('projects.form.save') }}
        </button>
      </div>
    </form>
  </v-dialog>
</template>

<style scoped>
.pf__field {
  display: grid;
  gap: 4px;
}
.pf__label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.pf__input {
  min-block-size: 36px;
  padding: 7px 10px;
  border-radius: 8px;
  border: 1px solid rgb(var(--v-theme-field-border));
  background: rgb(var(--v-theme-surface-sunken));
  color: rgb(var(--v-theme-ink));
  font: inherit;
  font-size: 0.875rem;
  outline: none;
  transition: border-color 120ms ease-out, box-shadow 120ms ease-out;
}
.pf__area {
  resize: vertical;
  line-height: 1.5;
}
.pf__input:hover {
  border-color: rgb(var(--v-theme-ink-2));
}
.pf__input:focus-visible {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
}
</style>
