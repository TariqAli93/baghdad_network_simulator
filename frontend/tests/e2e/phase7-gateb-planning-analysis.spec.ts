/// <reference lib="dom" />
// (page.evaluate callbacks run in the browser and use the DOM)
import { type Locator, type Page } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Phase 7 gate B, Network Planning and Analysis in Atlas (docs/web-studio/phase7-gateb-planning-analysis.md): at the
 * smallest supported window (1366 × 768) and at 1920 × 1080, in Arabic and English, every sheet of the Planning map
 * lies inside the window and none covers another, the toolbars fit the top bar, the Analysis pages do not scroll
 * sideways, and the new keyboard and inspection paths work (I inspects the map centre: the profile's point and the
 * cell readout; a click on an A/B map reads the same cell in A, B and B − A). Read-only: nothing is traced or written.
 */
type Box = { x: number; y: number; width: number; height: number }

async function open(page: Page, path: string, lang: 'ar' | 'en', w = 1366, h = 768): Promise<void> {
  await page.setViewportSize({ width: w, height: h })
  await page.addInitScript((l) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: l })), lang)
  await page.goto(path)
  await expect(page.locator('main')).toBeVisible()
}

async function box(l: Locator): Promise<Box> {
  const b = await l.boundingBox()
  expect(b, 'element has a box').not.toBeNull()
  return b!
}
const inside = (b: Box, w: number, h: number) => b.x >= -0.5 && b.y >= -0.5 && b.x + b.width <= w + 0.5 && b.y + b.height <= h + 0.5
const overlap = (a: Box, b: Box) => a.x < b.x + b.width - 0.5 && b.x < a.x + a.width - 0.5 && a.y < b.y + b.height - 0.5 && b.y < a.y + a.height - 0.5

/** the top bar's toolbar slot shows everything the screen put there (nothing clipped, no sideways scroll) */
async function toolbarFits(page: Page): Promise<void> {
  const fits = await page.evaluate(() => {
    const el = document.getElementById('screen-toolbar')!
    const kids = [...el.querySelectorAll<HTMLElement>('button, [role="radiogroup"]')]
    const r = el.getBoundingClientRect()
    return kids.every((k) => {
      const b = k.getBoundingClientRect()
      return b.width === 0 || (b.left >= r.left - 1 && b.right <= r.right + 1)
    })
  })
  expect(fits, 'every toolbar control lies inside the top bar').toBe(true)
}

for (const lang of ['ar', 'en'] as const) {
  for (const [w, h] of [[1366, 768], [1920, 1080]] as const) {
    test(`Planning: the sheets lie inside the window and none covers another (${lang}, ${w} px)`, async ({ page, request }) => {
      const plans = ((await (await request.get('/api/v1/planning/plans')).json()) as { plans: unknown[] }).plans
      test.skip(!plans.length, 'no saved site plan on this computer')
      await open(page, '/planning', lang, w, h)
      await expect(page.getByTestId('plan-rule')).toBeAttached({ timeout: 20_000 })
      const sheet = await box(page.getByTestId('plan-sheet'))
      const tools = await box(page.getByTestId('plan-tools'))
      const legend = await box(page.getByTestId('plan-legend'))
      for (const b of [sheet, tools, legend]) expect(inside(b, w, h), JSON.stringify(b)).toBe(true)
      expect(overlap(sheet, tools)).toBe(false)
      expect(overlap(legend, sheet)).toBe(false)
      expect(overlap(legend, tools)).toBe(false)
      // the map's own controls keep to the free map
      const controls = await box(page.locator('.mapctl'))
      expect(overlap(controls, sheet) || overlap(controls, tools)).toBe(false)
      await toolbarFits(page)
      // the planning tools' view switch is reachable at this width
      const tabs = await box(page.getByTestId('plan-tabs'))
      expect(inside(tabs, w, h)).toBe(true)
    })
  }

  test(`Analysis pages do not scroll sideways and the toolbar fits (${lang}, 1366 px)`, async ({ page }) => {
    for (const path of ['/analysis/comparison', '/analysis/comparison?mode=runs', '/analysis/comparison?mode=recorded', '/analysis/validation']) {
      await open(page, path, lang)
      await page.waitForLoadState('networkidle')
      const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)
      expect(wide, `${path} scrolls sideways`).toBe(false)
      await toolbarFits(page)
    }
  })
}

