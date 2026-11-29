<script setup lang="ts">
/**
 * Import stations from a file (A4) into the working design: the Data screen's panel (features/data/StationImportPanel)
 * previews the file, every point placed by the core (ws.place) after the stations of the design as it was when the
 * dialog opened; "Add" applies the accepted stations here as ONE undoable edit (importedStations), and never to a
 * design that changed since (the core's ids and placements belong to the snapshot). Nothing happens silently: the
 * preview lists every row, refused rows with the core's reason, and the result is said.
 */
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
  <v-dialog v-model="open" max-width="640" scrollable>
    <v-card class="tw:border tw:border-line" data-testid="station-import-dialog">
      <div class="tw:border-b tw:border-line tw:px-4 tw:py-2.5 tw:text-sm tw:font-semibold">{{ t('studio.import.title') }}</div>
      <v-card-text class="tw:grid tw:gap-2">
        <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.import.note') }}</p>
        <StationImportPanel v-if="open && snapshot && experimentId" :experiment-id="experimentId" :config="snapshot" @apply="apply" />
        <p v-if="refusal" class="tw:text-2xs tw:text-bad" role="alert" data-testid="station-import-refused">{{ refusal }}</p>
      </v-card-text>
      <v-card-actions class="tw:justify-end tw:px-4 tw:pb-3">
        <v-btn variant="text" @click="open = false">{{ t('common.cancel') }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
