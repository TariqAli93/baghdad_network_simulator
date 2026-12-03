import { type APIRequestContext } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Phase 4 Analysis › Comparison in the browser: one run (band table, CDFs from the core, network vs each site alone),
 * across runs from the route (?runs=a,b as the Projects screen links: the core's comparability check), the A/B
 * difference layer (drawn on one grid, refused by the core when the grids differ) and the recorded analyses
 * (TR 38.901 RMSE, sensitivity, height sensitivity, limitations). Read-only.
 */
const SHOTS = process.env.BNS_E2E_SHOTS

interface RunItem {
  run_id: string
  kind: string
  invalid: boolean
  sites: number
  carriers: { id: string }[]
  profile: string | null
  area: string | null
}

async function networkRuns(request: APIRequestContext): Promise<RunItem[]> {
  return ((await (await request.get('/api/v1/runs')).json()) as RunItem[]).filter((r) => r.kind === 'multi_site' && !r.invalid)
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
})

test('?runs=a,b opens the across-runs view with the core’s comparability check', async ({ page, request }) => {
  const runs = await networkRuns(request)
  test.skip(runs.length < 2, 'fewer than two network runs')
  const [a, b] = [runs[0]!, runs[1]!]
  const expected = (await (await request.get('/api/v1/analysis/compare', { params: { runs: `${a.run_id},${b.run_id}` } })).json()) as { comparable: boolean; pairs: { differences: string[] }[] }
  await page.goto(`/analysis/comparison?runs=${encodeURIComponent(a.run_id)},${encodeURIComponent(b.run_id)}`)
  await expect(page.getByTestId('comparison-runs')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('runs-comparable')).toHaveAttribute('data-comparable', String(expected.comparable))
  if (!expected.comparable) await expect(page.getByTestId('runs-differences').first()).not.toHaveText('nothing')
  await expect(page.getByTestId('comparison-runs').locator('svg').first()).toBeVisible()
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/analysis-runs.png` })
})

test('one run: band table, the core’s CDFs and the network against each site alone', async ({ page, request }) => {
  const runs = (await networkRuns(request)).filter((r) => r.sites > 1 && r.carriers.length > 1)
  test.skip(!runs.length, 'no multi-site run with several sites and carriers')
  const run = runs[0]!
  const cdf = page.waitForResponse((r) => r.url().includes(`/api/v1/analysis/runs/${encodeURIComponent(run.run_id)}/cdf/`) && r.url().endsWith('/sinr_db'))
  await page.goto(`/analysis/comparison?run=${encodeURIComponent(run.run_id)}`)
  const body = (await (await cdf).json()) as { rule: string; floored: number }
  expect(body.rule).toContain('-40 dB')
  await expect(page.getByTestId('run-network')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('run-network')).toContainText('Network vs each site alone')
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/analysis-single.png`, fullPage: true })
})

test('A/B: the difference layer is the core’s on one grid and refused when the grids differ', async ({ page, request }) => {
  const runs = await networkRuns(request)
  let same: [RunItem, RunItem, string] | null = null
  let differ: [RunItem, RunItem, string] | null = null
  for (let i = 0; i < runs.length && (!same || !differ); i++) {
    for (let j = i + 1; j < runs.length && (!same || !differ); j++) {
      const common = runs[i]!.carriers.map((c) => c.id).find((c) => runs[j]!.carriers.some((x) => x.id === c))
      if (!common) continue
      const r = await request.get('/api/v1/analysis/difference/meta', { params: { a: runs[i]!.run_id, b: runs[j]!.run_id, carrier_a: common, carrier_b: common, layer: 'sinr_db' } })
      if (r.status() === 200 && !same) same = [runs[i]!, runs[j]!, common]
      if (r.status() === 409 && !differ) differ = [runs[i]!, runs[j]!, common]
    }
  }
  test.skip(!same && !differ, 'no pair of runs with a common carrier')
  if (same) {
    await page.goto(`/analysis/comparison?mode=ab&a=${encodeURIComponent(same[0].run_id)}&b=${encodeURIComponent(same[1].run_id)}`)
    await expect(page.getByTestId('ab-grid-state')).toHaveAttribute('data-compatible', 'true', { timeout: 30_000 })
    await expect(page.getByTestId('ab-diff-info')).toContainText('Colour limit')
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/analysis-ab-same.png` })
  }
  if (differ) {
    await page.goto(`/analysis/comparison?mode=ab&a=${encodeURIComponent(differ[0].run_id)}&b=${encodeURIComponent(differ[1].run_id)}`)
    await expect(page.getByTestId('ab-diff-refused')).toContainText('receiver grids differ', { timeout: 30_000 })
    await expect(page.getByTestId('ab-grid-state')).toHaveAttribute('data-compatible', 'false')
    await expect(page.getByTestId('ab-core-differences')).toContainText('receiver grid')
  }
})

test('recorded analyses: TR 38.901 RMSE, sensitivity, height sensitivity and limitations', async ({ page }) => {
  await page.goto('/analysis/comparison?mode=recorded')
  await expect(page.getByTestId('recorded-analyses')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('recorded-limitations').locator('li')).toHaveCount(7)
  await expect(page.getByTestId('recorded-heights')).toContainText('not the SINR coverage')
  await expect(page.getByTestId('recorded-sensitivity')).toBeVisible()
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/analysis-recorded.png`, fullPage: true })
})
