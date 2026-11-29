<script setup lang="ts">
/**
 * Validation issues in Atlas's style: errors block what they name (Save, Simulate), warnings never do. Each line keeps
 * its glyph, so the level reads without colour. The texts come translated (features/<screen>/issues: the backend's
 * codes through the catalogue); `code` is kept as data-code for tests and links.
 */
import { CircleX, TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

export interface IssueItem {
  level: 'error' | 'warning'
  text: string
  code?: string
}

const props = withDefaults(defineProps<{ items: IssueItem[]; label?: string }>(), { label: '' })
const { t } = useI18n()
const sorted = computed(() => [...props.items.filter((i) => i.level === 'error'), ...props.items.filter((i) => i.level === 'warning')])
</script>

<template>
  <ul v-if="sorted.length" class="is" :aria-label="label || t('shell.issues')">
    <li
      v-for="(item, i) in sorted"
      :key="`${item.level}${i}`"
      class="is__row"
      :class="`is__row--${item.level}`"
      :role="item.level === 'error' ? 'alert' : undefined"
      :data-testid="item.level === 'error' ? 'issue-error' : 'issue-warning'"
      :data-code="item.code"
    >
      <CircleX v-if="item.level === 'error'" :size="15" class="is__icon" aria-hidden="true" />
      <TriangleAlert v-else :size="15" class="is__icon" aria-hidden="true" />
      <span>{{ item.text }}</span>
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
  font-size: 0.8125rem;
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
.is__row--warning {
  color: rgb(var(--v-theme-warning));
}
</style>
