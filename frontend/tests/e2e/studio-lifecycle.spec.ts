import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/** the experiments folder of the studio under test (BNS_EXPERIMENTS_DIR of its server), for a Streamlit-like write */
const EXPERIMENTS = process.env.BNS_EXPERIMENTS_DIR

/**
 * Phase 3: the experiment lifecycle in the Studio against a running studio server (its own data folder; see
 * docs/web-studio/phase3-studio.md). Every experiment created here is deleted through the API at the end (the core's
 * recoverable delete: the file moves to outputs/experiments/.deleted/).
 */
const DEMO = 'demo-research-baseline-network'
const created: string[] = []

async function token(request: APIRequestContext): Promise<string> {
  return ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
}

async function english(page: Page): Promise<void> {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' })))
}

/** the demonstration station's position (its roof): preview traces of it exist at bearing 23° on 1.8 GHz */
async function demoStation(request: APIRequestContext): Promise<{ lon: number; lat: number }> {
  const d = (await (await request.get(`/api/v1/experiments/${DEMO}`)).json()) as { stations: { lon: number; lat: number }[] }
  return d.stations[0]!
}

async function newExperiment(page: Page, name: string): Promise<string> {
  await page.getByTestId('experiment-menu').click()
  await page.getByTestId('menu-new').click()
  await page.getByTestId('name-input').locator('input').fill(name)
  const response = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments') && r.request().method() === 'POST')
  await page.getByTestId('name-submit').click()
  const body = (await (await response).json()) as { experiment_id: string }
  created.push(body.experiment_id)
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  return body.experiment_id
}

async function addStation(page: Page, at: { lon: number; lat: number }): Promise<void> {
  await page.getByTestId('add-lat').locator('input').fill(at.lat.toFixed(7))
  await page.getByTestId('add-lon').locator('input').fill(at.lon.toFixed(7))
  const placed = page.waitForResponse((r) => r.url().includes('/placement'))
  await page.getByTestId('add-at').click()
  expect((await placed).status()).toBe(200)
  await expect(page.getByTestId('station-list').locator('[data-station="S1"]')).toBeVisible()
}

async function setField(page: Page, testId: string, value: string): Promise<void> {
  const input = page.getByTestId(testId).locator('input')
  await input.fill(value)
  await input.blur()
}

test.afterAll(async ({ request }) => {
  const csrf = await token(request)
  for (const id of created) await request.delete(`/api/v1/experiments/${id}`, { headers: { 'X-CSRF-Token': csrf } })
})

