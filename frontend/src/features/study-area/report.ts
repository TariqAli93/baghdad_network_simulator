/**
 * Typed reading of the stored data-quality report (GET /study-areas/{area}/variants/{variant}/quality returns
 * quality_report.json as stored). Only fields the Study Area screen shows are read; anything missing stays
 * missing (null), never filled in.
 */

export interface Worklist {
  listed: number
  observed: number
  unmatched: number
  missing: string[]
  insufficient: string[]
}

export interface HeightModel {
  name: string
  scenario: string | null
  seed: number | null
  approved: boolean | null
  synthetic: boolean
}

export interface QualityFacts {
  fitForResearch: boolean | null
  notFitReasons: string[]
  fitnessNotes: string[]
  worklist: Worklist | null
  heightModel: HeightModel | null
  heightWarnings: { buildingId: string; warning: string }[]
  footprintAreaM2: number | null
  builtSharePercent: number | null
}

type Obj = Record<string, unknown>

function obj(v: unknown): Obj | null {
  return v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : null
}
function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}
function strings(v: unknown): string[] {
  return Array.isArray(v) ? v.map((x) => (typeof x === 'string' ? x : JSON.stringify(x))) : []
}

export function readReport(report: unknown): QualityFacts {
  const r = obj(report) ?? {}
  const ow = obj(r.observation_worklist)
  const hm = obj(r.height_model)
  const params = obj(hm?.params)
  return {
    fitForResearch: typeof r.fit_for_research === 'boolean' ? r.fit_for_research : null,
    notFitReasons: strings(r.not_fit_reasons),
    fitnessNotes: strings(r.fitness_notes),
    worklist: ow
      ? {
          listed: num(ow.listed) ?? 0,
          observed: num(ow.observed) ?? 0,
          unmatched: num(ow.unmatched) ?? 0,
          missing: strings(ow.missing),
          insufficient: strings(ow.insufficient),
        }
      : null,
    heightModel: hm
      ? {
          name: typeof hm.name === 'string' ? hm.name : '',
          scenario: typeof params?.scenario === 'string' ? params.scenario : null,
          seed: num(hm.seed),
          approved: typeof hm.approved === 'boolean' ? hm.approved : null,
          synthetic: !!obj(hm.synthetic),
        }
      : null,
    heightWarnings: Array.isArray(r.height_warnings)
      ? r.height_warnings.flatMap((w) => {
          const o = obj(w)
          return o && typeof o.building_id === 'string' ? [{ buildingId: o.building_id, warning: typeof o.warning === 'string' ? o.warning : '' }] : []
        })
      : [],
    footprintAreaM2: num(r.footprint_area_m2),
    builtSharePercent: num(r.built_share_of_receiver_area_percent),
  }
}

/** display categories in a fixed order (observed first), then any other category the backend reports */
export const CATEGORY_ORDER = ['observed', 'estimated', 'synthetic', 'placeholder'] as const

export function categoryRows(counts: Record<string, number> | undefined, total: number): { category: string; count: number; share: number | null }[] {
  const c = counts ?? {}
  const keys = [...CATEGORY_ORDER, ...Object.keys(c).filter((k) => !(CATEGORY_ORDER as readonly string[]).includes(k))]
  return keys.map((category) => {
    const count = c[category] ?? 0
    return { category, count, share: total > 0 ? count / total : null }
  })
}

type Translate = (key: string, values?: Record<string, unknown>) => string
/** the recorded English sentences of bns.geospatial.quality (not_fit_reasons) that have a translation */
const RECORDED: [RegExp, (m: RegExpMatchArray, t: Translate) => string][] = [
  [/^(\d+(?:\.\d+)?) % of buildings have placeholder heights$/, (m, t) => t('analysis.validation.tr.placeholder', { pct: m[1] })],
  [
    /^observation worklist incomplete: (\d+) of (\d+) buildings observed, (\d+) rows matching no building, (\d+) observed with a method class their priority does not accept$/,
    (m, t) => t('studyArea.fit.recorded.worklistInsufficient', { observed: m[1], listed: m[2], unmatched: m[3], insufficient: m[4] }),
  ],
  [/^observation worklist incomplete: (\d+) of (\d+) buildings observed, (\d+) rows matching no building$/, (m, t) => t('studyArea.fit.recorded.worklist', { observed: m[1], listed: m[2], unmatched: m[3] })],
  [/^no building-height methodology is configured \(configs\/study_area\.yaml, height_policy\)$/, (_m, t) => t('studyArea.fit.recorded.noMethod')],
]

/**
 * A reason recorded by the data pipeline in the interface language: the known sentences are translated at display time
 * (the recorded text is never rewritten); an unknown sentence, and every sentence in English, is shown as recorded.
 */
export function reasonText(recorded: string, t: Translate, lang: 'ar' | 'en'): { text: string; translated: boolean } {
  if (lang !== 'en') {
    for (const [re, tr] of RECORDED) {
      const m = recorded.match(re)
      if (m) return { text: tr(m, t), translated: true }
    }
  }
  return { text: recorded, translated: false }
}
