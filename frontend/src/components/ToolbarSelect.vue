<script setup lang="ts" generic="T extends string | number | boolean | null">
/**
 * A compact select for toolbars and panel headers (28 px): a button showing the current choice, a menu of
 * options. Vuetify supplies the menu, list, focus handling and keyboard navigation.
 */
import { ChevronDown } from '@lucide/vue'
import { computed } from 'vue'

export interface Option<V> {
  value: V
  title: string
  subtitle?: string
  ltr?: boolean
}

/** compact: the label is only the accessible name and tooltip (the value speaks for itself) */
const props = defineProps<{ modelValue: T; options: Option<T>[]; label: string; placeholder?: string; mono?: boolean; maxWidth?: string; compact?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: T] }>()
const current = computed(() => props.options.find((o) => o.value === props.modelValue))
</script>

<template>
  <v-menu location="bottom start" max-height="420">
    <template #activator="{ props: menu, isActive }">
      <button
        v-bind="menu"
        type="button"
        class="tsel tw:flex tw:h-7 tw:min-w-0 tw:items-center tw:gap-1.5 tw:rounded-control tw:border tw:border-line tw:ps-2 tw:pe-1.5 tw:text-xs"
        :class="{ 'tsel--open': isActive }"
        :style="{ maxWidth }"
        :aria-label="label"
        :title="`${label}: ${current?.title ?? '—'}`"
      >
        <span v-if="!compact" class="tw:shrink-0 tw:text-ink-3">{{ label }}</span>
        <bdi v-if="current" :dir="current.ltr ? 'ltr' : undefined" class="tw:truncate tw:font-medium tw:text-ink" :class="{ mono }">{{ current.title }}</bdi>
        <span v-else class="tw:truncate tw:text-ink-3">{{ placeholder ?? '—' }}</span>
        <ChevronDown :size="13" class="tw:shrink-0 tw:text-ink-3" />
      </button>
    </template>
    <v-list density="compact" class="tw:border tw:border-line tw:py-1" :aria-label="label">
      <v-list-item
        v-for="o in options"
        :key="String(o.value)"
        :active="o.value === modelValue"
        color="primary"
        min-height="30"
        @click="emit('update:modelValue', o.value)"
      >
        <bdi :dir="o.ltr ? 'ltr' : undefined" class="tw:text-xs" :class="{ mono }">{{ o.title }}</bdi>
        <div v-if="o.subtitle" class="tw:text-2xs tw:text-ink-3">{{ o.subtitle }}</div>
      </v-list-item>
    </v-list>
  </v-menu>
</template>

<style scoped>
.tsel {
  background: rgb(var(--v-theme-surface));
}
.tsel:hover,
.tsel--open {
  border-color: rgb(var(--v-theme-border-strong));
}
</style>
