/**
 * Phase 7 functional completion audit (docs/web-studio/phase7-functional-completion-audit.md): regression tests for the
 * defects found. No control may name a development phase or present itself as a prototype; every legitimately
 * disabled control says what the user can do about it; the project register, the archive answers and the shortcut list
 * follow what is actually implemented.
 */
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'

vi.mock('vuetify/components/VTooltip', async () => {
  const { defineComponent: dc, h: hh } = await import('vue')
  return { VTooltip: dc({ props: { text: { type: String, default: '' }, activator: { type: String, default: '' } }, setup: (p) => () => hh('span', { 'data-tooltip': p.text, 'data-activator': p.activator }) }) }
})
const push = vi.fn()
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))

import type { ExperimentSummary, StudyAreaOut } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import ExplainedAction from '@/components/ExplainedAction.vue'
import { archiveFailure, builtText, conflictText, importedText, planText } from '@/features/data/archive'
import type { ArchivePlan } from '@/features/data/schemas'
import { usePlanInStudio } from '@/features/planning/studioLink'
import { AREA_NAME, boundaryOf, copyName, useProjectActions } from '@/features/projects/projectActions'
import { areaReason, compareReason, reopenReason as runReopenReason, runAgainReason, viewReason } from '@/features/projects/reasons'
import { pendingNote, rowsWithPending } from '@/features/projects/util'
import { carrierToolReason, reopenReason, reportReason, ruleRoofsReason, saveReason, savedOnlyReason, simulateReason, type DesignState } from '@/features/studio/reasons'
import { useStudioStore } from '@/features/studio/store'
import { creationText } from '@/features/study-area/creation'
import { createAreaReason } from '@/features/study-area/reasons'
import { copiedFrom, useStudyAreaStore } from '@/features/study-area/store'
import { catalogue, i18n } from '@/i18n'
import { counted, pluralForm } from '@/lib/plural'
import { useUiStore } from '@/stores/ui'

const t = (key: string, values?: Record<string, unknown>) => i18n.global.t(key, values ?? {})
const te = (key: string) => i18n.global.te(key)

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
  push.mockClear()
})

// ------------------------------------------------------------------ no development-phase availability, no prototype
function strings(obj: unknown, prefix = ''): [string, string][] {
  if (typeof obj === 'string') return [[prefix, obj]]
  if (obj === null || typeof obj !== 'object') return []
  return Object.entries(obj as Record<string, unknown>).flatMap(([k, v]) => strings(v, prefix ? `${prefix}.${k}` : k))
}
const PHASED_EN = /(available|arrives?|coming|comes)\s+(in|with)\s+(the\s+)?phases?\b|\bin phases? \d|not yet (served|exposed|available|implemented|built)|\bprototype\b|coming soon/i
const PHASED_AR = /متاح في المرحلة|في المرحلتين|يأتي[^.]*في المرحلة|نموذج أولي|النموذج الأولي|لا تعرضها (هذه )?الواجهة بعد|(^|\s)قريبًا/

describe('interface texts name no development phase and no prototype', () => {
  it('in English', () => {
    const hits = strings(catalogue('en')).filter(([, v]) => PHASED_EN.test(v))
    expect(hits).toEqual([])
  })
  it('in Arabic', () => {
    const hits = strings(catalogue('ar')).filter(([, v]) => PHASED_AR.test(v))
    expect(hits).toEqual([])
  })
  it('the phase-gating button and its text are gone from the production code', () => {
    const sources = import.meta.glob<string>(['../../src/**/*.{vue,ts}', '!../../src/prototypes/**', '!../../src/api/generated/**'], { eager: true, query: '?raw', import: 'default' })
    const offenders = Object.entries(sources).filter(([, s]) => /PhaseButton|comingInPhase/.test(s)).map(([f]) => f)
    expect(offenders).toEqual([])
  })
})

