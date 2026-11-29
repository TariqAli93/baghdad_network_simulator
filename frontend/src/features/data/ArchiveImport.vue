<script setup lang="ts">
/**
 * Import a project archive (.bnsproj): the file is checked first (every security check and the plan: what would be
 * written, what is already here, the conflicts), then imported. Any conflict refuses the whole import and nothing is
 * overwritten. The archive's study area must be configured here with the same definition. Logic: archive.ts.
 */
import { Import, SearchCheck } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import ExplainedAction from '@/components/ExplainedAction.vue'
import { conflictText, importedText, planText, useArchiveImport } from '@/features/data/archive'
import ArchiveFailureNote from '@/features/data/ArchiveFailureNote.vue'

const { t, te, locale } = useI18n()
const im = useArchiveImport()

function onFile(e: Event): void {
  im.choose((e.target as HTMLInputElement).files?.[0] ?? null)
}
</script>

<template>
  <div class="tw:grid tw:gap-2 tw:text-xs" data-testid="archive-import-panel">
    <p class="tw:text-2xs tw:text-ink-3">{{ t('data.archives.rules') }}</p>
    <p class="tw:text-2xs tw:text-ink-3" data-testid="archive-area-rule">{{ t('data.archives.areaRule') }}</p>
    <label class="tw:grid tw:gap-1"><span class="tw:text-2xs tw:text-ink-3">{{ t('data.archives.choose') }}</span><input type="file" accept=".bnsproj,.zip" data-testid="archive-file" @change="onFile" /></label>
    <div>
      <ExplainedAction :reason="im.file.value ? null : t('data.archives.chooseFile')">
        <v-btn size="small" variant="outlined" :prepend-icon="SearchCheck" :disabled="!im.file.value || !!im.busy.value" :loading="im.busy.value === 'inspect'" data-testid="archive-inspect" @click="im.inspect()">{{ t('data.archives.inspect') }}</v-btn>
      </ExplainedAction>
    </div>
    <template v-if="im.plan.value">
      <p data-testid="archive-plan">{{ planText(im.plan.value, t, locale) }}</p>
      <template v-if="im.plan.value.conflicts.length">
        <p class="tw:text-bad">{{ t('data.archives.conflicts') }}</p>
        <ul class="tw:m-0 tw:list-none tw:ps-0" data-testid="archive-conflicts">
          <li v-for="c in im.plan.value.conflicts" :key="c.item" :data-code="c.code">
            <bdi dir="ltr" class="mono">{{ c.item }}</bdi> —
            <span v-if="conflictText(c, t, te).recorded" dir="ltr" lang="en">{{ c.reason }}</span>
            <span v-else>{{ conflictText(c, t, te).text }}</span>
          </li>
        </ul>
      </template>
      <div>
        <ExplainedAction :reason="im.plan.value.conflicts.length ? t('data.archives.conflictReason') : null">
          <v-btn color="primary" size="small" :prepend-icon="Import" :disabled="!!im.plan.value.conflicts.length || !!im.busy.value" :loading="im.busy.value === 'import'" data-testid="archive-import" @click="im.confirm()">{{ t('data.archives.doImport') }}</v-btn>
        </ExplainedAction>
      </div>
    </template>
    <p v-if="im.result.value" class="tw:text-ok" data-testid="archive-imported">{{ importedText(im.result.value, t, locale) }}</p>
    <ArchiveFailureNote v-if="im.failure.value" :failure="im.failure.value" />
  </div>
</template>
