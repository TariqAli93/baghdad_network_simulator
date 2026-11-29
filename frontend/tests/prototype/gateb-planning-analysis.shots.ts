import { existsSync, mkdirSync, readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/**
 * Phase 7 gate B: the screenshots of Network Planning and Analysis in Atlas (docs/web-studio/phase7-gateb-planning-
 * analysis.md), every state in Arabic light, Arabic dark and English light, at 1920 × 1080 and 1366 × 768, device
 * scale factor 1, into docs/web-studio/phase7/gateb-planning-analysis/ (git-ignored; BNS_SHOTS overrides the folder).
 *
 * Real data only, on this engineer's own studio (never the owner's on 8600): a server with a temporary database that
 * imports the real runs read-only. Nothing is written: re-evaluation and the genetic algorithm read the path-gain
 * cache, the MATLAB comparison is made without recording. Loading and failure states hold or refuse the real request
 * (a slow or unreachable local server); nothing is invented.
 *
 *   BNS_STUDIO_URL=http://127.0.0.1:8731 pnpm exec playwright test -c tests/prototype/playwright.proto.config.ts gateb-planning-analysis
 */
test.setTimeout(20 * 60_000)

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..')
const DIR = process.env.BNS_SHOTS ? resolve(process.env.BNS_SHOTS) : join(REPO, 'docs', 'web-studio', 'phase7', 'gateb-planning-analysis')
mkdirSync(DIR, { recursive: true })
const CASE = join(REPO, 'validation', 'matlab', 'uma-tahrir_bab_al_sharqi_v2-osm')

type Variant = { lang: 'ar' | 'en'; theme: 'light' | 'dark'; w: number; h: number }
const VARIANTS: Variant[] = [
  { lang: 'ar', theme: 'light', w: 1920, h: 1080 },
  { lang: 'ar', theme: 'dark', w: 1920, h: 1080 },
  { lang: 'en', theme: 'light', w: 1920, h: 1080 },
  { lang: 'ar', theme: 'light', w: 1366, h: 768 },
  { lang: 'ar', theme: 'dark', w: 1366, h: 768 },
  { lang: 'en', theme: 'light', w: 1366, h: 768 },
]
const only = (process.env.BNS_SHOT_ONLY ?? '').split(',').filter(Boolean)

interface Ctx {
  page: Page
  v: Variant
  data: Data
}
interface Data {
  twoRuns: [string, string] | null
  same: [string, string] | null
  differ: [string, string] | null
}

async function prepare(request: APIRequestContext): Promise<Data> {
  const runs = ((await (await request.get('/api/v1/runs')).json()) as { run_id: string; kind: string; invalid: boolean; carriers: { id: string }[]; created_utc: string }[])
    .filter((r) => r.kind === 'multi_site' && !r.invalid)
    .sort((a, b) => b.created_utc.localeCompare(a.created_utc))
  let same: [string, string] | null = null
  let differ: [string, string] | null = null
  for (let i = 0; i < runs.length && (!same || !differ); i++) {
    for (let j = i + 1; j < runs.length && (!same || !differ); j++) {
      const common = runs[i]!.carriers.map((c) => c.id).find((c) => runs[j]!.carriers.some((x) => x.id === c))
      if (!common) continue
      const r = await request.get('/api/v1/analysis/difference/meta', { params: { a: runs[i]!.run_id, b: runs[j]!.run_id, carrier_a: common, carrier_b: common, layer: 'sinr_db' } })
      if (r.status() === 200 && !same) same = [runs[i]!.run_id, runs[j]!.run_id]
      if (r.status() === 409 && !differ) differ = [runs[i]!.run_id, runs[j]!.run_id]
    }
  }
  return { twoRuns: runs.length >= 2 ? [runs[0]!.run_id, runs[1]!.run_id] : null, same, differ }
}

async function open(page: Page, v: Variant, path: string, extra: Record<string, unknown> = {}): Promise<void> {
  await page.setViewportSize({ width: v.w, height: v.h })
  await page.addInitScript(([l, t, x]) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: l, theme: t, ...(x as object) })), [v.lang, v.theme, extra] as const)
  await page.goto(path)
  await expect(page.locator('main')).toBeVisible()
}

