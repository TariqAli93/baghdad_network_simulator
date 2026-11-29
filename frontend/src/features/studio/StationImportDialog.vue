<script setup lang="ts">
/**
 * Import stations from a file (A4) into the working design: the Data screen's panel (features/data/StationImportPanel)
 * previews the file, every point placed by the core (ws.place) after the stations of the design as it was when the
 * dialog opened; "Add" applies the accepted stations here as ONE undoable edit (importedStations), and never to a
 * design that changed since (the core's ids and placements belong to the snapshot). Nothing happens silently: the
 * preview lists every row, refused rows with the core's reason, and the result is said.
 */
import { X } from '@lucide/vue'
import { computed, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import StationImportPanel from '@/features/data/StationImportPanel.vue'
import { importedStations } from '@/features/studio/actions'
import { clone, signature, useStudioStore, type ExperimentConfig, type StationRecord } from '@/features/studio/store'

const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ imported: [ids: string[]] }>()
const { t } = useI18n()
const studio = useStudioStore()

/** the design the preview is computed for: a copy taken when the dialog opens */
const snapshot = shallowRef<ExperimentConfig | null>(null)
const sent = ref('')
const refusal = ref<string | null>(null)
watch(
  open,
  (o) => {
    refusal.value = null
    if (o && studio.config) {
      snapshot.value = clone(studio.config)
      sent.value = signature(studio.config)
    }
  },
  { immediate: true },
)
const experimentId = computed(() => studio.experimentId ?? '')

function apply(stations: Record<string, unknown>[]): void {
  const out = importedStations(studio.config, sent.value, stations as unknown as StationRecord[])
  if (!out.ok) {
    refusal.value = t(`studio.import.refused.${out.reason}`)
    return
  }
  studio.edit((d) => (d.stations = clone(out.stations)))
  studio.select(null)
  emit('imported', out.added)
  open.value = false
}
</script>

<template>
  <v-dialog v-model="open" max-width="680" scrollable>
    <div class="at-dialog sid" role="dialog" aria-labelledby="studio-import-title" data-testid="station-import-dialog">
      <div class="at-dialog__head">
        <h2 id="studio-import-title" class="at-dialog__title">{{ t('studio.import.title') }}</h2>
        <button type="button" class="at-icon" :aria-label="t('common.close')" :title="t('common.close')" @click="open = false"><X :size="17" /></button>
      </div>
      <p class="at-dialog__text">{{ t('studio.import.note') }}</p>
      <div class="sid__body">
        <StationImportPanel v-if="open && snapshot && experimentId" :experiment-id="experimentId" :config="snapshot" @apply="apply" />
      </div>
      <p v-if="refusal" class="at-note at-note--bad" role="alert" data-testid="station-import-refused">{{ refusal }}</p>
      <div class="at-dialog__actions">
        <button type="button" class="at-btn at-btn--quiet" @click="open = false">{{ t('common.cancel') }}</button>
      </div>
    </div>
  </v-dialog>
</template>

<style scoped>
.sid {
  display: flex;
  flex-direction: column;
  max-block-size: calc(100dvh - 48px);
}
.sid__body {
  min-block-size: 0;
  overflow: auto;
  overscroll-behavior: contain;
}
</style>
