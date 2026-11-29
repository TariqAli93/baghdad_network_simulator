<script setup lang="ts">
/** The backend's validation issues as sheet rows: errors (block Save and Simulate) before warnings (never block). */
import { CircleX, TriangleAlert } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { IssueOut } from '@/api/generated/model'
import { issueText } from '@/features/studio/issues'

import Isolated from './Isolated.vue'

defineProps<{ errors?: IssueOut[]; warnings?: IssueOut[] }>()
const { t, te } = useI18n()
</script>

<template>
  <ul v-if="(errors?.length ?? 0) + (warnings?.length ?? 0)" class="iss" :aria-label="t('studio.check.title')">
    <li v-for="(e, i) in errors ?? []" :key="`e${i}`" class="iss__row iss__row--bad" role="alert" data-testid="issue-error">
      <CircleX :size="13" aria-hidden="true" class="iss__i" />
      <span><Isolated :text="issueText(t, te, e)" /></span>
    </li>
    <li v-for="(w, i) in warnings ?? []" :key="`w${i}`" class="iss__row iss__row--warn" data-testid="issue-warning">
      <TriangleAlert :size="13" aria-hidden="true" class="iss__i" />
      <span><Isolated :text="issueText(t, te, w)" /></span>
    </li>
  </ul>
</template>

<style scoped>
.iss {
  display: grid;
  gap: 1px;
}
.iss__row {
  display: flex;
  gap: 6px;
  padding: 4px 8px;
  font-size: var(--ia-fs-caption);
  line-height: 1.45;
  border-inline-start: 2px solid rgb(var(--c));
  background: color-mix(in srgb, rgb(var(--c)) 7%, transparent);
  color: rgb(var(--v-theme-ink));
  text-wrap: pretty;
}
.iss__row--bad {
  --c: var(--v-theme-error);
}
.iss__row--warn {
  --c: var(--v-theme-warning);
}
.iss__i {
  flex: none;
  margin-block-start: 2px;
  color: rgb(var(--c));
}
</style>
