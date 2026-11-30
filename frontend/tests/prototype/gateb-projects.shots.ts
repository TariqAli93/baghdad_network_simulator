import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/**
 * Phase 7 gate B: the screenshots of Projects, Study Area and the data panels in Atlas
 * (docs/web-studio/phase7-gateb-projects.md): every state in Arabic light, Arabic dark and English at 1920 × 1080, the
 * main states also at 1366 × 768, device scale factor 1, into docs/web-studio/phase7/gateb-projects/ (git-ignored;
 * BNS_SHOTS overrides the folder). Each shot also records whether the page scrolls sideways or a table had to scroll
 * (shots.json beside the images).
 *
 * Real data only, three servers of this engineer's own (never the owner's studio on 8600):
 *   BNS_SHOT_MAIN   a studio importing the real runs read-only (temporary database, a copy of the experiments): reads,
 *                   the new-area proposal and outline measurements only (they write nothing)
 *   BNS_SHOT_ROOT5  backend/tools/serve_phase5_root.py: archives, storage, backups, a created area (pending), observations
 *   BNS_SHOT_AREA   backend/tools/serve_temp_root.py after the study-area-write spec: an area without a snapshot, a build
 * Loading, empty and failure states hold, empty or refuse the real request in the browser (a slow, empty or unreachable
 * local server); nothing else is changed.
 *
 *   BNS_SHOT_MAIN=http://127.0.0.1:8721 BNS_SHOT_ROOT5=http://127.0.0.1:8723 BNS_SHOT_AREA=http://127.0.0.1:8722 \
 *   pnpm exec playwright test -c tests/prototype/playwright.proto.config.ts gateb-projects
 */
const MAIN = process.env.BNS_SHOT_MAIN ?? ''
const ROOT5 = process.env.BNS_SHOT_ROOT5 ?? ''
const AREA = process.env.BNS_SHOT_AREA ?? ''
test.skip(!MAIN || !ROOT5 || !AREA, 'needs BNS_SHOT_MAIN, BNS_SHOT_ROOT5 and BNS_SHOT_AREA')
test.setTimeout(8 * 60_000)

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..')
const DIR = process.env.BNS_SHOTS ? resolve(process.env.BNS_SHOTS) : join(REPO, 'docs', 'web-studio', 'phase7', 'gateb-projects')
mkdirSync(DIR, { recursive: true })
const STUDY = 'tahrir_bab_al_sharqi_study'

type Lang = 'ar' | 'en'
type Theme = 'light' | 'dark'
interface Look {
  lang: Lang
  theme: Theme
  w: 1920 | 1366
}
const L = (lang: Lang, theme: Theme, w: 1920 | 1366 = 1920): Look => ({ lang, theme, w })
/** the three looks of every state at 1920, and the 1366 pair for the main states */
const FULL: Look[] = [L('ar', 'light'), L('ar', 'dark'), L('en', 'light'), L('ar', 'light', 1366), L('en', 'dark', 1366)]
const THREE: Look[] = [L('ar', 'light'), L('ar', 'dark'), L('en', 'light')]

const record: Record<string, { pageScroll: boolean; scrollingTables: number; clipped: string[] }> = {}

async function open(page: Page, base: string, path: string, look: Look, project: string | null = STUDY): Promise<void> {
  await page.setViewportSize({ width: look.w, height: look.w === 1920 ? 1080 : 768 })
  await page.addInitScript(
    ([l, th, p]) => {
      localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: l, theme: th, ...(p ? { activeProject: p } : {}) }))
      localStorage.removeItem('bns-studio.sheets.v1')
    },
    [look.lang, look.theme, project] as const,
  )
  await page.goto(`${base}${path}`)
  await expect(page.locator('main')).toBeVisible({ timeout: 30_000 })
}

async function settle(page: Page, ms = 900): Promise<void> {
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(ms)
}

