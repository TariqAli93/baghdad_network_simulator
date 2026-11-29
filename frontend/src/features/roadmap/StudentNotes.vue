<script setup lang="ts">
/**
 * The student's recommendation for one roadmap stage: shown, edited and saved through PUT /roadmap/notes/{stage}
 * (bns.app.roadmap_notes writes outputs/roadmap/student_recommendations.json as the legacy page does). The save
 * names the version (token: a hash of the stored note) the editor started from; any other note on disk, even one
 * saved within the same second, is never overwritten (409, shown here with the saved text). An unreadable notes file
 * is never overwritten either: editing is unavailable and says why.
 */
import { PencilLine } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getGetRoadmapQueryKey, saveRoadmapNote } from '@/api/generated/catalog/catalog'
import type { StudentNote } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import ExplainedAction from '@/components/ExplainedAction.vue'
import { useIsolatedText } from '@/features/roadmap/useText'
import { errorMessage, stamp } from '@/lib/format'

const props = defineProps<{ stage: string; note: StudentNote | null; problem?: string | null }>()
const { t } = useI18n()
const qc = useQueryClient()
const ti = useIsolatedText()

const editing = ref(false)
const text = ref('')
const base = ref<string | null>(null)
const saving = ref(false)
const failure = ref<string | null>(null)
const conflict = ref<StudentNote | null>(null)
const justSaved = ref(false)
const editor = ref<HTMLTextAreaElement | null>(null)
const editButton = ref<HTMLElement | null>(null)

watch(
  () => props.stage,
  () => {
    editing.value = false
    failure.value = null
    conflict.value = null
    justSaved.value = false
  },
)

function edit(): void {
  text.value = props.note?.text ?? ''
  base.value = props.note?.token ?? null
  failure.value = null
  conflict.value = null
  justSaved.value = false
  editing.value = true
  void nextTick(() => editor.value?.focus())
}

function cancel(): void {
  editing.value = false
  void nextTick(() => (editButton.value?.querySelector('button') as HTMLButtonElement | null)?.focus())
}

async function save(): Promise<void> {
  saving.value = true
  failure.value = null
  try {
    await saveRoadmapNote(props.stage, { text: text.value, base_token: base.value })
    editing.value = false
    justSaved.value = true
  } catch (e) {
    if (e instanceof ApiError && e.code === 'note_conflict') {
      conflict.value = ((e.details as Record<string, unknown>).current as StudentNote | null) ?? null
    } else {
      failure.value = errorMessage(e, t('common.offline'))
    }
  } finally {
    saving.value = false
    await qc.invalidateQueries({ queryKey: getGetRoadmapQueryKey() })
  }
}

function onKey(e: KeyboardEvent): void {
  if (e.key === 'Escape' && !saving.value) {
    e.preventDefault()
    cancel()
  } else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !saving.value) {
    e.preventDefault()
    void save()
  }
}
</script>

<template>
  <section class="at-sec sn" aria-labelledby="rm-notes" data-testid="student-notes" :data-state="editing ? 'editing' : note?.text ? 'shown' : 'empty'">
    <div class="sn__head">
      <h2 id="rm-notes" class="at-sec__title">{{ t('roadmap.notes.title') }}</h2>
      <span v-if="!editing" ref="editButton">
        <ExplainedAction :reason="problem ? t('roadmap.notes.unreadableReason') : null">
          <template #default="{ disabled }">
            <v-btn size="small" variant="text" :prepend-icon="PencilLine" :disabled="disabled" data-testid="notes-edit" @click="edit">{{ t('roadmap.notes.edit') }}</v-btn>
          </template>
        </ExplainedAction>
      </span>
    </div>

    <p v-if="problem" class="at-callout at-callout--bad sn__problem" role="alert" data-testid="notes-problem">{{ ti('roadmap.notes.unreadable', { problem }) }}</p>

    <div v-if="editing" class="sn__edit">
      <label for="rm-notes-text" class="sn__label">{{ t('roadmap.notes.yourText') }}</label>
      <textarea
        id="rm-notes-text"
        ref="editor"
        v-model="text"
        rows="8"
        maxlength="20000"
        class="sn__field"
        :placeholder="t('roadmap.notes.placeholder')"
        aria-describedby="rm-notes-keys"
        dir="auto"
        data-testid="notes-text"
        @keydown="onKey"
      />
      <p id="rm-notes-keys" class="at-note">{{ ti('roadmap.notes.keys') }}</p>
      <div class="sn__actions">
        <v-btn size="small" color="primary" :loading="saving" data-testid="notes-save" @click="save">{{ t('roadmap.notes.save') }}</v-btn>
        <ExplainedAction :reason="saving ? t('roadmap.notes.saving') : null">
          <template #default="{ disabled }">
            <v-btn size="small" variant="text" :disabled="disabled" data-testid="notes-cancel" @click="cancel">{{ t('roadmap.notes.cancel') }}</v-btn>
          </template>
        </ExplainedAction>
      </div>
      <p v-if="failure" class="at-note at-note--bad" role="alert" data-testid="notes-failed">{{ t('roadmap.notes.failed', { message: failure }) }}</p>
    </div>
    <blockquote v-else-if="note?.text" class="sn__text" dir="auto" data-testid="notes-shown">{{ note.text }}</blockquote>
    <p v-else class="sn__empty" data-testid="notes-empty">{{ t('roadmap.notes.empty') }}</p>

    <div v-if="conflict" class="at-callout at-callout--warn sn__conflict" role="alert" data-testid="notes-conflict">
      <p>{{ t('roadmap.notes.conflict') }}</p>
      <p class="sn__conflict-text" dir="auto">{{ conflict.text }}</p>
    </div>

    <p v-if="justSaved || note?.saved_utc" class="at-note sn__meta" role="status">
      <span v-if="justSaved" class="sn__saved">{{ t('roadmap.notes.savedNow') }}</span>
      <span v-if="note?.saved_utc">{{ ti('roadmap.notes.saved', { date: stamp(note.saved_utc) }) }}</span>
    </p>
    <p class="at-note">{{ ti('roadmap.notes.readonly') }}</p>
  </section>
</template>

<style scoped>
.sn__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-block-size: 28px;
}
.sn__problem {
  font-size: 0.75rem;
}
.sn__edit {
  display: grid;
  gap: 6px;
}
.sn__label {
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.sn__field {
  inline-size: 100%;
  min-block-size: 9rem;
  padding: 8px 10px;
  border-radius: 8px;
  font: inherit;
  font-size: 0.875rem;
  line-height: 1.6;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-field-border));
  resize: vertical;
  transition: box-shadow 120ms ease-out;
}
.sn__field:hover {
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-ink-2));
}
.sn__field:focus {
  outline: none;
  box-shadow: inset 0 0 0 2px rgb(var(--v-theme-focus));
}
.sn__field::placeholder {
  color: rgb(var(--v-theme-ink-3));
}
.sn__actions {
  display: flex;
  gap: 8px;
  margin-block-start: 4px;
}
/* the note reads as the student's own text: a quiet well, the student's words in ink */
.sn__text {
  margin: 0;
  padding: 12px 14px;
  border-radius: 10px;
  font-size: 0.875rem;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.sn__empty {
  padding: 12px 14px;
  border-radius: 10px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.sn__conflict {
  display: grid;
  gap: 6px;
  font-size: 0.8125rem;
}
.sn__conflict-text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  color: rgb(var(--v-theme-ink));
}
.sn__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
}
.sn__saved {
  font-weight: 600;
  color: rgb(var(--v-theme-success));
}
</style>
