import { expect, test } from './fixtures'

import { openStage, resultsView } from './studio-helpers'

/**
 * Phase 4 integration in the Studio: the automatic planning (features/planning/AutoPlan.vue) in the results drawer
 * and the source of a radio value (features/reports/SourcePanel.vue) from the settings. Read-only: the demonstration
 * experiment has one station, so the planning states why it needs two; nothing is saved.
 */
test('the Studio offers automatic planning and the source of each radio value', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toBeVisible({ timeout: 20_000 })

  await resultsView(page, 'autoplan')
  const plan = page.getByTestId('studio-autoplan').getByTestId('auto-plan')
  await expect(plan).toBeVisible()
  await expect(plan).not.toHaveAttribute('data-state', '', { timeout: 20_000 })
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false') // looking changes nothing

  await openStage(page, 'simulate')
  await page.getByTestId('source-noise_figure_db').click()
  const dialog = page.getByTestId('source-dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('noise_figure_db', { timeout: 20_000 })
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(page.getByTestId('source-rain_rate_mm_h')).toHaveCount(0) // rain: a sensitivity case, not a parameter
})

test('keeping an automatic plan in the Studio is one undoable edit', async ({ page, request }) => {
  test.setTimeout(120_000)
  const headers = { 'X-CSRF-Token': ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token }
  const listed = (await (await request.get('/api/v1/experiments')).json()) as { experiment_id: string; carriers: { id: string; selected: boolean }[] }[]
  let pick: { id: string; carrier: string } | null = null
  for (const e of listed) {
    const config = ((await (await request.get(`/api/v1/experiments/${e.experiment_id}`)).json()) as { config: Record<string, unknown> }).config
    for (const c of e.carriers.filter((x) => x.selected)) {
      const r = await request.post('/api/v1/planning/auto/status', { headers, data: { config, carrier: c.id } })
      const s = r.status() === 200 ? ((await r.json()) as { available: boolean; complete: boolean }) : null
      if (s?.available && s.complete) {
        pick = { id: e.experiment_id, carrier: c.id }
        break
      }
    }
    if (pick) break
  }
  test.skip(!pick, 'no experiment with two or more fully cached stations on one carrier on this server')
  await page.addInitScript((id) => {
    localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' }))
    sessionStorage.setItem('bns-studio.experiment', id)
  }, pick!.id)
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false', { timeout: 20_000 })
  await page.locator(`[data-carrier="${pick!.carrier}"]`).first().click()
  await resultsView(page, 'autoplan')
  await page.getByTestId('auto-plan-run').click()
  await expect(page.getByTestId('auto-plan-result')).toBeVisible({ timeout: 60_000 })
  const applied = page.waitForResponse((r) => r.url().endsWith('/api/v1/planning/auto/apply'))
  await page.getByTestId('auto-plan-keep').click()
  expect((await applied).status()).toBe(200) // the patch applied by the core to the design as it is now
  await expect(page.getByTestId('studio-plan-note')).toHaveCount(0)
  const dirty = await page.getByTestId('dirty-state').getAttribute('data-dirty')
  if (dirty === 'true') {
    await page.keyboard.press('Control+z') // one undoable edit
    await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  } // a plan that keeps every station as it is changes nothing
})
