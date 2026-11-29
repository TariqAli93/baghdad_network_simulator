<script setup lang="ts">
/**
 * Export one study area as a project archive (.bnsproj): built by the backend, published as an artifact, then
 * downloaded. GlobalBuildingAtlas per-building values never enter an archive. Logic: features/data/archive.ts.
 */
import { Download, FileArchive } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import ExplainedAction from '@/components/ExplainedAction.vue'
import { builtText, useArchiveExport } from '@/features/data/archive'
import ArchiveFailureNote from '@/features/data/ArchiveFailureNote.vue'
import { downloadArtifact, formatBytes } from '@/features/reports/exports'

const props = defineProps<{ area: string | null }>()
const { t, locale } = useI18n()
const ex = useArchiveExport()
</script>

<template>
  <div class="tw:grid tw:gap-2 tw:text-xs" data-testid="archive-export-panel">
    <slot name="area" />
    <label class="tw:flex tw:items-center tw:gap-2"><input v-model="ex.includeCache.value" type="checkbox" />{{ t('data.archives.includeCache') }}</label>
    <label class="tw:flex tw:items-center tw:gap-2"><input v-model="ex.includeScenes.value" type="checkbox" />{{ t('data.archives.includeScenes') }}</label>
    <div>
      <ExplainedAction :reason="props.area ? null : t('data.archives.chooseArea')">
        <v-btn color="primary" size="small" :prepend-icon="FileArchive" :disabled="!props.area || !!ex.busy.value" :loading="ex.busy.value === 'export'" data-testid="archive-export" @click="props.area && ex.make(props.area)">{{ t('data.archives.make') }}</v-btn>
      </ExplainedAction>
    </div>
    <div v-if="ex.built.value" class="tw:flex tw:flex-wrap tw:items-center tw:gap-2" data-testid="archive-built">
      <span>{{ builtText(ex.built.value, formatBytes(ex.built.value.artifact.bytes), t, locale) }}</span>
      <a :href="ex.built.value.artifact.url" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-primary" data-testid="archive-download" @click.prevent="downloadArtifact(ex.built.value.artifact)"><Download :size="12" /><bdi dir="ltr" class="mono">{{ ex.built.value.artifact.filename }}</bdi></a>
    </div>
    <p class="tw:text-2xs tw:text-ink-3">{{ t('data.archives.gba') }}</p>
    <ArchiveFailureNote v-if="ex.failure.value" :failure="ex.failure.value" />
  </div>
</template>
