import { readdirSync, readFileSync, statSync, writeFileSync, mkdirSync } from 'node:fs'
import { extname, join, resolve } from 'node:path'
import { gzipSync } from 'node:zlib'

import { expect, test, type Browser, type BrowserContext, type CDPSession, type Page } from '@playwright/test'

import {
  BASE,
  conditions,
  cdpFor,
  DIST,
  gcMetrics,
  heapGrowth,
  heapSummary,
  instrument,
  LABEL,
  liveObjects,
  longTasks,
  machine,
  marks,
  now,
  record,
  settle,
  slope,
  stats,
  waitAny,
  waitMark,
  type Mark,
} from './lib'

/**
 * Phase 6 (brief §18: "Performance improvements must be evidence-driven"): the frontend measured in a real Chrome
 * against a studio server with a temporary database. Seven series, each written to docs/web-studio/phase6-frontend-perf.json
 * under series[BNS_PERF_LABEL]: bundle, startup, interaction, drag, result, large_grid, memory. Every number is a
 * measurement of this run; nothing is estimated. The studio's own User Timing marks (src/lib/perf.ts, on only when
 * this suite opens the page) name the stages.
 */

const DEMO = 'demo-research-baseline-network'
const MIXED = 'exp-20261127T200551-acceptance-mixed-generation-netw-43a0'
const SCREENS = [
  { key: 'projects', path: '/projects', map: false },
  { key: 'studyArea', path: '/study-area', map: true },
  { key: 'studio', path: '/studio', map: true },
  { key: 'planning', path: '/planning', map: true },
  { key: 'analysis', path: '/analysis', map: false },
  { key: 'roadmap', path: '/roadmap', map: false },
  { key: 'reports', path: '/reports', map: false },
] as const
const SCRATCH = process.env.BNS_PERF_SCRATCH ?? null
const N = Number(process.env.BNS_PERF_N ?? 7)

let machineInfo: Record<string, unknown> | undefined
test.beforeAll(async ({ browser }) => {
  machineInfo = machine(browser.version())
})

async function fresh(browser: Browser, o: Parameters<typeof instrument>[1] = {}): Promise<{ ctx: BrowserContext; page: Page }> {
  const ctx = await browser.newContext()
  await instrument(ctx, o)
  const page = await ctx.newPage()
  return { ctx, page }
}

/** client-side navigation through the application's router (as a click on a link would); returns performance.now() */
async function pushRoute(page: Page, to: string): Promise<number> {
  return page.evaluate((path) => {
    const app = (document.querySelector('#app') as unknown as { __vue_app__: { config: { globalProperties: { $router: { push: (to: string) => Promise<unknown> } } } } }).__vue_app__
    const t = performance.now()
    void app.config.globalProperties.$router.push(path)
    return t
  }, to)
}

/** sets a field of the studio's Pinia store `id` (a layer, as its toolbar would); returns performance.now() */
async function setStore(page: Page, id: string, key: string, value: unknown): Promise<number> {
  return page.evaluate(
    ([i, k, v]) => {
      const pinia = (document.querySelector('#app') as unknown as { __vue_app__: { config: { globalProperties: { $pinia: { _s: Map<string, Record<string, unknown>> } } } } }).__vue_app__.config.globalProperties.$pinia
      const t = performance.now()
      pinia._s.get(i as string)![k as string] = v
      return t
    },
    [id, key, value] as const,
  )
}

async function getStore(page: Page, id: string, key: string): Promise<unknown> {
  return page.evaluate(
    ([i, k]) => {
      const pinia = (document.querySelector('#app') as unknown as { __vue_app__: { config: { globalProperties: { $pinia: { _s: Map<string, Record<string, unknown>> } } } } }).__vue_app__.config.globalProperties.$pinia
      return pinia._s.get(i as string)![k as string]
    },
    [id, key] as const,
  )
}

/** the saved runs, from the studio's API (largest grid first) */
async function savedRuns(page: Page): Promise<{ run_id: string; sites: number; kind: string; invalid: boolean }[]> {
  const r = await page.request.get(`${BASE}/api/v1/runs`)
  const list = (await r.json()) as { run_id: string; n_sites?: number; sites?: number; kind: string; invalid: boolean }[]
  return list.map((x) => ({ run_id: x.run_id, sites: x.sites ?? x.n_sites ?? 0, kind: x.kind, invalid: x.invalid }))
}

async function gridShape(page: Page, run: string): Promise<{ carrier: string; layer: string; shape: number[]; bytes: number; stations: number } | null> {
  const d = (await (await page.request.get(`${BASE}/api/v1/runs/${encodeURIComponent(run)}`)).json()) as {
    carriers: { id: string; layers: string[] }[]
    stations: unknown[]
  }
  const c = d.carriers.find((x) => x.layers?.length)
  if (!c) return null
  const layer = c.layers.includes('sinr_db') ? 'sinr_db' : c.layers[0]!
  const m = (await (await page.request.get(`${BASE}/api/v1/runs/${encodeURIComponent(run)}/grids/${c.id}/${layer}/meta?masked=true`)).json()) as { shape: number[]; bytes: number }
  return { carrier: c.id, layer, shape: m.shape, bytes: m.bytes, stations: d.stations.length }
}

/** the largest grid among the saved valid multi-site runs, and the largest with the most stations */
async function pickRuns(page: Page) {
  const runs = (await savedRuns(page)).filter((r) => !r.invalid && r.kind === 'multi_site')
  const shaped: { run_id: string; cells: number; stations: number; shape: number[]; bytes: number }[] = []
  for (const r of runs) {
    const g = await gridShape(page, r.run_id)
    if (g) shaped.push({ run_id: r.run_id, cells: g.shape[0]! * g.shape[1]!, stations: g.stations, shape: g.shape, bytes: g.bytes })
  }
  shaped.sort((a, b) => b.cells - a.cells || b.stations - a.stations)
  const largest = shaped[0]!
  const small = shaped.filter((s) => s.cells < largest.cells).sort((a, b) => b.stations - a.stations)[0] ?? null
  return { largest, small, all: shaped.length }
}