// ------------------------------------------------------------------ the explanation wrapper
describe('ExplainedAction', () => {
  // the wrapper around a button, as the screens use it
  const Probe = defineComponent({
    props: { reason: { type: String, default: null } },
    setup: (p) => () => h(ExplainedAction, { reason: p.reason }, { default: ({ disabled }: { disabled: boolean }) => h('button', { disabled, 'data-testid': 'ctl' }, 'Simulate') }),
  })
  it('disables the control, takes focus and describes the actual prerequisite', () => {
    const w = mount(Probe, { props: { reason: 'Select at least one carrier' } })
    const wrap = w.find('.explained')
    expect(w.find('[data-testid="ctl"]').attributes('disabled')).toBeDefined()
    expect(wrap.attributes('tabindex')).toBe('0')
    const described = wrap.attributes('aria-describedby')!
    expect(w.find(`[id="${described}"]`).text()).toBe('Select at least one carrier')
    expect(w.find('[data-tooltip]').attributes('data-tooltip')).toBe('Select at least one carrier')
    expect(w.find('[data-tooltip]').attributes('data-activator')).toBe('parent')
  })
  it('leaves an available control alone: no focus stop, no description, no tooltip', () => {
    const w = mount(Probe)
    expect(w.find('button').attributes('disabled')).toBeUndefined()
    expect(w.find('.explained').attributes('tabindex')).toBeUndefined()
    expect(w.find('.explained').attributes('aria-describedby')).toBeUndefined()
    expect(w.find('[data-tooltip]').exists()).toBe(false)
  })
})

// ------------------------------------------------------------------ reasons
const exp = (selected: boolean, enabled: number) => ({ carriers: [{ id: 'lte_1800', selected }], enabled_stations: enabled }) as unknown as ExperimentSummary

describe('Projects: why an action is unavailable', () => {
  it('Run again names the running or queued job, the missing carrier or station', () => {
    expect(runAgainReason(exp(true, 2), 'ready', t)).toBeNull()
    expect(runAgainReason(exp(true, 2), 'running', t)).toMatch(/running/)
    expect(runAgainReason(exp(true, 2), 'queued', t)).toMatch(/queued/)
    expect(runAgainReason(exp(false, 2), 'completed', t)).toMatch(/no selected carrier/)
    expect(runAgainReason(exp(true, 0), 'ready', t)).toMatch(/no enabled station/)
  })
  it('Compare needs two runs; antenna-placement runs have no map; only network runs reopen', () => {
    expect(compareReason(1, t)).toMatch(/two or more/)
    expect(compareReason(2, t)).toBeNull()
    expect(viewReason({ kind: 'antenna_placement' }, t)).toMatch(/report/)
    expect(viewReason({ kind: 'multi_site' }, t)).toBeNull()
    expect(runReopenReason({ kind: 'single_site' }, t)).toMatch(/Single site/)
    expect(runReopenReason({ kind: 'site_plan' }, t)).toBeNull()
    expect(areaReason(false, t)).toMatch(/not configured/)
  })
})

describe('Studio: why an action is unavailable', () => {
  const ok: DesignState = { open: true, saved: true, selectedCarriers: 2, enabledStations: 3, errors: 0, carrier: 'lte_1800' }
  it('Simulate: an experiment, a carrier, an enabled station, no error (the conditions it always had)', () => {
    expect(simulateReason(ok, t)).toBeNull()
    expect(simulateReason({ ...ok, open: false }, t)).toMatch(/Open or create/)
    expect(simulateReason({ ...ok, selectedCarriers: 0 }, t)).toMatch(/carrier/)
    expect(simulateReason({ ...ok, enabledStations: 0 }, t)).toMatch(/station/)
    expect(simulateReason({ ...ok, errors: 2 }, t)).toBe(t('studio.run.blocked'))
  })
  it('Save, the saved-file actions, the report, the carrier tools, rule roofs and reopening', () => {
    expect(saveReason({ open: true, errors: 1 }, t)).toBe(t('studio.lifecycle.blocked'))
    expect(saveReason({ open: true, errors: 0 }, t)).toBeNull()
    expect(savedOnlyReason({ open: true, saved: false }, t)).toMatch(/not saved/)
    expect(reportReason(null, t)).toBe(t('studio.lifecycle.noRunYet'))
    expect(reportReason('run-1', t)).toBeNull()
    expect(carrierToolReason({ open: true, carrier: null }, t)).toMatch(/carrier/)
    expect(ruleRoofsReason(null, t)).toMatch(/checked/)
    expect(ruleRoofsReason(0, t)).toMatch(/site rule/)
    expect(ruleRoofsReason(4, t)).toBeNull()
    expect(reopenReason(null, null, t)).toMatch(/Choose a saved run/)
    expect(reopenReason('r', 'refused because', t)).toBe('refused because')
    expect(reopenReason('r', null, t)).toBeNull()
  })
})

describe('Study Area: why "Create study area" is unavailable', () => {
  const base = { saving: false, checking: false, name: 'karrada_north', shape: true, proposal: { valid: true } }
  it('names the missing shape, name, pending check or the errors', () => {
    expect(createAreaReason(base, t)).toBeNull()
    expect(createAreaReason({ ...base, shape: false }, t)).toMatch(/centre and size/)
    expect(createAreaReason({ ...base, name: ' ' }, t)).toMatch(/name/)
    expect(createAreaReason({ ...base, checking: true }, t)).toMatch(/checking/)
    expect(createAreaReason({ ...base, proposal: { valid: false } }, t)).toMatch(/errors/)
    expect(createAreaReason({ ...base, saving: true, name: '' }, t)).toBeNull()
  })
})

