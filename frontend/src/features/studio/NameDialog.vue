<script setup lang="ts">
/** A small dialog asking for an experiment name (New, Save as, Rename, Duplicate; Projects uses it too). Atlas. */
import { ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ open: boolean; title: string; note?: string; initial: string; action: string; busy?: boolean }>()
const emit = defineEmits<{ 'update:open': [open: boolean]; submit: [name: string] }>()
const { t } = useI18n()
const id = useId()
const name = ref(props.initial)
watch(() => [props.open, props.initial] as const, ([open, initial]) => open && (name.value = initial))

function submit(): void {
  if (name.value.trim()) emit('submit', name.value.trim())
}
</script>

<template>
  <v-dialog :model-value="open" max-width="460" @update:model-value="(v) => emit('update:open', v)">
    <form class="at-dialog" :aria-labelledby="`${id}-title`" data-testid="name-dialog" @submit.prevent="submit">
      <h2 :id="`${id}-title`" class="at-dialog__title">{{ title }}</h2>
      <p v-if="note" class="at-dialog__text">{{ note }}</p>
      <div class="nd__field" data-testid="name-input">
        <label :for="id" class="nd__label">{{ t('studio.lifecycle.name') }}</label>
        <input :id="id" :value="name" class="nd__input" type="text" dir="auto" autocomplete="off" spellcheck="false" autofocus @input="name = ($event.target as HTMLInputElement).value" />
      </div>
      <div class="at-dialog__actions">
        <button type="button" class="at-btn at-btn--quiet" @click="emit('update:open', false)">{{ t('common.cancel') }}</button>
        <button type="submit" class="at-btn at-btn--primary" :disabled="busy || !name.trim()" data-testid="name-submit">{{ action }}</button>
      </div>
    </form>
  </v-dialog>
</template>

<style scoped>
.nd__field {
  display: grid;
  gap: 4px;
}
.nd__label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.nd__input {
  block-size: 36px;
  padding-inline: 10px;
  border-radius: 8px;
  border: 1px solid rgb(var(--v-theme-field-border));
  background: rgb(var(--v-theme-surface-sunken));
  color: rgb(var(--v-theme-ink));
  font: inherit;
  font-size: 0.875rem;
  outline: none;
  transition: border-color 120ms ease-out, box-shadow 120ms ease-out;
}
.nd__input:hover {
  border-color: rgb(var(--v-theme-ink-2));
}
.nd__input:focus-visible {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
  outline: none;
}
</style>
