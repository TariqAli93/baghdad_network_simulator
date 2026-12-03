/// <reference lib="dom" />
// (page.evaluate callbacks run in the browser and use the DOM)
import { type Page } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Phase 7 functional completion audit (docs/web-studio/phase7-functional-completion-audit.md): regression checks of
 * the defects found, against a studio with its own data folder and experiments folder (no write here creates a study
 * area, a run or an archive: the writing flows are in phase7-projects-register.spec.ts on temporary roots).
 */
const STUDY = 'tahrir_bab_al_sharqi_study'
const SCREENS = ['/projects', '/study-area', '/studio', '/planning', '/analysis/comparison', '/analysis/validation', '/roadmap', '/reports']
const PHASED_EN = /(available|arrives?|coming|comes)\s+(in|with)\s+(the\s+)?phases?\b|\bin phases? \d|not yet (served|exposed|available|implemented|built)|\bprototype\b|coming soon/i
const PHASED_AR = /متاح في المرحلة|في المرحلتين|يأتي[^.]*في المرحلة|نموذج أولي|النموذج الأولي|لا تعرضها (هذه )?الواجهة بعد/

/** a screen inside the study district's project (opened by the fixture, fixtures.ts) */
async function open(page: Page, path: string, lang: 'ar' | 'en' = 'en'): Promise<void> {
  await page.addInitScript((l) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: l })), lang)
  await page.goto(path)
  await expect(page.locator('main')).toBeVisible()
}

/** every text, title and accessible name on the page (tooltips included) */
async function allText(page: Page): Promise<string> {
  return page.evaluate(() => {
    const parts = [document.body.innerText]
    for (const el of document.querySelectorAll('[title],[aria-label]')) parts.push(el.getAttribute('title') ?? '', el.getAttribute('aria-label') ?? '')
    return parts.join('\n')
  })
}

for (const lang of ['ar', 'en'] as const) {
  test(`no screen names a development phase or a prototype (${lang})`, async ({ page }) => {
    test.setTimeout(120_000)
    for (const path of SCREENS) {
      await open(page, path, lang)
      await page.waitForLoadState('networkidle')
      const text = await allText(page)
      const hit = text.split('\n').find((line) => (lang === 'en' ? PHASED_EN : PHASED_AR).test(line) && !/^(Phase \d+ .*check|Phase \d (gate|jobs|API))/.test(line.trim()))
      expect(hit, `${path}: ${hit}`).toBeUndefined()
      // no control is disabled by a development phase (the old wrapper was an aria-disabled span with a phase text)
      await expect(page.locator('[aria-disabled="true"][role="button"]')).toHaveCount(0)
    }
  })
}

// Projects is the entry point since project-driven Task 04: New project asks for the project's name (a project is
// created empty; its study areas are added inside it), not the Study Area form of a project-less studio
test('Projects › New project asks for a name; nothing is created until it is given', async ({ page }) => {
  const created: string[] = []
  page.on('request', (r) => r.method() === 'POST' && /\/api\/v1\/(projects|study-areas)$/.test(new URL(r.url()).pathname) && created.push(r.url()))
  await open(page, '/projects')
  await page.getByTestId('project-new').click()
  await expect(page.getByTestId('project-form')).toBeVisible()
  await expect(page.getByTestId('project-form-name')).toBeFocused()
  await expect(page.getByTestId('project-form-name')).toHaveValue('')
  await expect(page.getByTestId('project-form-submit')).toBeDisabled() // a project needs a name
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('project-form')).toBeHidden()
  expect(created).toEqual([])
})

// The copy of an area's boundary is the area's own Duplicate / Revise (project-driven Task 09): the geometry fields
// start with the area's exact rectangle, and nothing is written before a new key is given and the action chosen
test('Study Area › Manage study areas starts the geometry from the area’s exact rectangle; nothing is created', async ({ page, request }) => {
  const areas = (await (await request.get('/api/v1/study-areas')).json()) as { name: string; center_lat: number; center_lon: number; receiver_area_m: number[]; margin_m: number }[]
  const study = areas.find((a) => a.name === STUDY)
  test.skip(!study, 'the study district is not configured on this server')
  const writes: string[] = []
  page.on('request', (r) => r.method() !== 'GET' && /\/api\/v1\/(projects\/[^/]+\/areas|study-areas)/.test(new URL(r.url()).pathname) && writes.push(r.url()))
  await open(page, '/study-area')
  await page.getByTestId('area-manage').click()
  const dialog = page.getByTestId('area-manage-dialog')
  await expect(dialog).toBeVisible()
  await dialog.getByTestId('area-geometry').locator('summary').click()
  await expect(dialog.getByTestId('area-geom-lat')).toHaveValue(String(study!.center_lat))
  await expect(dialog.getByTestId('area-geom-lon')).toHaveValue(String(study!.center_lon))
  await expect(dialog.getByTestId('area-geom-width')).toHaveValue(String(study!.receiver_area_m[0]))
  await expect(dialog.getByTestId('area-geom-height')).toHaveValue(String(study!.receiver_area_m[1]))
  await expect(dialog.getByTestId('area-geom-margin')).toHaveValue(String(study!.margin_m))
  await expect(dialog.getByTestId('area-duplicate')).toBeDisabled() // a copy needs its own key first
  await expect(dialog.getByTestId('area-revise')).toBeDisabled()
  expect(writes).toEqual([])
})

