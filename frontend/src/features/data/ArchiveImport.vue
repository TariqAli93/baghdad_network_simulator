<script setup lang="ts">
/**
 * Import a project archive (.bnsproj): the file is checked first (every security check and the plan: what would be
 * written, what is already here, the conflicts with their codes), then imported. Any conflict refuses the whole import
 * and nothing is overwritten. The archive's study area must be configured here with the same definition. A refusal is
 * explained in the interface's language with the server's English folded as a technical detail. Logic: archive.ts.
 */
import { CircleCheck, Import, LoaderCircle, SearchCheck } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import ExplainedAction from '@/components/ExplainedAction.vue'
import { conflictText, importedText, planText, useArchiveImport } from '@/features/data/archive'
import ArchiveFailureNote from '@/features/data/ArchiveFailureNote.vue'
import FileField from '@/features/data/FileField.vue'

const { t, te, locale } = useI18n()
const im = useArchiveImport()
</script>

<template>
  <div class="ai" data-testid="archive-import-panel">
    <ul class="ai__rules">
      <li class="at-note">{{ t('data.archives.rules') }}</li>
      <li class="at-note" data-testid="archive-area-rule">{{ t('data.archives.areaRule') }}</li>
    </ul>
    <FileField :label="t('data.archives.choose')" accept=".bnsproj,.zip" testid="archive-file" @change="im.choose" />
    <div class="ai__act">
      <ExplainedAction :reason="im.file.value ? null : t('data.archives.chooseFile')">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="!im.file.value || !!im.busy.value" :aria-busy="im.busy.value === 'inspect'" data-testid="archive-inspect" @click="im.inspect()">
          <LoaderCircle v-if="im.busy.value === 'inspect'" :size="15" class="at-spin" aria-hidden="true" />
          <SearchCheck v-else :size="15" aria-hidden="true" />{{ t('data.archives.inspect') }}
        </button>
      </ExplainedAction>
    </div>

    <section v-if="im.plan.value" class="ai__plan" :aria-label="t('data.archives.inspect')">
      <p class="ai__text" data-testid="archive-plan">{{ planText(im.plan.value, t, locale) }}</p>
      <p v-if="im.plan.value.areas?.length" class="at-note"><bdi>{{ im.plan.value.areas.join(", ") }} · v{{ im.plan.value.schema_version }}</bdi></p>
      <p v-if="im.plan.value.compatibility?.length" class="at-note">{{ t('data.archives.compatibility') }}: {{ im.plan.value.compatibility.join(", ") }}</p>
      <template v-if="im.plan.value.conflicts.length">
        <p class="ai__bad">{{ t('data.archives.conflicts') }}</p>
        <ul class="ai__conflicts" data-testid="archive-conflicts">
          <li v-for="c in im.plan.value.conflicts" :key="c.item" :data-code="c.code">
            <bdi dir="ltr" class="ai__item">{{ c.item }}</bdi>
            <span v-if="conflictText(c, t, te).recorded" dir="ltr" lang="en">{{ c.reason }}</span>
            <span v-else>{{ conflictText(c, t, te).text }}</span>
          </li>
        </ul>
      </template>
      <div class="ai__act">
        <ExplainedAction :reason="im.plan.value.conflicts.length ? t('data.archives.conflictReason') : null">
          <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="!!im.plan.value.conflicts.length || !!im.busy.value" :aria-busy="im.busy.value === 'import'" data-testid="archive-import" @click="im.confirm()">
            <LoaderCircle v-if="im.busy.value === 'import'" :size="15" class="at-spin" aria-hidden="true" />
            <Import v-else :size="15" aria-hidden="true" />{{ t('data.archives.doImport') }}
          </button>
        </ExplainedAction>
      </div>
    </section>
    <p v-if="im.result.value" class="ai__ok" role="status" data-testid="archive-imported"><CircleCheck :size="15" aria-hidden="true" />{{ importedText(im.result.value, t, locale) }}</p>
    <ArchiveFailureNote v-if="im.failure.value" :failure="im.failure.value" />
  </div>
</template>

<style scoped>
.ai {
  display: grid;
  gap: 12px;
}
.ai__rules {
  display: grid;
  gap: 4px;
  margin: 0;
  padding-inline-start: 18px;
}
.ai__act {
  display: flex;
}
.ai__plan {
  display: grid;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.ai__text {
  font-size: 0.875rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink));
}
html[lang='ar'] .ai__text {
  line-height: 1.6;
}
.ai__bad {
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-error));
}
.ai__conflicts {
  display: grid;
  gap: 4px;
  margin: 0;
  padding-inline-start: 18px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.ai__item {
  margin-inline-end: 6px;
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
}
.ai__ok {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-success));
}
.ai__ok > svg {
  flex: none;
  margin-block-start: 2px;
}
</style>