/** saves <lang>-<theme>-<width>-<state>.png and what overflowed */
async function shot(page: Page, look: Look, state: string): Promise<void> {
  const name = `${look.lang}-${look.theme}-${look.w}-${state}`
  await page.mouse.move(2, look.w === 1920 ? 1070 : 760)
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  record[name] = await page.evaluate(() => {
    const clipped: string[] = []
    // a sheet, dialog or panel whose content is wider than itself while it does not scroll (the 1920 px lesson)
    for (const el of document.querySelectorAll<HTMLElement>('main *, .v-overlay__content *')) {
      const cs = getComputedStyle(el)
      if (el.scrollWidth > el.clientWidth + 1 && (cs.overflowX === 'hidden' || cs.overflowX === 'clip') && cs.textOverflow !== 'ellipsis' && el.clientWidth > 40) {
        const kids = [...el.children].some((c) => (c as HTMLElement).getBoundingClientRect().right > el.getBoundingClientRect().right + 1 || (c as HTMLElement).getBoundingClientRect().left < el.getBoundingClientRect().left - 1)
        if (kids) clipped.push(`${el.tagName.toLowerCase()}.${[...el.classList].join('.')}`)
      }
    }
    const tables = [...document.querySelectorAll<HTMLElement>('.tbl-wrap')].filter((w) => w.scrollWidth > w.clientWidth + 1).length
    return { pageScroll: document.documentElement.scrollWidth > window.innerWidth, scrollingTables: tables, clipped: [...new Set(clipped)].slice(0, 8) }
  })
  await page.screenshot({ path: join(DIR, `${name}.png`), animations: 'disabled' })
}

async function csrf(request: APIRequestContext, base: string): Promise<string> {
  return ((await (await request.get(`${base}/api/v1/session`)).json()) as { csrf_token: string }).csrf_token
}

// merged with the file a previous worker wrote (a failed test restarts the worker)
test.afterAll(() => {
  const file = join(DIR, 'shots.json')
  const before = existsSync(file) ? (JSON.parse(readFileSync(file, 'utf8')) as typeof record) : {}
  writeFileSync(file, JSON.stringify({ ...before, ...record }, null, 2))
})

// ===================================================================================== Projects
test('projects: the register, a project, its experiments and runs', async ({ page }) => {
  for (const look of FULL) {
    await open(page, MAIN, '/projects', look)
    await expect(page.locator('[data-experiment]').first()).toBeVisible({ timeout: 20_000 })
    await settle(page)
    await shot(page, look, 'projects-overview')
  }
  for (const look of [L('ar', 'light'), L('en', 'light', 1366), L('ar', 'dark')]) {
    await open(page, MAIN, '/projects', look)
    const rows = page.locator('[data-run]')
    await expect(rows.first()).toBeVisible({ timeout: 20_000 })
    await rows.nth(0).getByTestId('run-select').check()
    await rows.nth(2).getByTestId('run-select').check()
    await page.getByTestId('runs-compare').scrollIntoViewIfNeeded()
    await page.locator('#prj-runs').evaluate((h) => h.scrollIntoView({ block: 'start' }))
    await settle(page, 400)
    await shot(page, look, 'projects-runs-selected')
  }
  for (const look of [L('en', 'light'), L('ar', 'light')]) {
    await open(page, MAIN, '/projects', look)
    const row = page.locator('[data-experiment="demo-research-baseline-network"]')
    await row.getByTestId('experiment-menu').click()
    await expect(page.getByTestId('experiment-rename')).toBeVisible()
    await settle(page, 300)
    await shot(page, look, 'projects-experiment-menu')
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('experiment-rename')).toBeHidden() // the closing menu detaches its items
    await row.getByTestId('experiment-menu').click()
    await page.getByTestId('experiment-delete').click()
    await expect(page.getByTestId('history-delete-dialog')).toBeVisible()
    await settle(page, 300)
    await shot(page, look, 'projects-delete-confirm')
    await page.keyboard.press('Escape') // nothing is deleted
  }
  // the disabled Run again explains itself (an experiment without an enabled station)
  await open(page, MAIN, '/projects', L('en', 'light'))
  const blocked = page.locator('[data-experiment] [data-testid="experiment-run-again"]:disabled').first()
  if (await blocked.count()) {
    await blocked.locator('xpath=..').hover()
    await expect(page.getByRole('tooltip').last()).toBeVisible()
    await settle(page, 300)
    await shot(page, L('en', 'light'), 'projects-run-again-reason')
  }
})

test('projects: the studio-wide pages, folded index', async ({ page }) => {
  for (const [view, looks] of [
    ['processes', FULL],
    ['status', FULL],
    ['import', THREE],
    ['incomplete', THREE],
  ] as const) {
    for (const look of looks) {
      await open(page, MAIN, `/projects?view=${view}`, look)
      await expect(page.getByTestId(`projects-view-${view}`)).toHaveAttribute('aria-current', 'page')
      await settle(page)
      await shot(page, look, `projects-${view}`)
    }
  }
  for (const look of [L('ar', 'light', 1366), L('en', 'light')]) {
    await open(page, MAIN, '/projects', look)
    await page.keyboard.press('[')
    await settle(page, 400)
    await shot(page, look, 'projects-index-folded')
    await page.keyboard.press('[')
  }
})