test('create, place on a roof, save, reload, evaluate instantly, resolve a conflict and delete', async ({ page, request }) => {
  test.setTimeout(180_000)
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await english(page)
  await page.goto('/studio')
  await expect(page.locator('.studio-map canvas')).toBeVisible()
  await expect(page.getByTestId('dirty-state')).toBeVisible({ timeout: 20_000 })

  // New: from the research baseline, saved at once
  const id = await newExperiment(page, `E2E Phase 3 ${Date.now()}`)
  const detail = (await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: { profile: string; stations: unknown[] } }
  expect(detail.config.profile).toBe('preview')
  expect(detail.config.stations).toEqual([])

  // place a station on the demonstration's roof (the core's placement), sector 1 towards 23°
  await addStation(page, await demoStation(request))
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'true')
  await setField(page, 'station-azimuth_deg', '23')

  // Save (Ctrl+S) and reload: the station is stored
  await page.keyboard.press('Control+s')
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  const saved = (await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: { stations: { azimuth_deg: number; mount: string; building_id: string }[] } }
  expect(saved.config.stations).toHaveLength(1)
  expect(saved.config.stations[0]!.azimuth_deg).toBe(23)
  expect(saved.config.stations[0]!.mount).toBe('rooftop')
  await page.reload()
  await expect(page.getByTestId('station-list').locator('[data-station="S1"]')).toBeVisible({ timeout: 20_000 })

  // the 1.8 GHz traces of this station exist: the result is evaluated from the cache, at once
  await page.locator('button.band[data-carrier="lte_1800"]').click()
  await expect(page.getByTestId('result-state')).toHaveAttribute('data-kind', 'current', { timeout: 20_000 })
  await expect(page.getByTestId('result-state')).toContainText('cache')
  const row = page.getByTestId('metrics-table').locator('tr[data-carrier="lte_1800"]')
  const before = await row.getByTestId('metric-sinr').innerText()
  // the load is a radio value: re-evaluated from the cache, nothing traced
  await page.getByTestId('tab-settings').click()
  const jobsOf = async () => ((await (await request.get('/api/v1/jobs?limit=200')).json()) as { experiment?: { id?: string } }[]).filter((j) => j.experiment?.id === id).length
  expect(await jobsOf()).toBe(0)
  const evaluated = page.waitForResponse((r) => r.url().endsWith('/api/v1/experiments/evaluate') && r.status() === 200)
  await page.getByTestId('radio-load').getByRole('slider').focus()
  await page.keyboard.press('Home')
  await evaluated
  await expect(row.getByTestId('metric-sinr')).not.toHaveText(before, { timeout: 10_000 })
  await expect(page.getByTestId('result-state')).toHaveAttribute('data-kind', 'current')
  expect(await jobsOf()).toBe(0) // nothing was traced: no job for this experiment
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'true')

  // a concurrent change (another tab, through the API) while this copy has edits: Save answers 409
  const csrf = await token(request)
  const theirs = (await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: Record<string, unknown> & { notes: string; modified_utc: string }; sha256: string }
  await new Promise((r) => setTimeout(r, 1100)) // the core's modification time has a resolution of one second
  const other = await request.put(`/api/v1/experiments/${id}`, {
    headers: { 'X-CSRF-Token': csrf },
    data: { config: { ...theirs.config, notes: 'changed in another tab' }, base_modified_utc: theirs.config.modified_utc, base_sha256: theirs.sha256 },
  })
  expect(other.status()).toBe(200)
  await page.getByTestId('save').click()
  const dialog = page.getByTestId('conflict-dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog.getByTestId('diff-list')).toContainText('notes')
  await expect(dialog.getByTestId('diff-list')).toContainText('radio.interference_activity')
  // keep mine, after confirming: saved over their version
  await dialog.getByTestId('conflict-keep').click()
  await dialog.getByTestId('conflict-keep-confirm').click()
  await expect(dialog).toBeHidden()
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  const after = (await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: { notes: string; radio: { interference_activity: number } } }
  expect(after.config.radio.interference_activity).toBe(0)
  expect(after.config.notes).toBe('') // their note was replaced, as confirmed

  // Delete (confirmed): moved to .deleted/, gone from the list
  await page.getByTestId('experiment-menu').click()
  await page.getByTestId('menu-delete').click()
  const deleted = page.waitForResponse((r) => r.url().includes(`/api/v1/experiments/${id}`) && r.request().method() === 'DELETE')
  await page.getByTestId('delete-confirm').click()
  const out = (await (await deleted).json()) as { deleted: boolean; moved_to: string }
  expect(out.deleted).toBe(true)
  expect(out.moved_to).toContain('.deleted')
  expect((await request.get(`/api/v1/experiments/${id}`)).status()).toBe(404)
  created.splice(created.indexOf(id), 1)
  expect(errors).toEqual([])
})

test('a draft keeps unsaved edits and is offered back; reloading their version drops mine', async ({ page, request }) => {
  test.setTimeout(120_000)
  await english(page)
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toBeVisible({ timeout: 20_000 })
  const id = await newExperiment(page, `E2E draft ${Date.now()}`)
  await page.getByTestId('tab-settings').click()
  const drafted = page.waitForResponse((r) => r.url().endsWith(`/api/v1/experiments/${id}/draft`) && r.request().method() === 'PUT')
  await setField(page, 'radio-coverage_threshold', '-3')
  await drafted
  await page.reload()
  await expect(page.getByTestId('draft-banner')).toBeVisible({ timeout: 20_000 })
  await page.getByTestId('draft-restore').click()
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'true')
  await page.getByTestId('tab-settings').click()
  await expect(page.getByTestId('radio-coverage_threshold').locator('input')).toHaveValue('-3')

  // their version wins: the conflict dialog reloads it
  const csrf = await token(request)
  const theirs = (await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: Record<string, unknown> & { modified_utc: string }; sha256: string }
  await new Promise((r) => setTimeout(r, 1100))
  await request.put(`/api/v1/experiments/${id}`, { headers: { 'X-CSRF-Token': csrf }, data: { config: { ...theirs.config, rx_height_m: 2 }, base_modified_utc: theirs.config.modified_utc, base_sha256: theirs.sha256 } })
  await page.getByTestId('save').click()
  await page.getByTestId('conflict-reload').click()
  await expect(page.getByTestId('conflict-dialog')).toBeHidden()
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  await expect(page.getByTestId('rx-height').locator('input')).toHaveValue('2')
})

