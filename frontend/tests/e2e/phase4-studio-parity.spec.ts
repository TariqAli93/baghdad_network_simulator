import { type APIRequestContext, type Page, type Route } from '@playwright/test'
import { expect, test } from './fixtures'

import { field, openStage, resultsView } from './studio-helpers'

/**
 * Phase 4, Simulation Studio parity, against a studio server with its own data folder and a temporary experiments
 * folder holding a copy of the demonstration experiment (BNS_STUDIO_DATA, BNS_EXPERIMENTS_DIR,
 * BNS_STUDIO_AUTO_IMPORT=0; docs/web-studio/phase4-studio-projects.md). No simulation is ever started: every job
 * request is answered by a mock in the browser (runs always land in the repository's outputs/runs). Experiments created
 * here are deleted through the API at the end (the core's recoverable delete).
 */
const DEMO = 'demo-research-baseline-network'
const DEMO_RUN = 'multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-20261127T162816Z'
const created: string[] = []

async function token(request: APIRequestContext): Promise<string> {
  return ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
}

async function english(page: Page): Promise<void> {
  await page.addInitScript(() => {
    localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' }))
    sessionStorage.setItem('bns-studio.experiment', 'demo-research-baseline-network')
  })
}

/**
 * Never start a simulation: POST /jobs is answered here with a queued job (and the request is recorded); with
 * `running`, the job list answers one running job of the demonstration experiment.
 */
async function mockJobs(page: Page, sent: unknown[], running = { on: false }): Promise<void> {
  await page.route((url) => url.pathname === '/api/v1/jobs', async (route: Route) => {
    if (route.request().method() === 'POST') {
      sent.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, contentType: 'application/json', body: JSON.stringify(fakeJob('queued')) })
    }
    if (running.on) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([fakeJob('running')]) })
    return route.fallback()
  })
}

function fakeJob(state: string) {
  return {
    job_id: '01a2209d-4bbc-72e4-9688-f04b07de0fd5', kind: 'workspace_run', state, execution: state === 'running' ? 'Running' : 'Queued',
    experiment: { id: DEMO, name: 'demo' }, carriers: ['lte_1800'], coverage_target: 0.95, done: 1, total: 3, committed: 1, retries: 1,
    evaluating: false, current: { scenario: 'lte_1800', station: 'S1', sector: 2, bearing_deg: 120 }, attempts: [], elapsed_seconds: 42,
    remaining_seconds: 90, output_run: null, run_id: null, error: null, log_tail: ['PROGRESS 1/3 27.7 s'], input_hash: 'x', resumed_from: null,
    resumed_by: null, resumable: false, legacy_folder: null, pid: null, owner: null, created_at: '2026-11-28T10:00:00+00:00', started_at: '2026-11-28T10:00:01+00:00',
    finished_at: null, heartbeat_at: null, cancel_requested_at: null, revision: 1, checkpoints: [{ ts: 't', traces_committed: 1, cached: 0, to_trace: 3 }],
  }
}