test('Projects › Import and Export open the project archive panels with their rules', async ({ page }) => {
  await open(page, '/projects')
  await page.getByTestId('project-import').click()
  const imp = page.getByTestId('project-import-dialog')
  await expect(imp.getByTestId('archive-file')).toBeAttached()
  // project-driven Task 14: a missing area is added with its archived definition; a conflict refuses the import
  await expect(imp.getByTestId('archive-area-rule')).toContainText('Missing areas are added with their original definition')
  await expect(imp.getByTestId('archive-area-rule')).toContainText('Conflicts refuse import')
  await expect(imp.getByTestId('archive-inspect').locator('xpath=..')).toHaveAttribute('data-reason', /\.bnsproj/)
  await page.keyboard.press('Escape')
  await expect(imp).toBeHidden()
  // an archive holds one study area: Export is on the area's row of the open project (project-driven Task 14)
  await page.getByRole('button', { name: 'Export', exact: true }).click()
  const exp = page.getByTestId('project-export-dialog')
  await expect(exp).toContainText(STUDY)
  await expect(exp.getByTestId('archive-export')).toBeEnabled()
})

test('Network Planning opens automatic planning and the approximate placement in the Studio', async ({ page }) => {
  await open(page, '/planning')
  await page.getByTestId('plan-run').click()
  await expect(page).toHaveURL(/\/studio/)
  await expect(page.getByTestId('studio-autoplan')).toBeVisible({ timeout: 20_000 })
  await page.goto('/planning')
  await page.getByTestId('plan-approximate').click()
  await expect(page).toHaveURL(/\/studio/)
  await expect(page.getByTestId('studio-distribute')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('distribute-run')).toBeVisible()
})

