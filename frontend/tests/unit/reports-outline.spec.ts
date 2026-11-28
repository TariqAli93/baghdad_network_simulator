import { describe, expect, it } from 'vitest'

import { readOutline, reportUrl } from '@/features/reports/outline'

// the structure bns.reporting.report.build_html writes (abridged)
const HTML = `<!doctype html><html lang="en"><body>
<div class='label'>Simulation Results<span>Configuration: Research Baseline · Dataset: Estimated Building Heights</span></div>
<h1>Baghdad Network Simulator — run report</h1>
<h2>Configuration and provenance</h2><table></table>
<h2>Radio parameters used</h2><table></table>
<div class='source' lang='en' dir='ltr'><h2>summary.md</h2><p>…</p></div>
<h2>Scientific limitations</h2><ul><li>Building heights:
  real footprints.</li><li>Shannon rates are upper bounds.</li></ul>
<div class='label'>Simulation Results<span>details</span></div></body></html>`

describe('report outline', () => {
  const doc = new DOMParser().parseFromString(HTML, 'text/html')
  const outline = readOutline(doc)

  it('lists the section headings in order with their language', () => {
    expect(outline.sections.map((s) => s.title)).toEqual(['Configuration and provenance', 'Radio parameters used', 'summary.md', 'Scientific limitations'])
    expect(outline.sections[2]?.lang).toBe('en')
  })

  it('reads the limitations list under the last heading', () => {
    expect(outline.limitations).toEqual(['Building heights: real footprints.', 'Shannon rates are upper bounds.'])
  })

  it('reads the closing classification line', () => {
    expect(outline.label).toBe('Simulation Results')
  })

  it('finds no limitations when the report has none', () => {
    const empty = new DOMParser().parseFromString('<html><body><h2>Only</h2><p>x</p></body></html>', 'text/html')
    expect(readOutline(empty).limitations).toEqual([])
  })

  it('encodes the run id in the report address', () => {
    expect(reportUrl('a+b c', 'ar')).toBe('/api/v1/runs/a%2Bb%20c/report?lang=ar')
  })
})
