import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { expect, test, type Page } from '@playwright/test'

/**
 * Phase 7 gate B: the screenshots of the 6G Roadmap and Reports & Export in Atlas
 * (docs/web-studio/phase7-gateb-roadmap-reports.md), every state in Arabic light, Arabic dark and English, at
 * 1920 × 1080 (and the main states at 1366 × 768), device scale factor 1, into
 * docs/web-studio/phase7/gateb-roadmap-reports/ (git-ignored; BNS_SHOTS overrides the folder).
 *
 * Real data only, three servers of this engineer's own (never the owner's studio on 8600):
 *   BNS_SHOT_MAIN   a studio importing the real runs read-only (temporary database)
 *   BNS_SHOT_ROOT4  backend/tools/serve_phase4_root.py (writes: notes, exports) with BNS_SHOT_ROOT4_DIR its repo root
 *   BNS_SHOT_EMPTY  backend/tools/serve_temp_root.py (configured, no run)
 * Loading and failure states hold or refuse the real request (a slow or unreachable local server); nothing is invented.
 *
 *   BNS_SHOT_MAIN=http://127.0.0.1:8741 BNS_SHOT_ROOT4=http://127.0.0.1:8742 BNS_SHOT_ROOT4_DIR=<root>/repo \
 *   BNS_SHOT_EMPTY=http://127.0.0.1:8743 pnpm exec playwright test -c tests/prototype/playwright.proto.config.ts gateb-roadmap-reports
 */
const MAIN = process.env.BNS_SHOT_MAIN ?? ''
const ROOT4 = process.env.BNS_SHOT_ROOT4 ?? ''
const ROOT4_DIR = process.env.BNS_SHOT_ROOT4_DIR ?? ''
const EMPTY = process.env.BNS_SHOT_EMPTY ?? ''
test.skip(!MAIN || !ROOT4 || !ROOT4_DIR || !EMPTY, 'needs BNS_SHOT_MAIN, BNS_SHOT_ROOT4, BNS_SHOT_ROOT4_DIR and BNS_SHOT_EMPTY')
test.setTimeout(5 * 60_000)

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..')
const DIR = process.env.BNS_SHOTS ? resolve(process.env.BNS_SHOTS) : join(REPO, 'docs', 'web-studio', 'phase7', 'gateb-roadmap-reports')
mkdirSync(DIR, { recursive: true })

type Variant = { lang: 'ar' | 'en'; theme: 'light' | 'dark'; w: number; h: number }
const THREE: Variant[] = [
  { lang: 'ar', theme: 'light', w: 1920, h: 1080 },
  { lang: 'ar', theme: 'dark', w: 1920, h: 1080 },
  { lang: 'en', theme: 'light', w: 1920, h: 1080 },
]
const SMALL: Variant[] = [
  { lang: 'ar', theme: 'light', w: 1366, h: 768 },
  { lang: 'en', theme: 'dark', w: 1366, h: 768 },
]
const name = (v: Variant, state: string) => `${v.lang}-${v.theme}${v.w === 1366 ? '-1366' : ''}-${state}.png`

async function prepare(page: Page, v: Variant): Promise<string[]> {
  const problems: string[] = []
  page.on('pageerror', (e) => problems.push(String(e)))
  page.on('response', (r) => r.status() >= 500 && problems.push(`${r.status()} ${r.url()}`))
  await page.setViewportSize({ width: v.w, height: v.h })
  await page.addInitScript(([l, t]) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: l, theme: t })), [v.lang, v.theme] as const)
  return problems
}

/** fonts loaded, two frames drawn, one capture discarded (a cold browser can paint half a sheet) */
async function settle(page: Page, ms = 600): Promise<void> {
  await page.evaluate(() => document.fonts.ready)
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  await page.waitForTimeout(ms)
  await page.screenshot()
}

async function snap(page: Page, v: Variant, state: string): Promise<void> {
  await settle(page)
  await page.screenshot({ path: join(DIR, name(v, state)), animations: 'disabled' })
}

/** the Folio page body (it scrolls) */
async function scrollPage(page: Page, y: number): Promise<void> {
  await page.evaluate((top) => {
    const body = Array.from(document.querySelectorAll('[data-pane="page"] *')).find((e) => getComputedStyle(e).overflowY === 'auto')
    if (body) body.scrollTop = top
  }, y)
}

async function reportReady(page: Page): Promise<void> {
  await expect(page.getByTestId('report-preview')).toHaveAttribute('data-state', 'ready', { timeout: 60_000 })
}

async function view(page: Page, which: 'preview' | 'export' | 'parameters'): Promise<void> {
  await page.getByTestId('reports-view').locator(`[data-value="${which}"]`).click()
}

