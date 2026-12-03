/**
 * The browser suite's shared `test`: every page starts inside the study district's project when the server's
 * workspace has one (backend/tools/seed_e2e_workspace.py builds such a workspace from the committed research data).
 * Projects is the entry point since project-driven Task 04: without an open project every other screen redirects to
 * it, so the specs written before that open the project here instead of each on its own. On a workspace without the
 * study district (the empty-workspace specs) nothing is seeded and the page starts with no project, as a user would.
 *
 * The open project is seeded once per tab: a reload keeps what the interface saved since (a spec that switches
 * projects keeps its choice). Specs that set the language merge it into the saved state (`mergeUi`), never replace it.
 */
import { expect, test as base } from '@playwright/test'

export const STUDY_AREA = 'tahrir_bab_al_sharqi_study'
export const UI_KEY = 'bns-studio.ui.v1'

interface ProjectRow {
  id: string
  legacy_area: string | null
  study_areas?: { name: string }[]
}

export const test = base.extend<{ projectArea: string; studyProject: string | null }>({
  /** the study area whose project the page opens (test.use({ projectArea }) for another one) */
  projectArea: [STUDY_AREA, { option: true }],
  studyProject: async ({ request, projectArea }, use) => {
    const r = await request.get('/api/v1/projects')
    const rows = r.ok() ? ((await r.json()) as ProjectRow[]) : []
    const p = rows.find((x) => x.legacy_area === projectArea) ?? rows.find((x) => x.study_areas?.some((a) => a.name === projectArea))
    await use(p?.id ?? null)
  },
  page: async ({ page, studyProject, projectArea }, use) => {
    if (studyProject) {
      await page.addInitScript(
        ([key, projectId, area]) => {
          if (sessionStorage.getItem('bns-e2e-project')) return
          const saved = JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, unknown>
          localStorage.setItem(key, JSON.stringify({ ...saved, projectId, activeArea: area }))
          sessionStorage.setItem('bns-e2e-project', '1')
        },
        [UI_KEY, studyProject, projectArea] as const,
      )
    }
    await use(page)
  },
})

export { expect }
