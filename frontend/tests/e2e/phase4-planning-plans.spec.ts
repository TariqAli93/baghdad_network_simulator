import { type APIRequestContext } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Phase 4 Network Planning in the browser: a saved site plan with its rule, per-band results, selection history,
 * "sites vs frequency" (greedy, not a minimum), the uncovered map, and the re-evaluation from the cache: with the
 * recorded values it reproduces the recorded network and is no sensitivity case; a changed load is labelled one.
 * Read-only: re-evaluation reads the path-gain cache, nothing is traced or written. Run against a studio server with
 * its own data folder (BNS_STUDIO_URL; BNS_STUDIO_DATA, BNS_EXPERIMENTS_DIR temporary, BNS_STUDIO_AUTO_IMPORT=0).
 */
const SHOTS = process.env.BNS_E2E_SHOTS

async function firstPlan(request: APIRequestContext) {
  const body = (await (await request.get('/api/v1/planning/plans')).json()) as { plans: { run_id: string; area: string; bands: { scenario_id: string; selected: string[]; final: { coverage_fraction: number } }[] }[] }
  return body.plans
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
})

test('a saved plan shows its rule, history, sites vs frequency and the uncovered map', async ({ page, request }) => {
  const plans = await firstPlan(request)
  test.skip(!plans.length, 'no saved site plan on this computer')
  await page.goto('/planning')
  await expect(page.getByTestId('plan-rule')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('plan-rule')).toContainText('Minimum roof height')

  await page.getByTestId('plan-tabs').locator('[data-value="history"]').click()
  await expect(page.getByTestId('plan-history')).toContainText('Every candidate evaluated at every step')
  await expect(page.getByTestId('plan-history-download')).toBeVisible()
  const download = page.waitForEvent('download')
  await page.getByTestId('plan-history-download').click()
  expect((await download).suggestedFilename()).toBe('selection_history.csv')

  await page.getByTestId('plan-tabs').locator('[data-value="frequency"]').click()
  await expect(page.getByTestId('sites-vs-frequency-method')).toHaveText('greedy, not a minimum')
  await expect(page.getByTestId('sites-vs-frequency').locator('svg').first()).toBeVisible()
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/planning-frequency.png` })

  // the uncovered map: the core's mask, with its own legend
  await page.getByRole('button', { name: 'Planning grid' }).click()
  await page.getByRole('listitem').filter({ hasText: 'Uncovered outdoor cells' }).click()
  await expect(page.getByTestId('uncovered-legend')).toBeVisible({ timeout: 20_000 })
})

test('re-evaluation from the cache reproduces the recorded plan; a changed load is a sensitivity case', async ({ page, request }) => {
  const plans = await firstPlan(request)
  test.skip(!plans.length, 'no saved site plan on this computer')
  await page.goto('/planning')
  await page.getByTestId('plan-tabs').locator('[data-value="reevaluate"]').click()
  await expect(page.getByTestId('reeval-reproduction')).toContainText('reproduces all', { timeout: 30_000 })

  const evaluated = page.waitForResponse((r) => r.url().endsWith('/api/v1/planning/reevaluate') && r.request().method() === 'POST')
  await page.getByTestId('reeval-run').click()
  const body = (await (await evaluated).json()) as { network: { coverage_fraction: number }; sensitivity: boolean; scenario: string; run_id: string }
  expect(body.sensitivity).toBe(false)
  const plan = plans.find((p) => p.run_id === body.run_id)!
  expect(body.network.coverage_fraction).toBe(plan.bands.find((b) => b.scenario_id === body.scenario)!.final.coverage_fraction)
  await expect(page.getByTestId('reeval-result')).toBeVisible()
  await expect(page.getByTestId('reeval-sensitivity')).toHaveCount(0)

  // a different load: labelled a sensitivity case by the backend
  await page.getByTestId('reeval-load').fill('0.5')
  await page.getByTestId('reeval-load').press('Enter')                     // the field commits on Enter or on leaving it
  await expect(page.getByTestId('reeval-sensitivity-note')).toBeVisible()
  await page.getByTestId('reeval-run').click()
  await expect(page.getByTestId('reeval-sensitivity')).toContainText('interference_activity')
  await page.getByTestId('reeval-on-map').check()
  await expect(page.getByTestId('plan-map-source')).toContainText('Re-evaluation from the cache')
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/planning-reevaluate.png` })

  // a value outside the core's range is never sent
  await page.getByTestId('reeval-load').fill('1.5')
  await page.getByTestId('reeval-load').press('Enter')
  await expect(page.getByTestId('reeval-run')).toBeDisabled()
})

test('a script multi-site run of the project can be re-evaluated from the Planning screen', async ({ page, request }) => {
  const plans = await firstPlan(request)
  const runs = (await (await request.get('/api/v1/runs')).json()) as { run_id: string; kind: string; source: string; invalid: boolean; area: string | null }[]
  const network = runs.find((r) => r.kind === 'multi_site' && r.source === 'script' && !r.invalid && r.area === plans[0]?.area)
  test.skip(!plans.length || !network, 'no script multi-site run in the project of a saved plan')
  await page.goto('/planning')
  await page.getByTestId('plan-tabs').locator('[data-value="reevaluate"]').click()
  await page.getByTestId('reeval-source').click()
  const defaults = page.waitForResponse((r) => r.url().includes('/api/v1/planning/runs/multi_site') && r.url().includes('/reevaluation/'))
  await page.locator('.v-overlay__content').getByRole('option').nth(1).click()
  const answer = await defaults
  expect(answer.status()).toBe(200)
  await expect(page.getByTestId('reeval-reproduction')).toBeVisible({ timeout: 30_000 })
  await page.getByTestId('reeval-run').click()
  await expect(page.getByTestId('reeval-result')).toBeVisible({ timeout: 30_000 })
})
