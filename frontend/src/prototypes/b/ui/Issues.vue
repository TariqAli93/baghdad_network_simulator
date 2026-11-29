<script setup lang="ts">
/** The backend's validation issues in Atlas's style: errors block Save and Simulate, warnings never do. */
import { AlertTriangle, CircleX } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { IssueOut } from '@/api/generated/model'
import { issueText } from '@/features/studio/issues'

defineProps<{ errors?: IssueOut[]; warnings?: IssueOut[] }>()
const { t, te } = useI18n()
</script>

<template>
  <ul v-if="(errors?.length ?? 0) + (warnings?.length ?? 0)" class="is" :aria-label="t('studio.check.title')">
    <li v-for="(e, i) in errors ?? []" :key="`e${i}`" class="is__row is__row--error" role="alert" data-testid="issue-error">
      <CircleX :size="15" class="is__icon" aria-hidden="true" /><span>{{ issueText(t, te, e) }}</span>
    </li>
    <li v-for="(w, i) in warnings ?? []" :key="`w${i}`" class="is__row is__row--warn" data-testid="issue-warning">
      <AlertTriangle :size="15" class="is__icon" aria-hidden="true" /><span>{{ issueText(t, te, w) }}</span>
    </li>
  </ul>
</template>

<style scoped>
.is {
  display: grid;
  gap: 6px;
}
.is__row {
  display: flex;
  gap: 8px;
  font-size: 13px;
  line-height: 1.45;
  text-wrap: pretty;
}
.is__icon {
  flex: none;
  margin-block-start: 2px;
}
.is__row--error {
  color: rgb(var(--v-theme-error));
}
.is__row--warn {
  color: rgb(var(--v-theme-warning));
}
</style>