/** choose a run in the toolbar by text of its menu item (the list scrolls: click it in place) */
async function chooseRun(page: Page, text: string, label: RegExp): Promise<void> {
  await page.getByRole('button', { name: label }).first().click()
  await page.locator('.v-list-item', { hasText: text }).first().evaluate((el) => (el as HTMLElement).click())
}

// ------------------------------------------------------------------ 6G Roadmap
test.describe('6G Roadmap', () => {
  for (const v of [...THREE, ...SMALL]) {
    test(`overview ${name(v, 'roadmap-overview')}`, async ({ page }) => {
      const problems = await prepare(page, v)
      await page.goto(`${MAIN}/roadmap`)
      await expect(page.locator('[data-testid="roadmap-result"][data-metric="site_density"] table')).toBeVisible({ timeout: 30_000 })
      await expect(page.getByTestId('site-reuse').locator('[data-testid^="reuse-c6g"]').first()).toBeVisible({ timeout: 30_000 })
      await snap(page, v, 'roadmap-overview')
      expect(problems).toEqual([])
    })
  }

  for (const v of THREE) {
    for (const [stage, metric, y] of [['spectrum', 'band_comparison', 520], ['trials', 'validation', 260], ['commercial', 'capacity_tradeoff', 400]] as const) {
      test(`${stage} ${name(v, `roadmap-${stage}`)}`, async ({ page }) => {
        const problems = await prepare(page, v)
        await page.goto(`${MAIN}/roadmap`)
        await page.locator(`[data-testid="roadmap-stages"] [data-stage="${stage}"]`).click()
        await expect(page.locator(`[data-testid="roadmap-result"][data-metric="${metric}"]`)).toBeVisible({ timeout: 30_000 })
        await page.waitForLoadState('networkidle')
        await scrollPage(page, y)
        await snap(page, v, `roadmap-${stage}`)
        expect(problems).toEqual([])
      })
    }

    test(`notes editing ${name(v, 'roadmap-notes-editing')}`, async ({ page }) => {
      await prepare(page, v)
      await page.goto(`${MAIN}/roadmap`)
      await page.getByTestId('notes-edit').click()
      await expect(page.getByTestId('notes-text')).toBeFocused()
      await snap(page, v, 'roadmap-notes-editing') // nothing typed, nothing saved
    })

    test(`note shown and conflict ${name(v, 'roadmap-notes-conflict')}`, async ({ page, request }) => {
      await prepare(page, v)
      await page.goto(`${ROOT4}/roadmap`)
      await page.locator('[data-testid="roadmap-stages"] [data-stage="trials"]').click()
      // a note of this stage, saved through the studio's own API on the temporary root
      const csrf = ((await (await request.get(`${ROOT4}/api/v1/session`)).json()) as { csrf_token: string }).csrf_token
      const tokenOf = async () => ((await (await request.get(`${ROOT4}/api/v1/roadmap`)).json()) as { student_notes: Record<string, { token?: string }> }).student_notes.trials?.token ?? null
      const note = v.lang === 'ar' ? 'تجربة قصيرة على 8 GHz من سطح موقع S1 قبل أي قرار بشأن الطيف.' : 'A short 8 GHz link from the S1 rooftop before any spectrum decision.'
      await request.put(`${ROOT4}/api/v1/roadmap/notes/trials`, { headers: { 'X-CSRF-Token': csrf }, data: { text: note, base_token: await tokenOf() } })
      await page.reload()
      await page.locator('[data-testid="roadmap-stages"] [data-stage="trials"]').click()
      await expect(page.getByTestId('notes-shown')).toHaveText(note)
      await snap(page, v, 'roadmap-notes-shown')
      // the editor opens on that version; another tab saves meanwhile; this save is refused and shows theirs
      await page.getByTestId('notes-edit').click()
      const theirs = v.lang === 'ar' ? 'نص حُفظ من نافذة أخرى في الأثناء.' : 'Text saved from another window meanwhile.'
      await request.put(`${ROOT4}/api/v1/roadmap/notes/trials`, { headers: { 'X-CSRF-Token': csrf }, data: { text: theirs, base_token: await tokenOf() } })
      await page.getByTestId('notes-text').fill(v.lang === 'ar' ? 'نصي فوق نسخة أقدم' : 'Mine, over an older version')
      await page.getByTestId('notes-save').click()
      await expect(page.getByTestId('notes-conflict')).toContainText(theirs)
      await snap(page, v, 'roadmap-notes-conflict')
    })

    test(`notes save fails, notes file unreadable ${name(v, 'roadmap-notes-unreadable')}`, async ({ page }) => {
      await prepare(page, v)
      await page.goto(`${ROOT4}/roadmap`)
      // the local server does not answer the save (the request is refused before it leaves the browser)
      await page.route('**/api/v1/roadmap/notes/**', (r) => r.abort('connectionrefused'))
      await page.getByTestId('notes-edit').click()
      await page.getByTestId('notes-text').fill(v.lang === 'ar' ? 'توصية لن تُحفظ' : 'A recommendation that is not saved')
      await page.getByTestId('notes-save').click()
      await expect(page.getByTestId('notes-failed')).toBeVisible()
      await snap(page, v, 'roadmap-notes-failed')
      await page.unroute('**/api/v1/roadmap/notes/**')
      const file = join(ROOT4_DIR, 'outputs', 'roadmap', 'student_recommendations.json')
      const before = readFileSync(file, 'utf-8')
      writeFileSync(file, '{ not json', 'utf-8')
      try {
        await page.reload()
        await expect(page.getByTestId('notes-problem')).toBeVisible()
        await page.locator('[data-reason]', { has: page.getByTestId('notes-edit') }).focus()
        await snap(page, v, 'roadmap-notes-unreadable')
      } finally {
        writeFileSync(file, before, 'utf-8')
      }
    })

    test(`loading and failure ${name(v, 'roadmap-error')}`, async ({ page }) => {
      await prepare(page, v)
      await page.route('**/api/v1/roadmap', async (r) => {
        await new Promise((res) => setTimeout(res, 6000))
        await r.continue().catch(() => undefined)
      })
      await page.goto(`${MAIN}/roadmap`)
      await expect(page.locator('[data-state="loading"]').first()).toBeVisible()
      await page.screenshot()
      await page.waitForTimeout(300)
      await page.screenshot({ path: join(DIR, name(v, 'roadmap-loading')), animations: 'disabled' })
      await page.unrouteAll({ behavior: 'ignoreErrors' })
      await page.route('**/api/v1/roadmap', (r) => r.abort('connectionrefused'))
      await page.reload()
      await expect(page.locator('[data-state="error"]').first()).toBeVisible({ timeout: 30_000 })
      await snap(page, v, 'roadmap-error')
      await page.unrouteAll({ behavior: 'ignoreErrors' })
    })

    test(`no saved run ${name(v, 'roadmap-empty-results')}`, async ({ page }) => {
      const problems = await prepare(page, v)
      await page.goto(`${EMPTY}/roadmap`)
      await expect(page.getByTestId('reuse-none')).toBeVisible({ timeout: 30_000 })
      await page.locator('[data-testid="roadmap-stages"] [data-stage="spectrum"]').click()
      await expect(page.locator('[data-testid="roadmap-result"] [data-state="empty"]').first()).toBeVisible()
      await scrollPage(page, 480)
      await snap(page, v, 'roadmap-empty-results')
      expect(problems).toEqual([])
    })
  }
})

