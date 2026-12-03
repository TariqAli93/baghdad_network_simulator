import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { type APIRequestContext } from '@playwright/test'
import { expect, test } from './fixtures'

import { field, openStage, setField } from './studio-helpers'

/**
 * Phase 3 gate: a real simulation started from the Vue interface. A new experiment (preview profile) with one
 * station on the demonstration's roof, 1.8 GHz only, at a sector bearing whose three preview traces are not in the
 * path-gain cache; Simulate is clicked, the job is followed to completion through the event stream and its results
 * are shown. The job's record is written to outputs/studio/phase3-gate/vue-run.json for the CLI comparison
 * (backend/tools/phase3_gate_compare.py). Real tracing: run against a studio server with its own data folder.
 * Opt-in (BNS_E2E_REAL_RUN=1): every run traces three new sectors and adds a run folder to outputs/runs, which is
 * never deleted, so the everyday suite does not create runs.
 */
const DEMO = 'demo-research-baseline-network'
const here = dirname(fileURLToPath(import.meta.url))
const OUT = process.env.BNS_GATE_OUT ?? resolve(here, '..', '..', '..', 'outputs', 'studio', 'phase3-gate')

async function token(request: APIRequestContext): Promise<string> {
  return ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
}

test.skip(process.env.BNS_E2E_REAL_RUN !== '1', 'real simulation: set BNS_E2E_REAL_RUN=1 to run it')

