<script setup lang="ts">
/**
 * The student's recommendation for one roadmap stage: shown, edited and saved through PUT /roadmap/notes/{stage}
 * (bns.app.roadmap_notes writes outputs/roadmap/student_recommendations.json as the legacy page does). The save
 * names the version (token: a hash of the stored note) the editor started from; any other note on disk, even one
 * saved within the same second, is never overwritten (409, shown here).
 */
import { PencilLine } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getGetRoadmapQueryKey, saveRoadmapNote } from '@/api/generated/catalog/catalog'
import type { StudentNote } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { stamp } from '@/features/analysis/runs'

const props = defineProps<{ stage: string; note: StudentNote | null; problem?: string | null }>()
const { t } = useI18n()
const qc = useQueryClient()

const editing = ref(false)
const text = ref('')
const base = ref<string | null>(null)
const saving = ref(false)
const failure = ref<string | null>(null)
const conflict = ref<StudentNote | null>(null)
const justSaved = ref(false)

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
      failure.value = e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)
    }
  } finally {
    saving.value = false
    await qc.invalidateQueries({ queryKey: getGetRoadmapQueryKey() })
  }
}
</script>

<template>
  <section class="tw:border-b tw:border-line tw:pb-4" aria-labelledby="rm-notes" data-testid="student-notes">
    <div class="tw:flex tw:items-center tw:justify-between tw:gap-2 tw:pe-3">
      <h2 id="rm-notes" class="an-sect">{{ t('roadmap.notes.title') }}</h2>
      <v-btn v-if="!editing" size="small" variant="text" :prepend-icon="PencilLine" :disabled="!!problem" data-testid="notes-edit" @click="edit">{{ t('roadmap.notes.edit') }}</v-btn>
    </div>
    <p v-if="problem" class="tw:mx-4 tw:mb-2 tw:text-2xs tw:text-bad" role="alert">{{ t('roadmap.notes.unreadable', { problem }) }}</p>
    <div v-if="editing" class="tw:mx-4 tw:grid tw:gap-2">
      <textarea
        v-model="text"
        rows="7"
        maxlength="20000"
        class="ed tw:w-full tw:rounded-control tw:border tw:border-line tw:bg-surface tw:p-2 tw:text-xs"
        :placeholder="t('roadmap.notes.placeholder')"
        :aria-label="t('roadmap.notes.title')"
        dir="auto"
        data-testid="notes-text"
      />
      <div class="tw:flex tw:gap-2">
        <v-btn size="small" color="primary" :loading="saving" data-testid="notes-save" @click="save">{{ t('roadmap.notes.save') }}</v-btn>
        <v-btn size="small" variant="text" :disabled="saving" @click="editing = false">{{ t('roadmap.notes.cancel') }}</v-btn>
      </div>
      <p v-if="failure" class="tw:text-2xs tw:text-bad" role="alert">{{ t('roadmap.notes.failed', { message: failure }) }}</p>
    </div>
    <div v-else class="tw:mx-4 tw:rounded-control tw:border tw:border-line tw:bg-surface-sunken tw:p-3 tw:text-xs">
      <p v-if="note?.text" class="tw:whitespace-pre-wrap tw:text-ink" dir="auto" data-testid="notes-shown">{{ note.text }}</p>
      <p v-else class="tw:text-ink-3">{{ t('roadmap.notes.empty') }}</p>
    </div>
    <div v-if="conflict" class="tw:mx-4 tw:mt-2 tw:grid tw:gap-1 tw:rounded-control tw:border tw:border-warning tw:p-2 tw:text-2xs" role="alert" data-testid="notes-conflict">
      <p class="tw:text-warn">{{ t('roadmap.notes.conflict') }}</p>
      <p class="tw:whitespace-pre-wrap tw:text-ink" dir="auto">{{ conflict.text }}</p>
    </div>
    <p class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">
      <template v-if="justSaved">{{ t('roadmap.notes.savedNow') }} · </template>
      <template v-if="note?.saved_utc">{{ t('roadmap.notes.saved', { date: stamp(note.saved_utc) }) }} · </template>{{ t('roadmap.notes.readonly') }}
    </p>
  </section>
</template>

<style scoped>
.ed {
  resize: vertical;
  color: rgb(var(--v-theme-ink));
}
</style>
