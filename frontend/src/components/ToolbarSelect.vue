<script setup lang="ts" generic="T extends string | number | boolean | null">
/**
 * A compact select for toolbars and sheet heads (28 px): a button showing the current choice under its label, a
 * level-2 menu of options. Vuetify supplies the menu, list, focus handling and keyboard navigation; the button's
 * accessible name is its label (a compact one shows only the value), its tooltip label and value.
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
        class="tsel"
        :class="{ 'tsel--open': isActive }"
        :style="{ maxWidth }"
        :aria-label="label"
        :title="`${label}: ${current?.title ?? '—'}`"
      >
        <span v-if="!compact" class="tsel__label">{{ label }}</span>
        <bdi v-if="current" :dir="current.ltr ? 'ltr' : undefined" class="tsel__value" :class="{ mono }">{{ current.title }}</bdi>
        <span v-else class="tsel__value tsel__value--empty">{{ placeholder ?? '—' }}</span>
        <ChevronDown :size="14" class="tsel__chev" aria-hidden="true" />
      </button>
    </template>
    <div class="at-pop">
      <v-list density="compact" bg-color="transparent" :aria-label="label">
        <v-list-item v-for="o in options" :key="String(o.value)" :active="o.value === modelValue" min-height="32" @click="emit('update:modelValue', o.value)">
          <bdi :dir="o.ltr ? 'ltr' : undefined" class="tsel__item" :class="{ mono }">{{ o.title }}</bdi>
          <div v-if="o.subtitle" class="tsel__sub">{{ o.subtitle }}</div>
        </v-list-item>
      </v-list>
    </div>
  </v-menu>
</template>

<style scoped>
.tsel {
  display: flex;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
  block-size: 28px;
  padding-inline: 10px 6px;
  border-radius: 8px;
  font-size: 0.8125rem;
  white-space: nowrap;
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
  transition: box-shadow 120ms ease-out, background-color 120ms ease-out;
}
.tsel:hover,
.tsel--open {
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-ink-2));
}
.tsel__label {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.tsel__value {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  font-variant-numeric: tabular-nums;
}
.tsel__value--empty {
  font-weight: 400;
  color: rgb(var(--v-theme-ink-3));
}
.tsel__chev {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.tsel__item {
  font-size: 0.8125rem;
}
.tsel__sub {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
</style>