// ===================================================================================== 1. bundle
function assetKind(file: string): string {
  const e = extname(file)
  if (file.includes('worker')) return 'worker'
  if (e === '.js' || e === '.mjs') return 'js'
  if (e === '.css') return 'css'
  if (e === '.woff' || e === '.woff2') return 'font'
  return e.slice(1) || 'other'
}

function listAssets(): { file: string; kind: string; raw: number; gzip: number }[] {
  const dir = join(DIST, 'assets')
  return readdirSync(dir)
    .filter((f) => statSync(join(dir, f)).isFile() && !f.endsWith('.map'))
    .map((f) => {
      const buf = readFileSync(join(dir, f))
      // level 6: the backend's GZipMiddleware (compresslevel=6) compresses responses of 1,000 bytes and more
      return { file: `assets/${f}`, kind: assetKind(f), raw: buf.length, gzip: buf.length >= 1000 ? gzipSync(buf, { level: 6 }).length : buf.length }
    })
    .sort((a, b) => b.raw - a.raw)
}

interface Loaded {
  file: string
  type: string
  transfer: number
}

async function loadScreen(browser: Browser, path: string, map: boolean, after?: (page: Page) => Promise<void>) {
  const { ctx, page } = await fresh(browser, { experiment: DEMO })
  const assets: Promise<Loaded | null>[] = []
  let dataBytes = 0
  let dataRequests = 0
  const onFinished = (req: import('@playwright/test').Request) => {
    const url = new URL(req.url())
    if (url.pathname.startsWith('/assets/')) {
      assets.push(
        req.sizes().then(
          (s) => ({ file: url.pathname.slice(1), type: req.resourceType(), transfer: s.responseBodySize }),
          () => null,
        ),
      )
    } else if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/tiles/')) {
      dataRequests++
      assets.push(
        req.sizes().then(
          (s) => {
            dataBytes += s.responseBodySize
            return null
          },
          () => null,
        ),
      )
    }
  }
  page.on('requestfinished', onFinished)
  await page.goto(path)
  if (map) await waitMark(page, 'map-idle', 0, 60_000).catch(() => null)
  await settle(page, 1000)
  const atLoad = (await Promise.all(assets)).filter((x): x is Loaded => !!x)
  let later: Loaded[] = []
  if (after) {
    assets.length = 0
    await after(page)
    await settle(page, 1000)
    later = (await Promise.all(assets)).filter((x): x is Loaded => !!x)
  }
  await ctx.close()
  return { atLoad, later, dataBytes, dataRequests }
}

test('bundle: every chunk raw and gzip, the payload of each screen, eager and lazy', async ({ browser }) => {
  const cond = await conditions()
  const assets = listAssets()
  const bySize = new Map(assets.map((a) => [a.file, a]))
  const html = readFileSync(join(DIST, 'index.html'), 'utf8')
  const eager = [...html.matchAll(/(?:src|href)="\/(assets\/[^"]+)"/g)].map((m) => m[1]!)
  const sum = (files: string[], k: 'raw' | 'gzip') => files.reduce((x, f) => x + (bySize.get(f)?.[k] ?? 0), 0)

  const screens: Record<string, unknown> = {}
  for (const s of SCREENS) {
    const r = await loadScreen(browser, s.path, s.map)
    const files = [...new Set(r.atLoad.map((x) => x.file))]
    const byKind = (kind: string) => files.filter((f) => bySize.get(f)?.kind === kind)
    screens[s.key] = {
      path: s.path,
      files: files.length,
      js: { files: byKind('js').length, raw: sum(byKind('js'), 'raw'), gzip: sum(byKind('js'), 'gzip') },
      css: { files: byKind('css').length, raw: sum(byKind('css'), 'raw'), gzip: sum(byKind('css'), 'gzip') },
      fonts: { files: byKind('font').length, raw: sum(byKind('font'), 'raw') },
      workers: { files: byKind('worker').length, raw: sum(byKind('worker'), 'raw'), gzip: sum(byKind('worker'), 'gzip') },
      transfer_bytes: r.atLoad.reduce((x, f) => x + f.transfer, 0),
      lazy_beyond_index_html: files.filter((f) => !eager.includes(f)),
      data_requests: r.dataRequests,
      data_transfer_bytes: r.dataBytes,
    }
  }
  // what the Studio loads only when a tab is opened (the CDF charts)
  const cdf = await loadScreen(browser, '/studio', true, async (page) => {
    await page.getByTestId('tab-cdf').click()
    await page.waitForTimeout(1500)
  })
  const studioCdf = [...new Set(cdf.later.map((x) => x.file))]

  record(
    'bundle',
    {
      ...cond,
      method:
        'vite build output (BNS_PERF_DIST); gzip = zlib level 6 as the backend GZipMiddleware sends it (≥ 1,000 bytes); per screen: a new browser context (empty cache) opens the path, waits for the map to be idle (map screens) and 1 s without requests; transfer = encoded response bodies Chrome received',
      chunks: assets,
      totals: {
        js: { raw: assets.filter((a) => a.kind === 'js').reduce((x, a) => x + a.raw, 0), gzip: assets.filter((a) => a.kind === 'js').reduce((x, a) => x + a.gzip, 0) },
        css: { raw: assets.filter((a) => a.kind === 'css').reduce((x, a) => x + a.raw, 0), gzip: assets.filter((a) => a.kind === 'css').reduce((x, a) => x + a.gzip, 0) },
        worker: { raw: assets.filter((a) => a.kind === 'worker').reduce((x, a) => x + a.raw, 0), gzip: assets.filter((a) => a.kind === 'worker').reduce((x, a) => x + a.gzip, 0) },
        font: { raw: assets.filter((a) => a.kind === 'font').reduce((x, a) => x + a.raw, 0) },
      },
      eager_from_index_html: { files: eager, raw: sum(eager, 'raw'), gzip: sum(eager, 'gzip') },
      screens,
      studio_cdf_tab_loads: { files: studioCdf, raw: sum(studioCdf, 'raw'), gzip: sum(studioCdf, 'gzip') },
    },
    machineInfo,
  )
})

