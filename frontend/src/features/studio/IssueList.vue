<script setup lang="ts">
/** Validation issues of the backend in the interface language (errors block Save and Simulate; warnings never do). */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { IssueOut } from '@/api/generated/model'
import Issues from '@/components/Issues.vue'
import { issueText } from '@/features/studio/issues'

const props = defineProps<{ errors?: IssueOut[]; warnings?: IssueOut[] }>()
const { t, te } = useI18n()
const items = computed(() => [
  ...(props.errors ?? []).map((e) => ({ level: 'error' as const, text: issueText(t, te, e), code: e.code })),
  ...(props.warnings ?? []).map((w) => ({ level: 'warning' as const, text: issueText(t, te, w), code: w.code })),
])
</script>

<template>
  <Issues :items="items" :label="t('studio.check.title')" />
</template>
