<script setup lang="ts">
/**
 * A form field in Atlas's engineering style (EngField's look: the label above, the value and its unit in one run,
 * 34 px, the message under it) that reports every keystroke, for the forms whose server check runs while typing (the
 * new-area proposal, A6) and the observation editor. Numbers: a value that is not a number is refused here and never
 * sent ("Not a number"); a cleared field sends null, never 0; what the user typed is never reformatted under the cursor.
 * The test id is on the field's frame, the input inside it (the e2e specs address `[data-testid=…] input`).
 *
 * EngField (components) commits on Enter or blur; a `live` mode there would replace this component (reported to the
 * lead in docs/web-studio/phase7-gateb-projects.md).
 */
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

type Value = number | string | null

const props = withDefaults(
  defineProps<{
    modelValue: Value | undefined
    label: string
    unit?: string
    /** number (decimal), integer, text, date or a multi-line text */
    kind?: 'number' | 'integer' | 'text' | 'date' | 'multiline'
    error?: string | null
    hint?: string | null
    disabled?: boolean
    disabledReason?: string | null
    placeholder?: string
    /** a left-to-right value (identifiers, file names, coordinates) */
    ltr?: boolean
    autocomplete?: string
    testid?: string
  }>(),
  { unit: '', kind: 'number', error: null, hint: null, disabled: false, disabledReason: null, placeholder: '', ltr: false, autocomplete: 'off', testid: undefined },
)
const emit = defineEmits<{ 'update:modelValue': [value: Value] }>()
const { t } = useI18n()
const id = useId()
const numeric = computed(() => props.kind === 'number' || props.kind === 'integer')

/** a typed number: the minus sign and a decimal comma accepted, nothing else; '' is "no value" */
function parse(raw: string): number | null | undefined {
  const s = raw.trim().replace('−', '-').replace(',', '.')
  if (!s) return null
  const v = Number(s)
  return Number.isFinite(v) ? v : undefined
}
const shown = (v: Value | undefined): string => (v === null || v === undefined || (typeof v === 'number' && !Number.isFinite(v)) ? '' : String(v))

const text = ref(shown(props.modelValue))
const local = ref<string | null>(null)
/** what the typed text sends: a number, or null (empty, not a number, not whole) */
function sent(raw: string): number | null {
  const v = parse(raw)
  return v === undefined || (v !== null && props.kind === 'integer' && !Number.isInteger(v)) ? null : v
}
// the model changed elsewhere (a copied boundary, a reset): show it, unless it is what the user is typing
watch(
  () => props.modelValue,
  (v) => {
    if (numeric.value ? sent(text.value) !== v : text.value !== shown(v)) {
      text.value = shown(v)
      local.value = null
    }
  },
)

function onInput(e: Event): void {
  const raw = (e.target as HTMLInputElement | HTMLTextAreaElement).value
  text.value = raw
  if (!numeric.value) {
    emit('update:modelValue', raw)
    return
  }
  const v = parse(raw)
  if (v === undefined) {
    local.value = t('shell.field.notNumber')
    emit('update:modelValue', null)
  } else if (v !== null && props.kind === 'integer' && !Number.isInteger(v)) {
    local.value = t('shell.field.wholeNumber')
    emit('update:modelValue', null)
  } else {
    local.value = null
    emit('update:modelValue', v)
  }
}

const message = computed(() => local.value ?? props.error ?? null)
const note = computed(() => (props.disabled && props.disabledReason ? props.disabledReason : props.hint))
const describedBy = computed(() => [message.value ? `${id}-msg` : null, note.value ? `${id}-hint` : null].filter(Boolean).join(' ') || undefined)
const dir = computed(() => (numeric.value || props.ltr || props.kind === 'date' ? 'ltr' : 'auto'))
</script>

<template>
  <div class="lf" :class="{ 'lf--invalid': !!message, 'lf--off': disabled, 'lf--multi': kind === 'multiline' }" :data-testid="testid">
    <label :for="id" class="lf__label">{{ label }}</label>
    <div class="lf__box" :dir="dir">
      <textarea
        v-if="kind === 'multiline'"
        :id="id"
        :value="text"
        class="lf__input"
        rows="2"
        :placeholder="placeholder"
        :disabled="disabled"
        :aria-invalid="!!message"
        :aria-describedby="describedBy"
        @input="onInput"
      />
      <input
        v-else
        :id="id"
        :value="text"
        class="lf__input"
        :type="kind === 'date' ? 'date' : 'text'"
        :inputmode="kind === 'integer' ? 'numeric' : kind === 'number' ? 'decimal' : undefined"
        :placeholder="placeholder"
        :disabled="disabled"
        :aria-invalid="!!message"
        :aria-describedby="describedBy"
        :autocomplete="autocomplete"
        spellcheck="false"
        @input="onInput"
      />
      <span v-if="unit" class="lf__unit" aria-hidden="true">{{ unit }}</span>
    </div>
    <p v-if="message" :id="`${id}-msg`" class="lf__msg" role="alert">{{ message }}</p>
    <p v-if="note" :id="`${id}-hint`" class="lf__hint">{{ note }}</p>
  </div>
</template>

<style scoped>
.lf {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 4px;
  min-inline-size: 0;
}
.lf__label {
  font-size: 0.75rem;
  line-height: 1.35;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.lf__box {
  display: flex;
  align-items: center;
  min-block-size: 34px;
  padding-inline: 10px;
  border-radius: 8px;
  background: rgb(var(--v-theme-surface-sunken));
  border: 1px solid rgb(var(--v-theme-field-border));
  transition: border-color 120ms ease-out, box-shadow 120ms ease-out;
}
.lf--multi .lf__box {
  align-items: stretch;
  padding-block: 6px;
}
.lf__box:hover {
  border-color: rgb(var(--v-theme-ink-2));
}
.lf__box:focus-within {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
}
.lf__input {
  flex: 1;
  inline-size: 0;
  min-inline-size: 0;
  border: 0;
  outline: none;
  background: transparent;
  color: rgb(var(--v-theme-ink));
  font: inherit;
  font-size: 0.875rem;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  resize: vertical;
}
.lf__input:focus-visible {
  outline: none;
}
.lf__input::placeholder {
  color: rgb(var(--v-theme-ink-3));
  font-weight: 400;
}
/* the date picker's glyph follows the ink */
.lf__input::-webkit-calendar-picker-indicator {
  opacity: 0.7;
}
.lf__unit {
  flex: none;
  padding-inline-start: 6px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
}
.lf--invalid .lf__box {
  border-color: rgb(var(--v-theme-error));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-error));
}
.lf--off .lf__box {
  background: rgb(var(--v-theme-surface-variant));
  border-style: dashed;
  border-color: rgb(var(--v-theme-border-strong));
}
.lf--off .lf__input {
  color: rgb(var(--v-theme-ink-3));
  cursor: not-allowed;
}
.lf__msg,
.lf__hint {
  font-size: 0.75rem;
  line-height: 1.4;
  text-wrap: pretty;
}
.lf__msg {
  color: rgb(var(--v-theme-error));
}
.lf__hint {
  color: rgb(var(--v-theme-ink-3));
}
</style>
