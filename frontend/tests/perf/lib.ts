/**
 * Helpers of the frontend performance suite (frontend/tests/perf): statistics, CPU load, the result file, the
 * in-page instrumentation and waiting for a page to settle. Measurement only: nothing here changes the studio.
 */
import { execSync } from 'node:child_process'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { cpus, release, totalmem, version as osVersion } from 'node:os'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import type { BrowserContext, CDPSession, Page } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
export const REPO = resolve(here, '..', '..', '..')
export const OUT = process.env.BNS_PERF_OUT ?? resolve(REPO, 'docs', 'web-studio', 'phase6-frontend-perf.json')
export const LABEL = process.env.BNS_PERF_LABEL ?? 'adhoc'
export const DIST = process.env.BNS_PERF_DIST ?? resolve(REPO, 'frontend', 'dist')
export const BASE = process.env.BNS_STUDIO_URL ?? 'http://127.0.0.1:8681'
export const USER_STUDIO = 'http://127.0.0.1:8600'

// ------------------------------------------------------------------ statistics
export interface Stats {
  n: number
  median: number | null
  p95: number | null
  min: number | null
  max: number | null
  mean: number | null
}

const r1 = (v: number) => Math.round(v * 10) / 10

export function stats(values: (number | null | undefined)[]): Stats {
  const v = values.filter((x): x is number => typeof x === 'number' && Number.isFinite(x)).sort((a, b) => a - b)
  if (!v.length) return { n: 0, median: null, p95: null, min: null, max: null, mean: null }
  const q = (p: number) => {
    const i = (v.length - 1) * p
    const lo = Math.floor(i)
    const hi = Math.ceil(i)
    return v[lo]! + (v[hi]! - v[lo]!) * (i - lo)
  }
  return { n: v.length, median: r1(q(0.5)), p95: r1(q(0.95)), min: r1(v[0]!), max: r1(v.at(-1)!), mean: r1(v.reduce((a, b) => a + b, 0) / v.length) }
}

/** least-squares slope of y over x (per step); null with fewer than two points */
export function slope(ys: number[]): number | null {
  if (ys.length < 2) return null
  const n = ys.length
  const mx = (n - 1) / 2
  const my = ys.reduce((a, b) => a + b, 0) / n
  let num = 0
  let den = 0
  ys.forEach((y, x) => {
    num += (x - mx) * (y - my)
    den += (x - mx) ** 2
  })
  return num / den
}

// ------------------------------------------------------------------ machine, CPU load, the user's studio
export function machine(browserVersion: string): Record<string, unknown> {
  const c = cpus()
  let gpu: string | null = null
  try {
    gpu = execSync('powershell -NoProfile -Command "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join \'; \'"', { encoding: 'utf8', timeout: 20_000 }).trim()
  } catch {
    gpu = null
  }
  return {
    cpu: c[0]?.model ?? null,
    logical_cpus: c.length,
    memory_gb: Math.round((totalmem() / 2 ** 30) * 10) / 10,
    os: `${osVersion()} ${release()}`,
    gpu,
    node: process.version,
    browser: `Google Chrome ${browserVersion} (Playwright channel "chrome")`,
    viewport: '1366x768',
  }
}

/** whole-machine CPU utilisation over `ms` (all logical CPUs), percent */
export async function cpuLoad(ms = 1000): Promise<number> {
  const a = cpus()
  await new Promise((r) => setTimeout(r, ms))
  const b = cpus()
  let idle = 0
  let total = 0
  b.forEach((c, i) => {
    const p = a[i]!.times
    const q = c.times
    total += q.user - p.user + (q.nice - p.nice) + (q.sys - p.sys) + (q.irq - p.irq) + (q.idle - p.idle)
    idle += q.idle - p.idle
  })
  return total ? r1(100 * (1 - idle / total)) : 0
}

/** whether the user's own studio answered on 8600 (one read-only GET of /api/v1/health; nothing else is sent) */
export async function userStudio(): Promise<{ live: boolean; version: string | null }> {
  try {
    const r = await fetch(`${USER_STUDIO}/api/v1/health`, { signal: AbortSignal.timeout(3000) })
    const j = (await r.json()) as { studio_version?: string }
    return { live: r.ok, version: j.studio_version ?? null }
  } catch {
    return { live: false, version: null }
  }
}

/** the conditions a series was measured under: time, CPU load just before, the user's studio */
export async function conditions(): Promise<Record<string, unknown>> {
  const [load, user] = await Promise.all([cpuLoad(), userStudio()])
  return { measured_at: new Date().toISOString(), cpu_load_percent_at_start: load, user_studio_8600: user, server: BASE }
}

// ------------------------------------------------------------------ the result file
function gitCommit(): string | null {
  try {
    return execSync('git rev-parse --short HEAD', { cwd: REPO, encoding: 'utf8' }).trim()
  } catch {
    return null
  }
}

