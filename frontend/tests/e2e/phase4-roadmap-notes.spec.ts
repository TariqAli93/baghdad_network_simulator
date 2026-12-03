import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { type Page } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * 6G Roadmap against a studio on a TEMPORARY root (backend/tools/serve_phase4_root.py): the student's note of a
 * stage is written, survives a reload and lands in the temporary root's outputs/roadmap/student_recommendations.json
 * in the legacy format; the 5G-site-reuse indicator shows the recorded run that carries 3.5 and 8 GHz on the same
 * site. Skipped unless BNS_E2E_PHASE4_ROOT names that server's temporary repository root.
 */
const root = process.env.BNS_E2E_PHASE4_ROOT
test.skip(!root, 'needs a studio on a temporary root: backend/tools/serve_phase4_root.py (BNS_E2E_PHASE4_ROOT)')
test.setTimeout(90_000)

async function lang(page: Page, l: 'ar' | 'en'): Promise<void> {
  await page.addInitScript((x) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: x })), l)
}

test('a stage note is saved to the temporary root and shown again', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await lang(page, 'ar')
  await page.goto('/roadmap')
  await expect(page.getByTestId('student-notes')).toBeVisible()
  const text = `توصية اختبار ${Date.now()}: نطاق 8 GHz على مواقع الجيل الخامس`
  await page.getByTestId('notes-edit').click()
  await page.getByTestId('notes-text').fill(text)
  await page.getByTestId('notes-save').click()
  await expect(page.getByTestId('notes-shown')).toHaveText(text)
  await page.reload()
  await expect(page.getByTestId('notes-shown')).toHaveText(text)
  const saved = JSON.parse(readFileSync(join(root!, 'outputs', 'roadmap', 'student_recommendations.json'), 'utf-8'))
  expect(saved.preparation.text).toBe(text)
  expect(typeof saved.preparation.saved_utc).toBe('string')
  expect(errors, errors.join('\n')).toEqual([])
})

test('the 5G site reuse indicator shows the recorded run with its classification', async ({ page }) => {
  await lang(page, 'en')
  await page.goto('/roadmap')
  const panel = page.getByTestId('site-reuse')
  await expect(panel).toContainText('Provisional indicator')
  await expect(panel.getByTestId('reuse-c6g_8000')).toContainText('%', { timeout: 30_000 })
  await expect(panel).toContainText('Simulation')
  await expect(panel).toContainText('docs/assumptions.md')
})

test('a note saved elsewhere meanwhile is never overwritten: the conflict shows the saved text', async ({ page, request }) => {
  await lang(page, 'en')
  await page.goto('/roadmap')
  await page.getByTestId('roadmap-stages').getByRole('tab').nth(1).click() // spectrum
  await page.getByTestId('notes-edit').click()
  // another tab saves the same stage after this editor opened
  const current = (await (await request.get('/api/v1/roadmap')).json()) as { student_notes: Record<string, { token?: string | null }> }
  const theirs = `Saved elsewhere ${Date.now()}`
  const csrf = ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
  const put = await request.put('/api/v1/roadmap/notes/spectrum', { headers: { 'X-CSRF-Token': csrf }, data: { text: theirs, base_token: current.student_notes.spectrum?.token ?? null } })
  expect(put.ok()).toBe(true)
  await page.getByTestId('notes-text').fill('Mine, written over an older version')
  await page.getByTestId('notes-save').click()
  const conflict = page.getByTestId('notes-conflict')
  await expect(conflict).toBeVisible()
  await expect(conflict).toContainText(theirs)
  const saved = JSON.parse(readFileSync(join(root!, 'outputs', 'roadmap', 'student_recommendations.json'), 'utf-8'))
  expect(saved.spectrum.text).toBe(theirs)
})

test('an unreadable notes file is never overwritten: editing says why it is unavailable', async ({ page }) => {
  const file = join(root!, 'outputs', 'roadmap', 'student_recommendations.json')
  const before = readFileSync(file, 'utf-8')
  writeFileSync(file, '{ not json', 'utf-8')
  try {
    await lang(page, 'en')
    await page.goto('/roadmap')
    await expect(page.getByTestId('notes-problem')).toBeVisible()
    await expect(page.getByTestId('notes-edit')).toBeDisabled()
    const why = page.locator('[data-reason]', { has: page.getByTestId('notes-edit') })
    await expect(why).toHaveAttribute('data-reason', /never overwritten/)
    expect(readFileSync(file, 'utf-8')).toBe('{ not json')
  } finally {
    writeFileSync(file, before, 'utf-8')
  }
})