// ------------------------------------------------------------------ the project register
const area = { name: 'tahrir_bab_al_sharqi_study', center_lat: 33.328, center_lon: 44.4085, receiver_area_m: [1000, 800], margin_m: 150 } as unknown as StudyAreaOut

describe('Projects: New project and New project with this boundary', () => {
  it('names the copy within the backend rule and never reuses a name', () => {
    expect(copyName('karrada', [])).toBe('karrada_copy')
    expect(copyName('karrada', ['karrada_copy', 'karrada_copy2'])).toBe('karrada_copy3')
    const long = 'a'.repeat(48)
    expect(copyName(long, [])).toMatch(AREA_NAME)
    expect(copyName(long, []).length).toBe(48)
  })
  it("copies exactly the core's rectangle: centre, receiver width and height, margin", () => {
    expect(boundaryOf(area)).toEqual({ lat: 33.328, lon: 44.4085, width_m: 1000, height_m: 800, margin_m: 150 })
  })
  it('opens the Study Area form, filled with the boundary, without creating anything', () => {
    const actions = useProjectActions()
    const store = useStudyAreaStore()
    actions.sameBoundary(area, ['tahrir_bab_al_sharqi_study', 'tahrir_bab_al_sharqi_study_copy'])
    expect(store.tab).toBe('draw')
    expect(store.createFrom).toBe('numeric')
    expect(store.numeric).toEqual({ lat: 33.328, lon: 44.4085, width_m: 1000, height_m: 800 })
    expect(store.margin).toBe(150)
    expect(store.newName).toBe('tahrir_bab_al_sharqi_study_copy2')
    expect(store.createPending).toBe(true)
    expect(store.copySource).toEqual({ name: 'tahrir_bab_al_sharqi_study', lat: 33.328, lon: 44.4085, width_m: 1000, height_m: 800, margin_m: 150 })
    expect(useUiStore().panel('study-area', 'left').collapsed).toBe(false)
    expect(push).toHaveBeenCalledWith('/study-area')
    actions.newProject()
    expect(store.newName).toBe('')
    expect(store.copySource).toBeNull()
  })
})

describe('Projects lists a study area created since the last data import', () => {
  it('adds the configured areas the database has no project for, marked pending, after the database projects', () => {
    const projects = [{ id: 'p1', name: 'tahrir_bab_al_sharqi_study', legacy_area: 'tahrir_bab_al_sharqi_study', study_areas: [], counts: { experiments: 7, runs: 35, invalid_runs: 1, scene_builds: 6 }, last_activity: null }] as never
    const areas = [area, { ...area, name: 'karrada_north', variants: [] }] as unknown as StudyAreaOut[]
    const counts = new Map([['karrada_north', { experiments: 1, runs: 0, invalidRuns: 0 }]])
    const rows = rowsWithPending(projects, areas, counts)
    expect(rows.map((r) => [r.key, !!r.pending])).toEqual([
      ['tahrir_bab_al_sharqi_study', false],
      ['karrada_north', true],
    ])
    expect(rows[1]!.experiments).toBe(1)
  })
})

describe('Network Planning opens the Studio tools', () => {
  it('asks the Studio for automatic planning or the distribution, then shows it', () => {
    const open = usePlanInStudio()
    open('autoplan')
    expect(useStudioStore().request).toBe('autoplan')
    expect(push).toHaveBeenLastCalledWith('/studio')
    open('distribute')
    expect(useStudioStore().request).toBe('distribute')
  })
})

