import { readdirSync } from 'node:fs'
import { join } from 'node:path'

import { type APIRequestContext, type Page, type Route } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Phase 4, Projects parity (legacy History and Research status), against a studio server with its own data folder and
 * a temporary experiments folder holding a copy of the demonstration experiment (BNS_EXPERIMENTS_DIR is set for this
 * process too). No simulation is ever started: job requests are answered by mocks in the browser. Experiments created
 * here are deleted through the API at the end.
 */
const EXPERIMENTS = process.env.BNS_EXPERIMENTS_DIR
const DEMO = 'demo-research-baseline-network'
const MONUMENT_RUN = 'multi_site-tahrir_bab_al_sharqi_v2-osm-preview-4sites-20261126T113044Z'
const created: string[] = []

async function token(request: APIRequestContext): Promise<string> {
  return ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
}

/** the Projects screen of the open project: the fixture opens the project of `projectArea` (the study district by default) */
async function projects(page: Page): Promise<void> {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
  await page.goto('/projects')
  // the project's experiments or runs show the page has loaded (Phase 7 gate B: the research status and the background
  // processes are studio-wide pages of the Projects index, opened by the tests that check them)
  await expect(page.locator(`[data-experiment="${DEMO}"], [data-run]`).first()).toBeVisible({ timeout: 20_000 })
}

function job(state: string) {
  return {
    job_id: '01a2209d-4bbc-72e4-9688-f04b07de0fd5', kind: 'workspace_run', state, execution: state === 'running' ? 'Running' : 'Queued',
    experiment: { id: DEMO, name: 'Demonstration' }, carriers: ['lte_1800'], coverage_target: 0.95, done: 1, total: 3, committed: 1, retries: 0,
    evaluating: false, current: null, attempts: [], elapsed_seconds: 10, remaining_seconds: 60, output_run: null, run_id: null, error: null,
    log_tail: ['WORKLOAD {"jobs": 3, "cached": 0, "to_trace": 3}', 'PROGRESS 1/3 27.7 s'], input_hash: 'x', resumed_from: null, resumed_by: null,
    resumable: false, legacy_folder: null, pid: null, owner: null, created_at: '2026-11-28T10:00:00+00:00', started_at: '2026-11-28T10:00:01+00:00',
    finished_at: null, heartbeat_at: null, cancel_requested_at: null, revision: 1, checkpoints: [],
  }
}

test.afterAll(async ({ request }) => {
  const csrf = await token(request)
  for (const id of created) await request.delete(`/api/v1/experiments/${id}`, { headers: { 'X-CSRF-Token': csrf } })
})

test('experiments: state, run again with its coverage target, rename, duplicate and delete to .deleted/', async ({ page, request }) => {
  test.setTimeout(120_000)
  const sent: { carriers: string[]; coverage_target?: number; experiment_id: string }[] = []
  await page.route((url) => url.pathname === '/api/v1/jobs', async (route: Route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    sent.push(route.request().postDataJSON())
    await route.fulfill({ status: 202, contentType: 'application/json', body: JSON.stringify(job('queued')) })
  })
  await projects(page)
  const row = page.locator(`[data-experiment="${DEMO}"]`)
  await expect(row.locator('[data-state]')).toHaveAttribute('data-state', /completed|ready/)

  // Run again: the saved experiment's selected carriers and the run's coverage target, then the Studio
  const listed = (await (await request.get('/api/v1/experiments')).json()) as { experiment_id: string; coverage_target: number; carriers: { id: string; selected: boolean }[] }[]
  const demo = listed.find((e) => e.experiment_id === DEMO)!
  await row.getByTestId('experiment-run-again').click()
  await expect.poll(() => sent.length).toBe(1)
  expect(sent[0]!.experiment_id).toBe(DEMO)
  expect(sent[0]!.carriers).toEqual(demo.carriers.filter((c) => c.selected).map((c) => c.id))
  expect(sent[0]!.coverage_target).toBe(demo.coverage_target)
  expect(demo.coverage_target).toBeGreaterThan(0)
  await expect(page).toHaveURL(/\/studio/)

  // duplicate (the core's copy), rename it, delete it to .deleted/
  await projects(page)
  await row.getByTestId('experiment-menu').click()
  await page.getByTestId('experiment-duplicate').click()
  const dup = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments') && r.request().method() === 'POST')
  await page.getByTestId('name-input').locator('input').fill(`E2E copy ${Date.now()}`)
  await page.getByTestId('name-submit').click()
  const copy = (await (await dup).json()) as { experiment_id: string }
  created.push(copy.experiment_id)
  const copyRow = page.locator(`[data-experiment="${copy.experiment_id}"]`)
  await expect(copyRow).toBeVisible()
  await copyRow.getByTestId('experiment-menu').click()
  await page.getByTestId('experiment-rename').click()
  await page.getByTestId('name-input').locator('input').fill('E2E renamed')
  await page.getByTestId('name-submit').click()
  await expect(copyRow).toContainText('E2E renamed')
  await copyRow.getByTestId('experiment-menu').click()
  await page.getByTestId('experiment-delete').click()
  await page.getByTestId('history-delete-confirm').click()
  await expect(copyRow).toHaveCount(0)
  created.pop()
  if (EXPERIMENTS) expect(readdirSync(join(EXPERIMENTS, '.deleted')).some((f) => f.startsWith(copy.experiment_id))).toBe(true)
  expect((await request.get(`/api/v1/experiments/${copy.experiment_id}`)).status()).toBe(404)
})

