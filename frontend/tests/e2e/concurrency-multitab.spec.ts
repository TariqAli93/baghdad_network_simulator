import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/**
 * Two tabs of the studio on the same experiment at the same time (Phase 4 closure). The suite runs its files one
 * after another (playwright.config.ts: one worker), so this file makes the overlap itself: two pages of one browser,
 * each with its own working copy, both live on the event stream.
 *
 * - both tabs edit; the first saves; the second's save answers 409 and shows the conflict dialog (no silent
 *   overwrite of the first tab's edit);
 * - the first tab's save reaches the second tab through the event stream (its saved version is the new one after it
 *   reloads theirs);
 * - two tabs each keep their own stream.
 * Read-only for the repository: a copy of the demonstration is created and deleted through the API.
 */
const DEMO = 'demo-research-baseline-network'

async function token(request: APIRequestContext): Promise<string> {
  return ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
}

async function openOn(page: Page, id: string): Promise<void> {
  await page.addInitScript((exp) => {
    localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' }))
    sessionStorage.setItem('bns-studio.experiment', exp)
  }, id)
  await page.goto('/studio')
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false', { timeout: 20_000 })
}

async function edit(page: Page): Promise<void> {
  await page.getByTestId('tab-settings').click()
  await page.getByTestId('radio-load').getByRole('slider').focus()
  await page.keyboard.press('Home')
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'true')
}

test('two tabs editing one experiment: one save wins, the other gets the conflict dialog', async ({ browser, request }) => {
  test.setTimeout(120_000)
  const csrf = await token(request)
  const copy = await request.post('/api/v1/experiments', { headers: { 'X-CSRF-Token': csrf }, data: { duplicate_of: DEMO, name: `E2E two tabs ${Date.now()}` } })
  expect(copy.status()).toBe(201)
  const id = ((await copy.json()) as { experiment_id: string }).experiment_id
  const context = await browser.newContext()
  try {
    const [a, b] = [await context.newPage(), await context.newPage()]
    const streams = { a: 0, b: 0 }
    a.on('response', (r) => r.url().includes('/api/v1/events') && !r.url().includes('since') && streams.a++)
    b.on('response', (r) => r.url().includes('/api/v1/events') && !r.url().includes('since') && streams.b++)
    await openOn(a, id)
    await openOn(b, id)
    expect(streams.a).toBeGreaterThan(0)
    expect(streams.b).toBeGreaterThan(0) // each tab its own event stream

    await edit(a)
    await edit(b)
    await new Promise((r) => setTimeout(r, 1100)) // the core's modification time has a resolution of one second
    const saved = a.waitForResponse((r) => r.url().endsWith(`/api/v1/experiments/${id}`) && r.request().method() === 'PUT')
    await a.getByTestId('save').click()
    expect((await saved).status()).toBe(200)
    await expect(a.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')

    const refused = b.waitForResponse((r) => r.url().endsWith(`/api/v1/experiments/${id}`) && r.request().method() === 'PUT')
    await b.getByTestId('save').click()
    expect((await refused).status()).toBe(409) // never a silent overwrite of tab A's edit
    const dialog = b.getByTestId('conflict-dialog')
    await expect(dialog).toBeVisible()
    await b.getByTestId('conflict-reload').click() // take theirs: tab B now holds tab A's saved version
    await expect(dialog).toBeHidden()
    await expect(b.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')

    // what is saved is tab A's whole edit (the load slider at its minimum, 0), not tab B's nor a mix
    const onDisk = (await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: { radio: { interference_activity?: number } } }
    expect(onDisk.config.radio.interference_activity).toBe(0)
  } finally {
    await context.close()
    const detail = (await (await request.get(`/api/v1/experiments/${id}`)).json()) as { config: { modified_utc: string }; sha256: string }
    await request.delete(`/api/v1/experiments/${id}?base_modified_utc=${encodeURIComponent(detail.config.modified_utc)}&base_sha256=${detail.sha256}`, { headers: { 'X-CSRF-Token': csrf } })
  }
})