/** merges one section into series[LABEL] of the result file (other series and the hand-written parts are kept) */
export function record(section: string, data: unknown, machineInfo?: Record<string, unknown>): void {
  const doc = (existsSync(OUT) ? JSON.parse(readFileSync(OUT, 'utf8')) : {}) as Record<string, unknown>
  doc.schema ??= 'bns-phase6-frontend-perf/1'
  if (machineInfo) doc.machine = machineInfo
  const series = (doc.series ??= {}) as Record<string, Record<string, unknown>>
  const s = (series[LABEL] ??= {})
  s.label = LABEL
  s.static_dir = DIST
  s.commit = gitCommit()
  s[section] = data
  writeFileSync(OUT, `${JSON.stringify(doc, null, 1)}\n`)
}

// ------------------------------------------------------------------ in-page instrumentation
export interface InitOptions {
  /** localStorage preferences (bns-studio.ui.v1) */
  ui?: Record<string, unknown>
  /** sessionStorage: the experiment open in the Studio */
  experiment?: string
}

/**
 * Before any page script: turns the studio's User Timing marks on (src/lib/perf.ts), observes long tasks, the shell's
 * first render and first input-ready moment, the first station marker, pointer moves, and keeps weak references to
 * WebGL canvases (maps), chart containers, workers and object URLs, so leaks can be counted after a forced GC.
 */
export async function instrument(target: BrowserContext | Page, o: InitOptions = {}): Promise<void> {
  await target.addInitScript((opts: InitOptions) => {
    const w = window as unknown as Record<string, unknown>
    w.__BNS_PERF__ = true
    try {
      if (opts.ui) localStorage.setItem('bns-studio.ui.v1', JSON.stringify(opts.ui))
      if (opts.experiment) sessionStorage.setItem('bns-studio.experiment', opts.experiment)
    } catch {
      /* storage unavailable */
    }
    const P = {
      shell: null as number | null,
      inputReady: null as number | null,
      stations: null as number | null,
      longtasks: [] as [number, number][],
      lastMove: null as number | null,
      moves: 0,
      webgl: [] as WeakRef<HTMLCanvasElement>[],
      charts: [] as WeakRef<Element>[],
      workers: [] as WeakRef<Worker>[],
      workersTerminated: 0,
      urlsCreated: 0,
      urlsRevoked: 0,
    }
    w.__perf = P
    try {
      new PerformanceObserver((list) => {
        for (const e of list.getEntries()) P.longtasks.push([e.startTime, e.duration])
      }).observe({ type: 'longtask', buffered: true })
    } catch {
      /* no long-task timing */
    }
    // the first moment after the shell is drawn at which a task scheduled now runs within 50 ms (an input would too)
    const probe = () => {
      const s = performance.now()
      setTimeout(() => {
        const now = performance.now()
        if (now - s < 50) P.inputReady = now
        else probe()
      }, 0)
    }
    const seen = new WeakSet<Element>()
    const mo = new MutationObserver(() => {
      if (P.shell === null && document.querySelector('nav.rail a')) {
        P.shell = performance.now()
        probe()
      }
      if (P.stations === null && document.querySelector('.stn')) P.stations = performance.now()
      for (const el of document.querySelectorAll('[_echarts_instance_]')) {
        if (!seen.has(el)) {
          seen.add(el)
          P.charts.push(new WeakRef(el))
        }
      }
    })
    mo.observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: ['_echarts_instance_'] })
    document.addEventListener(
      'mousemove',
      (e) => {
        P.lastMove = e.timeStamp
        P.moves++
      },
      { capture: true, passive: true },
    )
    const getContext = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      const ctx = (getContext as (...a: unknown[]) => unknown).call(this, type, ...rest)
      if (ctx && /webgl/.test(type) && !(this as unknown as { __gl?: boolean }).__gl) {
        ;(this as unknown as { __gl?: boolean }).__gl = true
        P.webgl.push(new WeakRef(this))
      }
      return ctx
    } as typeof getContext
    const NativeWorker = window.Worker
    class CountedWorker extends NativeWorker {
      constructor(url: string | URL, options?: WorkerOptions) {
        super(url, options)
        P.workers.push(new WeakRef(this))
      }
      override terminate(): void {
        P.workersTerminated++
        super.terminate()
      }
    }
    window.Worker = CountedWorker
    const create = URL.createObjectURL.bind(URL)
    const revoke = URL.revokeObjectURL.bind(URL)
    URL.createObjectURL = (o: Blob | MediaSource) => {
      P.urlsCreated++
      return create(o)
    }
    URL.revokeObjectURL = (u: string) => {
      P.urlsRevoked++
      revoke(u)
    }
  }, o)
}

export interface Mark {
  name: string
  t: number
  detail: Record<string, unknown> | null
}