// ------------------------------------------------------------------ Reports & Export
test.describe('Reports & Export', () => {
  for (const v of [...THREE, ...SMALL]) {
    test(`preview ${name(v, 'reports-preview')}`, async ({ page }) => {
      const problems = await prepare(page, v)
      await page.goto(`${MAIN}/reports`)
      await reportReady(page)
      await snap(page, v, 'reports-preview')
      await view(page, 'export')
      await expect(page.getByTestId('recorded-files')).toBeVisible({ timeout: 30_000 })
      await snap(page, v, 'reports-export')
      await view(page, 'parameters')
      await expect(page.getByTestId('radio-scenarios')).toBeVisible({ timeout: 30_000 })
      await snap(page, v, 'reports-parameters')
      expect(problems).toEqual([])
    })
  }

  for (const v of THREE) {
    test(`a section of the report ${name(v, 'reports-preview-section')}`, async ({ page }) => {
      await prepare(page, v)
      await page.goto(`${MAIN}/reports`)
      await reportReady(page)
      await page.getByTestId('report-contents').locator('button').nth(2).click()
      await page.waitForTimeout(1200)
      await snap(page, v, 'reports-preview-section')
      await page.getByTestId('report-contents').locator('button').last().click()
      await page.waitForTimeout(1200)
      await snap(page, v, 'reports-preview-end')
    })

    test(`an invalidated run ${name(v, 'reports-invalid')}`, async ({ page }) => {
      await prepare(page, v)
      await page.goto(`${MAIN}/reports`)
      await reportReady(page)
      await chooseRun(page, v.lang === 'ar' ? 'مُبطَل' : 'Invalidated', v.lang === 'ar' ? /^التشغيل/ : /^Run/)
      await expect(page.getByTestId('run-invalid')).toBeVisible()
      await reportReady(page)
      await snap(page, v, 'reports-invalid')
    })

    test(`the source of a parameter ${name(v, 'reports-source')}`, async ({ page }) => {
      await prepare(page, v)
      await page.goto(`${MAIN}/reports`)
      await view(page, 'parameters')
      await page.getByTestId('param-tx_power_dbm').click()
      await expect(page.getByTestId('source-panel')).toBeVisible({ timeout: 30_000 })
      await snap(page, v, 'reports-source')
    })

    test(`exports built, busy, PNG ${name(v, 'reports-export-done')}`, async ({ page }) => {
      await prepare(page, v)
      await page.goto(`${ROOT4}/reports`)
      await reportReady(page)
      await view(page, 'export')
      for (const key of ['csv', 'geojson'] as const) {
        await page.getByTestId(`export-${key}`).click()
        await expect(page.getByTestId(`download-${key}`)).toBeVisible({ timeout: 60_000 })
      }
      await page.getByTestId('export-geotiff').click()
      await expect(page.getByTestId('download-geotiff')).toBeVisible({ timeout: 60_000 })
      await page.getByTestId('figure-format').locator('[data-value="png"]').click()
      await expect(page.getByTestId('figure-dpi')).toBeEnabled()
      await scrollPage(page, 0)
      await snap(page, v, 'reports-export-done')
      // one export at a time: while the ZIP is built (held a few seconds), the others say why they wait
      await page.route('**/api/v1/exports/runs/*/zip', async (r) => {
        await new Promise((res) => setTimeout(res, 5000))
        await r.continue().catch(() => undefined)
      })
      await page.getByTestId('export-zip').click()
      await page.locator('[data-reason]', { has: page.getByTestId('export-json') }).hover()
      await page.waitForTimeout(500)
      await page.screenshot({ path: join(DIR, name(v, 'reports-export-busy')), animations: 'disabled' })
      await expect(page.getByTestId('download-zip')).toBeVisible({ timeout: 60_000 })
      await page.unrouteAll({ behavior: 'ignoreErrors' })
    })

    test(`a GlobalBuildingAtlas run ${name(v, 'reports-export-gba')}`, async ({ page }) => {
      await prepare(page, v)
      await page.goto(`${ROOT4}/reports`)
      await reportReady(page)
      await chooseRun(page, 'osm+gba', v.lang === 'ar' ? /^التشغيل/ : /^Run/)
      await reportReady(page)
      await snap(page, v, 'reports-preview-gba')
      await view(page, 'export')
      await expect(page.getByTestId('gba-restricted')).toBeVisible({ timeout: 30_000 })
      await scrollPage(page, 900)
      await snap(page, v, 'reports-export-gba')
    })

    test(`loading and failures ${name(v, 'reports-preview-error')}`, async ({ page }) => {
      await prepare(page, v)
      await page.route('**/api/v1/runs/*/report*', async (r) => {
        await new Promise((res) => setTimeout(res, 6000))
        await r.continue().catch(() => undefined)
      })
      await page.goto(`${MAIN}/reports`)
      await expect(page.getByTestId('report-preview')).toHaveAttribute('data-state', 'loading', { timeout: 30_000 })
      await page.waitForTimeout(400)
      await page.screenshot({ path: join(DIR, name(v, 'reports-preview-loading')), animations: 'disabled' })
      await page.unrouteAll({ behavior: 'ignoreErrors' })
      // the local server does not answer the report
      await page.route('**/api/v1/runs/*/report*', (r) => r.abort('connectionrefused'))
      await page.reload()
      await expect(page.getByTestId('report-preview')).toHaveAttribute('data-state', 'error', { timeout: 30_000 })
      await snap(page, v, 'reports-preview-error')
      await page.unrouteAll({ behavior: 'ignoreErrors' })
      // the run list does not load
      await page.route('**/api/v1/runs', (r) => r.abort('connectionrefused'))
      await page.reload()
      await expect(page.locator('[data-state="error"]').first()).toBeVisible({ timeout: 30_000 })
      await snap(page, v, 'reports-runs-error')
      await page.unrouteAll({ behavior: 'ignoreErrors' })
    })

    test(`no saved run ${name(v, 'reports-no-runs')}`, async ({ page }) => {
      const problems = await prepare(page, v)
      await page.goto(`${EMPTY}/reports`)
      await expect(page.locator('[data-state="empty"]').first()).toBeVisible({ timeout: 30_000 })
      await snap(page, v, 'reports-no-runs')
      expect(problems).toEqual([])
    })
  }
})