async function settle(page: Page, ms = 1200): Promise<void> {
  await page.waitForLoadState('networkidle')
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(ms)
}

async function planning(page: Page, v: Variant): Promise<void> {
  await open(page, v, '/planning')
  await expect(page.getByTestId('plan-rule')).toBeAttached({ timeout: 30_000 })
  await settle(page)
}
async function tool(page: Page, tab: string): Promise<void> {
  await page.getByTestId('plan-tabs').locator(`[data-value="${tab}"]`).click()
}
/** the legend's planning-grid choice: none, covered, uncovered, SINR, serving site (in that order) */
async function layer(page: Page, index: number): Promise<void> {
  await page.locator('.pl__legend button.tsel').nth(1).click()
  await page.locator('.v-overlay__content .v-list-item').nth(index).click()
  await settle(page, 1500)
}
async function scrollTo(page: Page, selector: string): Promise<void> {
  await page.locator(selector).first().scrollIntoViewIfNeeded()
  await page.locator(selector).first().evaluate((el) => el.scrollIntoView({ block: 'start' }))
  await page.waitForTimeout(400)
}

/** a state prepares the page; false: the data for it does not exist on this computer (no shot) */
const STATES: Record<string, (c: Ctx) => Promise<void | false>> = {
  // ------------------------------------------------------------------ Network Planning
  'planning-overview': async ({ page, v }) => planning(page, v),
  'planning-uncovered': async ({ page, v }) => {
    await planning(page, v)
    await layer(page, 2)
    await expect(page.getByTestId('uncovered-legend')).toBeVisible()
  },
  'planning-sinr-cell-profile': async ({ page, v }) => {
    await planning(page, v)
    await layer(page, 3)
    await page.getByTestId('plan-step').first().click()
    await page.waitForTimeout(900)
    const canvas = page.locator('.studio-map canvas').first()
    const b = (await canvas.boundingBox())!
    await canvas.click({ position: { x: b.width / 2 + (v.lang === 'ar' ? -90 : 90), y: b.height / 2 - 110 } })
    await tool(page, 'profile')
    await expect(page.getByTestId('los-profile')).not.toHaveAttribute('data-verdict', 'none', { timeout: 30_000 })
    await settle(page)
  },
  'planning-serving-history': async ({ page, v }) => {
    await planning(page, v)
    await layer(page, 4)
    await tool(page, 'history')
    await expect(page.getByTestId('plan-history-download')).toBeVisible()
    await settle(page, 600)
  },
  'planning-frequency': async ({ page, v }) => {
    await planning(page, v)
    await tool(page, 'frequency')
    await expect(page.getByTestId('sites-vs-frequency').locator('svg').first()).toBeVisible()
    await settle(page, 600)
  },
  'planning-reevaluate': async ({ page, v }) => {
    await planning(page, v)
    await tool(page, 'reevaluate')
    await expect(page.getByTestId('reeval-reproduction')).toBeVisible({ timeout: 30_000 })
    await page.getByTestId('reeval-run').click()
    await expect(page.getByTestId('reeval-result')).toBeVisible({ timeout: 30_000 })
    await page.getByTestId('reeval-on-map').check()
    await settle(page, 1500)
  },
  'planning-genetic': async ({ page, v }) => {
    await planning(page, v)
    await tool(page, 'genetic')
    await page.getByTestId('ga-run').click()
    await expect(page.getByTestId('ga-result')).toBeVisible({ timeout: 90_000 })
    await settle(page, 600)
  },
  'planning-folded': async ({ page, v }) => {
    await planning(page, v)
    await page.getByTestId('plan-sheet-collapse').click()
    await page.getByTestId('plan-tools-collapse').click()
    await page.getByTestId('plan-legend-collapse').click()
    await settle(page, 800)
  },
  'planning-empty': async ({ page, v }) => {
    await open(page, v, '/planning', { activeProject: 'tahrir_bab_al_sharqi_v2' })
    await expect(page.getByTestId('plan-empty')).toBeVisible({ timeout: 30_000 })
    await settle(page)
  },
  'planning-loading': async ({ page, v }) => {
    await page.route('**/api/v1/planning/plans', () => new Promise(() => undefined))      // a slow local server: never answers here
    await open(page, v, '/planning')
    await page.waitForTimeout(2500)
  },
  'planning-error': async ({ page, v }) => {
    await page.route('**/api/v1/planning/plans', (r) => r.abort('connectionrefused'))        // the local server does not answer
    await open(page, v, '/planning')
    await expect(page.getByTestId('plan-sheet').locator('[data-state="error"]')).toBeVisible({ timeout: 30_000 })
    await page.waitForTimeout(800)
  },

  // ------------------------------------------------------------------ Analysis › Comparison
  'analysis-single': async ({ page, v }) => {
    await open(page, v, '/analysis/comparison')
    await expect(page.getByTestId('an-key-figures')).toBeVisible({ timeout: 30_000 })
    await settle(page)
  },
  'analysis-single-charts': async ({ page, v }) => {
    await open(page, v, '/analysis/comparison')
    await expect(page.getByTestId('an-key-figures')).toBeVisible({ timeout: 30_000 })
    await settle(page)
    await scrollTo(page, '#an-cdf')
  },
  'analysis-single-network': async ({ page, v }) => {
    await open(page, v, '/analysis/comparison')
    await expect(page.getByTestId('an-key-figures')).toBeVisible({ timeout: 30_000 })
    await settle(page)
    await scrollTo(page, '#an-per-carrier')
  },
  'analysis-runs-none': async ({ page, v }) => {
    await open(page, v, '/analysis/comparison?mode=runs')
    await expect(page.getByTestId('runs-need-two')).toBeVisible({ timeout: 30_000 })
    await settle(page, 600)
  },
  'analysis-runs': async ({ page, v, data }) => {
    if (!data.twoRuns) return false
    await open(page, v, `/analysis/comparison?runs=${data.twoRuns!.map(encodeURIComponent).join(',')}`)
    await expect(page.getByTestId('runs-comparable')).toBeVisible({ timeout: 30_000 })
    await settle(page)
  },
  'analysis-ab': async ({ page, v, data }) => {
    if (!data.same) return false
    await open(page, v, `/analysis/comparison?mode=ab&a=${encodeURIComponent(data.same![0])}&b=${encodeURIComponent(data.same![1])}`)
    await expect(page.getByTestId('ab-grid-state')).toHaveAttribute('data-compatible', 'true', { timeout: 30_000 })
    await settle(page, 2000)
    const map = page.getByTestId('ab-map-a').locator('.studio-map canvas')
    const b = (await map.boundingBox())!
    await map.click({ position: { x: b.width / 2, y: b.height / 2 + 30 } })
    await settle(page, 600)
  },
  'analysis-ab-refused': async ({ page, v, data }) => {
    if (!data.differ) return false
    await open(page, v, `/analysis/comparison?mode=ab&a=${encodeURIComponent(data.differ![0])}&b=${encodeURIComponent(data.differ![1])}`)
    await expect(page.getByTestId('ab-diff-refused')).toBeVisible({ timeout: 30_000 })
    await settle(page, 2000)
  },
  'analysis-recorded': async ({ page, v }) => {
    await open(page, v, '/analysis/comparison?mode=recorded')
    await expect(page.getByTestId('recorded-limitations').locator('li').first()).toBeVisible({ timeout: 30_000 })
    await settle(page)
  },
  'analysis-recorded-heights': async ({ page, v }) => {
    await open(page, v, '/analysis/comparison?mode=recorded')
    await expect(page.getByTestId('recorded-limitations').locator('li').first()).toBeVisible({ timeout: 30_000 })
    await settle(page)
    await scrollTo(page, '#ra-sens')
  },
  'analysis-loading': async ({ page, v }) => {
    await page.route('**/api/v1/runs', () => new Promise(() => undefined))
    await open(page, v, '/analysis/comparison')
    await page.waitForTimeout(2500)
  },
  'analysis-error': async ({ page, v }) => {
    await page.route('**/api/v1/runs', (r) => r.abort('connectionrefused'))
    await open(page, v, '/analysis/comparison')
    await expect(page.locator('[data-state="error"]').first()).toBeVisible({ timeout: 30_000 })
    await page.waitForTimeout(800)
  },

  // ------------------------------------------------------------------ Analysis › Scientific validation
  'validation-overview': async ({ page, v }) => {
    await open(page, v, '/analysis/validation')
    await expect(page.getByTestId('validation-categories')).toBeVisible({ timeout: 30_000 })
    await settle(page)
  },
  'validation-tr': async ({ page, v }) => {
    await open(page, v, '/analysis/validation')
    await expect(page.getByTestId('validation-categories')).toBeVisible({ timeout: 30_000 })
    await settle(page)
    await scrollTo(page, '[data-testid="tr-pathloss"]')
  },
  'validation-records': async ({ page, v }) => {
    await open(page, v, '/analysis/validation')
    await expect(page.getByTestId('engine-experiments')).toBeVisible({ timeout: 30_000 })
    await settle(page)
    await scrollTo(page, '#val-engine')
  },
  'validation-scopes': async ({ page, v }) => {
    await open(page, v, '/analysis/validation')
    await expect(page.getByTestId('validation-scopes').locator('tbody tr').first()).toBeVisible({ timeout: 30_000 })
    await settle(page)
    await scrollTo(page, '#val-scopes')
  },
  'validation-matlab': async ({ page, v }) => {
    if (!existsSync(join(CASE, 'receivers.csv'))) return false
    await open(page, v, '/analysis/validation')
    await expect(page.getByTestId('matlab-cases')).toBeVisible({ timeout: 30_000 })
    // results as run_case.m writes them: the Sionna values of the case + 0.5 dB (compared, never recorded)
    const rx = readFileSync(join(CASE, 'receivers.csv'), 'utf-8').split(/\r?\n/).slice(2).filter(Boolean).map((l) => l.split(','))
    const spec = JSON.parse(readFileSync(join(CASE, 'case.json'), 'utf-8')) as { frequencies_hz: number[] }
    const lines = ['id,frequency_hz,matlab_pathloss_db,matlab_rays']
    spec.frequencies_hz.forEach((f, k) => rx.forEach((r) => lines.push(`${r[0]},${f},${(Number(r[6 + k]) + 0.5).toFixed(2)},4`)))
    await page.getByTestId('matlab-file').setInputFiles({ name: 'matlab_results.csv', mimeType: 'text/csv', buffer: Buffer.from(lines.join('\n') + '\n') })
    await expect(page.getByTestId('matlab-record')).not.toBeChecked()
    await page.getByTestId('matlab-compare').click()
    await expect(page.getByTestId('matlab-b1')).toBeVisible({ timeout: 30_000 })
    await settle(page, 600)
    await scrollTo(page, '[data-testid="matlab-comparison"]')
  },
}

const shots: string[] = []
for (const v of VARIANTS) {
  test(`planning and analysis shots ${v.lang}-${v.theme}-${v.w}`, async ({ browser, request }) => {
    const data = await prepare(request)
    for (const [name, run] of Object.entries(STATES)) {
      if (only.length && !only.some((o) => name.startsWith(o))) continue
      const context = await browser.newContext({ viewport: { width: v.w, height: v.h }, deviceScaleFactor: 1 })
      const page = await context.newPage()
      try {
        if ((await run({ page, v, data })) === false) continue
        const path = join(DIR, `${v.lang}-${v.theme}-${v.w}-${name}.png`)
        await page.screenshot({ path, animations: 'disabled' })
        shots.push(path)
      } finally {
        await context.close()
      }
    }
  })
}
