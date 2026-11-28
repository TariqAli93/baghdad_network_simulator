import { expect, test, type Page } from '@playwright/test'

/**
 * Live validation of a new study area (A6) on any studio: the proposal (POST /api/v1/study-areas/proposal) writes
 * nothing, so this runs against the real repository too. The simulated rectangle is shown before saving; refusals
 * disable "Create"; overlaps with configured areas are warnings.
 */
async function english(page: Page): Promise<void> {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' })))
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

  await input(page, 'num-width').fill('50')
  await expect(proposal.locator('[data-code="too_small"]')).toBeVisible()
  await expect(page.getByTestId('create-area')).toBeDisabled()

  await input(page, 'num-width').fill('5000')
  await expect(proposal.locator('[data-code="too_large"]')).toBeVisible()
  await input(page, 'num-width').fill('1000')
  await input(page, 'new-name').fill('Bad Name')
  await expect(proposal.locator('[data-code="name_invalid"]')).toBeVisible()
  await expect(page.getByTestId('create-area')).toBeDisabled()
})

test('the Arabic interface shows the same proposal right to left', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'ar' })))
  await page.goto('/study-area')
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await page.getByTestId('tab-draw').click()
  await input(page, 'num-width').fill('800')
  await expect(page.getByTestId('proposal-rectangle')).toContainText('800.0 × 1000.0 m')
})