test('Simulate from the Studio: 3 preview traces at 1.8 GHz, followed to completion through the event stream', async ({ page, request }) => {
  test.setTimeout(15 * 60_000)
  const csrf = await token(request)
  const headers = { 'X-CSRF-Token': csrf }
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toBeVisible({ timeout: 20_000 })

  // a new experiment from the research baseline, through the interface
  await page.getByTestId('experiment-menu').click()
  await page.getByTestId('menu-new').click()
  await page.getByTestId('name-input').locator('input').fill(`E2E gate ${Date.now()}`)
  const createdResponse = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments') && r.request().method() === 'POST')
  await page.getByTestId('name-submit').click()
  const id = ((await (await createdResponse).json()) as { experiment_id: string }).experiment_id
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')

  try {
    // a bearing of the demonstration roof whose 1.8 GHz preview traces are all missing (the gate needs 3 to trace)
    const demo = (await (await request.get(`/api/v1/experiments/${DEMO}`)).json()) as { stations: { lon: number; lat: number }[] }
    const saved = (await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: Record<string, unknown> & { carriers: { id: string; selected: boolean }[] } }
    const only18 = { ...saved.config, carriers: saved.config.carriers.map((c) => ({ ...c, selected: c.id === 'lte_1800' })) }
    const placed = (await (await request.post(`/api/v1/experiments/${id}/placement`, { headers, data: { ...demo.stations[0], config: only18 } })).json()) as { station: Record<string, unknown> & { carriers?: Record<string, unknown>[] | null } }
    // the bearing of the station and of each of its own carriers (a station placed by coordinates has its own: Task 10)
    const at = (b: number) => ({ ...placed.station, azimuth_deg: b, carriers: placed.station.carriers?.map((c) => ({ ...c, azimuth_deg: b })) ?? null })
    let bearing: number | null = null
    for (let b = 0; b < 120 && bearing === null; b += 7) {
      const status = (await (await request.post('/api/v1/experiments/trace-status', { headers, data: { config: { ...only18, stations: [at(b)] } } })).json()) as { carriers: { carrier_id: string; jobs: number; missing: number }[] }
      const lte = status.carriers.find((c) => c.carrier_id === 'lte_1800')!
      if (lte.jobs === 3 && lte.missing === 3) bearing = b
    }
    expect(bearing, 'a bearing without cached traces').not.toBeNull()

    // the station, through the interface: placed by the core on the roof; 1.8 GHz only
    await openStage(page, 'stations')
    await field(page, 'add-lat').fill(demo.stations[0]!.lat.toFixed(7))
    await field(page, 'add-lon').fill(demo.stations[0]!.lon.toFixed(7))
    await page.getByTestId('add-at').click()
    await expect(page.getByTestId('station-list').locator('[data-station="S1"]')).toBeVisible()
    await page.getByTestId('station-editor').getByTestId('card-more').click()
    // placed by coordinates, it joins the shown carrier only (Task 10): the bearing is that carrier's value, set by the
    // core (wait for its answer before going on; an unchanged value sends nothing)
    const azimuth = field(page, 'station-carrier-lte_1800-azimuth_deg')
    if (Number(await azimuth.inputValue()) !== bearing) {
      const applied = page.waitForResponse((r) => r.url().includes('/station-carriers') && r.status() === 200)
      await setField(page, 'station-carrier-lte_1800-azimuth_deg', String(bearing))
      await applied
    }
    await expect(azimuth).toHaveValue(String(bearing))
    await openStage(page, 'carriers')
    for (const cid of ['nr_3500', 'c6g_8000', 'c6g_15000', 'nr_28000']) {
      await page.getByTestId(`carrier-on-${cid}`).click()
      await expect(page.getByTestId(`carrier-on-${cid}`)).toHaveAttribute('aria-checked', 'false')
    }
    await expect(page.getByTestId('result-state')).toHaveAttribute('data-kind', 'not_simulated', { timeout: 20_000 })
    await expect(page.getByTestId('result-state')).toContainText('3 traces missing')

    // Simulate: saved first, 3 traces to compute, then queued
    await page.getByTestId('simulate').click()
    await expect(page.getByTestId('simulate-traces')).toHaveAttribute('data-missing', '3')
    const t0 = Date.now()
    const jobResponse = page.waitForResponse((r) => r.url().endsWith('/api/v1/jobs') && r.request().method() === 'POST')
    await page.getByTestId('simulate-start').click()
    const job = (await (await jobResponse).json()) as { job_id: string }
    const config = ((await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: { stations: { azimuth_deg: number; carriers: { carrier_id: string; azimuth_deg: number }[] | null }[]; carriers: { id: string; selected: boolean }[] } }).config
    const s1 = config.stations[0]!
    expect(s1.carriers?.find((c) => c.carrier_id === 'lte_1800')?.azimuth_deg ?? s1.azimuth_deg).toBe(bearing)
    expect(config.carriers.filter((c) => c.selected).map((c) => c.id)).toEqual(['lte_1800'])

    // running, then completed: the interface switches to the run when the job's completion event arrives
    await expect(page.getByTestId('result-state')).toHaveAttribute('data-kind', 'running', { timeout: 30_000 })
    const runOverlay = page.getByTestId('run-banner')
    await expect(runOverlay).toBeVisible({ timeout: 14 * 60_000 })
    const seenAfter = (Date.now() - t0) / 1000
    const done = (await (await request.get(`/api/v1/jobs/${job.job_id}`)).json()) as Record<string, unknown> & { state: string; output_run: string; legacy_folder: string; checkpoints: unknown[]; attempts: unknown[] }
    expect(done.state).toBe('completed')
    await expect(runOverlay).toHaveAttribute('data-run', done.output_run)
    const row = page.getByTestId('metrics-table').locator('tr[data-carrier="lte_1800"]')
    await expect(row.getByTestId('metric-coverage')).toContainText('%')
    // back to the design: its traces are cached now, so it is current (evaluated from the cache)
    await page.getByTestId('show-design').click()
    await expect(page.getByTestId('result-state')).toHaveAttribute('data-kind', 'current', { timeout: 20_000 })

    mkdirSync(OUT, { recursive: true })
    await page.screenshot({ path: resolve(OUT, 'vue-run.png') })
    writeFileSync(resolve(OUT, 'vue-run.json'), JSON.stringify({ experiment_id: id, bearing_deg: bearing, job, final: done, ui_seconds_to_run_shown: seenAfter }, null, 2))
  } finally {
    await request.delete(`/api/v1/experiments/${id}`, { headers })
  }
})
