import { type Page } from '@playwright/test'
import { expect, test } from './fixtures'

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
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
}
const input = (page: Page, id: string) => page.getByTestId(id).locator('input').first()

test('create an area, import a snapshot, build, observe, undo/redo, apply', async ({ page, request }) => {
  const errors: string[] = []
  const projectName = `E2E Workspace ${Date.now().toString(36)}`
  const areaName = `e2e_area_${Date.now().toString(36)}`
  page.on('pageerror', (e) => errors.push(String(e)))
  await english(page)
  await page.goto('/projects')
  await page.getByTestId('project-new').click()
  await expect(page.getByRole('dialog', { name: 'New project' })).toBeVisible()
  await page.getByTestId('project-form-name').fill(projectName)
  await page.getByTestId('project-form-submit').click()
  await expect(page.getByTestId('project-title')).toHaveText(projectName)
  await page.getByTestId('project-add-area').click()
  await expect(page).toHaveURL(/\/study-area/)
  await page.getByTestId('tab-draw').click()

  // numeric entry (keyboard alternative to drawing); the proposal shows the simulated rectangle before saving
  await input(page, 'num-lat').fill('33.3')
  await input(page, 'num-lon').fill('44.37')
  await input(page, 'num-width').fill('600')
  await input(page, 'num-height').fill('500')
  await input(page, 'new-name').fill(areaName)
  await expect(page.getByTestId('proposal-rectangle')).toContainText('600.0 × 500.0 m')
  await page.getByTestId('create-area').click()

  // the new area is active; its data tab offers an import
  await expect(page.getByTestId('snapshot-file')).toBeVisible()
  await page.getByTestId('snapshot-file').setInputFiles(`${fixtures}/tiny.json`)
  await page.getByTestId('snapshot-upload').click()
  await expect(page.getByTestId('snapshot-present')).toContainText(areaName)

  await page.getByTestId('build-start').click()
  await expect(page.getByTestId('build-card')).toHaveAttribute('data-state', 'completed', { timeout: 90_000 })
  const importState = async () => {
    const response = await request.get('/api/v1/study-areas/builds', { params: { area: areaName, limit: 10 } })
    expect(response.ok()).toBe(true)
    const builds = (await response.json()) as { database_import: { state: string } | null }[]
    return builds[0]?.database_import?.state ?? null
  }
  await expect.poll(importState, { timeout: 90_000 }).toBe('completed')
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