/** the studio's User Timing marks (bns:*) since `since` (performance.now() of the page) */
export async function marks(page: Page, since = 0): Promise<Mark[]> {
  return page.evaluate(
    (s) =>
      performance
        .getEntriesByType('mark')
        .filter((m) => m.name.startsWith('bns:') && m.startTime >= s)
        .map((m) => ({ name: m.name.slice(4), t: m.startTime, detail: ((m as PerformanceMark).detail ?? null) as Record<string, unknown> | null })),
    since,
  )
}

/** waits for a mark (optionally matching a predicate on its detail) that is newer than `since` */
export async function waitMark(page: Page, name: string, since = 0, timeout = 30_000, where?: Record<string, unknown>): Promise<Mark> {
  return waitAny(page, [{ name, where }], since, timeout)
}

/** the earliest of several marks (each with an optional detail predicate) newer than `since` */
export async function waitAny(page: Page, specs: { name: string; where?: Record<string, unknown> }[], since = 0, timeout = 30_000): Promise<Mark> {
  const handle = await page.waitForFunction(
    ([list, s]) => {
      const found = (list as { name: string; where?: Record<string, unknown> }[])
        .map(({ name, where }) => {
          const m = performance
            .getEntriesByName(`bns:${name}`)
            .find((e) => e.startTime >= (s as number) && Object.entries(where ?? {}).every(([k, v]) => ((e as PerformanceMark).detail as Record<string, unknown> | null)?.[k] === v))
          return m ? { name, t: m.startTime, detail: ((m as PerformanceMark).detail ?? null) as Record<string, unknown> | null } : null
        })
        .filter((x) => x !== null)
        .sort((a, b) => a!.t - b!.t)
      return found[0] ?? null
    },
    [specs, since] as const,
    { timeout, polling: 50 },
  )
  return (await handle.jsonValue()) as Mark
}

export const now = (page: Page) => page.evaluate(() => performance.now())

/**
 * Waits until no request (except the event stream) has started or been in flight for `quietMs`; at most `maxMs`.
 * Returns the time waited.
 */
export async function settle(page: Page, quietMs = 800, maxMs = 30_000): Promise<number> {
  const t0 = Date.now()
  let inflight = 0
  let last = Date.now()
  const skip = (u: string) => u.includes('/api/v1/events')
  const on = (r: { url(): string }) => {
    if (skip(r.url())) return
    inflight++
    last = Date.now()
  }
  const off = (r: { url(): string }) => {
    if (skip(r.url())) return
    inflight = Math.max(0, inflight - 1)
    last = Date.now()
  }
  page.on('request', on)
  page.on('requestfinished', off)
  page.on('requestfailed', off)
  try {
    while (Date.now() - t0 < maxMs) {
      await page.waitForTimeout(100)
      if (inflight === 0 && Date.now() - last >= quietMs) break
    }
  } finally {
    page.off('request', on)
    page.off('requestfinished', off)
    page.off('requestfailed', off)
  }
  return Date.now() - t0
}

// ------------------------------------------------------------------ Chrome DevTools Protocol
export async function cdpFor(page: Page): Promise<CDPSession> {
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Performance.enable')
  return cdp
}

export async function gcMetrics(cdp: CDPSession): Promise<Record<string, number>> {
  await cdp.send('HeapProfiler.collectGarbage')
  await cdp.send('HeapProfiler.collectGarbage')
  const { metrics } = (await cdp.send('Performance.getMetrics')) as { metrics: { name: string; value: number }[] }
  const m = Object.fromEntries(metrics.map((x) => [x.name, x.value]))
  return {
    js_heap_used_mb: Math.round(((m.JSHeapUsedSize ?? 0) / 2 ** 20) * 100) / 100,
    js_heap_total_mb: Math.round(((m.JSHeapTotalSize ?? 0) / 2 ** 20) * 100) / 100,
    dom_nodes: m.Nodes ?? 0,
    js_event_listeners: m.JSEventListeners ?? 0,
    documents: m.Documents ?? 0,
    layout_objects: m.LayoutObjects ?? 0,
  }
}

/** live (not collected) WebGL canvases, chart containers and workers; how many of them are still in the document */
export async function liveObjects(page: Page): Promise<Record<string, number>> {
  return page.evaluate(() => {
    const P = (window as unknown as { __perf: Record<string, unknown> }).__perf as {
      webgl: WeakRef<HTMLCanvasElement>[]
      charts: WeakRef<Element>[]
      workers: WeakRef<Worker>[]
      workersTerminated: number
      urlsCreated: number
      urlsRevoked: number
    }
    const alive = <T extends object>(refs: WeakRef<T>[]) => refs.map((r) => r.deref()).filter((x): x is T => !!x)
    const gl = alive(P.webgl)
    const charts = alive(P.charts)
    return {
      webgl_created: P.webgl.length,
      webgl_alive: gl.length,
      webgl_in_document: gl.filter((c) => c.isConnected).length,
      maps_in_document: document.querySelectorAll('.maplibregl-map').length,
      charts_created: P.charts.length,
      charts_alive: charts.length,
      charts_in_document: charts.filter((c) => c.isConnected).length,
      workers_created: P.workers.length,
      workers_alive: alive(P.workers).length,
      workers_terminated: P.workersTerminated,
      object_urls_created: P.urlsCreated,
      object_urls_revoked: P.urlsRevoked,
    }
  })
}