async function openDemo(page: Page): Promise<void> {
  await english(page)
  await page.goto('/studio')
  await expect(page.locator('.studio-map canvas')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false', { timeout: 20_000 })
  await expect(page.getByTestId('result-state')).toHaveAttribute('data-kind', 'current', { timeout: 30_000 })
}

/** undo every edit (one step each) until the working copy is the saved experiment again */
async function undoAll(page: Page): Promise<void> {
  await page.locator('body').click({ position: { x: 5, y: 5 } })
  for (let i = 0; i < 12 && (await page.getByTestId('dirty-state').getAttribute('data-dirty')) === 'true'; i++) {
    await page.keyboard.press('Control+z')
    await page.waitForTimeout(150)
  }
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
}

test.afterAll(async ({ request }) => {
  const csrf = await token(request)
  for (const id of created) await request.delete(`/api/v1/experiments/${id}`, { headers: { 'X-CSRF-Token': csrf } })
})

test('template, apply to all, reset to the baseline and rule roofs are undoable edits computed by the core', async ({ page }) => {
  test.setTimeout(120_000)
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await openDemo(page)
  // the demonstration's stations as this server holds them (the committed file has S1; a working copy may have more)
  const stations = page.getByTestId('station-list').locator('[data-station]')
  await expect(stations.first()).toBeVisible({ timeout: 20_000 })
  const before = await stations.evaluateAll((els) => els.map((e) => e.getAttribute('data-station')))

  await openStage(page, 'area')
  await expect(page.getByTestId('synthetic-note')).toContainText('%')                 // the dataset's synthetic share
  const power = field(page, 'template-tx_power_dbm')
  await power.fill('40')
  await power.blur()
  const applied = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments/template'))
  await page.getByTestId('template-apply-all').click()
  expect((await applied).status()).toBe(200)
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'true')

  const reset = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments/reset'))
  await page.getByTestId('reset-baseline').click()
  const body = (await (await reset).json()) as { config: { profile: string; backend: string; template: { tx_power_dbm: number } } }
  expect([body.config.profile, body.config.backend]).toEqual(['standard', 'cpu'])
  expect(body.config.template.tx_power_dbm).not.toBe(40)                                // the baseline value again

  // rule roofs: S1..S2 from the site rule replace the stations; undo brings the demonstration's stations back
  await openStage(page, 'stations')
  await expect(page.getByTestId('rule-place')).toBeEnabled({ timeout: 20_000 })
  await field(page, 'rule-count').fill('2')
  const placed = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments/rule-stations'))
  await page.getByTestId('rule-place').click()
  const out = (await (await placed).json()) as { placed: number; stations: { origin: string }[] }
  expect(out.placed).toBe(2)
  expect(out.stations.map((s) => s.origin)).toEqual(['site rule', 'site rule'])
  await expect(page.getByTestId('station-list').locator('[data-station="S2"]')).toBeVisible()
  await expect(stations).toHaveCount(2)
  await undoAll(page)
  await expect.poll(() => stations.evaluateAll((els) => els.map((e) => e.getAttribute('data-station')))).toEqual(before)
  expect(errors).toEqual([])
})

test('traced k/n per station, CDFs of the evaluation and a dataset change', async ({ page }) => {
  test.setTimeout(120_000)
  await openDemo(page)
  await page.getByTestId('station-list').locator('[data-station="S1"]').click()
  const traced = page.getByTestId('station-traced')
  await expect(traced).toBeVisible({ timeout: 20_000 })
  const jobs = Number(await traced.getAttribute('data-jobs'))
  expect(jobs).toBeGreaterThan(0)
  expect(await traced.getAttribute('data-cached')).toBe(String(jobs))                  // current: every trace cached

  // the CDF of the design's evaluation (the run's function, from the cache)
  await resultsView(page, 'cdf')
  const cdf = page.getByTestId('cdf-sinr')
  await expect(cdf).toHaveAttribute('data-source', 'design')
  expect(Number(await cdf.getAttribute('data-carriers'))).toBeGreaterThan(0)

  // another variant: the station is re-bound to its building there (or reported as dropped)
  await openStage(page, 'area')
  await page.getByTestId('dataset-variant').click()
  const options = page.locator('.v-overlay-container .v-list-item')
  const count = await options.count()
  test.skip(count < 2, 'only one dataset of the study district')
  const changed = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments/dataset'))
  await options.filter({ hasNotText: 'synthetic_urban-seed42+fp_3d_globfp' }).first().click()
  const answer = (await (await changed).json()) as { dropped: string[]; config: { variant: string } }
  expect(answer.config.variant).not.toBe('synthetic_urban-seed42+fp_3d_globfp')
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'true')
  await undoAll(page)
})

test('simulate passes the coverage target; a running job shows its progress and cancels through the job API', async ({ page }) => {
  test.setTimeout(120_000)
  const sent: unknown[] = []
  const running = { on: false }
  await mockJobs(page, sent, running)
  await openDemo(page)
  await page.getByTestId('simulate').click()
  await expect(page.getByTestId('simulate-target')).toContainText('%')
  await page.getByTestId('simulate-start').click()
  await expect.poll(() => sent.length).toBe(1)
  const req = sent[0] as { experiment_id: string; carriers: string[]; coverage_target: number }
  expect(req.experiment_id).toBe(DEMO)
  expect(req.carriers.length).toBeGreaterThan(0)
  expect(req.coverage_target).toBeGreaterThan(0)

  // a running job of this experiment (mocked list): band, station, sector, bearing; counts; Cancel
  const cancelled: string[] = []
  running.on = true
  await page.route('**/api/v1/jobs/*/cancel', async (route) => {
    cancelled.push(route.request().url())
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(fakeJob('cancelling')) })
  })
  await page.reload()
  const progress = page.getByTestId('run-progress')
  await expect(progress).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('run-current')).toContainText('S1')
  await expect(page.getByTestId('run-current')).toContainText('120')
  await expect(page.getByTestId('run-counts')).toContainText('0 cached · 3 new · 1 committed · 2 left')
  await page.getByTestId('run-cancel').click()
  await expect.poll(() => cancelled.length).toBe(1)
})

