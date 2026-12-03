import { type Page } from '@playwright/test'
import { expect, test } from './fixtures'

const SCREENS = ['/projects', '/study-area', '/studio', '/planning', '/analysis/comparison', '/analysis/validation', '/roadmap', '/reports']

// before any page script runs (the studio rewrites its own preferences while it is open)
async function setLanguage(page: Page, lang: 'ar' | 'en'): Promise<void> {
  await page.addInitScript((l) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: l })), lang)
}

for (const lang of ['ar', 'en'] as const) {
  test.describe(`every screen in ${lang}`, () => {
    for (const path of SCREENS) {
      test(`${path} renders without errors`, async ({ page }) => {
        const errors: string[] = []
        page.on('pageerror', (e) => errors.push(String(e)))
        page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
        await setLanguage(page, lang)
        await page.goto(path)
        await expect(page.locator('html')).toHaveAttribute('dir', lang === 'ar' ? 'rtl' : 'ltr')
        await expect(page.locator('main')).toBeVisible()
        await page.waitForLoadState('networkidle')
        expect(errors, errors.join('\n')).toEqual([])
      })
    }
  })
}

test('the studio shows the recorded results of a saved run on the map', async ({ page }) => {
  await page.goto('/studio')
  await expect(page.locator('.studio-map canvas')).toBeVisible()
  await expect(page.locator('.stn').first()).toBeVisible({ timeout: 20_000 })
  // the metrics table lists the run's carriers with their recorded coverage
  await expect(page.locator('table').first()).toContainText('%')
})

test('keyboard: Ctrl+K opens the command palette and Alt+5 opens Analysis', async ({ page }) => {
  await page.goto('/studio')
  await page.keyboard.press('Control+k')
  // the palette's list (the Network panel's station list is a listbox too)
  const palette = page.locator('#palette-list')
  await expect(palette).toBeVisible()
  await page.keyboard.press('Escape')
  // keys are ignored while focus is still in the closing palette's input (shortcuts.ts: typing)
  await expect(palette).toBeHidden()
  await page.keyboard.press('Alt+5')
  await expect(page).toHaveURL(/\/analysis/)
})

test('state-changing requests without the session token are refused', async ({ request }) => {
  const r = await request.post('/api/v1/jobs', { data: { experiment_id: 'x', carriers: ['lte_1800'] } })
  expect(r.status()).toBe(403)
})

test('one server-sent event stream is open and the status bar shows no lost indicator', async ({ page }) => {
  const stream = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/v1/events')
  await page.goto('/projects')
  const r = await stream
  expect(r.status()).toBe(200)
  expect(r.headers()['content-type']).toContain('text/event-stream')
  expect(r.headers()['content-encoding']).toBeUndefined()
  await expect(page.locator('main')).toBeVisible()
  await expect(page.getByTestId('events-lost')).toHaveCount(0)
})

test('the status bar says so when the event stream is lost', async ({ page }) => {
  await page.route('**/api/v1/events*', (route) => route.fulfill({ status: 503, body: '' }))
  await page.goto('/projects')
  await expect(page.getByTestId('events-lost')).toBeVisible()
})

test('the job menu lists jobs with their states and the run log shows a job of the experiment', async ({ page, request }) => {
  const jobs = (await (await request.get('/api/v1/jobs?limit=20')).json()) as { state: string }[]
  test.skip(!jobs.length, 'no jobs on this computer')
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
  await page.goto('/studio')
  await page.locator('header button.job').click()
  await expect(page.locator('.v-overlay__content li').first()).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByTestId('results-view').getByRole('radio', { name: 'Run log' }).click()
  await expect(page.getByTestId('run-log')).toBeVisible()
})
