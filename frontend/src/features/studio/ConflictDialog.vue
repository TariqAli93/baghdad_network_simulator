<script setup lang="ts">
/**
 * 409 on save: the experiment was saved elsewhere. Shows what saving this version would change against theirs (the
 * backend's structured difference) and offers to reload their version or, after a confirmation, save over it.
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import DiffList from '@/features/studio/DiffList.vue'
import { changes, useLifecycle } from '@/features/studio/lifecycle'

const { t } = useI18n()
const life = useLifecycle()
const confirming = ref(false)
const c = computed(() => life.conflict.value)
watch(c, () => (confirming.value = false))
const n = computed(() => changes(c.value?.difference ?? null))
</script>

<template>
  <v-dialog :model-value="!!c" max-width="640" persistent>
    <v-card v-if="c" class="tw:border tw:border-line" data-testid="conflict-dialog">
      <div class="tw:border-b tw:border-line tw:px-4 tw:py-2.5 tw:text-sm tw:font-semibold">{{ t('studio.conflict.title') }}</div>
      <div class="tw:grid tw:max-h-[60vh] tw:gap-2 tw:overflow-auto tw:px-4 tw:py-3 tw:text-xs">
        <p>{{ t('studio.conflict.text', { name: c.current.name, time: c.modifiedUtc, n }) }}</p>
        <DiffList v-if="n" :difference="c.difference" />
        <p v-else class="tw:text-ink-3">{{ t('studio.conflict.none') }}</p>
        <p v-if="confirming" class="tw:rounded-control tw:bg-surface-variant tw:p-2 tw:text-warn" role="alert">{{ t('studio.conflict.keepConfirm') }}</p>
      </div>
      <div class="tw:flex tw:flex-wrap tw:justify-end tw:gap-2 tw:border-t tw:border-line tw:px-4 tw:py-2.5">
        <v-btn variant="text" data-testid="conflict-reload" @click="life.reloadTheirs()">{{ t('studio.conflict.reload') }}</v-btn>
        <v-btn v-if="!confirming" variant="outlined" data-testid="conflict-keep" @click="confirming = true">{{ t('studio.conflict.keep') }}</v-btn>
        <v-btn v-else color="warning" :loading="life.busy.value" data-testid="conflict-keep-confirm" @click="life.keepMine()">{{ t('studio.conflict.confirmKeep') }}</v-btn>
      </div>
    </v-card>
  </v-dialog>
</template>
