import { existsSync, readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { expect, test } from './fixtures'

/**
 * Phase 4 Analysis › Scientific validation in the browser: the categories apart, engine experiments E1–E5, the
 * recorded notes, the validation scope of every run, the MATLAB case package downloaded (built in a temporary folder
 * on the server) and MATLAB results imported and compared without recording: the B1 check and the statement that a
 * comparison marks nothing validated by itself. Nothing is written into the repository.
 */
const SHOTS = process.env.BNS_E2E_SHOTS
const here = dirname(fileURLToPath(import.meta.url))
const CASE = resolve(here, '..', '..', '..', 'validation', 'matlab', 'uma-tahrir_bab_al_sharqi_v2-osm')

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
})

test('engine experiments, recorded notes and the scope of every run', async ({ page, request }) => {
  await page.goto('/analysis/validation')
  await expect(page.getByTestId('engine-experiments')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('engine-experiments').locator('tbody tr')).toHaveCount(5)
  await expect(page.getByTestId('record-convergence')).toBeVisible()
  const scopes = (await (await request.get('/api/v1/validation/scopes')).json()) as { runs: unknown[] }
  await expect(page.getByTestId('validation-scopes')).toContainText(`${scopes.runs.length} runs`)
  await expect(page.locator('body')).not.toContainText('NOT APPROVED FOR RESEARCH')
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/validation.png`, fullPage: true })
})

test('MATLAB: the case package downloads; imported results are compared, not recorded, and validate nothing', async ({ page }) => {
  test.skip(!existsSync(resolve(CASE, 'receivers.csv')), 'no MATLAB case on this computer')
  await page.goto('/analysis/validation')
  await expect(page.getByTestId('matlab-cases')).toBeVisible({ timeout: 20_000 })

  const download = page.waitForEvent('download', { timeout: 60_000 })
  await page.getByTestId('matlab-export').click()
  expect((await download).suggestedFilename()).toMatch(/^uma-tr38901-.*\.zip$/)
  await expect(page.getByTestId('matlab-exported')).toBeVisible()

  // results as run_case.m writes them: the Sionna values of the case + 0.5 dB
  const rx = readFileSync(resolve(CASE, 'receivers.csv'), 'utf-8').split(/\r?\n/).slice(2).filter(Boolean).map((l) => l.split(','))
  const spec = JSON.parse(readFileSync(resolve(CASE, 'case.json'), 'utf-8')) as { frequencies_hz: number[] }
  const lines = ['id,frequency_hz,matlab_pathloss_db,matlab_rays']
  spec.frequencies_hz.forEach((f, k) => rx.forEach((r) => lines.push(`${r[0]},${f},${(Number(r[6 + k]) + 0.5).toFixed(2)},4`)))
  await page.getByTestId('matlab-file').setInputFiles({ name: 'matlab_results.csv', mimeType: 'text/csv', buffer: Buffer.from(lines.join('\n') + '\n') })
  await expect(page.getByTestId('matlab-record')).not.toBeChecked()
  await page.getByTestId('matlab-compare').click()
  await expect(page.getByTestId('matlab-b1')).toContainText('B1 met', { timeout: 30_000 })
  await expect(page.getByTestId('matlab-statement')).toContainText('marks nothing validated by itself')
  await expect(page.getByTestId('matlab-comparison')).toContainText('Not recorded')
  await expect(page.getByTestId('matlab-package')).toContainText('do not name this package')
  expect(existsSync(resolve(CASE, 'comparison.json'))).toBe(false)
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/validation-matlab.png`, fullPage: true })

  // a file that is not the case's results is refused with the reason
  await page.getByTestId('matlab-file').setInputFiles({ name: 'bad.csv', mimeType: 'text/csv', buffer: Buffer.from('id,frequency_hz\n1,3.5e9\n') })
  await page.getByTestId('matlab-compare').click()
  await expect(page.getByTestId('matlab-compare-error')).toContainText('matlab_pathloss_db')

  // non-finite values are refused; NaN everywhere ("not reached") never passes B1
  const inf = [lines[0], ...lines.slice(1).map((l) => l.replace(/,[^,]+,4$/, ',inf,4'))].join('\n') + '\n'
  await page.getByTestId('matlab-file').setInputFiles({ name: 'inf.csv', mimeType: 'text/csv', buffer: Buffer.from(inf) })
  await page.getByTestId('matlab-compare').click()
  await expect(page.getByTestId('matlab-compare-error')).toContainText('not a finite number')
  const nan = [lines[0], ...lines.slice(1).map((l) => l.replace(/,[^,]+,4$/, ',NAN,4'))].join('\n') + '\n'
  await page.getByTestId('matlab-file').setInputFiles({ name: 'nan.csv', mimeType: 'text/csv', buffer: Buffer.from(nan) })
  await page.getByTestId('matlab-compare').click()
  await expect(page.getByTestId('matlab-b1')).toContainText('B1 not met')
  expect(existsSync(resolve(CASE, 'comparison.json'))).toBe(false)
})
