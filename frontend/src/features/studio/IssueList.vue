<script setup lang="ts">
/** Validation issues of the backend (errors block Save and Simulate; warnings never do). */
import { AlertTriangle, CircleX } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { IssueOut } from '@/api/generated/model'
import { issueText } from '@/features/studio/issues'

defineProps<{ errors?: IssueOut[]; warnings?: IssueOut[] }>()
const { t, te } = useI18n()
</script>

<template>
  <ul class="tw:grid tw:gap-1 tw:text-2xs" :aria-label="t('studio.check.title')">
    <li v-for="(e, i) in errors ?? []" :key="`e${i}`" class="tw:flex tw:gap-1.5 tw:text-bad" role="alert" data-testid="issue-error">
      <CircleX :size="13" class="tw:mt-px tw:shrink-0" aria-hidden="true" />
      <span>{{ issueText(t, te, e) }}</span>
    </li>
    <li v-for="(w, i) in warnings ?? []" :key="`w${i}`" class="tw:flex tw:gap-1.5 tw:text-warn" data-testid="issue-warning">
      <AlertTriangle :size="13" class="tw:mt-px tw:shrink-0" aria-hidden="true" />
      <span>{{ issueText(t, te, w) }}</span>
    </li>
  </ul>
</template>