test('projects: loading, empty, unreachable server, a project whose area is not configured here', async ({ page }) => {
  for (const look of [L('ar', 'light'), L('en', 'dark')]) {
    await page.route('**/api/v1/projects', () => {}) // never answered: the loading state
    await page.route('**/api/v1/study-areas', () => {})
    await open(page, MAIN, '/projects', look)
    await page.waitForTimeout(1500)
    await shot(page, look, 'projects-loading')
    await page.unrouteAll({ behavior: 'ignoreErrors' })

    await page.route('**/api/v1/projects', (r) => r.fulfill({ json: [] }))
    await page.route('**/api/v1/study-areas', (r) => r.fulfill({ json: [] }))
    await open(page, MAIN, '/projects', look)
    await settle(page)
    await shot(page, look, 'projects-empty')
    await page.unrouteAll({ behavior: 'ignoreErrors' })

    await page.route('**/api/v1/projects', (r) => r.fulfill({ json: [] }))
    await page.route('**/api/v1/study-areas', (r) => r.abort('connectionrefused'))
    await open(page, MAIN, '/projects', look)
    await expect(page.locator('[data-state="error"]').first()).toBeVisible({ timeout: 40_000 }) // after the client's retries
    await settle(page, 300)
    await shot(page, look, 'projects-offline')
    await page.unrouteAll({ behavior: 'ignoreErrors' })
  }
  // the database lists a project whose study area is no longer configured here (the configured list without it)
  for (const look of [L('ar', 'light'), L('en', 'light')]) {
    await page.route('**/api/v1/study-areas', async (r) => {
      const res = await r.fetch()
      const list = ((await res.json()) as { name: string }[]).filter((a) => a.name !== STUDY)
      await r.fulfill({ response: res, json: list })
    })
    await open(page, MAIN, '/projects', look)
    await settle(page)
    if (await page.locator(`[data-project="${STUDY}"]`).count()) await shot(page, look, 'projects-area-missing')
    await page.unrouteAll({ behavior: 'ignoreErrors' })
  }
})

test('projects: a study area created since the last data import (pending), archive export and import', async ({ page, request }) => {
  // a temporary root with a database project: an area created through the API is listed as pending, created here
  const name = `gateb_pending`
  const areas = (await (await request.get(`${ROOT5}/api/v1/study-areas`)).json()) as { name: string }[]
  if (!areas.some((a) => a.name === name)) {
    const token = await csrf(request, ROOT5)
    const r = await request.post(`${ROOT5}/api/v1/study-areas`, {
      headers: { 'X-CSRF-Token': token },
      data: { name, shape: { kind: 'rectangle', center: [44.39, 33.31], width_m: 600, height_m: 500 }, margin_m: 120, description: 'Gate B screenshot area' },
    })
    expect(r.status()).toBeLessThan(300)
  }
  for (const look of THREE) {
    await open(page, ROOT5, '/projects', look, name)
    await expect(page.locator(`[data-project="${name}"] [data-testid="project-pending"]`)).toBeVisible({ timeout: 20_000 })
    await settle(page)
    await shot(page, look, 'projects-pending')
  }
  // Export: built and offered for download; Import: the archive checked (the plan) and imported; a refusal translated
  let archive: Buffer | null = null
  for (const look of THREE) {
    await open(page, ROOT5, '/projects', look, STUDY)
    await page.getByTestId('project-export').click()
    const exp = page.getByTestId('project-export-dialog')
    await expect(exp).toBeVisible()
    await settle(page, 300)
    await shot(page, look, 'projects-export-dialog')
    await exp.getByTestId('archive-export').click()
    await expect(exp.getByTestId('archive-built')).toContainText('.bnsproj', { timeout: 90_000 })
    await settle(page, 300)
    await shot(page, look, 'projects-export-built')
    if (!archive) archive = await (await page.request.get(new URL((await exp.getByTestId('archive-download').getAttribute('href'))!, ROOT5).href)).body()
    await page.keyboard.press('Escape')
    await page.getByTestId('project-import').click()
    const imp = page.getByTestId('project-import-dialog')
    await settle(page, 300)
    await shot(page, look, 'projects-import-dialog')
    await imp.getByTestId('archive-file').setInputFiles({ name: 'project.bnsproj', mimeType: 'application/zip', buffer: archive })
    await imp.getByTestId('archive-inspect').click()
    await expect(imp.getByTestId('archive-plan')).toBeVisible({ timeout: 60_000 })
    await settle(page, 300)
    await shot(page, look, 'projects-import-plan')
    await imp.getByTestId('archive-file').setInputFiles({ name: 'notes.bnsproj', mimeType: 'application/zip', buffer: Buffer.from('not a zip archive') })
    await imp.getByTestId('archive-inspect').click()
    await expect(imp.getByTestId('archive-failure')).toBeVisible()
    await imp.locator('details summary').click()
    await settle(page, 300)
    await shot(page, look, 'projects-import-refused')
    await page.keyboard.press('Escape')
  }
})

