<script setup lang="ts">
/**
 * A file chooser in Atlas's field style: the label above, a "Choose a file…" button and the chosen file's name
 * (a left-to-right run). The native input stays the control (keyboard, screen readers, the browser's dialog); it is
 * only drawn by its label. Used by the archive import, the station import, the OSM snapshot and observation photos.
 */
import { FileUp } from '@lucide/vue'
import { ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(defineProps<{ label: string; accept?: string; disabled?: boolean; hint?: string | null; testid?: string; clearAfter?: boolean }>(), {
  accept: undefined,
  disabled: false,
  hint: null,
  testid: undefined,
  clearAfter: false,
})
const emit = defineEmits<{ change: [file: File | null] }>()
const { t } = useI18n()
const id = useId()
const name = ref<string | null>(null)

function onChange(e: Event): void {
  const input = e.target as HTMLInputElement
  const f = input.files?.[0] ?? null
  name.value = props.clearAfter ? null : (f?.name ?? null)
  emit('change', f)
  if (props.clearAfter) input.value = ''
}
</script>

<template>
  <div class="ff" :class="{ 'ff--off': disabled }">
    <span :id="`${id}-label`" class="ff__label">{{ label }}</span>
    <label class="ff__box">
      <input :id="id" type="file" class="ff__input" :accept="accept" :disabled="disabled" :aria-labelledby="`${id}-label`" :aria-describedby="hint ? `${id}-hint` : undefined" :data-testid="testid" @change="onChange" />
      <span class="ff__btn" aria-hidden="true"><FileUp :size="15" />{{ t('data.common.chooseFile') }}</span>
      <bdi dir="ltr" class="ff__name" :class="{ 'ff__name--none': !name }">{{ name ?? t('data.common.noFile') }}</bdi>
    </label>
    <p v-if="hint" :id="`${id}-hint`" class="ff__hint">{{ hint }}</p>
  </div>
</template>

<style scoped>
.ff {
  display: grid;
  gap: 4px;
  min-inline-size: 0;
}
.ff__label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.ff__box {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  min-inline-size: 0;
  block-size: 34px;
  padding-inline: 3px 10px;
  border-radius: 8px;
  border: 1px solid rgb(var(--v-theme-field-border));
  background: rgb(var(--v-theme-surface-sunken));
  cursor: pointer;
  transition: border-color 120ms ease-out;
}
.ff__box:hover {
  border-color: rgb(var(--v-theme-ink-2));
}
/* the native input covers nothing and keeps its focus: the box shows it */
.ff__input {
  position: absolute;
  inline-size: 1px;
  block-size: 1px;
  opacity: 0;
  pointer-events: none;
}
.ff__box:focus-within {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
}
.ff__btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
  block-size: 26px;
  padding-inline: 10px;
  border-radius: 6px;
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.ff__name {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink));
}
.ff__name--none {
  color: rgb(var(--v-theme-ink-3));
}
.ff__hint {
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-3));
}
.ff--off .ff__box {
  cursor: not-allowed;
  border-style: dashed;
  border-color: rgb(var(--v-theme-border-strong));
  background: rgb(var(--v-theme-surface-variant));
}
.ff--off .ff__btn,
.ff--off .ff__name {
  color: rgb(var(--v-theme-ink-3));
}
</style>
