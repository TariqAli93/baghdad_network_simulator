import { expect, test } from './fixtures'

/**
 * Study Area statistics (legacy Study area page) on a studio with the study district's dataset: read only (no write
 * is made). Counts by provenance, observation progress, the tallest buildings and the external evaluations, which
 * hold aggregate values only.
 */
test('the study area shows the dataset statistics from the core', async ({ page, request }) => {
  const areas = await (await request.get('/api/v1/study-areas')).json()
  const study = areas.find((a: { role: string; variants: string[] }) => a.role === 'study district' && a.variants.length)
  test.skip(!study, 'no study district with a built dataset on this server')
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
  await page.goto('/study-area')
  const stats = page.getByTestId('area-statistics')
  await expect(stats).toBeVisible({ timeout: 30_000 })
  await expect(stats).toContainText('Synthetic heights')
  await expect(page.getByTestId('stats-observations')).toContainText('P0, P1')
  await stats.getByText('Tallest buildings').click()
  await expect(page.getByTestId('stats-tallest').locator('tbody tr')).toHaveCount(25)
  await expect(page.getByTestId('stats-external-gba')).toBeVisible()
  expect(errors, errors.join('\n')).toEqual([])
})

test('the statistics rows are translated; configured values stay as recorded', async ({ page, request }) => {
  const areas = await (await request.get('/api/v1/study-areas')).json()
  const study = areas.find((a: { role: string; variants: string[] }) => a.role === 'study district' && a.variants.length)
  test.skip(!study, 'no study district with a built dataset on this server')
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'ar' })))
  await page.goto('/study-area')
  const stats = page.getByTestId('area-statistics')
  await expect(stats).toBeVisible({ timeout: 30_000 })
  await stats.getByText('المنهجية').click()
  await expect(stats).toContainText('المركز')
  await expect(stats).toContainText('الإعدادات البحثية الأساسية')
  await stats.getByText('قاعدة المواقع وبوابة المرشحين').click()
  await expect(stats).toContainText('ارتفاع السارية فوق السطح')
  await expect(page.getByTestId('stats-external-3d_globfp').or(page.getByTestId('stats-external-gba')).first()).toBeVisible()
})