// ===================================================================================== the data panels
async function openData(page: Page, look: Look): Promise<void> {
  await open(page, ROOT5, '/projects', look)
  await page.getByRole('button', { name: look.lang === 'ar' ? 'الإعدادات' : 'Settings' }).first().click()
  await page.getByTestId('open-data').click()
  await expect(page.getByTestId('data-dialog')).toBeVisible()
}

test('data panels: storage, cleanup, recycle, integrity, archives, backups, basemap', async ({ page }) => {
  for (const look of [...THREE, L('ar', 'light', 1366)]) {
    await openData(page, look)
    await expect(page.getByTestId('storage-categories')).toBeVisible()
    await settle(page)
    await shot(page, look, 'data-storage')
    if (look.w === 1366) continue
    const clean = page.getByTestId('clean-pathgain_unreferenced')
    if (await clean.isEnabled()) {
      await clean.click()
      await expect(page.getByTestId('storage-confirm')).toBeVisible()
      await settle(page, 300)
      await shot(page, look, 'data-cleanup-confirm')
      await page.getByTestId('storage-confirm-yes').click()
      await expect(page.getByTestId('recycle-restore').first()).toBeVisible()
      await page.getByTestId('verify-artifacts').click()
      await expect(page.getByTestId('integrity-result')).toBeVisible({ timeout: 60_000 })
      await page.getByTestId('integrity-result').scrollIntoViewIfNeeded()
      await settle(page, 300)
      await shot(page, look, 'data-recycle-integrity')
      await page.getByTestId('recycle-restore').first().click() // put it back
      await expect(page.getByTestId('recycle-restore')).toHaveCount(0)
    }
    await page.getByTestId('data-tab-archives').click()
    await settle(page)
    await shot(page, look, 'data-archives')
    await page.getByTestId('data-tab-backups').click()
    await expect(page.getByTestId('backups-panel')).toBeVisible()
    if (!(await page.getByTestId('backup-row').count())) await page.getByTestId('backup-make').click()
    await expect(page.getByTestId('backup-row').first()).toBeVisible({ timeout: 60_000 })
    await page.getByTestId('backup-row').first().locator('summary').click()
    await settle(page)
    await shot(page, look, 'data-backups')
    await page.getByTestId('data-tab-basemap').click()
    await settle(page)
    await shot(page, look, 'data-basemap')
    await page.getByTestId('basemap-prepare').click()
    await expect(page.getByTestId('basemap-confirm')).toBeVisible()
    await settle(page, 300)
    await shot(page, look, 'data-basemap-confirm')
    await page.keyboard.press('Escape') // nothing is downloaded
  }
})

