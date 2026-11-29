<script lang="ts">
/** ids of the direction's fields (label for, aria-describedby): unique per page */
let fields = 0
</script>

<script setup lang="ts">
/**
 * Atlas's compact engineering field (issue 4): the label above, the value and its unit in one left-to-right run,
 * validation inline under the value. A native input (label, aria-invalid, aria-describedby come with it); the value
 * is committed on Enter, on leaving the field and on the arrow keys (one step, Shift ten), Escape restores it. A text
 * that is not a number is refused here and never sent; ranges are the backend's (passed in as `error`).
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(
  defineProps<{
    modelValue: number | string | null | undefined
    label: string
    unit?: string
    step?: number
    /** the backend's message for this value (a range, a missing value) */
    error?: string | null
    hint?: string | null
    disabled?: boolean
    /** why it cannot be edited (shown, never only greyed out) */
    disabledReason?: string | null
    /** several selected stations with different values */
    mixed?: boolean
    numeric?: boolean
    integer?: boolean
    placeholder?: string
    testid?: string
  }>(),
  { unit: '', step: 1, error: null, hint: null, disabled: false, disabledReason: null, mixed: false, numeric: true, integer: false, placeholder: '', testid: undefined },
)
const emit = defineEmits<{ commit: [value: number | string] }>()
const { t } = useI18n()
const id = `b-ef-${++fields}`
const text = ref('')
const local = ref<string | null>(null)

function shown(v: number | string | null | undefined): string {
  if (v === null || v === undefined || (typeof v === 'number' && !Number.isFinite(v))) return ''
  return typeof v === 'number' ? String(Number(v.toFixed(6))) : v
}
watch(
  () => props.modelValue,
  (v) => {
    text.value = props.mixed ? '' : shown(v)
    local.value = null
  },
  { immediate: true },
)

const message = computed(() => local.value ?? props.error ?? null)
const describedBy = computed(() => [message.value ? `${id}-msg` : null, props.hint || props.disabledReason ? `${id}-hint` : null].filter(Boolean).join(' ') || undefined)

function parse(raw: string): number | null {
  const s = raw.trim().replace('−', '-').replace(',', '.')
  if (!s) return null
  const v = Number(s)
  return Number.isFinite(v) ? v : null
}

function commit(): void {
  if (props.disabled) return
  if (!props.numeric) {
    if (text.value !== shown(props.modelValue)) emit('commit', text.value)
    return
  }
  if (text.value.trim() === '') {
    // an empty field changes nothing (never 0)
    text.value = props.mixed ? '' : shown(props.modelValue)
    local.value = null
    return
  }
  const v = parse(text.value)
  if (v === null) {
    local.value = t('protoB.field.notNumber')
    return
  }
  if (props.integer && !Number.isInteger(v)) {
    local.value = t('protoB.field.wholeNumber')
    return
  }
  local.value = null
  if (props.mixed || v !== props.modelValue) emit('commit', v)
}

function onKey(e: KeyboardEvent): void {
  if (e.key === 'Enter') {
    e.preventDefault()
    commit()
  } else if (e.key === 'Escape') {
    text.value = props.mixed ? '' : shown(props.modelValue)
    local.value = null
  } else if (props.numeric && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
    e.preventDefault()
    const base = parse(text.value) ?? (typeof props.modelValue === 'number' ? props.modelValue : 0)
    const d = (e.key === 'ArrowUp' ? 1 : -1) * props.step * (e.shiftKey ? 10 : 1)
    text.value = String(Number((base + d).toFixed(6)))
    commit()
  }
}
</script>

<template>
  <div class="ef" :class="{ 'ef--invalid': !!message, 'ef--disabled': disabled }">
    <label :for="id" class="ef__label">{{ label }}</label>
    <div class="ef__box" dir="ltr">
      <input
        :id="id"
        :value="text"
        class="ef__input"
        type="text"
        :inputmode="numeric ? 'decimal' : 'text'"
        :placeholder="mixed ? t('protoB.field.mixed') : placeholder"
        :disabled="disabled"
        :aria-invalid="!!message"
        :aria-describedby="describedBy"
        :data-testid="testid"
        autocomplete="off"
        spellcheck="false"
        @input="text = ($event.target as HTMLInputElement).value"
        @keydown="onKey"
        @blur="commit"
      />
      <span v-if="unit" class="ef__unit" aria-hidden="true">{{ unit }}</span>
    </div>
    <p v-if="message" :id="`${id}-msg`" class="ef__msg" role="alert">{{ message }}</p>
    <p v-else-if="disabled && disabledReason" :id="`${id}-hint`" class="ef__hint">{{ disabledReason }}</p>
    <p v-else-if="hint" :id="`${id}-hint`" class="ef__hint">{{ hint }}</p>
  </div>
</template>

<style scoped>
.ef {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 4px;
  min-inline-size: 0;
}
.ef__label {
  font-size: 12px;
  line-height: 1.35;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.ef__box {
  display: flex;
  align-items: center;
  block-size: 34px;
  padding-inline: 10px;
  border-radius: 8px;
  background: rgb(var(--v-theme-surface-sunken));
  border: 1px solid rgb(var(--v-theme-field-border));
  transition: border-color 120ms ease-out, box-shadow 120ms ease-out;
}
.ef__box:hover {
  border-color: rgb(var(--v-theme-ink-2));
}
.ef__box:focus-within {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
}
.ef__input {
  flex: 1;
  inline-size: 0;
  min-inline-size: 0;
  border: 0;
  outline: none;
  background: transparent;
  color: rgb(var(--v-theme-ink));
  font: inherit;
  font-size: 14px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
.ef__input::placeholder {
  color: rgb(var(--v-theme-ink-3));
  font-weight: 400;
}
.ef__unit {
  flex: none;
  padding-inline-start: 6px;
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
}
.ef--invalid .ef__box {
  border-color: rgb(var(--v-theme-error));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-error));
}
.ef--disabled .ef__box {
  background: rgb(var(--v-theme-surface-variant));
  border-style: dashed;
}
.ef--disabled .ef__input {
  color: rgb(var(--v-theme-ink-3));
}
.ef__msg,
.ef__hint {
  font-size: 12px;
  line-height: 1.4;
  text-wrap: pretty;
}
.ef__msg {
  color: rgb(var(--v-theme-error));
}
.ef__hint {
  color: rgb(var(--v-theme-ink-3));
}
</style>
