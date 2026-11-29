<script setup lang="ts" generic="V extends string | number | null">
/**
 * A choice in a form, in the shape of EngField (label above, a 34 px box below) so selects and number fields line up
 * in one sheet. Vuetify's select supplies the menu, focus handling and keyboard navigation; the label is a real
 * <label> bound to the select's input. Options are { value, title }.
 */
import { useId } from 'vue'

defineProps<{ modelValue: V; items: { value: V; title: string }[]; label: string; testid?: string; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: V] }>()
const id = useId()
</script>

<template>
  <div class="fsel">
    <label :for="id" class="fsel__label">{{ label }}</label>
    <v-select
      :id="id"
      :model-value="modelValue"
      :items="items"
      item-title="title"
      item-value="value"
      hide-details
      :disabled="disabled"
      :data-testid="testid"
      @update:model-value="(v: V) => emit('update:modelValue', v)"
    />
  </div>
</template>

<style scoped>
.fsel {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 4px;
  min-inline-size: 0;
}
.fsel__label {
  font-size: 0.75rem;
  line-height: 1.35;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
</style>
