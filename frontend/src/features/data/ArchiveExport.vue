<script setup lang="ts">
/**
 * Export one study area as a project archive (.bnsproj): built by the backend, published as an artifact, then
 * downloaded. GlobalBuildingAtlas per-building values never enter an archive. Logic: features/data/archive.ts.
 */
import { Download, FileArchive, LoaderCircle } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import ExplainedAction from '@/components/ExplainedAction.vue'
import Toggle from '@/components/Toggle.vue'
import { builtText, useArchiveExport } from '@/features/data/archive'
import ArchiveFailureNote from '@/features/data/ArchiveFailureNote.vue'
import { ltr } from '@/features/data/text'
import { downloadArtifact, formatBytes } from '@/features/reports/exports'

const props = defineProps<{ area: string | null; projectId?: string | null }>()
const { t, locale } = useI18n()
const ex = useArchiveExport()
</script>

<template>
  <div class="ax" data-testid="archive-export-panel">
    <slot name="area" />
    <div class="ax__opts">
      <Toggle v-if="props.projectId" v-model="ex.allAreas.value" :label="t('data.archives.allAreas')" show-label />
      <Toggle v-model="ex.includeSources.value" :label="t('data.archives.includeSources')" show-label />
      <Toggle v-model="ex.includeObservations.value" :label="t('data.archives.includeObservations')" show-label />
      <Toggle v-model="ex.includeResults.value" :label="t('data.archives.includeResults')" show-label />
      <Toggle v-model="ex.includeCache.value" :label="t('data.archives.includeCache')" show-label />
      <Toggle v-model="ex.includeScenes.value" :label="t('data.archives.includeScenes')" show-label />
    </div>
    <div class="ax__act">
      <ExplainedAction :reason="props.area ? null : t('data.archives.chooseArea')">
        <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="!props.area || !!ex.busy.value" :aria-busy="ex.busy.value === 'export'" data-testid="archive-export" @click="props.area && ex.make(props.area, props.projectId)">
          <LoaderCircle v-if="ex.busy.value === 'export'" :size="15" class="at-spin" aria-hidden="true" />
          <FileArchive v-else :size="15" aria-hidden="true" />{{ t('data.archives.make') }}
        </button>
      </ExplainedAction>
    </div>
    <div v-if="ex.built.value" class="ax__built" role="status" data-testid="archive-built">
      <span>{{ builtText(ex.built.value, ltr(formatBytes(ex.built.value.artifact.bytes)), t, locale) }}</span>
      <a :href="ex.built.value.artifact.url" class="at-btn at-btn--secondary at-btn--sm" data-testid="archive-download" @click.prevent="downloadArtifact(ex.built.value.artifact)">
        <Download :size="15" aria-hidden="true" /><bdi dir="ltr">{{ ex.built.value.artifact.filename }}</bdi>
      </a>
    </div>
    <p class="at-note">{{ t('data.archives.gba') }}</p>
    <ArchiveFailureNote v-if="ex.failure.value" :failure="ex.failure.value" />
  </div>
</template>

<style scoped>
.ax {
  display: grid;
  gap: 12px;
}
.ax__opts {
  display: grid;
  gap: 4px;
}
.ax__act {
  display: flex;
}
.ax__built {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 10px 12px;
  border-radius: 8px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-success), 0.07);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-success), 0.3);
}
.ax__built bdi {
  max-inline-size: 22rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