describe('archive answers', () => {
  it('explains an archive whose study area is not configured here, in both languages', () => {
    const e = new ApiError(409, 'archive_area_not_configured', 'The study area x is not configured here', { area: 'x_area' })
    expect(archiveFailure(e, t, te).text).toMatch(/x_area is not configured on this computer/)
    i18n.global.locale.value = 'ar'
    expect(archiveFailure(e, t, te).text).toContain('x_area')
    expect(archiveFailure(e, t, te).text).toContain('غير مُعرَّفة')
  })
  // review follow-up: every code had to be translated, not only six ("تعذّر: Not a ZIP archive: …" in Arabic)
  it('translates every refusal by its code; the server English stays a technical detail; the item is named', () => {
    i18n.global.locale.value = 'ar'
    const notZip = archiveFailure(new ApiError(422, 'archive_not_zip', 'Not a ZIP archive: File is not a zip file'), t, te)
    expect(notZip.text).toContain('ليس أرشيف ZIP')
    expect(notZip.text).not.toMatch(/[A-Za-z]{4,} (a|an|the) /)
    expect(notZip.detail).toBe('Not a ZIP archive: File is not a zip file')
    const run = archiveFailure(new ApiError(422, 'archive_invalid_run', 'The run r1 is incomplete', { run: 'r1' }), t, te)
    expect([run.text.includes('التشغيلات'), run.item]).toEqual([true, 'r1'])
    const names = archiveFailure(new ApiError(422, 'archive_unlisted', 'Files not listed', { names: ['a', 'b', 'c', 'd'] }), t, te)
    expect(names.item).toBe('a, b, c, …')
    // the catalogue holds a text for each code, in both languages (backend/tests/test_phase7_audit.py checks the list
    // against the service's refusals)
    for (const lang of ['ar', 'en'] as const) {
      const codes = (catalogue(lang).data as { archives: { codes: Record<string, string> } }).archives.codes
      expect(Object.keys(codes).length).toBeGreaterThanOrEqual(30)
    }
  })
  it('keeps the server message for an error that is not an archive refusal', () => {
    const e = new ApiError(500, 'http_error', 'Internal Server Error')
    expect(archiveFailure(e, t, te)).toEqual({ text: 'Failed: Internal Server Error', item: null, detail: null })
  })
  it('translates a conflict by its code and keeps an unknown one as recorded', () => {
    i18n.global.locale.value = 'ar'
    expect(conflictText({ reason: 'exists with another content', code: 'file_differs' }, t, te)).toEqual({ text: 'يوجد هنا هذا الملف بمحتوى آخر', recorded: false })
    expect(conflictText({ reason: 'exists with another content' }, t, te)).toEqual({ text: 'exists with another content', recorded: true })
  })
})

describe('counts read in the right plural form (Arabic six forms, English two; bns.i18n.plural_form)', () => {
  it('chooses the CLDR form', () => {
    const ar = [0, 1, 2, 3, 10, 11, 99, 100, 101, 102, 103, 111, 1.5].map((n) => pluralForm('ar', n))
    expect(ar).toEqual(['zero', 'one', 'two', 'few', 'few', 'many', 'many', 'other', 'other', 'other', 'few', 'many', 'other'])
    expect([0, 1, 2, 5].map((n) => pluralForm('en', n))).toEqual(['other', 'one', 'other', 'other'])
  })
  it('writes the archive plan, result and export with grammatical counts', () => {
    const plan = { area: 'study', runs: ['r1'], experiments: ['e1'], write: 0, skip: 3, observations_new: 11, conflicts: [] } as unknown as ArchivePlan
    i18n.global.locale.value = 'ar'
    expect(planText(plan, t, 'ar')).toBe('المنطقة study: تشغيل واحد، تجربة واحدة. للكتابة: لا ملفات. موجود هنا مسبقًا: 3 ملفات. جديد: 11 رصدًا.')
    expect(importedText({ written: 2, skipped: 100, observations_added: 0 }, t, 'ar')).toContain('كُتب: ملفان. موجود هنا مسبقًا: 100 ملف.')
    expect(builtText({ runs: 35, experiments: 6, files: 3629 }, '46.6 MB', t, 'ar')).toBe('35 تشغيلًا، 6 تجارب، 3629 ملفًا، 46.6 MB')
    i18n.global.locale.value = 'en'
    expect(planText(plan, t, 'en')).toBe('Area study: one run, one experiment. To write: 0 files. Already here: 3 files. New: 11 observations.')
    expect(counted(t, 'en', 'data.counts.files', 1)).toBe('one file')
  })
})

describe('Projects: why a pending project is not in the database yet follows its origin', () => {
  it('created in the studio, or configured by hand', () => {
    expect(pendingNote({ pending: true, createdInStudio: true })).toBe('projects.pendingStudio')
    expect(pendingNote({ pending: true, createdInStudio: false })).toBe('projects.pendingConfigured')
    expect(pendingNote({ pending: false, createdInStudio: true })).toBeNull()
    const projects = [] as never
    const rows = rowsWithPending(projects, [{ ...area, variants: [], created_in_studio: '2026-11-29T10:00:00Z' }, { ...area, name: 'tahrir_bab_al_sharqi', variants: [], created_in_studio: null }] as unknown as StudyAreaOut[], new Map())
    expect(rows.map((r) => [r.key, pendingNote(r)])).toEqual([
      ['tahrir_bab_al_sharqi_study', 'projects.pendingStudio'],
      ['tahrir_bab_al_sharqi', 'projects.pendingConfigured'],
    ])
  })
})

