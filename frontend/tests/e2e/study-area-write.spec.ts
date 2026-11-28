import { expect, test, type Page } from '@playwright/test'

/**
 * The Study Area write flow against a server on a TEMPORARY repository root (backend/tools/serve_temp_root.py):
 * create an area from a typed centre and size → import a tiny OpenStreetMap file → build the scene → record an
 * observation (undo, redo) → apply it → a new variant. Skipped unless BNS_E2E_FIXTURES names the server's fixture
 * folder (the studio on the real repository must never receive these writes).
 */
const fixtures = process.env.BNS_E2E_FIXTURES
test.skip(!fixtures, 'needs a studio on a temporary root: backend/tools/serve_temp_root.py (BNS_E2E_FIXTURES)')
test.setTimeout(180_000)

async function english(page: Page): Promise<void> {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' })))
}
const input = (page: Page, id: string) => page.getByTestId(id).locator('input').first()

test('create an area, import a snapshot, build, observe, undo/redo, apply', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await english(page)
  await page.goto('/study-area')
  await page.getByTestId('tab-draw').click()

  // numeric entry (keyboard alternative to drawing); the proposal shows the simulated rectangle before saving
  await input(page, 'num-lat').fill('33.3')
  await input(page, 'num-lon').fill('44.37')
  await input(page, 'num-width').fill('600')
  await input(page, 'num-height').fill('500')
  await input(page, 'new-name').fill('e2e_area')
  await expect(page.getByTestId('proposal-rectangle')).toContainText('600.0 × 500.0 m')
  await page.getByTestId('create-area').click()

  // the new area is active; its data tab offers an import
  await expect(page.getByTestId('snapshot-file')).toBeVisible()
  await page.getByTestId('snapshot-file').setInputFiles(`${fixtures}/tiny.json`)
  await page.getByTestId('snapshot-upload').click()
  await expect(page.getByTestId('snapshot-present')).toContainText('e2e_area')

  await page.getByTestId('build-start').click()
  await expect(page.getByTestId('build-card')).toHaveAttribute('data-state', 'completed', { timeout: 90_000 })
  await expect(page.getByTestId('variants')).toContainText('osm')

  // an observation of a building without height information, selected by its id
  await page.getByTestId('tab-observations').click()
  await input(page, 'find-building').fill('way/900003')
  await page.getByTestId('find-building-go').click()
  await expect(page.getByTestId('observation-editor')).toBeVisible()
  await input(page, 'obs-height').fill('27.5')
  await input(page, 'obs-source').fill('laser rangefinder')
  await page.getByTestId('obs-save').click()
  await expect(page.getByTestId('observation-list')).toContainText('way/900003')
  await expect(page.getByTestId('observation-list')).toContainText('27.5 m')

  await page.getByTestId('undo').click()
  await expect(page.getByTestId('observation-list')).toHaveCount(0)
  await page.getByTestId('redo').click()
  await expect(page.getByTestId('observation-list')).toContainText('way/900003')

  await page.getByTestId('apply').click()
  await expect(page.getByTestId('build-card')).toHaveAttribute('data-state', 'completed', { timeout: 90_000 })
  await expect(page.getByTestId('variants')).toContainText('osm+observations-')
  expect(errors, errors.join('\n')).toEqual([])
})
