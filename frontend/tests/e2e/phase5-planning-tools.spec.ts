import { readdirSync, readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { type APIRequestContext } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Phase 5 Network Planning: the genetic algorithm seeded with the greedy on a saved plan (in the browser: both arms on
 * the same candidates, never worse than the greedy, labelled a heuristic; reproducible with the seed), the
 * line-of-sight profile from a plan's site to a point clicked on the map, and, through the API the Studio's
 * DistributePanel uses, the hexagonal station distribution and the Poisson-disk candidate pool of a design, and the
 * genetic algorithm over a design's cached stations. The designs are the repository's saved experiments, read from disk
 * and sent unsaved. Read-only: cached path gain only, nothing is traced or written. Run against a studio server with
 * its own data folder (BNS_STUDIO_URL; BNS_STUDIO_DATA, BNS_EXPERIMENTS_DIR temporary, BNS_STUDIO_AUTO_IMPORT=0).
 */
const here = dirname(fileURLToPath(import.meta.url))
// the experiments of the server under test (playwright.config.ts sets it to the seeded workspace's folder)
const EXPERIMENTS = process.env.BNS_EXPERIMENTS_DIR ?? resolve(here, '..', '..', '..', 'outputs', 'experiments')
const SHOTS = process.env.BNS_E2E_SHOTS

type Config = Record<string, unknown> & { stations: Record<string, unknown>[]; area?: string }

async function token(request: APIRequestContext): Promise<string> {
  return ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
}

function savedDesigns(): Config[] {
  try {
    return readdirSync(EXPERIMENTS)
      .filter((f) => f.endsWith('.json'))
      .map((f) => JSON.parse(readFileSync(resolve(EXPERIMENTS, f), 'utf-8')) as Config)
      .filter((c) => Array.isArray(c.stations))
  } catch {
    return []
  }
}

async function plans(request: APIRequestContext) {
  return ((await (await request.get('/api/v1/planning/plans')).json()) as { plans: { run_id: string; bands: { scenario_id: string; target: number | null }[] }[] }).plans
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
})

test('the genetic algorithm is compared with the greedy on the plan shown, and is reproducible', async ({ page, request }) => {
  test.setTimeout(120_000)
  test.skip(!(await plans(request)).length, 'no saved site plan on this computer')
  await page.goto('/planning')
  await expect(page.getByTestId('plan-rule')).toBeVisible({ timeout: 20_000 })
  await page.getByTestId('plan-tabs').locator('[data-value="genetic"]').click()
  const panel = page.getByTestId('plan-genetic')
  await expect(panel).toContainText('no optimality guarantee')
  await page.getByTestId('ga-run').click()
  const result = page.getByTestId('ga-result')
  await expect(result).toBeVisible({ timeout: 60_000 })
  expect(['better', 'same']).toContain(await result.getAttribute('data-verdict'))
  await expect(page.getByTestId('ga-row-greedy')).toBeVisible()
  await expect(page.getByTestId('ga-row-genetic')).toBeVisible()
  await expect(result).toContainText('Seed 42')
  await expect(result).toContainText(/custom experiment/i)
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/planning-genetic.png` })

  // the same request twice: the same selection and convergence (fixed seed)
  const headers = { 'X-CSRF-Token': await token(request) }
  const plan = (await plans(request))[0]!
  const band = plan.bands.find((b) => b.scenario_id === 'nr_28000') ?? plan.bands[0]!
  const body = { run_id: plan.run_id, scenario: band.scenario_id, target: 1.0, seed: 7 }
  const a = (await (await request.post('/api/v1/planning/genetic', { headers, data: body })).json()) as { genetic: { selected: string[]; history: number[]; fitness: number }; greedy: { fitness: number } }
  const b = (await (await request.post('/api/v1/planning/genetic', { headers, data: body })).json()) as typeof a
  expect(b.genetic.selected).toEqual(a.genetic.selected)
  expect(b.genetic.history).toEqual(a.genetic.history)
  expect(a.genetic.fitness).toBeLessThanOrEqual(a.greedy.fitness)
})

test('the line-of-sight profile runs from a selected site to a point clicked on the map', async ({ page, request }) => {
  test.setTimeout(90_000)
  test.skip(!(await plans(request)).length, 'no saved site plan on this computer')
  await page.goto('/planning')
  await expect(page.getByTestId('plan-rule')).toBeVisible({ timeout: 20_000 })
  await page.getByTestId('plan-tabs').locator('[data-value="profile"]').click()
  await expect(page.getByTestId('los-profile-empty')).toContainText('Select a site')
  // a site: the first step of the greedy curve (the table focuses the map on it)
  await page.getByTestId('plan-tabs').locator('[data-value="curve"]').click()
  await page.getByTestId('plan-step').first().click()
  const canvas = page.locator('.studio-map canvas').first()
  await expect(canvas).toBeVisible()
  await page.waitForTimeout(800)                                   // the map eases to the site
  const box = (await canvas.boundingBox())!
  // the map runs under the sheets (Atlas): click a point of the free map above the planning tools sheet
  await canvas.click({ position: { x: box.width / 2 + 120, y: box.height / 2 - 120 } })
  await page.getByTestId('plan-tabs').locator('[data-value="profile"]').click()
  const profile = page.getByTestId('los-profile')
  await expect(profile).not.toHaveAttribute('data-verdict', 'none', { timeout: 30_000 })
  expect(['clear', 'fresnel', 'blocked']).toContain(await profile.getAttribute('data-verdict'))
  await expect(page.getByTestId('los-profile-verdict')).toBeVisible()
  await expect(profile).toContainText('Geometry only')
  await expect(profile.locator('svg, canvas').first()).toBeVisible()
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/planning-profile.png` })
})