// ===================================================================================== Study Area
test('study area: overview, quality, statistics, height fill, 3D, folded sheets', async ({ page }) => {
  for (const look of FULL) {
    await open(page, MAIN, '/study-area', look)
    await expect(page.locator('.studio-map canvas')).toBeVisible()
    await expect(page.getByTestId('area-sheet')).toBeVisible()
    await settle(page, 1800)
    await shot(page, look, 'area-overview')
  }
  for (const look of [L('ar', 'light'), L('en', 'light')]) {
    await open(page, MAIN, '/study-area', look)
    await expect(page.getByTestId('area-statistics')).toBeVisible({ timeout: 30_000 })
    await page.getByTestId('area-statistics').evaluate((el) => el.scrollIntoView({ block: 'start' }))
    await page.getByTestId('area-statistics').locator('details summary').nth(3).click() // the tallest buildings
    await settle(page, 1200)
    await shot(page, look, 'area-statistics')
  }
  for (const look of [L('ar', 'light'), L('en', 'dark')]) {
    await open(page, MAIN, '/study-area', look)
    await page.getByTestId('area-fill').locator('[data-value="height"]').click()
    await settle(page, 1500)
    await shot(page, look, 'area-height-fill')
    await page.getByTestId('area-fill').locator('[data-value="category"]').click()
  }
  for (const look of [L('en', 'dark'), L('ar', 'light')]) {
    await open(page, MAIN, '/study-area', look)
    await page.getByTestId('area-view').locator('[data-value="true"]').click()
    await settle(page, 2500)
    await shot(page, look, 'area-3d')
    await page.getByTestId('area-view').locator('[data-value="false"]').click()
  }
  for (const look of [L('ar', 'light'), L('en', 'light', 1366)]) {
    await open(page, MAIN, '/study-area', look)
    await page.getByTestId('area-sheet-collapse').click()
    await page.getByTestId('area-legend').locator('button').click()
    await settle(page, 1200)
    await shot(page, look, 'area-folded')
    await page.getByTestId('area-sheet-pill').click()
    await page.getByTestId('area-legend-pill').click()
  }
  // a building: its height provenance and observation (selected by id, the keyboard path)
  for (const look of [...THREE, L('en', 'light', 1366)]) {
    await open(page, MAIN, '/study-area', look)
    await page.getByTestId('tab-observations').click()
    const first = page.getByTestId('observation-list').or(page.locator('.ob__row')).first()
    await expect(first).toBeVisible({ timeout: 20_000 })
    await page.locator('.ob__row').first().click()
    await expect(page.getByTestId('building-sheet')).toBeVisible()
    await expect(page.getByTestId('observation-editor')).toBeVisible({ timeout: 20_000 })
    await settle(page, 1500)
    await shot(page, look, 'area-building')
  }
})

test('study area: drawing, keyboard drawing, the new-area form and its proposal, a copied boundary', async ({ page }) => {
  for (const look of [...THREE, L('ar', 'light', 1366)]) {
    await open(page, MAIN, '/study-area', look)
    await page.getByTestId('tab-draw').click()
    await page.getByTestId('new-name').locator('input').fill('karrada_north')
    await expect(page.getByTestId('proposal-rectangle')).toBeVisible({ timeout: 20_000 })
    await page.getByTestId('create-area-panel').evaluate((el) => el.scrollIntoView({ block: 'start' }))
    await settle(page, 1500)
    await shot(page, look, 'area-new-area')
  }
  for (const look of [L('en', 'light'), L('ar', 'dark')]) {
    await open(page, MAIN, '/study-area', look)
    await page.getByTestId('tab-draw').click()
    await page.getByTestId('num-width').locator('input').fill('50')
    await page.getByTestId('new-name').locator('input').fill('Bad Name')
    await expect(page.getByTestId('proposal').locator('[data-code="too_small"]')).toBeVisible({ timeout: 20_000 })
    await page.getByTestId('create-area').locator('xpath=..').hover()
    await page.getByTestId('proposal').evaluate((el) => el.scrollIntoView({ block: 'center' }))
    await settle(page, 800)
    await shot(page, look, 'area-proposal-refused')
  }
  // drawing with the keyboard: two points placed at the map centre, then a finished, measured polygon
  for (const look of [L('ar', 'light'), L('en', 'light'), L('en', 'dark', 1366)]) {
    await open(page, MAIN, '/study-area', look)
    await page.getByTestId('tab-draw').click()
    await page.getByTestId('kbd-on').click()
    const canvas = page.locator('.studio-map canvas')
    await canvas.focus()
    for (const keys of [['Enter'], ['ArrowRight', 'ArrowRight', 'ArrowRight', 'Enter'], ['ArrowDown', 'ArrowDown', 'ArrowDown', 'Enter']]) {
      for (const k of keys) {
        await page.keyboard.press(k)
        await page.waitForTimeout(250)
      }
    }
    await expect(page.getByTestId('kbd-note')).not.toBeEmpty()
    await page.getByTestId('keyboard-draw').evaluate((el) => el.scrollIntoView({ block: 'start' }))
    await settle(page, 800)
    await shot(page, look, 'area-keyboard-points')
    await page.getByTestId('kbd-finish').click()
    await expect(page.locator('.dl__item').first()).toBeVisible()
    await expect(page.locator('.dl__state--ok, .dl__state--bad').first()).toBeVisible({ timeout: 20_000 })
    await page.locator('.dl__item').first().evaluate((el) => el.scrollIntoView({ block: 'start' }))
    await settle(page, 1000)
    await shot(page, look, 'area-outline-measured')
  }
  // Projects › New project with this boundary: the form holds the copied boundary and says how it will be recorded
  for (const look of [L('ar', 'light'), L('en', 'light')]) {
    await open(page, MAIN, '/projects', look)
    await page.getByTestId('project-same-boundary').click()
    await expect(page.getByTestId('copy-source')).toBeVisible({ timeout: 20_000 })
    await expect(page.getByTestId('proposal-rectangle')).toBeVisible({ timeout: 20_000 })
    await page.getByTestId('copy-source').evaluate((el) => el.scrollIntoView({ block: 'center' }))
    await settle(page, 1200)
    await shot(page, look, 'area-copied-boundary')
  }
})