test('validation errors block Save and Simulate; a refused carrier is explained', async ({ page }) => {
  test.setTimeout(120_000)
  await english(page)
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toBeVisible({ timeout: 20_000 })
  await newExperiment(page, `E2E validation ${Date.now()}`)
  await page.getByTestId('tab-settings').click()
  await setField(page, 'rx-height', '50')
  await expect(page.getByTestId('settings-panel').getByTestId('issue-error')).toBeVisible({ timeout: 10_000 })
  await expect(page.getByTestId('save')).toBeDisabled()
  await setField(page, 'rx-height', '1.5')
  await expect(page.getByTestId('save')).toBeEnabled({ timeout: 10_000 })
  await page.getByTestId('tab-carriers').click()
  const panel = page.getByTestId('carriers-panel')
  await panel.locator('summary').click()
  await panel.getByLabel('Frequency').last().fill('500')
  await panel.getByRole('button', { name: 'Add' }).click()
  await expect(page.getByTestId('carrier-error')).toContainText('500 GHz')
})

test('an outdated draft, once restored, is saved against its own base: 409 with the difference', async ({ page, request }) => {
  test.skip(!EXPERIMENTS, 'needs BNS_EXPERIMENTS_DIR: the experiments folder of the studio under test')
  test.setTimeout(120_000)
  await english(page)
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toBeVisible({ timeout: 20_000 })
  const id = await newExperiment(page, `E2E outdated draft ${Date.now()}`)
  await page.getByTestId('tab-settings').click()
  const drafted = page.waitForResponse((r) => r.url().endsWith(`/api/v1/experiments/${id}/draft`) && r.request().method() === 'PUT')
  await setField(page, 'radio-coverage_threshold', '-4')
  expect((await drafted).status()).toBe(200)
  // the Streamlit workspace saves the file meanwhile (bns.app.experiments.save: an atomic rewrite with a new
  // modification time; it never touches the studio's drafts): the draft is now older than the saved experiment.
  // A save from another studio tab would drop the experiment's one draft instead.
  const file = join(EXPERIMENTS!, `${id}.json`)
  const stored = JSON.parse(readFileSync(file, 'utf-8')) as Record<string, unknown>
  await new Promise((r) => setTimeout(r, 1100))
  writeFileSync(file, JSON.stringify({ ...stored, notes: 'saved in another tab', modified_utc: new Date().toISOString().slice(0, 19) + '+00:00' }, null, 1))
  await page.reload()
  await expect(page.getByTestId('draft-banner')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('draft-banner')).toContainText('older saved version')
  await page.getByTestId('draft-restore').click()
  await page.getByTestId('save').click()
  const dialog = page.getByTestId('conflict-dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog.getByTestId('diff-list')).toContainText('notes') // what saving the draft would revert
  await dialog.getByTestId('conflict-reload').click()
  const kept = (await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: { notes: string } }
  expect(kept.config.notes).toBe('saved in another tab')
})

test('an experiment deleted elsewhere keeps the unsaved edits, which can be saved as a new experiment', async ({ page, request }) => {
  test.setTimeout(120_000)
  await english(page)
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toBeVisible({ timeout: 20_000 })
  const id = await newExperiment(page, `E2E deleted elsewhere ${Date.now()}`)
  await page.getByTestId('tab-settings').click()
  await setField(page, 'radio-coverage_threshold', '-2')
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'true')
  const csrf = await token(request)
  expect((await request.delete(`/api/v1/experiments/${id}`, { headers: { 'X-CSRF-Token': csrf } })).status()).toBe(200)
  created.splice(created.indexOf(id), 1)
  await expect(page.getByTestId('deleted-elsewhere')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('radio-coverage_threshold').locator('input')).toHaveValue('-2')
  await page.getByTestId('deleted-elsewhere').click()
  await page.getByTestId('name-input').locator('input').fill(`E2E kept ${Date.now()}`)
  const saved = page.waitForResponse((r) => r.url().includes(`/api/v1/experiments/${id}/save-as`))
  await page.getByTestId('name-submit').click()
  const body = (await (await saved).json()) as { experiment_id: string; config: { radio: { coverage_threshold: number } } }
  created.push(body.experiment_id)
  expect(body.config.radio.coverage_threshold).toBe(-2)
  await expect(page.getByTestId('deleted-elsewhere')).toHaveCount(0)
})
