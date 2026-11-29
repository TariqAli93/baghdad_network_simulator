/**
 * Phase 7 gate B, the Studio's workflow rail (features/studio/stages.ts): each stage's state follows the studio's own
 * state (validation, trace status, the result-freshness rule of design.ts), the issue counts follow the validation
 * errors, the stored layout is read defensively, and the sheets leave the map its free part in both reading directions.
 */
import { readFileSync } from 'node:fs'

import { describe, expect, it } from 'vitest'

import { atlasTexts } from '@/features/studio/atlasTexts'
import { layoutDefaults, mapInsets, readLayout, sheetGeometry, stageIssues, stageStates, type StageInput } from '@/features/studio/stages'
import { catalogue, i18n } from '@/i18n'

const base: StageInput = {
  hasExperiment: true,
  datasetChecked: true,
  areaErrors: 0,
  enabledStations: 4,
  stationErrors: 0,
  selectedCarriers: 5,
  transmittingCarriers: 5,
  carrierErrors: 0,
  kind: 'current',
  missing: 0,
  jobs: 60,
  viewingRun: false,
}

describe('stage states', () => {
  it('a checked design with every trace cached and a current result: every stage done', () => {
    expect(stageStates(base)).toEqual({ area: 'done', stations: 'done', carriers: 'done', simulate: 'done', results: 'done' })
  })

  it('no experiment: nothing is done', () => {
    const s = stageStates({ ...base, hasExperiment: false, datasetChecked: false, kind: 'empty', missing: null, jobs: null, enabledStations: 0 })
    expect(Object.values(s)).toEqual(['todo', 'todo', 'todo', 'todo', 'todo'])
  })

  it('the area waits for the dataset check and fails on an area error', () => {
    expect(stageStates({ ...base, datasetChecked: false }).area).toBe('todo')
    expect(stageStates({ ...base, areaErrors: 1 }).area).toBe('todo')
  })

  it('stations need one on air and no station error; carriers need a transmitting selected carrier', () => {
    expect(stageStates({ ...base, enabledStations: 0 }).stations).toBe('todo')
    expect(stageStates({ ...base, stationErrors: 2 }).stations).toBe('todo')
    expect(stageStates({ ...base, transmittingCarriers: 0 }).carriers).toBe('todo')
    expect(stageStates({ ...base, selectedCarriers: 0, transmittingCarriers: 0 }).carriers).toBe('todo')
    expect(stageStates({ ...base, carrierErrors: 1 }).carriers).toBe('todo')
  })

  it('stale exactly when the freshness rule says stale; running while a job runs', () => {
    const stale = stageStates({ ...base, kind: 'stale', missing: 12 })
    expect(stale.simulate).toBe('stale')
    expect(stale.results).toBe('stale')
    const notSimulated = stageStates({ ...base, kind: 'not_simulated', missing: 12 })
    expect(notSimulated.simulate).toBe('todo')
    expect(notSimulated.results).toBe('todo')
    const running = stageStates({ ...base, kind: 'running', missing: 12 })
    expect(running.simulate).toBe('running')
    // the trace status is not known yet: not done (never claimed)
    expect(stageStates({ ...base, kind: 'checking', missing: null, jobs: null }).simulate).toBe('todo')
  })

  it('a shown saved run makes the results stage done whatever the design', () => {
    expect(stageStates({ ...base, kind: 'stale', missing: 3, viewingRun: true }).results).toBe('done')
  })
})

describe('stage issues', () => {
  it('counts every error once, under the stage it belongs to', () => {
    const errors = [
      { code: 'variant_unknown', station: null, carrier: null },
      { code: 'spacing', station: 'S2', carrier: null },
      { code: 'station_carrier_unknown', station: 'S3', carrier: 'x' },
      { code: 'carrier_frequency_range', station: null, carrier: 'c1' },
      { code: 'value_range', station: null, carrier: null },
    ]
    expect(stageIssues(errors)).toEqual({ area: 1, stations: 2, carriers: 1, simulate: 1, results: 0 })
  })
})

describe('the stored layout', () => {
  it('keeps valid values, clamps sizes to the sheet limits and drops what it does not know', () => {
    const d = layoutDefaults(false)
    expect(readLayout({ stage: 'carriers', stageWidth: 9999, resultsHeight: 50, resultsView: 'autoplan', legendOpen: false }, d)).toEqual({
      ...d,
      stage: 'carriers',
      stageWidth: 520,
      resultsHeight: 200,
      resultsView: 'autoplan',
      legendOpen: false,
    })
    expect(readLayout({ stage: 'nowhere', stageOpen: 'yes', resultsView: 'tabs' }, d)).toEqual(d)
    expect(readLayout(null, d)).toEqual(d)
  })

  it('small windows start with a lower results sheet and the legend folded', () => {
    expect(layoutDefaults(true).resultsHeight).toBeLessThan(layoutDefaults(false).resultsHeight)
    expect(layoutDefaults(true).legendOpen).toBe(false)
  })
})

const here = import.meta.url // a variable: Vite rewrites a literal new URL(…, import.meta.url) into an asset URL

describe('the Atlas Studio texts (loaded with the Studio chunk)', () => {
  const flat = (o: object, p = ''): string[] => Object.entries(o).flatMap(([k, v]) => (v && typeof v === 'object' ? flat(v as object, `${p}${k}.`) : [`${p}${k}`]))

  it('have the same keys in Arabic and English, none of them empty', () => {
    expect(flat(atlasTexts.ar).sort()).toEqual(flat(atlasTexts.en).sort())
    for (const lang of ['ar', 'en'] as const) for (const k of flat(atlasTexts[lang])) expect(k.split('.').reduce<unknown>((o, p) => (o as Record<string, unknown>)[p], atlasTexts[lang]), `${lang} ${k}`).not.toBe('')
  })

  it('never redefine a text of the eager catalogue, and are merged under studio.*', () => {
    for (const lang of ['ar', 'en'] as const) {
      // the eager catalogue as stored (the loaded one has the Atlas texts merged into it by now)
      const eager = new Set(flat(JSON.parse(readFileSync(new URL(`../../src/features/studio/locales/${lang}.json`, here), 'utf8')) as object))
      expect(eager.size).toBeGreaterThan(100)
      expect(flat((catalogue(lang) as { studio: object }).studio).length).toBeGreaterThan(eager.size)
      expect(flat(atlasTexts[lang]).filter((k) => eager.has(k)), lang).toEqual([])
    }
    i18n.global.locale.value = 'en'
    expect(i18n.global.t('studio.stage.simulate')).toBe('Simulate')
    expect(i18n.global.t('studio.lifecycle.save')).toBe('Save') // the eager texts of the same namespace stay
  })
})

describe('sheet geometry', () => {
  it('the free map lies between the sheets; in Arabic the start edge is on the right', () => {
    const g = sheetGeometry({ stageOpen: true, stageWidth: 372, resultsOpen: true, resultsHeight: 300 }, false)
    expect(g).toEqual({ top: 121, start: 396, end: 68, bottom: 324 })
    expect(mapInsets(g, false)).toEqual({ top: 121, bottom: 324, left: 396, right: 68 })
    expect(mapInsets(g, true)).toEqual({ top: 121, bottom: 324, left: 68, right: 396 })
  })

  it('folded sheets leave their pills; a pinned card takes the end edge', () => {
    const g = sheetGeometry({ stageOpen: false, stageWidth: 372, resultsOpen: false, resultsHeight: 300 }, true)
    expect(g.start).toBe(12)
    expect(g.bottom).toBe(64)
    expect(g.end).toBe(12 + 340 + 12 + 44 + 12)
  })
})