for (const lang of ['en', 'ar'] as const) {
  for (const width of [1366, 1600]) {
    test(`the Studio toolbar paints no control over another (${lang}, ${width} px)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 })
      await open(page, '/studio', lang)
      await expect(page.getByTestId('simulate')).toBeVisible({ timeout: 20_000 })
      await page.waitForLoadState('networkidle')
      const covered = await page.evaluate(() => {
        const out: string[] = []
        // the experiment bar in the top bar, and the command sheet (workflow rail, Simulate, the stage's actions)
        for (const e of document.querySelectorAll('#screen-toolbar button, #screen-toolbar [role=radio], [data-testid=command-sheet] button, [data-testid=command-sheet] [role=radio]')) {
          const r = e.getBoundingClientRect()
          if (!r.width) continue
          let left = r.left
          let right = r.right
          for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
            if (/(auto|scroll|hidden)/.test(getComputedStyle(p).overflowX)) {
              const pr = p.getBoundingClientRect()
              left = Math.max(left, pr.left)
              right = Math.min(right, pr.right)
            }
          }
          if (right - left < 4) continue // scrolled out of the toolbar's scroll area: reachable by scrolling
          const top = document.elementFromPoint((left + right) / 2, (r.top + r.bottom) / 2)
          if (top && !e.contains(top) && !top.contains(e)) out.push(e.getAttribute('aria-label') ?? e.textContent ?? '')
        }
        return out
      })
      expect(covered).toEqual([])
      // Simulate stays in view; the experiment menu and undo opens/work with the pointer
      const box = await page.getByTestId('simulate').boundingBox()
      expect(box!.x + box!.width).toBeLessThanOrEqual(width)
      await page.getByTestId('experiment-menu').click()
      await expect(page.getByTestId('menu-new')).toBeVisible()
      await page.keyboard.press('Escape')
    })
  }
}

for (const lang of ['en', 'ar'] as const) {
  // Atlas (gate B): the map runs edge to edge and never moves; folding the stage sheet ([) leaves its pill at the start
  // edge, and the results sheet takes the room at the reading start (it replaced the docked panes of WorkspaceLayout)
  test(`folding the stage sheet keeps the map edge to edge and widens the results sheet (${lang})`, async ({ page }) => {
    await open(page, '/studio', lang)
    await expect(page.locator('.studio-map canvas')).toBeVisible({ timeout: 30_000 })
    const map = page.locator('.studio-map')
    const results = page.getByTestId('results-sheet')
    await expect(results).toBeVisible()
    const mapBefore = (await map.boundingBox())!
    const before = (await results.boundingBox())!
    await page.locator('body').click({ position: { x: 5, y: 300 } })
    await page.keyboard.press('[') // fold the stage sheet
    await expect(page.getByTestId('stage-sheet')).toBeHidden()
    await expect(page.getByTestId('stage-sheet-pill')).toBeVisible()
    const mapAfter = (await map.boundingBox())!
    const after = (await results.boundingBox())!
    expect(mapAfter).toEqual(mapBefore)
    expect(after.width).toBeGreaterThan(before.width)
    // it grows towards the reading start; its end edge stays where it was
    if (lang === 'en') expect(Math.abs(after.x + after.width - (before.x + before.width))).toBeLessThan(2)
    else expect(Math.abs(after.x - before.x)).toBeLessThan(2)
    await page.keyboard.press('[')
    await expect(page.getByTestId('stage-sheet')).toBeVisible()
  })
}

test('a disabled Simulate says what is missing, and is available again after undo', async ({ page }) => {
  await open(page, '/studio')
  const wrap = page.getByTestId('simulate').locator('xpath=..')
  await expect(page.getByTestId('station-list').locator('[data-station]').first()).toBeVisible({ timeout: 20_000 })
  await expect(wrap).not.toHaveAttribute('data-reason')
  await page.getByTestId('stations-clear').click()
  await expect(page.getByTestId('simulate')).toBeDisabled()
  await expect(wrap).toHaveAttribute('data-reason', /station/)
  await wrap.focus()
  await expect(page.getByRole('tooltip').filter({ hasText: 'Add or enable at least one station' })).toBeVisible()
  await page.keyboard.press('Control+z')
  await expect(wrap).not.toHaveAttribute('data-reason')
  await expect(page.getByTestId('simulate')).toBeEnabled()
})

test('Projects: Compare and Run again explain why they are unavailable', async ({ page, request, studyProject }) => {
  test.skip(!studyProject, 'the study district has no project on this server')
  // an experiment without a station, made for this check and deleted after it (a new experiment has no station)
  const csrf = ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
  const headers = { 'X-CSRF-Token': csrf }
  const made = await request.post('/api/v1/experiments', { headers, data: { name: `E2E no station ${Date.now()}`, area: STUDY, project_id: studyProject } })
  expect(made.status(), await made.text()).toBe(201)
  const empty = ((await made.json()) as { experiment_id: string }).experiment_id
  try {
    await open(page, '/projects')
    const compare = page.getByTestId('runs-compare')
    await expect(compare).toBeDisabled()
    await expect(compare.locator('xpath=..')).toHaveAttribute('data-reason', /two or more runs/)
    const run = page.locator(`[data-experiment="${empty}"]`).getByTestId('experiment-run-again')
    await expect(run).toBeDisabled()
    await expect(run.locator('xpath=..')).toHaveAttribute('data-reason', /no enabled station/)
  } finally {
    await request.delete(`/api/v1/experiments/${empty}`, { headers })
  }
})

test('Reports lists the sections of every report without fake checkboxes', async ({ page }) => {
  await open(page, '/reports')
  const sections = page.getByTestId('report-sections')
  await expect(sections).toBeVisible({ timeout: 20_000 })
  await expect(sections.locator('input')).toHaveCount(0)
  await expect(sections.locator('li')).toHaveCount(11)
})

test('the re-evaluation tab of Network Planning opens without a script error', async ({ page, request }) => {
  const plans = ((await (await request.get('/api/v1/planning/plans')).json()) as { plans: unknown[] }).plans
  test.skip(!plans.length, 'no saved site plan on this server')
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  await open(page, '/planning')
  await page.getByTestId('plan-tabs').locator('[data-value="reevaluate"]').click()
  await expect(page.getByTestId('reeval-reproduction')).toBeVisible({ timeout: 30_000 })
  expect(errors, errors.join('\n')).toEqual([])
})

test('the shortcut list shows every registered key; the status bar states the design review truthfully', async ({ page }) => {
  await open(page, '/projects')
  await page.keyboard.press('Shift+?')
  const dialog = page.getByTestId('shortcuts-dialog')
  await expect(dialog).toBeVisible()
  for (const label of ['Fit the study area', 'Show the candidate roofs', 'Add a station at the map centre', 'Inspect the map centre', 'This list of shortcuts']) await expect(dialog).toContainText(label)
  await page.keyboard.press('Escape')
  const badge = page.getByTestId('design-review')
  await expect(badge).toHaveText('Design under review')
  await badge.focus()
  await expect(page.getByRole('tooltip').filter({ hasText: 'edits are saved' })).toBeVisible()
})
