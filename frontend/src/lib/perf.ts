/**
 * User Timing marks ("bns:<name>") for the on-demand performance suite (frontend/tests/perf). Off unless the page was
 * opened with window.__BNS_PERF__ = true (the suite's init script sets it), so normal use records nothing. The marks
 * only name moments (a grid requested, decoded, coloured, shown on the map); they never carry a result value.
 */
export function perfEnabled(): boolean {
  return typeof window !== 'undefined' && (window as { __BNS_PERF__?: boolean }).__BNS_PERF__ === true
}

export function perfMark(name: string, detail?: Record<string, unknown>): void {
  if (!perfEnabled()) return
  try {
    performance.mark(`bns:${name}`, { detail })
  } catch {
    try {
      performance.mark(`bns:${name}`) // a detail that cannot be cloned
    } catch {
      /* User Timing unavailable */
    }
  }
}