test('Planning: I inspects the map centre — the profile’s point and the cell under it', async ({ page, request }) => {
  const plans = ((await (await request.get('/api/v1/planning/plans')).json()) as { plans: unknown[] }).plans
  test.skip(!plans.length, 'no saved site plan on this computer')
  await open(page, '/planning', 'en')
  await expect(page.getByTestId('plan-rule')).toBeAttached({ timeout: 20_000 })
  await page.locator('.studio-map canvas').first().waitFor()
  await page.waitForLoadState('networkidle')
  await page.locator('body').click({ position: { x: 5, y: 5 } })
  await page.keyboard.press('i')
  await expect(page.getByTestId('plan-cell')).toBeVisible()
  await page.getByTestId('plan-tabs').locator('[data-value="profile"]').click()
  // no site chosen yet: the profile asks for one and names the keyboard path
  await expect(page.getByTestId('los-profile-empty')).toContainText('Select a site')
})

test('Planning: an unavailable Re-evaluate says what to correct', async ({ page, request }) => {
  const plans = ((await (await request.get('/api/v1/planning/plans')).json()) as { plans: unknown[] }).plans
  test.skip(!plans.length, 'no saved site plan on this computer')
  await open(page, '/planning', 'en')
  await page.getByTestId('plan-tabs').locator('[data-value="reevaluate"]').click()
  await expect(page.getByTestId('reeval-reproduction')).toBeVisible({ timeout: 30_000 })
  await page.getByTestId('reeval-target').fill('7')
  await page.getByTestId('reeval-target').press('Enter')
  await expect(page.getByTestId('reeval-run')).toBeDisabled()
  await expect(page.getByTestId('reeval-run').locator('xpath=..')).toHaveAttribute('data-reason', /range/)
  await expect(page.getByTestId('reeval-target')).toHaveAttribute('aria-invalid', 'true')
})

test('A/B: a click on a map reads the same cell in A, B and B − A', async ({ page, request }) => {
  const runs = ((await (await request.get('/api/v1/runs')).json()) as { run_id: string; kind: string; invalid: boolean; carriers: { id: string }[] }[]).filter((r) => r.kind === 'multi_site' && !r.invalid)
  let pair: [string, string] | null = null
  for (let i = 0; i < runs.length && !pair; i++) {
    for (let j = i + 1; j < runs.length && !pair; j++) {
      const common = runs[i]!.carriers.map((c) => c.id).find((c) => runs[j]!.carriers.some((x) => x.id === c))
      if (!common) continue
      const r = await request.get('/api/v1/analysis/difference/meta', { params: { a: runs[i]!.run_id, b: runs[j]!.run_id, carrier_a: common, carrier_b: common, layer: 'sinr_db' } })
      if (r.status() === 200) pair = [runs[i]!.run_id, runs[j]!.run_id]
    }
  }
  test.skip(!pair, 'no pair of runs on one grid')
  await open(page, `/analysis/comparison?mode=ab&a=${encodeURIComponent(pair![0])}&b=${encodeURIComponent(pair![1])}`, 'en', 1920, 1080)
  await expect(page.getByTestId('ab-grid-state')).toHaveAttribute('data-compatible', 'true', { timeout: 30_000 })
  const map = page.getByTestId('ab-map-a').locator('.studio-map canvas')
  const b = await box(map)
  await page.waitForLoadState('networkidle')
  await map.click({ position: { x: b.width / 2, y: b.height / 2 } })
  const cell = page.getByTestId('ab-cell')
  await expect(cell).toContainText('A')
  await expect(cell.locator('dd')).toHaveCount(3)
})