test('a design gets a hexagonal distribution on eligible roofs and a Poisson-disk pool; nothing is saved', async ({ request }) => {
  test.setTimeout(120_000)
  const headers = { 'X-CSRF-Token': await token(request) }
  let config: Config | null = null
  for (const c of savedDesigns()) {
    const r = await request.post('/api/v1/planning/candidates', { headers, data: { config: c } })
    if (r.status() === 200) {
      config = c
      break
    }
  }
  test.skip(!config, 'no saved experiment on a dataset with a scene')
  const before = (await (await request.get('/api/v1/experiments')).json()) as unknown
  const r = await request.post('/api/v1/planning/distribute', { headers, data: { config, carrier: 'nr_28000', model: 'UMa', los: false } })
  expect(r.status()).toBe(200)
  const d = (await r.json()) as { radius_m: number; spacing_m: number; radius: { model: string; los: boolean; h_bs_m: number }; stations: { station_id: string; meets_site_rule: boolean; origin: string; mount: string }[]; added: number; unplaced: number; points: unknown[]; note: string }
  expect(d.radius.model).toBe('UMa')
  expect(d.radius.h_bs_m).toBe(25)
  expect(d.spacing_m).toBeCloseTo(Math.sqrt(3) * d.radius_m, 6)
  expect(d.added + d.unplaced).toBe(d.points.length)
  for (const s of d.stations) {
    expect(s.mount).toBe('rooftop')
    expect(s.meets_site_rule).toBe(true)
    expect(s.origin).toBe('plan')
  }
  const existing = new Set(config!.stations.map((s) => String(s.station_id)))
  expect(d.stations.some((s) => existing.has(s.station_id))).toBe(false)
  expect(d.note).toContain('not an optimised or minimal set')
  // a higher frequency gives a smaller radius with the same model
  const low = (await (await request.post('/api/v1/planning/distribute', { headers, data: { config, carrier: 'nr_3500', model: 'UMa', los: false } })).json()) as { radius_m: number }
  expect(low.radius_m).toBeGreaterThan(d.radius_m)

  const pool = (await (await request.post('/api/v1/planning/candidates', { headers, data: { config } })).json()) as { count: number; eligible: number; target_range: number[]; in_range: boolean; min_spacing_m: number; rule_spacing_m: number }
  expect(pool.target_range).toEqual([20, 40])
  expect(pool.min_spacing_m).toBe(pool.rule_spacing_m)
  expect(pool.count).toBeLessThanOrEqual(pool.eligible)
  const wider = (await (await request.post('/api/v1/planning/candidates', { headers, data: { config, min_spacing_m: pool.min_spacing_m * 2 } })).json()) as { count: number }
  expect(wider.count).toBeLessThanOrEqual(pool.count)
  expect(await (await request.get('/api/v1/experiments')).json()).toEqual(before)          // nothing saved
})

test('the genetic algorithm over a design refuses missing traces and keeps a cached selection as a patch', async ({ request }) => {
  test.setTimeout(180_000)
  const headers = { 'X-CSRF-Token': await token(request) }
  let config: Config | null = null
  let carrier: string | null = null
  let missingConfig: Config | null = null
  let missingCarrier: string | null = null
  for (const c of savedDesigns().filter((x) => x.stations.length > 1)) {
    for (const id of ['nr_3500', 'lte_1800', 'nr_28000', 'c6g_8000', 'c6g_15000']) {
      const r = await request.post('/api/v1/planning/auto/status', { headers, data: { config: c, carrier: id } })
      if (r.status() !== 200) break
      const s = (await r.json()) as { available: boolean; complete: boolean }
      if (s.available && s.complete && !config) {
        config = c
        carrier = id
      } else if (s.available && !s.complete && !missingConfig) {
        missingConfig = c
        missingCarrier = id
      }
    }
    if (config && missingConfig) break
  }
  if (missingConfig) {
    const r = await request.post('/api/v1/planning/auto/genetic', { headers, data: { config: missingConfig, carrier: missingCarrier, target: 0.95 } })
    expect(r.status()).toBe(409)
    expect(((await r.json()) as { error: { code: string } }).error.code).toBe('traces_missing')
  }
  test.skip(!config, 'no saved experiment with two cached stations on one carrier')
  const r = await request.post('/api/v1/planning/auto/genetic', { headers, data: { config, carrier, target: 0.95, generations: 20 } })
  expect(r.status()).toBe(200)
  const g = (await r.json()) as { genetic: { selected: string[]; fitness: number; method: string; params: { seed: number } }; greedy: { fitness: number }; patch: Record<string, Record<string, boolean>>; classification: { configuration: string } }
  expect(g.genetic.fitness).toBeLessThanOrEqual(g.greedy.fitness)
  expect(g.genetic.method).toContain('no optimality guarantee')
  expect(g.genetic.params.seed).toBe(42)
  expect(Object.entries(g.patch).filter(([, v]) => v[carrier!]).map(([k]) => k).sort()).toEqual([...g.genetic.selected].sort())
  expect(['Custom Experiment', 'Configuration not recorded']).toContain(g.classification.configuration)
})
