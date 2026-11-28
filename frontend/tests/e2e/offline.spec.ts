import { expect, test } from '@playwright/test'

/**
 * Offline operation: with every request outside the studio's own origin refused, all seven screens load, the map
 * draws the local basemap archive by HTTP range requests, and nothing tries to reach the internet.
 */
const SCREENS = ['/projects', '/study-area', '/studio', '/planning', '/analysis/comparison', '/analysis/validation', '/roadmap', '/reports']

test('the studio works with the internet cut off', async ({ page, baseURL }) => {
  const origin = new URL(baseURL ?? 'http://127.0.0.1:8600').origin
  const external: string[] = []
  const ranges: number[] = []
  await page.route('**/*', (route) => {
    const url = route.request().url()
    if (url.startsWith(origin) || url.startsWith('blob:') || url.startsWith('data:')) return route.continue()
    external.push(url)
    return route.abort('internetdisconnected')
  })
  page.on('response', (r) => {
    if (r.url().includes('/tiles/') && r.url().endsWith('.pmtiles')) ranges.push(r.status())
  })
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  for (const path of SCREENS) {
    await page.goto(path)
    await expect(page.locator('main')).toBeVisible()
    await page.waitForLoadState('networkidle')
  }
  await page.goto('/studio')
  await expect(page.locator('.studio-map canvas')).toBeVisible()
  await page.waitForLoadState('networkidle')
  expect(external, external.join('\n')).toEqual([])
  expect(errors, errors.join('\n')).toEqual([])
  // the basemap archive (when prepared) is read by range requests from the studio's own origin
  if (ranges.length) expect(ranges.every((s) => s === 206 || s === 304)).toBe(true)
})
