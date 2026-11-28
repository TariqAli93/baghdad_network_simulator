/**
 * What the rendered report holds, read from the report document itself (bns.reporting.report.build_html, framed
 * from the same origin): its section headings and its "Scientific limitations" list (the last <h2> followed by a
 * <ul>). Read only, nothing is rewritten; the text stays in the report's language.
 */

export interface ReportSection {
  index: number
  title: string
  lang: string
}

export interface ReportOutline {
  sections: ReportSection[]
  limitations: string[]
  /** the classification line at the end of the report */
  label: string | null
  lang: string
}

function clean(s: string | null | undefined): string {
  return (s ?? '').replace(/\s+/g, ' ').trim()
}

export function reportUrl(runId: string, lang: 'ar' | 'en'): string {
  return `/api/v1/runs/${encodeURIComponent(runId)}/report?lang=${lang}`
}

export function readOutline(doc: Document): ReportOutline {
  const lang = doc.documentElement.lang || ''
  const headings = Array.from(doc.querySelectorAll('h2'))
  const sections = headings.map((h, index) => ({
    index,
    title: clean(h.textContent),
    lang: h.closest('[lang]')?.getAttribute('lang') ?? lang,
  }))
  const last = headings[headings.length - 1]
  const list = last?.nextElementSibling?.tagName === 'UL' ? last.nextElementSibling : null
  const limitations = list ? Array.from(list.querySelectorAll(':scope > li')).map((li) => clean(li.textContent)).filter(Boolean) : []
  const labelEl = doc.querySelector('body > div.label')
  const label = labelEl ? clean(labelEl.firstChild?.textContent ?? labelEl.textContent) : null
  return { sections, limitations, label, lang }
}

/** Scroll the framed report to its n-th section heading. */
export function scrollToSection(doc: Document, index: number): void {
  doc.querySelectorAll('h2')[index]?.scrollIntoView({ block: 'start', behavior: 'smooth' })
}