describe('Study areas say truthfully how their boundary was made', () => {
  it('records a copy only while the form still holds the copied boundary', () => {
    const src = { name: 'src_area', lat: 33.3, lon: 44.37, width_m: 600, height_m: 500, margin_m: 150 }
    const form = { createFrom: 'numeric', numeric: { lat: 33.3, lon: 44.37, width_m: 600, height_m: 500 }, margin: 150 }
    expect(copiedFrom(src, form)).toBe('src_area')
    expect(copiedFrom(src, { ...form, numeric: { ...form.numeric, width_m: 610 } })).toBeNull()
    expect(copiedFrom(src, { ...form, margin: 120 })).toBeNull()
    expect(copiedFrom(src, { ...form, createFrom: 'outline' })).toBeNull()
    expect(copiedFrom(null, form)).toBeNull()
  })
  it('shows the creation record translated, never "drawn" for a typed-in area', () => {
    const made = (method: string, extra = {}) => ({ creation: { method, kind: 'rectangle', copied_from: null, created_utc: '2026-11-29T10:00:00Z', user_description: 'my note', ...extra } }) as unknown as StudyAreaOut
    expect(creationText(made('entered'), t)).toEqual({ how: 'Created in the studio on 2026-11-29 from an entered centre and size; the simulated area is that rectangle.', note: 'my note' })
    expect(creationText(made('copied', { copied_from: 'src_area' }), t)!.how).toContain('boundary of src_area')
    expect(creationText(made('drawn', { kind: 'circle' }), t)!.how).toContain('drawn outline (Circle)')
    i18n.global.locale.value = 'ar'
    expect(creationText(made('entered'), t)!.how).toContain('من مركز وأبعاد مُدخلة')
    expect(creationText({ creation: null } as unknown as StudyAreaOut, t)).toBeNull()
  })
})

// ------------------------------------------------------------------ colours the browser would drop
describe('style rules with an alpha on a theme colour', () => {
  // Vuetify 4 writes --v-theme-* as comma triplets ("21, 101, 192"): rgb(var(--v-theme-x) / 0.3) becomes
  // rgb(21, 101, 192 / 0.3), which is invalid, so the browser drops the whole declaration (Phase 7 audit: 46 rules
  // rendered nothing). rgba(var(--v-theme-x), 0.3) is valid. src/styles is the lead's (reported separately).
  it('use rgba(var(--x), a), never rgb(var(--x) / a), in the production sources', () => {
    const sources = import.meta.glob<string>(['../../src/**/*.{vue,css,scss,ts}', '!../../src/prototypes/**', '!../../src/api/generated/**'], {
      eager: true,
      query: '?raw',
      import: 'default',
    })
    const bad = Object.entries(sources).flatMap(([f, s]) => (s.match(/rgb\(var\(--[\w-]+\)\s*\//g) ?? []).map((m) => `${f}: ${m}`))
    expect(bad).toEqual([])
  })
})

// ------------------------------------------------------------------ the shortcut list follows the registrations
describe('the keyboard shortcut list', () => {
  it('lists every single-key shortcut a screen registers', () => {
    const sources = import.meta.glob<string>(['../../src/features/*/*Page.vue', '../../src/app/AppShell.vue'], { eager: true, query: '?raw', import: 'default' })
    const dialog = import.meta.glob<string>('../../src/app/ShortcutsDialog.vue', { eager: true, query: '?raw', import: 'default' })
    const listed = Object.values(dialog)[0]!
    const registered = new Set<string>()
    for (const s of Object.values(sources)) for (const m of s.matchAll(/keys: '([^']+)'/g)) for (const k of m[1]!.split(',')) registered.add(k.trim())
    const shown = (k: string): boolean => {
      const parts = k.split('+').map((p) => (p === 'ctrl' ? 'Ctrl' : p === 'shift' ? 'Shift' : p === 'escape' ? 'Esc' : p.length === 1 ? p.toUpperCase() : p[0]!.toUpperCase() + p.slice(1)))
      return parts.every((p) => listed.includes(`'${p}'`))
    }
    const missing = [...registered].filter((k) => !['backspace', 'ctrl+/', 'ctrl+shift+z', 'shift+?'].includes(k) && !shown(k))
    expect(missing).toEqual([])
  })
})