test('study area: data and builds, observations, worklist, loading and failure', async ({ page, request }) => {
  for (const look of THREE) {
    await open(page, MAIN, '/study-area', look)
    await page.getByTestId('tab-dataset').click()
    await expect(page.getByTestId('snapshot-present')).toBeVisible({ timeout: 20_000 })
    await settle(page, 1200)
    await shot(page, look, 'area-dataset')
    await page.getByTestId('tab-observations').click()
    await expect(page.getByTestId('worklist-progress').or(page.getByTestId('observation-list')).first()).toBeVisible({ timeout: 20_000 })
    await settle(page, 1200)
    await shot(page, look, 'area-observations')
  }
  // an area without a snapshot (temporary root): the import and the confirmed download
  const areas = (await (await request.get(`${AREA}/api/v1/study-areas`)).json()) as { name: string; snapshot_present: boolean; variants: string[] }[]
  const bare = areas.find((a) => !a.snapshot_present)
  const built = areas.find((a) => a.variants.length)
  for (const look of THREE) {
    if (bare) {
      await open(page, AREA, '/study-area', look, bare.name)
      await page.getByTestId('tab-dataset').click()
      await expect(page.getByTestId('snapshot-file')).toBeAttached({ timeout: 20_000 })
      await settle(page, 1200)
      await shot(page, look, 'area-no-snapshot')
      await page.getByTestId('snapshot-fetch').click()
      await expect(page.getByTestId('fetch-confirm')).toBeVisible()
      await settle(page, 300)
      await shot(page, look, 'area-fetch-confirm')
      await page.keyboard.press('Escape') // nothing is downloaded
    }
  }
  // a scene build followed live (temporary root): the running state, then the finished build
  if (built) {
    const look = L('en', 'light')
    await open(page, AREA, '/study-area', look, built.name)
    await page.getByTestId('tab-dataset').click()
    await page.getByTestId('build-start').click()
    // the tiny fixture's build can finish before the first poll: the running state is shot only when it was seen
    await expect(page.getByTestId('build-card')).toHaveAttribute('data-state', /queued|running|completed/, { timeout: 20_000 })
    if (/queued|running/.test((await page.getByTestId('build-card').getAttribute('data-state')) ?? '')) await shot(page, look, 'area-build-running')
    await expect(page.getByTestId('build-card')).toHaveAttribute('data-state', 'completed', { timeout: 120_000 })
    await settle(page, 600)
    await shot(page, look, 'area-build-completed')
    for (const l2 of [L('ar', 'light'), L('ar', 'dark')]) {
      await open(page, AREA, '/study-area', l2, built.name)
      await page.getByTestId('tab-dataset').click()
      await expect(page.getByTestId('build-card')).toBeVisible({ timeout: 20_000 })
      await settle(page, 1000)
      await shot(page, l2, 'area-build-completed')
    }
  }
  // buildings loading and refused (a slow or unreachable local server)
  for (const look of [L('ar', 'light'), L('en', 'dark')]) {
    await page.route('**/buildings?**', () => {})
    await page.route(/\/variants\/[^/]+\/buildings$/, () => {})
    await open(page, MAIN, '/study-area', look)
    await page.waitForTimeout(2000)
    await shot(page, look, 'area-buildings-loading')
    await page.unrouteAll({ behavior: 'ignoreErrors' })
    await page.route(/\/variants\/[^/]+\/buildings(\?.*)?$/, (r) => r.abort('connectionrefused'))
    await open(page, MAIN, '/study-area', look)
    await expect(page.locator('.sa__chip--bad')).toBeVisible({ timeout: 40_000 }) // after the client's retries
    await settle(page, 600)
    await shot(page, look, 'area-buildings-error')
    await page.unrouteAll({ behavior: 'ignoreErrors' })
  }
})
