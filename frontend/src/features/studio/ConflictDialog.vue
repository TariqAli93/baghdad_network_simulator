<script setup lang="ts">
/**
 * 409 on save: the experiment was saved elsewhere (another tab, the Streamlit workspace) since this copy was opened.
 * Shows what saving this version would change against theirs (the backend's structured difference) and offers to
 * reload their version or, after a confirmation, save over it. Nothing is written until one is chosen (lifecycle.ts).
 */
import { TriangleAlert } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import DiffList from '@/features/studio/DiffList.vue'
import { changes, useLifecycle } from '@/features/studio/lifecycle'
import { ltr, minutes } from '@/features/studio/text'

const { t } = useI18n()
const life = useLifecycle()
const confirming = ref(false)
const c = computed(() => life.conflict.value)
watch(c, () => (confirming.value = false))
const n = computed(() => changes(c.value?.difference ?? null))
</script>

<template>
  <v-dialog :model-value="!!c" max-width="680" persistent>
    <div v-if="c" class="at-dialog cf" role="alertdialog" aria-labelledby="studio-conflict-title" aria-describedby="studio-conflict-text" data-testid="conflict-dialog">
      <h2 id="studio-conflict-title" class="at-dialog__title cf__title"><TriangleAlert :size="18" class="cf__icon" aria-hidden="true" />{{ t('studio.conflict.title') }}</h2>
      <p id="studio-conflict-text" class="at-dialog__text">{{ t('studio.conflict.text', { name: c.current.name, time: ltr(minutes(c.modifiedUtc)), n }) }}</p>
      <div v-if="n" class="cf__diff"><DiffList :difference="c.difference" /></div>
      <p v-else class="at-note">{{ t('studio.conflict.none') }}</p>
      <p v-if="confirming" class="at-callout at-callout--warn" role="alert">{{ t('studio.conflict.keepConfirm') }}</p>
      <div class="at-dialog__actions cf__actions">
        <button type="button" class="at-btn at-btn--secondary" data-testid="conflict-reload" @click="life.reloadTheirs()">{{ t('studio.conflict.reload') }}</button>
        <button v-if="!confirming" type="button" class="at-btn at-btn--quiet" data-testid="conflict-keep" @click="confirming = true">{{ t('studio.conflict.keep') }}</button>
        <button v-else type="button" class="at-btn at-btn--primary" :disabled="life.busy.value" data-testid="conflict-keep-confirm" @click="life.keepMine()">{{ t('studio.conflict.confirmKeep') }}</button>
      </div>
    </div>
  </v-dialog>
</template>

<style scoped>
.cf__title {
  display: flex;
  align-items: center;
  gap: 8px;
}
.cf__icon {
  flex: none;
  color: rgb(var(--v-theme-warning));
}
.cf__diff {
  max-block-size: 40vh;
  overflow: auto;
  overscroll-behavior: contain;
  border-radius: 8px;
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.cf__actions {
  flex-wrap: wrap;
}
</style>
