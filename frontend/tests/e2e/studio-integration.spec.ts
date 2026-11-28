import { expect, test } from '@playwright/test'

/**
 * Phase 4 integration in the Studio: the automatic planning (features/planning/AutoPlan.vue) in the results drawer
 * and the source of a radio value (features/reports/SourcePanel.vue) from the settings. Read-only: the demonstration
 * experiment has one station, so the planning states why it needs two; nothing is saved.
 */
test('the Studio offers automatic planning and the source of each radio value', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' })))
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toBeVisible({ timeout: 20_000 })

  await page.getByTestId('tab-autoplan').click()
  const plan = page.getByTestId('studio-autoplan').getByTestId('auto-plan')
  await expect(plan).toBeVisible()
  await expect(plan).not.toHaveAttribute('data-state', '', { timeout: 20_000 })
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false') // looking changes nothing

  await page.getByTestId('tab-settings').click()
  await page.getByTestId('source-noise_figure_db').click()
  const dialog = page.getByTestId('source-dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('noise_figure_db', { timeout: 20_000 })
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(page.getByTestId('source-rain_rate_mm_h')).toHaveCount(0) // rain: a sensitivity case, not a parameter
})
