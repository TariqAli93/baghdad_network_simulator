import { expect, test, type Page } from '@playwright/test'

import { field, openStage } from './studio-helpers'

/**
 * The complete create-to-report workflow on an EMPTY workspace (a server started with a temporary BNS_WORKSPACE):
 * a new project → a study area entered as centre and size → a small OpenStreetMap file imported (no network) → the
 * scene built → a network plan with one rooftop station on 1.8 GHz → Simulate (real ray tracing, preview profile,
 * three traces) followed to completion → results → the run's report exported from Reports. Opt-in: BNS_E2E_TINY names
 * the tiny OpenStreetMap file (backend/tests/area_tree.py tiny_snapshot) and the server must use an empty workspace,
 * never the user's.
 */
const tiny = process.env.BNS_E2E_TINY
test.skip(!tiny, 'needs a studio on an empty BNS_WORKSPACE and BNS_E2E_TINY (the tiny OpenStreetMap file)')

const input = (page: Page, id: string) => page.getByTestId(id).locator('input').first()

test('create a project and a study area, build, plan, simulate and export the report', async ({ page, request }) => {
  test.setTimeout(20 * 60_000)
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  const stamp = Date.now().toString(36)
  const areaName = `ctr_area_${stamp}`
  await page.addInitScript(() => {
    // once per tab: later navigations keep the open project the interface saved
    if (!sessionStorage.getItem('seeded')) {
      localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' }))
      sessionStorage.setItem('seeded', '1')
    }
  })

  // 1. project
  await page.goto('/projects')
  await page.getByTestId('project-new').click()
  await page.getByTestId('project-form-name').fill(`Create to report ${stamp}`)
  await page.getByTestId('project-form-submit').click()
  await expect(page.getByTestId('project-title')).toHaveText(`Create to report ${stamp}`)

  // 2. study area: centre and size around the tiny file's buildings
  await page.getByTestId('project-add-area').click()
  await expect(page).toHaveURL(/\/study-area/)
  await page.getByTestId('tab-draw').click()
  await input(page, 'num-lat').fill('33.3')
  await input(page, 'num-lon').fill('44.37')
  await input(page, 'num-width').fill('600')
  await input(page, 'num-height').fill('500')
  await input(page, 'new-name').fill(areaName)
  await expect(page.getByTestId('proposal-rectangle')).toContainText('600.0 × 500.0 m')
  await page.getByTestId('create-area').click()

  // 3. building data from a file, then the scene
  await expect(page.getByTestId('snapshot-file')).toBeVisible()
  await page.getByTestId('snapshot-file').setInputFiles(tiny!)
  await page.getByTestId('snapshot-upload').click()
  await expect(page.getByTestId('snapshot-present')).toContainText(areaName)
  await page.getByTestId('build-start').click()
  await expect(page.getByTestId('build-card')).toHaveAttribute('data-state', 'completed', { timeout: 180_000 })
  await expect(page.getByTestId('variants')).toContainText('osm')

  // 4. a network plan in the Studio: one station on the 12 m building at the file's centre, 1.8 GHz only
  await page.goto('/studio')
  await expect(page.locator('.studio-map canvas')).toBeVisible({ timeout: 30_000 })
  await page.getByTestId('experiment-menu').click()
  await page.getByTestId('menu-new').click()
  await page.getByTestId('name-input').locator('input').fill(`Plan ${stamp}`)
  await page.getByTestId('name-submit').click()
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false', { timeout: 30_000 })
  await openStage(page, 'carriers')
  for (const cid of ['nr_3500', 'c6g_8000', 'c6g_15000', 'nr_28000']) {
    const on = page.getByTestId(`carrier-on-${cid}`)
    if ((await on.getAttribute('aria-checked')) === 'true') await on.click()
    await expect(on).toHaveAttribute('aria-checked', 'false')
  }
  await openStage(page, 'stations')
  await field(page, 'add-lat').fill('33.3')
  await field(page, 'add-lat').blur()
  await field(page, 'add-lon').fill('44.37')
  await field(page, 'add-lon').blur()
  await page.getByTestId('add-at').click()
  await expect(page.getByTestId('station-list').locator('[data-station="S1"]')).toBeVisible({ timeout: 30_000 })
  // not simulated yet, or already evaluated from the cache when a reused workspace traced this scene before
  await expect(page.getByTestId('result-state')).toHaveAttribute('data-kind', /^(not_simulated|current)$/, { timeout: 30_000 })

  // 5. Simulate: the dialog shows the traces and the resource check, the job runs to completion
  await page.getByTestId('simulate').click()
  // three sector traces at 1.8 GHz; on a reused workspace they may already be in the path-gain cache (same scene)
  await expect(page.getByTestId('simulate-traces')).toHaveAttribute('data-missing', /^[0-3]$/, { timeout: 30_000 })
  await expect(page.getByTestId('simulate-resources')).toContainText('GB')
  const jobResponse = page.waitForResponse((r) => r.url().endsWith('/api/v1/jobs') && r.request().method() === 'POST')
  await page.getByTestId('simulate-start').click()
  const job = (await (await jobResponse).json()) as { job_id: string }
  await expect(page.getByTestId('run-banner')).toBeVisible({ timeout: 15 * 60_000 })
  const done = (await (await request.get(`/api/v1/jobs/${job.job_id}`)).json()) as { state: string; output_run: string }
  expect(done.state).toBe('completed')
  const row = page.getByTestId('metrics-table').locator('tr[data-carrier="lte_1800"]')
  await expect(row.getByTestId('metric-coverage')).toContainText('%')

  // 6. Reports: the run's report is built by the backend and downloads
  await page.goto('/reports')
  await page.getByTestId('reports-view').locator('[data-value="export"]').click()
  await expect(page.getByTestId('export-panel')).toBeVisible()
  await expect(page.getByTestId('recorded-files')).toContainText('summary.json')
  await page.getByTestId('export-report').click()
  await expect(page.getByTestId('download-report')).toContainText('.html', { timeout: 120_000 })
  const href = await page.getByTestId('download-report').getAttribute('href')
  const report = await page.request.get(href!)
  expect(report.ok()).toBe(true)
  expect(await report.text()).toContain(areaName)
  expect(errors, errors.join('\n')).toEqual([])
})
