<script setup lang="ts">
/**
 * The compact engineering field (issue 4): a 22 px inset well, the value in Plex Mono right-aligned, the unit as a
 * suffix, no floating label (the sheet row is the label). A value is committed on Enter or when the field is left,
 * and by the arrow keys (one step; Shift: ten), so each change is one undo step; Escape restores the shown value. A
 * field that is empty or not a number commits nothing and says so inline. Mixed: the selected stations differ (the
 * placeholder says so; a value typed here applies to all of them). The backend checks every committed value.
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(
  defineProps<{
    modelValue: number | null | undefined
    unit?: string
    step?: number
    integer?: boolean
    mixed?: boolean
    disabled?: boolean
    reason?: string
    invalid?: boolean
    placeholder?: string
    id?: string
    label?: string
    digits?: number
    testid?: string
  }>(),
  {
    unit: '',
    step: 1,
    integer: false,
    mixed: false,
    disabled: false,
    reason: undefined,
    invalid: false,
    placeholder: undefined,
    id: undefined,
    label: undefined,
    digits: undefined,
    testid: undefined,
  },
)
const emit = defineEmits<{ commit: [value: number] }>()
const { t } = useI18n()

function shown(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return ''
  return props.digits === undefined ? String(Number(v.toFixed(6))) : v.toFixed(props.digits)
}
const text = ref(props.mixed ? '' : shown(props.modelValue))
const local = ref<string | null>(null)
watch(
  () => [props.modelValue, props.mixed] as const,
  ([v, mixed]) => {
    text.value = mixed ? '' : shown(v)
    local.value = null
  },
)

function parse(raw: string): number | null {
  const s = raw.trim().replace(',', '.').replace('−', '-')
  if (!s) return null
  const v = Number(s)
  return Number.isFinite(v) ? v : null
}

function commit(): void {
  if (props.disabled) return
  const raw = text.value
  if (!raw.trim()) {
    local.value = null
    if (!props.mixed) text.value = shown(props.modelValue)
    return
  }
  const v = parse(raw)
  if (v === null) {
    local.value = t('protoA.field.notNumber')
    return
  }
  if (props.integer && !Number.isInteger(v)) {
    local.value = t('protoA.field.integer')
    return
  }
  local.value = null
  if (!props.mixed && props.modelValue === v) return
  emit('commit', v)
}

function stepBy(dir: 1 | -1, big: boolean): void {
  const base = parse(text.value) ?? props.modelValue ?? 0
  const v = Number((base + dir * props.step * (big ? 10 : 1)).toFixed(6))
  text.value = shown(v)
  local.value = null
  emit('commit', v)
}

function onKey(e: KeyboardEvent): void {
  if (e.key === 'Enter') {
    commit()
    ;(e.target as HTMLInputElement).select()
  } else if (e.key === 'Escape') {
    text.value = props.mixed ? '' : shown(props.modelValue)
    local.value = null
    ;(e.target as HTMLInputElement).blur()
  } else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
    e.preventDefault()
    stepBy(e.key === 'ArrowUp' ? 1 : -1, e.shiftKey)
  }
}
const ph = computed(() => (props.mixed ? t('protoA.field.mixed') : props.placeholder))
</script>

<template>
  <span class="nf">
    <span class="fld" :class="{ 'is-invalid': invalid || !!local, 'is-disabled': disabled }" :title="disabled ? reason : undefined">
      <input
        :id="id"
        v-model="text"
        type="text"
        inputmode="decimal"
        autocomplete="off"
        spellcheck="false"
        :disabled="disabled"
        :placeholder="ph"
        :aria-label="label"
        :aria-invalid="invalid || !!local"
        :data-testid="testid"
        :data-mixed="mixed || undefined"
        @keydown="onKey"
        @change="commit"
      />
      <span v-if="unit" class="fld__unit">{{ unit }}</span>
    </span>
    <span v-if="local" class="nf__msg" role="alert">{{ local }}</span>
    <span v-else-if="disabled && reason" class="nf__why">{{ reason }}</span>
  </span>
</template>

<style scoped>
.nf {
  display: grid;
  flex: 1;
  min-inline-size: 0;
}
.nf__msg,
.nf__why {
  margin-block-start: 2px;
  font-size: var(--ia-fs-caption);
  line-height: 1.3;
}
.nf__msg {
  color: rgb(var(--v-theme-error));
}
.nf__why {
  color: rgb(var(--v-theme-ink-3));
}
</style>