test('a saved run opens as a new experiment with its job keys reproduced; duplicate as candidate 6G', async ({ page, request }) => {
  test.setTimeout(120_000)
  await openDemo(page)
  await openStage(page, 'stations')
  await page.getByTestId('reopen-pick').click()
  await page.locator('.v-overlay-container .v-list-item').filter({ hasText: '2026-11-27 16:28' }).first().click()
  await expect(page.getByTestId('reopen-ok')).toBeVisible({ timeout: 20_000 })
  const opened = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments/from-run') && r.request().method() === 'POST')
  await page.getByTestId('reopen-open').click()
  const w = (await (await opened).json()) as { experiment_id: string; reopen: { exact: boolean; recorded: number }; config: { origin: Record<string, string> } }
  created.push(w.experiment_id)
  expect(w.reopen.exact).toBe(true)
  expect(w.config.origin.opened_from_run).toBe(DEMO_RUN)
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  // its design is current at once: the run's traces are cached (or its recorded arrays are of exactly this design)
  await expect(page.getByTestId('result-state')).toHaveAttribute('data-kind', 'current', { timeout: 30_000 })

  await page.getByTestId('experiment-menu').click()
  await page.getByTestId('menu-from-template').click()                 // Phase 5: New > From template
  await page.getByTestId('menu-duplicate-6g').click()
  const dup = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments') && r.request().method() === 'POST')
  await page.getByTestId('name-submit').click()
  const copy = (await (await dup).json()) as { experiment_id: string; config: { carriers: { id: string; selected: boolean }[] } }
  created.push(copy.experiment_id)
  expect(copy.config.carriers.filter((c) => c.selected).map((c) => c.id)).toEqual(['c6g_8000', 'c6g_15000'])
  const d = (await (await request.get(`/api/v1/experiments/${copy.experiment_id}`)).json()) as { config: { origin: Record<string, string> } }
  expect(d.config.origin.duplicated_from).toBe(w.experiment_id)
})

test('review: CDF counts and share, every scientific figure of the result, candidate roofs, fit, report, mechanisms', async ({ page }) => {
  test.setTimeout(120_000)
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await openDemo(page)

  // the shown carrier's other figures, every deviation and the limitations (all from bns): the results' notes
  await resultsView(page, 'notes')
  await expect(page.getByTestId('carrier-details')).toBeVisible()
  await expect(page.getByTestId('detail-unreached')).toContainText('%')
  await expect(page.getByTestId('limitations').locator('li').first()).toBeVisible()

  // CDFs say their rule, what F is the share of and what was floored or left out
  await resultsView(page, 'cdf')
  await expect(page.getByTestId('cdf-sinr-rule')).toContainText('dB')
  await expect(page.getByTestId('cdf-sinr-note').first()).toContainText('outdoor cells')

  // candidate roofs of the site rule on the map; fit
  const roofs = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments/rule-roofs'))
  await page.getByTestId('toggle-candidates').click()
  const answer = (await (await roofs).json()) as { candidates: unknown[] }
  expect(answer.candidates.length).toBeGreaterThan(0)
  await expect(page.getByTestId('toggle-candidates')).toHaveAttribute('data-count', String(answer.candidates.length))
  await page.getByTestId('tool-fit').click()

  // the newest run's report from the experiment bar; the read-only mechanisms line
  await expect(page.getByTestId('experiment-report')).toHaveAttribute('href', /\/api\/v1\/runs\/.+\/report\?lang=en/)
  await openStage(page, 'area')
  await expect(page.getByTestId('mechanisms')).toContainText('Diffraction')
  expect(errors).toEqual([])
})