test('runs: compare two or more in Analysis, the report link, view in the Studio, open as an experiment', async ({ page }) => {
  test.setTimeout(120_000)
  await projects(page)
  const rows = page.locator('[data-run]')
  await expect(rows.first()).toBeVisible()
  const ids = [await rows.nth(0).getAttribute('data-run'), await rows.nth(1).getAttribute('data-run')] as string[]
  await expect(page.getByTestId('runs-compare')).toBeDisabled()
  await rows.nth(0).getByTestId('run-select').check()
  await rows.nth(1).getByTestId('run-select').check()
  await expect(rows.nth(0).getByTestId('run-report')).toHaveAttribute('href', `/api/v1/runs/${encodeURIComponent(ids[0]!)}/report?lang=en`)
  await page.getByTestId('runs-compare').click()
  await page.waitForURL(/\/analysis/)
  const runsParam = new URL(page.url()).searchParams.get('runs')
  expect(runsParam?.split(',')).toEqual(ids)

  // view a run in the Studio: the run's own stations and arrays
  await projects(page)
  await page.locator('[data-run]').first().getByTestId('run-view').click()
  await expect(page).toHaveURL(/\/studio/)
  await expect(page.getByTestId('run-banner')).toBeVisible({ timeout: 20_000 })

  // open a run as an experiment: the core rebuilds its design (job keys reproduced)
  await projects(page)
  const reopen = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments/from-run'))
  await page.locator('[data-run]').first().getByTestId('run-reopen').click()
  const w = await reopen
  expect(w.status()).toBe(201)
  const body = (await w.json()) as { experiment_id: string; reopen: { exact: boolean } }
  created.push(body.experiment_id)
  expect(body.reopen.exact).toBe(true)
  await expect(page).toHaveURL(/\/studio/)
})

test.describe('in the project of the development area', () => {
  test.use({ projectArea: 'tahrir_bab_al_sharqi_v2' })            // the monument run's area (fixtures.ts)

  test('a run the core refuses to reopen says why (a site on a monument)', async ({ page, request }) => {
    test.setTimeout(60_000)
    const csrf = await token(request)
    const check = (await (await request.post('/api/v1/experiments/from-run/check', { data: { run_id: MONUMENT_RUN }, headers: { 'X-CSRF-Token': csrf } })).json()) as { reopenable: boolean; code: string }
    test.skip(!check || check.reopenable === undefined, 'the monument run is not on this computer')
    expect(check.code).toBe('monument')
    await projects(page)
    const row = page.locator(`[data-run="${MONUMENT_RUN}"]`)
    await expect(row).toBeVisible({ timeout: 20_000 })
    await row.getByTestId('run-reopen').click()
    await expect(page.getByTestId('history-snack')).toContainText('monument')
    await expect(page).toHaveURL(/\/projects/)
  })
})

test('background processes: live jobs with cancel and log tail; the research status from the core', async ({ page, request }) => {
  test.setTimeout(60_000)
  const cancelled: string[] = []
  await page.route((url) => url.pathname === '/api/v1/jobs', (route) => (route.request().method() === 'GET' ? route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([job('running')]) }) : route.fallback()))
  await page.route('**/api/v1/jobs/*/cancel', async (route) => {
    cancelled.push(route.request().url())
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(job('cancelling')) })
  })
  await projects(page)
  await page.getByTestId('projects-view-processes').click()
  const proc = page.getByTestId('processes').locator('[data-state="running"]')
  await expect(proc).toBeVisible()
  await proc.locator('summary').click()
  await expect(proc.getByTestId('process-log')).toContainText('PROGRESS 1/3')
  await proc.getByTestId('process-cancel').click()
  await expect.poll(() => cancelled.length).toBe(1)

  const status = (await (await request.get('/api/v1/projects/research-status', { params: { lang: 'en' } })).json()) as { indicators: { id: string }[]; limitations: unknown[] }
  await page.getByTestId('projects-view-status').click()
  const panel = page.getByTestId('research-status')
  await expect(panel.getByTestId('readiness-table').locator('[data-indicator]')).toHaveCount(status.indicators.length)
  await expect(panel.getByTestId('status-limitations').locator('li')).toHaveCount(status.limitations.length)
  await expect(panel.getByTestId('status-dataset')).toBeVisible()
})
