<script setup lang="ts">
/** A sortable column header's button; the <th> carries aria-sort. */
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
    class="sortbtn tw:inline-flex tw:items-center tw:gap-1 tw:rounded-sm tw:font-medium"
    :class="{ 'tw:text-ink': active }"
    :title="active ? t(`projects.sort.${dir}`) : t('projects.sort.by', { column: label })"
    @click="emit('toggle')"
  >
    {{ label }}
    <ArrowUp v-if="active && dir === 'asc'" :size="12" aria-hidden="true" />
    <ArrowDown v-else-if="active" :size="12" aria-hidden="true" />
    <ArrowUpDown v-else :size="12" class="tw:opacity-50" aria-hidden="true" />
  </button>
</template>

<style scoped>
.sortbtn:hover {
  color: rgb(var(--v-theme-ink));
}
</style>