/** the long tasks the page observed in [from, to) (performance.now() of the page) */
export async function longTasks(page: Page, from: number, to: number): Promise<{ count: number; total_ms: number; max_ms: number; blocking_ms: number }> {
  return page.evaluate(
    ([a, b]) => {
      const list = ((window as unknown as { __perf: { longtasks: [number, number][] } }).__perf.longtasks ?? []).filter(([s]) => s >= a && s < b)
      const total = list.reduce((x, [, d]) => x + d, 0)
      return {
        count: list.length,
        total_ms: Math.round(total),
        max_ms: Math.round(list.reduce((x, [, d]) => Math.max(x, d), 0)),
        blocking_ms: Math.round(list.reduce((x, [, d]) => x + Math.max(0, d - 50), 0)),
      }
    },
    [from, to] as const,
  )
}

// ------------------------------------------------------------------ heap snapshots (leak diagnosis)
export interface HeapSummary {
  /** (type, name) → [count, self size bytes] */
  byName: Map<string, [number, number]>
  /** detached DOM nodes (snapshot detachedness = 2) by name */
  detached: Map<string, number>
  totalBytes: number
}

/** a heap snapshot (after a forced GC) aggregated by node type and name */
export async function heapSummary(cdp: CDPSession): Promise<HeapSummary> {
  await cdp.send('HeapProfiler.enable')
  await cdp.send('HeapProfiler.collectGarbage')
  const parts: string[] = []
  const onChunk = (e: { chunk: string }) => parts.push(e.chunk)
  cdp.on('HeapProfiler.addHeapSnapshotChunk', onChunk)
  await cdp.send('HeapProfiler.takeHeapSnapshot', { reportProgress: false, captureNumericValue: false })
  cdp.off('HeapProfiler.addHeapSnapshotChunk', onChunk)
  const snap = JSON.parse(parts.join('')) as {
    snapshot: { meta: { node_fields: string[]; node_types: [string[]] } }
    nodes: number[]
    strings: string[]
  }
  const f = snap.snapshot.meta.node_fields
  const width = f.length
  const iType = f.indexOf('type')
  const iName = f.indexOf('name')
  const iSize = f.indexOf('self_size')
  const iDet = f.indexOf('detachedness')
  const types = snap.snapshot.meta.node_types[0]
  const byName = new Map<string, [number, number]>()
  const detached = new Map<string, number>()
  let totalBytes = 0
  for (let i = 0; i < snap.nodes.length; i += width) {
    const type = types[snap.nodes[i + iType]!]!
    const name = snap.strings[snap.nodes[i + iName]!]!
    const size = snap.nodes[i + iSize]!
    totalBytes += size
    const key = `${type}:${type === 'string' || type === 'concatenated string' || type === 'sliced string' ? '(string)' : name.slice(0, 80)}`
    const e = byName.get(key) ?? [0, 0]
    e[0]++
    e[1] += size
    byName.set(key, e)
    if (iDet >= 0 && snap.nodes[i + iDet] === 2) detached.set(name.slice(0, 60), (detached.get(name.slice(0, 60)) ?? 0) + 1)
  }
  return { byName, detached, totalBytes }
}

/** what grew between two heap summaries: the largest increases in count and in bytes */
export function heapGrowth(a: HeapSummary, b: HeapSummary, k = 15) {
  const rows = [...b.byName.entries()].map(([name, [n, size]]) => {
    const [n0, s0] = a.byName.get(name) ?? [0, 0]
    return { name, count: n - n0, bytes: size - s0 }
  })
  return {
    total_mb: { from: Math.round((a.totalBytes / 2 ** 20) * 100) / 100, to: Math.round((b.totalBytes / 2 ** 20) * 100) / 100 },
    by_bytes: rows.sort((x, y) => y.bytes - x.bytes).slice(0, k),
    by_count: [...rows].sort((x, y) => y.count - x.count).slice(0, k),
    detached_dom: { from: [...a.detached.values()].reduce((x, y) => x + y, 0), to: [...b.detached.values()].reduce((x, y) => x + y, 0), names: [...b.detached.entries()].sort((x, y) => y[1] - x[1]).slice(0, 10) },
  }
}