// ===================================================================================== 2. startup
/** a CPU profile of `run`, summarised by script (build hashes removed) and by function (self time) */
async function profiled(page: Page, run: () => Promise<void>, save: string | null) {
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Profiler.enable')
  await cdp.send('Profiler.setSamplingInterval', { interval: 200 })
  await cdp.send('Profiler.start')
  await run()
  const { profile } = (await cdp.send('Profiler.stop')) as {
    profile: { nodes: { id: number; callFrame: { functionName: string; url: string; lineNumber: number }; hitCount?: number }[]; samples: number[]; timeDeltas: number[]; startTime: number; endTime: number }
  }
  if (save) writeFileSync(save, JSON.stringify(profile))
  const byId = new Map(profile.nodes.map((n) => [n.id, n]))
  const self = new Map<number, number>()
  profile.samples.forEach((id, i) => self.set(id, (self.get(id) ?? 0) + (profile.timeDeltas[i] ?? 0)))
  const byScript = new Map<string, number>()
  const byFn = new Map<string, number>()
  for (const [id, us] of self) {
    const n = byId.get(id)!
    const url = n.callFrame.url ? new URL(n.callFrame.url, BASE).pathname.replace(/^\/assets\//, '').replace(/-[A-Za-z0-9_-]{8}\./, '.') : `(${n.callFrame.functionName || 'native'})`
    byScript.set(url, (byScript.get(url) ?? 0) + us)
    const fn = `${n.callFrame.functionName || '(anonymous)'} ${url}:${n.callFrame.lineNumber}`
    byFn.set(fn, (byFn.get(fn) ?? 0) + us)
  }
  const top = (m: Map<string, number>, k: number) =>
    [...m.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, k)
      .map(([name, us]) => ({ name, ms: Math.round(us / 100) / 10 }))
  return { wall_ms: Math.round((profile.endTime - profile.startTime) / 1000), by_script: top(byScript, 14), top_functions: top(byFn, 25) }
}

/** the Projects screen (where `/` leads without an active project): paint, shell, input-ready, long tasks */
async function projectsSample(page: Page, cdp: CDPSession) {
  await page.goto('/')
  await page.waitForURL('**/projects')
  await page.locator('main table, main [data-testid]').first().waitFor({ timeout: 20_000 }).catch(() => null)
  await settle(page, 800)
  const t = await page.evaluate(() => {
    const n = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming
    const fcp = performance.getEntriesByName('first-contentful-paint')[0]
    const P = (window as unknown as { __perf: { shell: number | null; inputReady: number | null } }).__perf
    const res = (performance.getEntriesByType('resource') as PerformanceResourceTiming[]).filter((r) => new URL(r.name).pathname.startsWith('/assets/'))
    return {
      fcp: fcp?.startTime ?? null,
      dom_content_loaded: n.domContentLoadedEventEnd,
      shell_rendered: P.shell,
      shell_input_ready: P.inputReady,
      load_event: n.loadEventEnd,
      asset_transfer_bytes: res.reduce((x, r) => x + r.transferSize, 0),
      assets: res.length,
    }
  })
  const lt = await longTasks(page, 0, (await now(page)) + 1)
  return { ...t, long_tasks: lt, heap_after_settle_mb: (await gcMetrics(cdp)).js_heap_used_mb }
}

async function startupSample(page: Page, cdp: CDPSession | null) {
  await page.goto('/studio')
  const idle = await waitMark(page, 'map-idle', 0, 60_000, { view: 'studio' })
  const raster = await waitMark(page, 'raster-idle', 0, 20_000, { view: 'studio' }).catch(() => null)
  await page.locator('.stn').first().waitFor({ timeout: 20_000 }).catch(() => null)
  await settle(page, 800)
  const t = await page.evaluate(() => {
    const n = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming
    const fcp = performance.getEntriesByName('first-contentful-paint')[0]
    const P = (window as unknown as { __perf: { shell: number | null; inputReady: number | null; stations: number | null } }).__perf
    const res = performance.getEntriesByType('resource') as PerformanceResourceTiming[]
    const assets = res.filter((r) => new URL(r.name).pathname.startsWith('/assets/'))
    return {
      ttfb: n.responseStart,
      dom_content_loaded: n.domContentLoadedEventEnd,
      load_event: n.loadEventEnd,
      fcp: fcp?.startTime ?? null,
      shell_rendered: P.shell,
      shell_input_ready: P.inputReady,
      first_station_marker: P.stations,
      assets: assets.length,
      assets_from_cache: assets.filter((r) => r.transferSize === 0).length,
      asset_transfer_bytes: assets.reduce((x, r) => x + r.transferSize, 0),
    }
  })
  const ms = await marks(page)
  const at = (name: string) => ms.find((m) => m.name === name && m.detail?.view === 'studio')?.t ?? null
  const lt = await longTasks(page, t.fcp ?? 0, idle.t)
  const heap = cdp ? await gcMetrics(cdp) : null
  return {
    ...t,
    map_create: at('map-create'),
    map_load: at('map-load'),
    map_idle: idle.t,
    result_layer_idle: raster?.t ?? null,
    long_tasks_fcp_to_map_idle: lt,
    heap_after_settle_mb: heap?.js_heap_used_mb ?? null,
  }
}

const STARTUP_KEYS = ['ttfb', 'dom_content_loaded', 'fcp', 'shell_rendered', 'shell_input_ready', 'map_create', 'map_load', 'map_idle', 'result_layer_idle', 'first_station_marker', 'load_event'] as const

function summarise(samples: Awaited<ReturnType<typeof startupSample>>[]) {
  const out: Record<string, unknown> = {}
  for (const k of STARTUP_KEYS) out[k] = stats(samples.map((s) => s[k]))
  out.long_tasks_count = stats(samples.map((s) => s.long_tasks_fcp_to_map_idle.count))
  out.blocking_ms = stats(samples.map((s) => s.long_tasks_fcp_to_map_idle.blocking_ms))
  out.longest_task_ms = stats(samples.map((s) => s.long_tasks_fcp_to_map_idle.max_ms))
  out.heap_after_settle_mb = stats(samples.map((s) => s.heap_after_settle_mb))
  out.asset_transfer_bytes = stats(samples.map((s) => s.asset_transfer_bytes))
  out.assets_from_cache = stats(samples.map((s) => s.assets_from_cache))
  return out
}

test('startup: navigation to first paint, shell interactive and the Studio map, cold and warm', async ({ browser }) => {
  const result: Record<string, unknown> = {
    method:
      'ms from navigation start (performance.timeOrigin) to: TTFB, DOMContentLoaded, first contentful paint, the navigation rail in the DOM (MutationObserver), the first moment after it at which a task posted then ran within 50 ms (input-ready probe), MapLibre map created / load / first idle (bns:map-* marks), the result layer idle (bns:raster-idle) and the first station marker; long tasks (PerformanceObserver) between FCP and map idle, blocking = Σ(duration − 50 ms). Cold: a new browser context per sample (empty HTTP cache). Warm: one context primed once, then a new page per sample (HTTP cache filled, assets immutable). The Studio opens the demonstration experiment. cold_projects: `/` in a new context without an active project leads to Projects (no map); long tasks over the whole load.',
  }
  for (const mode of ['cold', 'warm'] as const) {
    const cond = await conditions()
    const samples: Awaited<ReturnType<typeof startupSample>>[] = []
    let shared: BrowserContext | null = null
    if (mode === 'warm') {
      shared = await browser.newContext()
      await instrument(shared, { experiment: DEMO })
      const p = await shared.newPage()
      await startupSample(p, null)
      await p.close()
    }
    for (let i = 0; i < N; i++) {
      const ctx = shared ?? (await browser.newContext())
      if (!shared) await instrument(ctx, { experiment: DEMO })
      const page = await ctx.newPage()
      const cdp = await cdpFor(page)
      samples.push(await startupSample(page, cdp))
      await page.close()
      if (!shared) await ctx.close()
    }
    await shared?.close()
    result[mode] = { ...cond, n: samples.length, summary: summarise(samples), samples }
  }
  {
    const cond = await conditions()
    const samples: Awaited<ReturnType<typeof projectsSample>>[] = []
    for (let i = 0; i < N; i++) {
      const { ctx, page } = await fresh(browser)
      samples.push(await projectsSample(page, await cdpFor(page)))
      await ctx.close()
    }
    const summary: Record<string, unknown> = {}
    for (const k of ['fcp', 'dom_content_loaded', 'shell_rendered', 'shell_input_ready', 'load_event', 'asset_transfer_bytes', 'heap_after_settle_mb'] as const) summary[k] = stats(samples.map((x) => x[k]))
    summary.long_tasks = stats(samples.map((x) => x.long_tasks.count))
    summary.blocking_ms = stats(samples.map((x) => x.long_tasks.blocking_ms))
    summary.longest_task_ms = stats(samples.map((x) => x.long_tasks.max_ms))
    result.cold_projects = { ...cond, path: '/ → /projects (no active project)', n: samples.length, summary, samples }
  }
  // one more cold start under the CPU profiler (not in the timed samples): where the main thread spends it
  const { ctx, page } = await fresh(browser, { experiment: DEMO })
  result.cpu_profile_cold = await profiled(
    page,
    async () => {
      await page.goto('/studio')
      await waitMark(page, 'map-idle', 0, 60_000, { view: 'studio' })
      await waitMark(page, 'raster-idle', 0, 20_000, { view: 'studio' }).catch(() => null)
    },
    SCRATCH ? resolve(SCRATCH, `startup-${LABEL}.cpuprofile`) : null,
  )
  await ctx.close()
  record('startup', result, machineInfo)
})

// ===================================================================================== 3. map interaction
async function startFrames(page: Page): Promise<number> {
  return page.evaluate(() => {
    const P = (window as unknown as { __perf: Record<string, unknown> }).__perf
    P.frames = []
    P.sampling = true
    const loop = (ts: number) => {
      if (!P.sampling) return
      ;(P.frames as number[]).push(ts)
      requestAnimationFrame(loop)
    }
    requestAnimationFrame(loop)
    return performance.now()
  })
}

async function stopFrames(page: Page): Promise<{ t: number; frames: number[] }> {
  return page.evaluate(() => {
    const P = (window as unknown as { __perf: Record<string, unknown> }).__perf
    P.sampling = false
    return { t: performance.now(), frames: P.frames as number[] }
  })
}

async function gesture(page: Page, cx: number, cy: number): Promise<void> {
  for (const [dx, dy] of [
    [220, 0],
    [0, 160],
    [-220, 0],
    [0, -160],
  ] as const) {
    await page.mouse.move(cx, cy)
    await page.mouse.down()
    for (let i = 1; i <= 30; i++) {
      await page.mouse.move(cx + (dx * i) / 30, cy + (dy * i) / 30)
      await page.waitForTimeout(16)
    }
    await page.mouse.up()
    await page.waitForTimeout(200)
  }
  await page.mouse.move(cx, cy)
  for (const dir of [-1, 1]) {
    for (let i = 0; i < 5; i++) {
      await page.mouse.wheel(0, dir * 200)
      await page.waitForTimeout(120)
    }
    await page.waitForTimeout(300)
  }
  await page.waitForTimeout(600)
}

function frameStats(frames: number[]) {
  const d = frames.slice(1).map((t, i) => t - frames[i]!)
  return {
    frames: frames.length,
    interval_ms: stats(d),
    over_33ms: d.filter((x) => x > 33.4).length,
    over_50ms: d.filter((x) => x > 50).length,
  }
}

test('map interaction: frame times and long tasks while panning and zooming over stations and a result layer', async ({ browser }) => {
  const cond = await conditions()
  const { ctx, page } = await fresh(browser, { experiment: DEMO })
  const runs = await pickRuns(page)
  const run = runs.largest
  await page.goto('/studio')
  await waitMark(page, 'map-idle', 0, 60_000, { view: 'studio' })
  await settle(page, 800)
  const t0 = await pushRoute(page, `/studio?run=${encodeURIComponent(run.run_id)}`)
  await waitMark(page, 'raster-idle', t0, 30_000, { view: 'studio' })
  await expect(page.locator('.stn')).toHaveCount(run.stations, { timeout: 20_000 })
  await settle(page, 1000)
  const box = (await page.locator('.studio-map canvas').boundingBox())!
  const cx = box.x + box.width / 2
  const cy = box.y + box.height / 2
  const reps: unknown[] = []
  const variants: Record<string, unknown> = {}
  for (const view of ['2d', '3d'] as const) {
    if (view === '3d') {
      await page.keyboard.press('p')
      await page.waitForTimeout(1500)
      await settle(page, 800)
    }
    const list: { frames: ReturnType<typeof frameStats>; long_tasks: Awaited<ReturnType<typeof longTasks>>; duration_ms: number }[] = []
    for (let i = 0; i < (view === '2d' ? 5 : 3); i++) {
      const t0 = await startFrames(page)
      await gesture(page, cx, cy)
      const { t, frames } = await stopFrames(page)
      list.push({ frames: frameStats(frames), long_tasks: await longTasks(page, t0, t), duration_ms: Math.round(t - t0) })
    }
    variants[view] = {
      repetitions: list.length,
      frame_interval_median_ms: stats(list.map((x) => x.frames.interval_ms.median)),
      frame_interval_p95_ms: stats(list.map((x) => x.frames.interval_ms.p95)),
      frame_interval_max_ms: stats(list.map((x) => x.frames.interval_ms.max)),
      frames_over_33ms: stats(list.map((x) => x.frames.over_33ms)),
      frames_over_50ms: stats(list.map((x) => x.frames.over_50ms)),
      long_tasks: stats(list.map((x) => x.long_tasks.count)),
      long_task_total_ms: stats(list.map((x) => x.long_tasks.total_ms)),
      long_task_max_ms: stats(list.map((x) => x.long_tasks.max_ms)),
      samples: list,
    }
    reps.push(view)
  }
  // one more 2D gesture under the CPU profiler: where the main thread spends its time while the map moves
  await page.keyboard.press('p')
  await page.waitForTimeout(1500)
  await settle(page, 800)
  const profile = await profiled(page, () => gesture(page, cx, cy), SCRATCH ? resolve(SCRATCH, `interaction-${LABEL}.cpuprofile`) : null)
  await ctx.close()
  record(
    'interaction',
    {
      ...cond,
      method:
        'Studio showing a saved run (its stations, sectors and the first result layer) at 1366×768; one gesture = four mouse drags of 220/160 px in 30 moves 16 ms apart, then 5 wheel steps in and 5 out (120 ms apart); requestAnimationFrame timestamps sampled during the gesture; long tasks from PerformanceObserver. 2D: 5 gestures, 3D (P): 3. A sixth 2D gesture under the CPU profiler (200 µs sampling), self time by script and function.',
      run: run.run_id,
      stations: run.stations,
      grid_shape: run.shape,
      ...variants,
      cpu_profile_2d: profile,
    },
    machineInfo,
  )
})

// ===================================================================================== 4. station drag
test('station drag: pointer move to the approximate preview on the map, and cancelled requests', async ({ browser }) => {
  const cond = await conditions()
  const { ctx, page } = await fresh(browser, { experiment: MIXED })
  const requests = { grid: 0, meta: 0, aborted: 0, finished: 0 }
  page.on('request', (r) => {
    if (r.method() !== 'POST') return
    if (r.url().endsWith('/api/v1/preview/grid')) requests.grid++
    else if (r.url().endsWith('/api/v1/preview')) requests.meta++
  })
  page.on('requestfailed', (r) => r.url().includes('/api/v1/preview') && r.failure()?.errorText.includes('ABORTED') && requests.aborted++)
  page.on('requestfinished', (r) => r.url().includes('/api/v1/preview') && requests.finished++)
  await page.goto('/studio')
  await waitMark(page, 'map-idle', 0, 60_000, { view: 'studio' })
  await expect(page.locator('.stn')).toHaveCount(4, { timeout: 20_000 })
  await settle(page, 1000)
  let since = await now(page)
  await page.getByTestId('preview-toggle').click()
  await waitMark(page, 'raster-idle', since, 30_000, { view: 'studio' })
  await settle(page, 800)
  await page.getByTestId('tool-move').click()
  const marker = page.locator('.stn').first()
  const mb = (await marker.locator('.stn__glyph').boundingBox())!
  let x = mb.x + mb.width / 2
  let y = mb.y + mb.height / 2
  const origin = { x, y }

  // A: move, then hold still until the preview on the map changed (or the move was refused)
  const moves: Record<string, unknown>[] = []
  await page.mouse.move(x, y)
  await page.mouse.down()
  const path = [
    [18, 0],
    [0, 18],
    [-18, 0],
    [0, -18],
    [26, 14],
    [-12, 22],
    [-26, -14],
    [12, -22],
    [30, 0],
    [-30, 0],
    [0, 26],
    [0, -26],
  ]
  for (const [dx, dy] of path) {
    for (let i = 1; i <= 4; i++) {
      await page.mouse.move(x + (dx! * i) / 4, y + (dy! * i) / 4)
      await page.waitForTimeout(16)
    }
    x += dx!
    y += dy!
    const last = (await page.evaluate(() => (window as unknown as { __perf: { lastMove: number } }).__perf.lastMove)) as number
    const outcome = await waitAny(page, [{ name: 'raster-idle', where: { view: 'studio' } }, { name: 'preview-error' }], last, 8000).then(
      (m) => ({ kind: m.name === 'raster-idle' ? 'shown' : `refused:${String(m.detail?.code ?? '')}`, m: m as Mark | null }),
      () => ({ kind: 'timeout', m: null as Mark | null }),
    )
    const ms = await marks(page, last)
    const first = (n: string) => ms.find((m) => m.name === n)?.t ?? null
    const send = first('preview-send')
    const result = first('preview-result')
    const post = ms.find((m) => m.name === 'raster-post' && (result === null || m.t >= result))?.t ?? null
    const image = ms.find((m) => m.name === 'raster-image' && m.detail?.current === true && (post === null || m.t >= post))
    const set = ms.find((m) => m.name === 'raster-set' && (image === undefined || m.t >= image.t))?.t ?? null
    moves.push({
      outcome: outcome.kind,
      total_ms: outcome.m ? Math.round(outcome.m.t - last) : null,
      wait_to_send_ms: send !== null ? Math.round(send - last) : null,
      request_ms: send !== null && result !== null ? Math.round(result - send) : null,
      to_worker_ms: result !== null && post !== null ? Math.round(post - result) : null,
      worker_ms: post !== null && image ? Math.round(image.t - post) : null,
      worker_color_ms: (image?.detail?.colorMs as number | undefined) ?? null,
      worker_encode_ms: (image?.detail?.encodeMs as number | undefined) ?? null,
      to_map_ms: image && set !== null ? Math.round(set - image.t) : null,
      map_upload_ms: set !== null && outcome.kind === 'shown' && outcome.m ? Math.round(outcome.m.t - set) : null,
    })
    await page.waitForTimeout(150)
  }
  const reqA = { ...requests }

  // B: keep moving (a move every 120 ms, longer than the 80 ms pause): each pause sends, the next move aborts it
  for (const k of Object.keys(requests) as (keyof typeof requests)[]) requests[k] = 0
  since = await now(page)
  for (let i = 0; i < 20; i++) {
    const dx = i % 2 ? -14 : 14
    await page.mouse.move(x + dx, y + (i % 4 < 2 ? 6 : -6), { steps: 2 })
    await page.waitForTimeout(120)
  }
  const tB = await now(page)
  await page.waitForTimeout(2500)
  const mB = await marks(page, since)
  const answersB = mB.filter((m) => m.name === 'preview-result').length
  const refusedB = mB.filter((m) => m.name === 'preview-error').length
  const shownB = mB.filter((m) => m.name === 'raster-set').length
  const reqB = { ...requests }

  // B2: the same moves with 250 ms of emulated network latency (CDP), so a request is still in flight when the next
  // pause ends: the scheduler must abort it and drop any late answer
  for (const k of Object.keys(requests) as (keyof typeof requests)[]) requests[k] = 0
  const net = await page.context().newCDPSession(page)
  await net.send('Network.enable')
  await net.send('Network.emulateNetworkConditions', { offline: false, latency: 250, downloadThroughput: -1, uploadThroughput: -1 })
  const sinceB2 = await now(page)
  for (let i = 0; i < 20; i++) {
    const dx = i % 2 ? -14 : 14
    await page.mouse.move(x + dx, y + (i % 4 < 2 ? 6 : -6), { steps: 2 })
    await page.waitForTimeout(120)
  }
  await page.waitForTimeout(3000)
  await net.send('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 })
  const mB2 = await marks(page, sinceB2)
  const reqB2 = {
    ...requests,
    sends: mB2.filter((m) => m.name === 'preview-send').length,
    answers_applied: mB2.filter((m) => m.name === 'preview-result').length,
    refused: mB2.filter((m) => m.name === 'preview-error').length,
    images_set: mB2.filter((m) => m.name === 'raster-set').length,
  }

  // C: continuous movement (16 ms apart) for 2 s: nothing is sent until the pointer pauses
  for (const k of Object.keys(requests) as (keyof typeof requests)[]) requests[k] = 0
  const tC0 = await now(page)
  for (let i = 0; i < 120; i++) {
    await page.mouse.move(x + 12 * Math.sin(i / 6), y + 12 * Math.cos(i / 6))
    await page.waitForTimeout(16)
  }
  const tC1 = await now(page)
  const duringC = { ...requests }
  await page.waitForTimeout(2000)
  const afterC = { ...requests }

  // drop, then the preview of the dropped position (the move goes through the core's placement)
  const tDrop = await now(page)
  await page.mouse.up()
  const dropped = await waitAny(page, [{ name: 'raster-idle', where: { view: 'studio' } }, { name: 'preview-error' }], tDrop, 10_000).then(
    (m) => ({ kind: m.name === 'raster-idle' ? 'shown' : `refused:${String(m.detail?.code ?? '')}`, ms: Math.round(m.t - tDrop) as number | null }),
    () => ({ kind: 'timeout', ms: null as number | null }),
  )
  await page.keyboard.press('Control+z')
  const ltAll = await longTasks(page, 0, await now(page))
  await ctx.close()

  const shown = moves.filter((m) => m.outcome === 'shown')
  const col = (k: string) => stats(shown.map((m) => m[k] as number | null))
  record(
    'drag',
    {
      ...cond,
      method:
        'Studio, mixed-generation acceptance experiment (4 stations, 1.8 GHz, SINR layer), approximate preview on, Move tool. A: 12 moves of 18–30 px (4 pointer moves 16 ms apart each), then holding still until the preview image on the map is idle (bns:raster-idle) or the core refused the position (bns:preview-error); latency = from the last pointer move. Stages: wait to send (80 ms pause + scheduling), request (POST /preview/grid; metadata reused during a drag), to worker, worker (colour + PNG encode), to map, map upload/draw (setRaster → idle). B: 20 moves 120 ms apart (longer than the pause); B2: the same with 250 ms emulated network latency (CDP Network.emulateNetworkConditions), so requests are in flight when the next one is sent. C: 120 moves 16 ms apart (2 s).',
      origin_px: origin,
      moves_a: moves,
      summary_a: {
        shown: shown.length,
        refused: moves.filter((m) => String(m.outcome).startsWith('refused')).length,
        timeout: moves.filter((m) => m.outcome === 'timeout').length,
        total_ms: col('total_ms'),
        wait_to_send_ms: col('wait_to_send_ms'),
        request_ms: col('request_ms'),
        to_worker_ms: col('to_worker_ms'),
        worker_ms: col('worker_ms'),
        worker_color_ms: col('worker_color_ms'),
        worker_encode_ms: col('worker_encode_ms'),
        to_map_ms: col('to_map_ms'),
        map_upload_ms: col('map_upload_ms'),
      },
      requests_a: reqA,
      b_moves_120ms: { duration_ms: Math.round(tB - since), requests: reqB, answers_applied: answersB, refused: refusedB, images_set: shownB },
      b2_moves_120ms_latency_250ms: reqB2,
      c_moves_16ms: { duration_ms: Math.round(tC1 - tC0), requests_while_moving: duringC, requests_after_pause: afterC },
      drop: dropped,
      long_tasks_whole_test: ltAll,
    },
    machineInfo,
  )
})

// ===================================================================================== 5 and 6. result rendering, large grid
async function openRun(page: Page, run: string, cdp: CDPSession) {
  const before = await gcMetrics(cdp)
  const t0 = await pushRoute(page, `/studio?run=${encodeURIComponent(run)}`)
  const idle = await waitMark(page, 'raster-idle', t0, 30_000, { view: 'studio' })
  const ms = await marks(page, t0)
  const after = await gcMetrics(cdp)
  const first = (n: string, from = t0) => ms.find((m) => m.name === n && m.t >= from) ?? null
  const start = first('grid-start')
  const loaded = first('grid-loaded')
  const decoded = first('grid-decoded')
  const post = first('raster-post', decoded?.t ?? t0)
  const image = ms.find((m) => m.name === 'raster-image' && m.detail?.current === true && m.t >= (post?.t ?? t0)) ?? null
  const set = ms.find((m) => m.name === 'raster-set' && m.t >= (image?.t ?? t0)) ?? null
  const res = await page.evaluate(
    ([from, id]) =>
      (performance.getEntriesByType('resource') as PerformanceResourceTiming[])
        .filter((r) => r.startTime >= from && r.name.includes(encodeURIComponent(id)))
        .map((r) => ({ path: new URL(r.name).pathname.split('/').slice(-3).join('/') + new URL(r.name).search, start: Math.round(r.startTime - from), duration: Math.round(r.duration), transfer: r.transferSize, decoded: r.decodedBodySize })),
    [t0, run] as const,
  )
  const lt = await longTasks(page, t0, idle.t)
  const d = (a: Mark | null, b: Mark | null) => (a && b ? Math.round((b.t - a.t) * 10) / 10 : null)
  return {
    total_ms: Math.round(idle.t - t0),
    before_request_ms: start ? Math.round(start.t - t0) : null,
    request_ms: d(start, loaded),
    decode_ms: d(loaded, decoded),
    to_worker_ms: d(decoded, post),
    worker_ms: d(post, image),
    worker_color_ms: (image?.detail?.colorMs as number | undefined) ?? null,
    worker_encode_ms: (image?.detail?.encodeMs as number | undefined) ?? null,
    to_map_ms: d(image, set),
    map_upload_ms: set ? Math.round((idle.t - set.t) * 10) / 10 : null,
    grid_bytes: (loaded?.detail?.bytes as number | undefined) ?? null,
    shape: (loaded?.detail?.shape as number[] | undefined) ?? null,
    requests: res,
    long_tasks: lt,
    heap_before_mb: before.js_heap_used_mb,
    heap_after_mb: after.js_heap_used_mb,
  }
}

const RESULT_KEYS = ['total_ms', 'before_request_ms', 'request_ms', 'decode_ms', 'to_worker_ms', 'worker_ms', 'worker_color_ms', 'worker_encode_ms', 'to_map_ms', 'map_upload_ms', 'heap_before_mb', 'heap_after_mb'] as const

test('result rendering: a saved multi-site run opened in the Studio, first grid layer by stage; the largest grid', async ({ browser }) => {
  const cond = await conditions()
  const probe = await fresh(browser)
  const runs = await pickRuns(probe.page)
  await probe.ctx.close()
  const out: Record<string, unknown> = {}
  for (const [name, run] of [
    ['largest', runs.largest],
    ['smaller', runs.small],
  ] as const) {
    if (!run) continue
    const samples: Awaited<ReturnType<typeof openRun>>[] = []
    const switches: number[] = []
    for (let i = 0; i < N; i++) {
      // a fresh page each time: the run, its grid and the colouring are not in any cache
      const { ctx, page } = await fresh(browser, { experiment: DEMO })
      const cdp = await cdpFor(page)
      await page.goto('/projects')
      await settle(page, 800)
      await pushRoute(page, '/studio')
      await waitMark(page, 'map-idle', 0, 60_000, { view: 'studio' })
      await settle(page, 1000)
      samples.push(await openRun(page, run.run_id, cdp))
      await settle(page, 600)
      // switching to another layer of the same run (rx power): request, colour, upload again
      const t0 = await setStore(page, 'studio', 'layer', 'rx_power_dbm')
      const idle = await waitMark(page, 'raster-idle', t0, 20_000, { view: 'studio' }).catch(() => null)
      if (idle) switches.push(Math.round(idle.t - t0))
      await ctx.close()
    }
    const summary: Record<string, unknown> = {}
    for (const k of RESULT_KEYS) summary[k] = stats(samples.map((s) => s[k] as number | null))
    // superseded grid requests: four layers not loaded yet, chosen 40 ms apart with 250 ms emulated latency; only
    // the last one is needed
    const { ctx, page } = await fresh(browser, { experiment: DEMO })
    await page.goto('/studio')
    await waitMark(page, 'map-idle', 0, 60_000, { view: 'studio' })
    await settle(page, 800)
    await openRun(page, run.run_id, await cdpFor(page))
    await settle(page, 600)
    const grid = { started: 0, aborted: 0, finished: 0 }
    page.on('request', (r) => r.url().includes('/grids/') && grid.started++)
    page.on('requestfailed', (r) => r.url().includes('/grids/') && r.failure()?.errorText.includes('ABORTED') && grid.aborted++)
    page.on('requestfinished', (r) => r.url().includes('/grids/') && grid.finished++)
    const net = await page.context().newCDPSession(page)
    await net.send('Network.enable')
    await net.send('Network.emulateNetworkConditions', { offline: false, latency: 250, downloadThroughput: -1, uploadThroughput: -1 })
    const tSwitch = await now(page)
    for (const layer of ['rx_power_dbm', 'path_gain_db', 'rate_bps', 'interference_dbm']) {
      await setStore(page, 'studio', 'layer', layer)
      await page.waitForTimeout(40)
    }
    const shownLast = await waitMark(page, 'raster-idle', tSwitch, 20_000, { view: 'studio' }).catch(() => null)
    await page.waitForTimeout(1500)
    const finalLayer = await getStore(page, 'studio', 'layer')
    const gridMarks = (await marks(page, tSwitch)).filter((m) => m.name === 'grid-loaded').map((m) => String(m.detail?.base ?? '').split('/').at(-1))
    await ctx.close()
    const superseded = { ...grid, grids_loaded: gridMarks, shown_ms: shownLast ? Math.round(shownLast.t - tSwitch) : null, final_layer: finalLayer }
    out[name] = { run: run.run_id, shape: run.shape, grid_bytes: run.bytes, stations: run.stations, n: samples.length, summary, layer_switch_total_ms: stats(switches), superseded_layers_latency_250ms: superseded, samples }
  }
  record(
    'result',
    {
      ...cond,
      method:
        'A fresh page per sample (empty query cache): Projects, then the Studio (map idle, 1 s quiet), then the run is opened through the router (/studio?run=…) and timed to the first idle map frame after its image was set (bns:raster-idle). Stages from the studio marks: before request (route, run detail, Vue), request (grid metadata + float32 cells, in parallel), decode (Float32Array view), to worker, worker (colour + PNG encode, timed inside the worker), to map, map upload/draw. Heap = JS heap after a forced GC, before and after. Then a layer switch (rx power) of the same run.',
      runs_compared: runs.all,
      ...out,
    },
    machineInfo,
  )
  if (runs.largest) {
    const l = out.largest as { summary: Record<string, unknown>; run: string; shape: number[]; grid_bytes: number }
    record(
      'large_grid',
      {
        ...cond,
        method: 'the largest grid among the saved valid multi-site runs on this PC (cells of the first layer), from the result series above',
        run: l.run,
        shape: l.shape,
        grid_bytes: l.grid_bytes,
        render_total_ms: l.summary.total_ms,
        worker_ms: l.summary.worker_ms,
        map_upload_ms: l.summary.map_upload_ms,
        heap_before_mb: l.summary.heap_before_mb,
        heap_after_mb: l.summary.heap_after_mb,
      },
      machineInfo,
    )
  }
})

// ===================================================================================== 7. memory and disposal
test('memory: JS heap, maps, charts and workers over 10 rounds through the seven screens', async ({ browser }) => {
  test.setTimeout(30 * 60_000)
  const cond = await conditions()
  const { ctx, page } = await fresh(browser, { experiment: DEMO })
  const cdp = await cdpFor(page)
  await page.goto('/studio')
  await waitMark(page, 'map-idle', 0, 60_000, { view: 'studio' })
  await settle(page, 1000)
  const start = { ...(await gcMetrics(cdp)), ...(await liveObjects(page)) }
  const rounds: Record<string, unknown>[] = []
  const snapshots = process.env.BNS_PERF_HEAPSNAP === '1'
  let snap3: Awaited<ReturnType<typeof heapSummary>> | null = null
  let growth: ReturnType<typeof heapGrowth> | null = null
  for (let round = 1; round <= 10; round++) {
    for (const s of SCREENS) {
      const t0 = await now(page)
      await page.locator(`nav.rail a.rail__item[href="${s.path}"]`).click()
      if (s.map) await waitMark(page, 'map-idle', t0, 30_000).catch(() => null)
      await settle(page, 600, 20_000)
    }
    // back on the Studio at the end of each round
    const t0 = await now(page)
    await page.locator('nav.rail a.rail__item[href="/studio"]').click()
    await waitMark(page, 'map-idle', t0, 15_000).catch(() => null)
    await settle(page, 600)
    rounds.push({ round, ...(await gcMetrics(cdp)), ...(await liveObjects(page)) })
    // heap snapshots after rounds 3 and 10 (opt-in, slow): what the heap gained between them
    if (snapshots && round === 3) snap3 = await heapSummary(cdp)
    if (snapshots && round === 10 && snap3) growth = heapGrowth(snap3, await heapSummary(cdp))
  }
  await ctx.close()
  const series = (k: string) => rounds.map((r) => r[k] as number)
  record(
    'memory',
    {
      ...cond,
      method:
        'one page; Studio first, then 10 rounds of clicking the seven screens in the navigation rail (map screens: until the map is idle; then 600 ms without requests), ending each round on the Studio. After each round: two forced GCs (CDP HeapProfiler.collectGarbage), JS heap and DOM counters (CDP Performance.getMetrics), and the WebGL canvases, chart containers and workers still alive (weak references) and how many of them are in the document. KeepAlive keeps up to 3 screens.',
      start,
      rounds,
      heap_growth_round3_to_10: growth,
      slope_per_round: {
        js_heap_used_mb: slope(series('js_heap_used_mb')),
        dom_nodes: slope(series('dom_nodes')),
        js_event_listeners: slope(series('js_event_listeners')),
        webgl_alive: slope(series('webgl_alive')),
        charts_alive: slope(series('charts_alive')),
        workers_alive: slope(series('workers_alive')),
      },
    },
    machineInfo,
  )
})

// keep the scratch folder usable for CPU profiles
if (SCRATCH) mkdirSync(SCRATCH, { recursive: true })
