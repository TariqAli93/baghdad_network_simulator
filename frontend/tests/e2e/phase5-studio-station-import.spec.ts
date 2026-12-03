import { type APIRequestContext, type Page } from '@playwright/test'
import { expect, test } from './fixtures'

import { openStage } from './studio-helpers'

/**
 * Phase 5, Studio: stations imported from a file (A4) through the Data engineer's panel, mounted in the Studio. The
 * preview places every row with the core's rules (two roofs of the demonstration dataset, one row outside the area,
 * refused with the core's reason); Add applies the accepted stations as ONE undoable edit. Against a studio server with
 * its own data folder and a temporary experiments folder holding a copy of the demonstration experiment. Nothing is
 * saved or simulated.
 */
const DEMO = 'demo-research-baseline-network'

async function token(request: APIRequestContext): Promise<string> {
  return ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
}

async function openDemo(page: Page): Promise<void> {
  await page.addInitScript(() => {
    localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' }))
    sessionStorage.setItem('bns-studio.experiment', 'demo-research-baseline-network')
  })
  await page.goto('/studio')
  await expect(page.locator('.studio-map canvas')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false', { timeout: 20_000 })
}

/** two rule roofs of the demonstration dataset that hold no station yet (the core's candidates) */
async function twoRoofs(request: APIRequestContext): Promise<{ lon: number; lat: number; building_id: string }[]> {
  const detail = (await (await request.get(`/api/v1/experiments/${DEMO}`)).json()) as { config: { stations: { building_id: string | null }[] } }
  const taken = new Set(detail.config.stations.map((s) => s.building_id))
  const roofs = (await (await request.post('/api/v1/experiments/rule-roofs', { data: { config: detail.config }, headers: { 'X-CSRF-Token': await token(request) } })).json()) as {
    candidates: { building_id: string; lon: number; lat: number }[]
  }
  return roofs.candidates.filter((c) => !taken.has(c.building_id)).slice(0, 2)
}

test('a file of two roofs and one point outside: preview, refused reason, one undoable edit', async ({ page, request }) => {
  test.setTimeout(120_000)
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  const roofs = await twoRoofs(request)
  expect(roofs).toHaveLength(2)
  const csv = ['name,lon,lat', `roof A,${roofs[0]!.lon.toFixed(7)},${roofs[0]!.lat.toFixed(7)}`, `roof B,${roofs[1]!.lon.toFixed(7)},${roofs[1]!.lat.toFixed(7)}`, 'far away,44.0000000,33.0000000'].join('\n')

  await openDemo(page)
  await openStage(page, 'stations')
  const list = page.getByTestId('station-list')
  await expect(list.locator('[data-station="S1"]')).toBeVisible()        // the demonstration's stations are listed
  const before = await list.locator('[data-station]').count()
  await page.getByTestId('station-import-open').click()
  const dialog = page.getByTestId('station-import-dialog')
  await dialog.getByTestId('station-file').setInputFiles({ name: 'stations.csv', mimeType: 'text/csv', buffer: Buffer.from(csv, 'utf-8') })
  const previewed = page.waitForResponse((r) => r.url().endsWith('/api/v1/data/station-import/preview'))
  await dialog.getByTestId('station-preview').click()
  expect((await previewed).status()).toBe(200)
  await expect(dialog.getByTestId('station-summary')).toContainText('2 placed, 1 refused')
  // the refused row keeps the core's reason
  const refused = dialog.getByTestId('station-rows').locator('[data-code]')
  await expect(refused).toHaveCount(1)
  await expect(refused).toHaveAttribute('data-code', 'outside')
  await expect(refused).toContainText('outside the scene')
  // nothing changed yet
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')

  await dialog.getByTestId('station-apply').click()
  await expect(dialog).toBeHidden()
  await expect(list.locator('[data-station]')).toHaveCount(before + 2)
  await expect(page.getByTestId('station-import-done')).toContainText('2 station(s) imported')
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'true')

  // one undo removes both: the import was one edit
  await page.locator('body').click({ position: { x: 5, y: 5 } })
  await page.keyboard.press('Control+z')
  await expect(list.locator('[data-station]')).toHaveCount(before)
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  expect(errors).toEqual([])
})
