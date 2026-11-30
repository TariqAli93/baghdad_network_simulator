<script setup lang="ts">
/** A sortable column head's button (Atlas's table heads: caption size, ink-3, ink when sorted); the <th> carries aria-sort. */
import { ArrowDown, ArrowUp, ArrowUpDown } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { SortDir } from '@/features/projects/util'

defineProps<{ label: string; active: boolean; dir: SortDir }>()
const emit = defineEmits<{ toggle: [] }>()
const { t } = useI18n()
</script>

<template>
  <button
    type="button"
    class="sortbtn"
    :class="{ 'sortbtn--on': active }"
    :title="active ? t(`projects.sort.${dir}`) : t('projects.sort.by', { column: label })"
    @click="emit('toggle')"
  >
    <span>{{ label }}</span>
    <ArrowUp v-if="active && dir === 'asc'" :size="13" aria-hidden="true" />
    <ArrowDown v-else-if="active" :size="13" aria-hidden="true" />
    <ArrowUpDown v-else :size="13" class="sortbtn__idle" aria-hidden="true" />
  </button>
</template>

<style scoped>
.sortbtn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-inline: -4px;
  padding: 2px 4px;
  border-radius: 6px;
  font: inherit;
  color: inherit;
  white-space: nowrap;
}
.sortbtn:hover,
.sortbtn--on {
  color: rgb(var(--v-theme-ink));
}
.sortbtn:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.sortbtn__idle {
  opacity: 0.45;
}
</style>
