import { expect, test } from './fixtures'

/**
 * Phase 3 (U5): the approximate placement preview in the Studio. Turned on, it estimates the open design from the
 * TR 38.901 model (POST /api/v1/preview, labelled approximate) and shows its badge; it never replaces the result
 * state or the inspector, and turning it off shows the design's own result again. Read-only: nothing is saved.
 */
test('the approximate preview is labelled, answered by the backend and never shown as a result', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toBeVisible({ timeout: 20_000 })

  const answered = page.waitForResponse((r) => r.url().endsWith('/api/v1/preview') && r.request().method() === 'POST')
  await page.getByTestId('preview-toggle').click()
  await expect(page.getByTestId('preview-toggle')).toHaveAttribute('aria-pressed', 'true')
  const response = await answered
  expect(response.status()).toBe(200)
  const body = (await response.json()) as { approximate: boolean; ray_traced: boolean; los_rule: string }
  expect(body.approximate).toBe(true)
  expect(body.ray_traced).toBe(false)

  const badge = page.getByTestId('preview-badge')
  await expect(badge).toBeVisible()
  await expect(badge).toContainText('Approximate preview')
  await expect(badge).toContainText(/Estimated in \d+ ms/, { timeout: 20_000 })
  // the design's own result state stays where it was: the preview never stands in for it
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')

  await page.getByTestId('preview-toggle').click()
  await expect(page.getByTestId('preview-toggle')).toHaveAttribute('aria-pressed', 'false')
  await expect(badge).toBeHidden()
})
