import { expect, test } from './fixtures'

/**
 * An observation photograph against a studio on a TEMPORARY root (backend/tools/serve_phase5_root.py): record an
 * observation with its method, attach a JPEG (its EXIF is stripped by the server), see it, remove the link.
 * Skipped unless BNS_E2E_PHASE5_ROOT is set.
 */
const root = process.env.BNS_E2E_PHASE5_ROOT
test.skip(!root, 'needs a studio on a temporary root: backend/tools/serve_phase5_root.py (BNS_E2E_PHASE5_ROOT)')
test.setTimeout(120_000)

// a tiny generated JPEG (fixture, made by Pillow: 2x2 grey pixels; no real photograph)
const JPEG = Buffer.from(
  '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABALDA4MChAODQ4SERATGCgaGBYWGDEjJR0oOjM9PDkzODdASFxOQERXRTc4UG1RV19iZ2hnPk1xeXBkeFxlZ2P/2wBDARESEhgVGC8aGi9jQjhCY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2P/wAARCAACAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwAooooA/9k=',
  'base64',
)

test('an observation gets a method and a photograph', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
  await page.goto('/study-area')
  await page.getByTestId('tab-observations').click()
  await page.getByTestId('find-building').locator('input').first().fill('way/919688856')
  await page.getByTestId('find-building-go').click()
  await expect(page.getByTestId('observation-editor')).toBeVisible()
  await page.getByTestId('obs-height').locator('input').first().fill('56.5')
  await page.getByTestId('obs-how').locator('input').first().fill('laser rangefinder, three readings')
  await page.getByTestId('obs-save').click()
  await expect(page.getByTestId('obs-photo-file')).toBeAttached({ timeout: 20_000 })
  await page.getByTestId('obs-photo-file').setInputFiles({ name: 'roof.jpg', mimeType: 'image/jpeg', buffer: JPEG })
  await expect(page.getByTestId('obs-photo-img')).toBeVisible({ timeout: 20_000 })
  const src = await page.getByTestId('obs-photo-img').getAttribute('src')
  const img = await page.request.get(src!)
  expect(img.headers()['content-type']).toBe('image/jpeg')
  await page.getByTestId('obs-photo-remove').click()
  await expect(page.getByTestId('obs-photo-img')).toHaveCount(0)
  expect(errors, errors.join('\n')).toEqual([])
})
