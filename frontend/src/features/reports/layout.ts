/**
 * Layout helpers of the two reading screens (Reports, 6G Roadmap), presentation only: the widths of the Folio's index
 * and aside sheets for the window (narrower below 1600 px, so the page keeps a reading measure at 1366 px), and the
 * element that scrolls a page (the Folio page body), found from any element inside it.
 */
import { computed, onScopeDispose, ref, type ComputedRef } from 'vue'

export interface FolioWidths {
  index: number
  aside: number
}

/** 264 / 340 px from 1600 px up, 232 / 300 px below (design-system.md §1.4: Folio index 264, aside 340) */
export function useFolioWidths(): ComputedRef<FolioWidths> {
  const query = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(max-width: 1599.98px)') : null
  const narrow = ref(query?.matches ?? false)
  const update = (e: MediaQueryListEvent) => (narrow.value = e.matches)
  query?.addEventListener('change', update)
  onScopeDispose(() => query?.removeEventListener('change', update))
  return computed(() => (narrow.value ? { index: 232, aside: 300 } : { index: 264, aside: 340 }))
}

/** The nearest ancestor that scrolls vertically (the Folio's page body), or null. */
export function scrollParent(el: Element | null | undefined): HTMLElement | null {
  let node = el?.parentElement ?? null
  while (node) {
    const y = getComputedStyle(node).overflowY
    if (y === 'auto' || y === 'scroll') return node
    node = node.parentElement
  }
  return null
}

/** smooth scrolling unless the reader asked for reduced motion */
export function scrollBehavior(): ScrollBehavior {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
}
