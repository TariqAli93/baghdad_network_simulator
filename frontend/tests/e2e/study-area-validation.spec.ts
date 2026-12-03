import { type Page } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Live validation of a new study area (A6) on any studio: the proposal (POST /api/v1/study-areas/proposal) writes
 * nothing, so this runs against the real repository too. The simulated rectangle is shown before saving; refusals
 * disable "Create"; overlaps with configured areas are warnings, and so are the recommended size limits (owner's
 * request of 2026-12-01: any area size can be created; the resources of a run are checked when it is started).
 */
async function english(page: Page): Promise<void> {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
}
const input = (page: Page, id: string) => page.getByTestId(id).locator('input').first()

test('the enclosing rectangle, refusals and overlap warnings are shown while typing', async ({ page }) => {
  await english(page)
  await page.goto('/study-area')
  await page.getByTestId('tab-draw').click()
  await input(page, 'num-lat').fill('33.328')
  await input(page, 'num-lon').fill('44.4085')
  await input(page, 'num-width').fill('1000')
  await input(page, 'num-height').fill('1000')
  await input(page, 'new-name').fill('overlap_check')
  const proposal = page.getByTestId('proposal')
  await expect(page.getByTestId('proposal-rectangle')).toContainText('1000.0 × 1000.0 m')
  await expect(proposal.locator('[data-code="overlaps_area"]').first()).toBeVisible()
  await expect(page.getByTestId('create-area')).toBeEnabled()

  // size limits are warnings: Create stays available
  await input(page, 'num-width').fill('50')
  await expect(proposal.locator('[data-code="too_small"]')).toBeVisible()
  await expect(page.getByTestId('create-area')).toBeEnabled()

  await input(page, 'num-width').fill('5000')
  await expect(proposal.locator('[data-code="too_large"]')).toBeVisible()
  await expect(page.getByTestId('create-area')).toBeEnabled()
  // a refusal (an invalid name) disables it
  await input(page, 'num-width').fill('1000')
  await input(page, 'new-name').fill('Bad Name')
  await expect(proposal.locator('[data-code="name_invalid"]')).toBeVisible()
  await expect(page.getByTestId('create-area')).toBeDisabled()
})

test('the Arabic interface shows the same proposal right to left', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'ar' })))
  await page.goto('/study-area')
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await page.getByTestId('tab-draw').click()
  // the form starts empty (no silent default centre or size)
  await input(page, 'num-lat').fill('33.328')
  await input(page, 'num-lon').fill('44.4085')
  await input(page, 'num-width').fill('800')
  await input(page, 'num-height').fill('1000')
  await expect(page.getByTestId('proposal-rectangle')).toContainText('800.0 × 1000.0 m')
})
