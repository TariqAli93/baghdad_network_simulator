import { expect, test, type Page } from '@playwright/test'

const SCREENS = ['/projects', '/study-area', '/studio', '/planning', '/analysis/comparison', '/analysis/validation', '/roadmap', '/reports']

// before any page script runs (the studio rewrites its own preferences while it is open)
async function setLanguage(page: Page, lang: 'ar' | 'en'): Promise<void> {
  await page.addInitScript((l) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: l })), lang)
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
  await expect(page.getByRole('listbox')).toBeVisible()
  await page.keyboard.press('Escape')
  await page.keyboard.press('Alt+5')
  await expect(page).toHaveURL(/\/analysis/)
})

test('state-changing requests without the session token are refused', async ({ request }) => {
  const r = await request.post('/api/v1/jobs', { data: { experiment_id: 'x', carriers: ['lte_1800'] } })
  expect(r.status()).toBe(403)
})
