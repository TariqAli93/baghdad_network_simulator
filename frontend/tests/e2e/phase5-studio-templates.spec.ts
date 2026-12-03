import { type APIRequestContext, type Page } from '@playwright/test'
import { expect, test } from './fixtures'

import { field, openStage } from './studio-helpers'

/**
 * Phase 5, Studio: the WRC-27 band check as a live warning that never blocks (A6), and new experiments from templates
 * (A13: the research baseline and the recorded rain sensitivity cases, classified by bns). Against a studio server with
 * its own data folder and a temporary experiments folder holding a copy of the demonstration experiment. Nothing is
 * simulated; experiments created here are deleted through the API at the end.
 */
const created: string[] = []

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

test.afterAll(async ({ request }) => {
  const csrf = await token(request)
  for (const id of created) await request.delete(`/api/v1/experiments/${id}`, { headers: { 'X-CSRF-Token': csrf } })
})

test('a candidate 6G carrier moved outside the WRC-27 bands is a warning beside it, and Save and Simulate stay open', async ({ page }) => {
  test.setTimeout(120_000)
  await openDemo(page)
  await openStage(page, 'carriers')
  const row = page.getByTestId('carriers-panel').locator('li[data-carrier="c6g_8000"]')
  await expect(row).toBeVisible()
  await expect(page.getByTestId('carrier-wrc27').locator('[data-testid="issue-warning"]')).toHaveCount(0)
  // 8.45 GHz / 200 MHz: 8350-8550 MHz, beyond the studied 7750-8400 MHz
  await row.getByTestId('carrier-expand-c6g_8000').click()                  // its properties: frequency and bandwidth
  await row.locator('form input').nth(0).fill('8.45')
  await row.locator('form input').nth(1).fill('200')
  const edited = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments/carriers'))
  await row.locator('form button[type="submit"]').click()
  expect((await edited).status()).toBe(200)
  const warning = page.getByTestId('carrier-wrc27').locator('[data-testid="issue-warning"]')
  await expect(warning).toHaveCount(1, { timeout: 20_000 })
  await expect(warning).toContainText('8350')
  await expect(warning).toContainText('ITU-RES256')
  // a warning never blocks: Save and Simulate are open
  await expect(page.getByTestId('save')).toBeEnabled()
  await expect(page.getByTestId('simulate')).toBeEnabled()
})

test('new experiments from templates: the research baseline and a recorded rain case, classified by bns', async ({ page, request }) => {
  test.setTimeout(120_000)
  await openDemo(page)
  await page.getByTestId('experiment-menu').click()
  await page.getByTestId('menu-from-template').click()
  const list = page.getByTestId('template-list')
  await expect(list.getByTestId('template-research_baseline')).toContainText('Research Baseline')
  const rain = list.getByTestId('template-rain_rate_mm_h:18.6')
  await expect(rain).toContainText('18.6')
  await expect(rain).toContainText('Sensitivity Analysis')                  // the label bns gives it
  await rain.click()
  await expect(page.getByTestId('name-input').locator('input')).toHaveValue('Sensitivity: rain 18.6 mm/h')
  const answer = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments') && r.request().method() === 'POST')
  await page.getByTestId('name-submit').click()
  const body = (await (await answer).json()) as { experiment_id: string; config: { radio: Record<string, number>; origin: Record<string, string>; profile: string } }
  created.push(body.experiment_id)
  expect(body.config.radio.rain_rate_mm_h).toBe(18.6)
  expect(body.config.origin.template).toBe('rain_rate_mm_h:18.6')
  expect(body.config.profile).toBe('standard')
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  const detail = (await (await request.get(`/api/v1/experiments/${body.experiment_id}`)).json()) as { config: { name: string } }
  expect(detail.config.name).toBe('Sensitivity: rain 18.6 mm/h')
  await openStage(page, 'simulate')
  await expect(field(page, 'radio-rain_rate_mm_h')).toHaveValue('18.6')
})
