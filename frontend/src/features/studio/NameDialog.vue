<script setup lang="ts">
/** A small dialog asking for an experiment name (New, Save as, Rename, Duplicate). */
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ open: boolean; title: string; note?: string; initial: string; action: string; busy?: boolean }>()
const emit = defineEmits<{ 'update:open': [open: boolean]; submit: [name: string] }>()
const { t } = useI18n()
const name = ref(props.initial)
watch(() => [props.open, props.initial] as const, ([open, initial]) => open && (name.value = initial))

function submit(): void {
  if (name.value.trim()) emit('submit', name.value.trim())
}
</script>

<template>
  <v-dialog :model-value="open" max-width="440" @update:model-value="(v) => emit('update:open', v)">
    <v-card class="tw:border tw:border-line" data-testid="name-dialog">
      <div class="tw:border-b tw:border-line tw:px-4 tw:py-2.5 tw:text-sm tw:font-semibold">{{ title }}</div>
      <form class="tw:grid tw:gap-2 tw:px-4 tw:py-3" @submit.prevent="submit">
        <p v-if="note" class="tw:text-2xs tw:text-ink-3">{{ note }}</p>
        <v-text-field v-model="name" :label="t('studio.lifecycle.name')" autofocus data-testid="name-input" />
        <div class="tw:flex tw:justify-end tw:gap-2">
          <v-btn variant="text" @click="emit('update:open', false)">{{ t('common.cancel') }}</v-btn>
          <v-btn type="submit" color="primary" :loading="busy" :disabled="!name.trim()" data-testid="name-submit">{{ action }}</v-btn>
        </div>
      </form>
    </v-card>
  </v-dialog>
</template>
