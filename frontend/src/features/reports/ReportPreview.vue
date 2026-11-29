<script setup lang="ts">
/**
 * The printable report of a run, framed from the same origin and read as a page of the studio (issue 9): the
 * backend's document (bns.reporting.report.build_html) with Atlas's stylesheet added (reportTheme.ts), grown to its
 * full height so the Folio page scrolls it like any page. Its headings and limitations are read for the contents and
 * the aside (outline.ts); the heading in view is followed while the page scrolls. The frame is sandboxed without
 * scripts; a report that cannot be shown says why (the API is asked for the reason) and can be loaded again.
 */
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { request } from '@/api/http'
import type { ClassKind } from '@/components/classification'
import StateBlock from '@/components/StateBlock.vue'
import { readOutline, type ReportOutline } from '@/features/reports/outline'
import { scrollBehavior, scrollParent } from '@/features/reports/layout'
import { applyReportCss, reportCss } from '@/features/reports/reportTheme'
import { errorMessage } from '@/lib/format'
import { useUiStore } from '@/stores/ui'
import { palettes } from '@/styles/tokens'

const props = defineProps<{ url: string; kind: ClassKind }>()
const emit = defineEmits<{ outline: [value: ReportOutline | null]; active: [index: number]; state: [value: 'loading' | 'ready' | 'error'] }>()
const { t } = useI18n()
const ui = useUiStore()

const frame = ref<HTMLIFrameElement | null>(null)
const state = ref<'loading' | 'ready' | 'error'>('loading')
const failure = ref<string | null>(null)
const reloads = ref(0)
const height = ref(0)
const doc = shallowRef<Document | null>(null)
const css = computed(() => reportCss(ui.theme, palettes[ui.theme], palettes.light, props.kind))

function reset(): void {
  state.value = 'loading'
  failure.value = null
  doc.value = null
  height.value = 0
  emit('outline', null)
}
function reload(): void {
  reset()
  reloads.value++
}
watch(() => props.url, reset)

/** the document's own height (the frame grows to it; the Folio page scrolls) */
function measure(): void {
  const d = doc.value
  if (!d) return
  height.value = Math.ceil(d.documentElement.getBoundingClientRect().height)
  offsets = null
}

async function onLoad(): Promise<void> {
  let d: Document | null = null
  try {
    d = frame.value?.contentDocument ?? null
  } catch {
    d = null
  }
  if (d && d.contentType === 'text/html' && d.querySelector('h1, h2')) {
    applyReportCss(d, css.value)
    doc.value = d
    for (const img of Array.from(d.images)) if (!img.complete) img.addEventListener('load', measure, { once: true })
    measure()
    emit('outline', readOutline(d))
    state.value = 'ready'
    return
  }
  // refused (the backend's error pages may not be framed) or not a report: ask the API why
  state.value = 'error'
  try {
    await request<string>({ url: props.url, method: 'GET', responseType: 'text' })
    failure.value = t('reports.preview.unreadable')
  } catch (e) {
    failure.value = errorMessage(e, t('common.offline'))
  }
}

watch(css, (c) => {
  if (doc.value) {
    applyReportCss(doc.value, c)
    measure()
  }
})

// the frame's width follows the page; its height follows the document at that width
let resize: ResizeObserver | null = null
let lastWidth = 0
watch(frame, (el) => {
  resize?.disconnect()
  if (!el || typeof ResizeObserver === 'undefined') return
  resize = new ResizeObserver((entries) => {
    const w = Math.round(entries[0]?.contentRect.width ?? 0)
    if (w !== lastWidth) {
      lastWidth = w
      measure()
    }
  })
  resize.observe(el)
})

// ------------------------------------------------------------------ sections: jump to one, follow the one in view
let scroller: HTMLElement | null = null
let offsets: number[] | null = null
let frameTop = 0
function headingOffsets(): number[] {
  if (!offsets) {
    const d = doc.value
    const el = frame.value
    scroller = scrollParent(el)
    if (!d || !el || !scroller) return []
    frameTop = el.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop
    offsets = Array.from(d.querySelectorAll('h2')).map((h) => h.getBoundingClientRect().top)
  }
  return offsets
}

let raf = 0
let current = -1
/** after a jump the chosen section stays current until the reader scrolls again (a short last section never reaches the top) */
let pinned = false
let unpin = 0
function release(): void {
  pinned = false
}

/** scroll the page to the report's n-th section heading */
function goTo(index: number): void {
  const top = headingOffsets()[index]
  if (top === undefined || !scroller) return
  pinned = true
  current = index
  emit('active', index)
  window.clearTimeout(unpin)
  unpin = window.setTimeout(release, 1200)
  scroller.scrollTo({ top: Math.max(0, frameTop + top - 12), behavior: scrollBehavior() })
}

function onScroll(): void {
  if (raf || pinned) return
  raf = requestAnimationFrame(() => {
    raf = 0
    // another view of the page is shown (the frame is hidden): nothing of the report is in view
    if (!frame.value?.offsetParent) return
    const list = headingOffsets()
    if (!scroller || !list.length) return
    const y = scroller.scrollTop - frameTop + 48
    let i = -1
    for (let k = 0; k < list.length; k++) if (list[k]! <= y) i = k
    // at the end of the page the last section is the one being read
    if (scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 2) i = list.length - 1
    if (i !== current) {
      current = i
      emit('active', i)
    }
  })
}
watch(state, (s) => emit('state', s), { immediate: true })
watch(state, (s) => {
  scroller?.removeEventListener('scroll', onScroll)
  if (s !== 'ready') return
  offsets = null
  headingOffsets()
  scroller?.addEventListener('scroll', onScroll, { passive: true })
  current = -2
  onScroll()
})
onBeforeUnmount(() => {
  resize?.disconnect()
  scroller?.removeEventListener('scroll', onScroll)
  if (raf) cancelAnimationFrame(raf)
  window.clearTimeout(unpin)
})

defineExpose({ goTo, reload })
</script>

<template>
  <div class="rp" :data-state="state" data-testid="report-preview">
    <iframe
      :key="`${url}#${reloads}`"
      ref="frame"
      :src="url"
      class="rp__frame"
      :class="{ 'rp__frame--hidden': state !== 'ready' }"
      :style="state === 'ready' ? { blockSize: `${height}px` } : undefined"
      sandbox="allow-same-origin"
      referrerpolicy="no-referrer"
      scrolling="no"
      :title="t('reports.preview.frame')"
      @load="onLoad"
    />
    <StateBlock v-if="state === 'loading'" kind="loading" :title="t('reports.preview.loading')" :text="t('reports.preview.loadingText')" class="rp__state" />
    <StateBlock v-else-if="state === 'error'" kind="error" :title="t('reports.preview.failedTitle')" :text="failure" class="rp__state">
      <v-btn size="small" variant="outlined" data-testid="report-retry" @click="reload">{{ t('common.retry') }}</v-btn>
    </StateBlock>
  </div>
</template>

<style scoped>
.rp {
  position: relative;
  min-block-size: 12rem;
}
.rp__frame {
  display: block;
  inline-size: 100%;
  min-block-size: 12rem;
  border: 0;
  background: rgb(var(--v-theme-surface));
  color-scheme: normal;
}
/* kept in the layout (it loads), never shown before it is styled */
.rp__frame--hidden {
  position: absolute;
  inset: 0;
  visibility: hidden;
}
.rp__state {
  position: relative;
}
</style>
