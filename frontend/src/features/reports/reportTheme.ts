/**
 * The printable report's preview as an Atlas document (issue 9). The report itself is the backend's
 * (bns.reporting.report.build_html, served by /runs/{id}/report and framed from the same origin): its words, numbers,
 * classification and limitations are never touched. Only its look in the studio changes: a stylesheet built here
 * from the design tokens (both palettes, the UI font, the type scale) is added after the report's own one, so the
 * preview reads as a page of the studio — ink on the sheet, hairline tables with tabular figures, the classification
 * banner in its class colour, a reading measure for running text. Printing from the preview uses the light palette.
 * The exported HTML file and "Open printable HTML" stay exactly as the backend writes them.
 *
 * The report's CSP allows inline styles (`style-src 'unsafe-inline'`), so a <style> element is enough; nothing runs
 * inside the frame (it is sandboxed without scripts).
 */
import { classTone, type ClassKind } from '@/components/classification'
import { fonts, type Palette, type ThemeName } from '@/styles/tokens'

export const STYLE_ID = 'bns-atlas-report'

/** the token colours the report's stylesheet uses */
const USED = ['surface', 'surface-variant', 'surface-sunken', 'ink', 'ink-2', 'ink-3', 'border', 'border-strong', 'warning', 'error'] as const

/** '#1a1e23' → '26, 30, 35' (the triplet form of Vuetify's theme variables, for rgba()) */
export function triplet(hex: string): string {
  const h = hex.replace('#', '')
  const full = h.length === 3 ? [...h].map((c) => c + c).join('') : h.slice(0, 6)
  const n = Number.parseInt(full, 16)
  return `${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}`
}

function vars(p: Palette, kind: ClassKind): string {
  const cls = p[`class-${classTone(kind)}`]
  return [...USED.map((k) => `--a-${k}: ${triplet(p[k])};`), `--a-cls: ${triplet(cls)};`].join(' ')
}

/** The Atlas stylesheet of the report preview, for a theme (and the light palette for print) and the run's class. */
export function reportCss(theme: ThemeName, palette: Palette, print: Palette, kind: ClassKind): string {
  return `
:root { color-scheme: ${theme}; ${vars(palette, kind)} }
@media print { :root { color-scheme: light; ${vars(print, kind)} } }
html { background: rgb(var(--a-surface)); }
body {
  max-width: none; margin: 0; padding: 0 0 40px;
  font-family: ${fonts.text}; font-size: 14px; line-height: 1.55; letter-spacing: 0;
  color: rgb(var(--a-ink)); background: transparent;
  -webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility;
}
:root[lang='ar'] body { line-height: 1.7; }
h1 { margin: 22px 0 4px; font-size: 20px; line-height: 1.3; font-weight: 600; text-wrap: balance; }
h1 + p { margin: 0 0 4px; font-size: 12px; color: rgb(var(--a-ink-3)); }
h2 {
  margin: 36px 0 12px; padding: 0 0 8px; border: 0; border-bottom: 1px solid rgb(var(--a-border));
  font-size: 16px; line-height: 1.4; font-weight: 600; scroll-margin-top: 16px; text-wrap: balance;
}
h3 { margin: 20px 0 6px; font-size: 13px; font-weight: 600; color: rgb(var(--a-ink-2)); }
h3.ltr { font-size: 12px; font-weight: 500; color: rgb(var(--a-ink-3)); }
p, li { max-width: 72ch; text-wrap: pretty; }
p { margin: 8px 0; }
ul, ol { margin: 8px 0; padding-inline-start: 22px; }
li { margin: 6px 0; }
li::marker { color: rgb(var(--a-ink-3)); }
b, strong { font-weight: 600; }
i, em { font-style: normal; color: rgb(var(--a-ink-2)); }
a { color: rgb(var(--a-ink)); text-decoration-color: rgba(var(--a-ink-3), 0.6); text-underline-offset: 3px; }
hr { border: 0; border-top: 1px solid rgb(var(--a-border)); }
table {
  display: block; max-width: 100%; overflow-x: auto; margin: 10px 0 6px;
  border: 0; border-collapse: separate; border-spacing: 0; font-size: 13px; line-height: 1.45;
}
th, td { border: 0; padding: 7px 10px; text-align: start; vertical-align: top; }
th {
  font-size: 12px; font-weight: 600; white-space: nowrap; color: rgb(var(--a-ink-3));
  background: none; border-bottom: 1px solid rgb(var(--a-border-strong));
}
td { border-bottom: 1px solid rgb(var(--a-border)); }
tr:has(> td) > th { min-width: 10em; font-weight: 500; white-space: normal; border-bottom: 1px solid rgb(var(--a-border)); }
td.num { text-align: end; white-space: nowrap; font-variant-numeric: tabular-nums; }
.ltr, code { direction: ltr; unicode-bidi: isolate; }
code {
  padding: 1px 5px; border-radius: 4px; font-family: inherit; font-size: 0.92em; font-variant-numeric: tabular-nums;
  color: rgb(var(--a-ink-2)); background: rgb(var(--a-surface-sunken));
}
pre { white-space: pre-wrap; font-family: inherit; font-size: 13px; }
.label {
  margin: 0 0 12px; padding: 12px 14px; border: 0; border-radius: 10px;
  font-size: 14px; line-height: 1.5; font-weight: 600;
  color: rgb(var(--a-cls)); background: rgba(var(--a-cls), 0.07); box-shadow: inset 0 0 0 1px rgba(var(--a-cls), 0.3);
}
.label span { display: block; margin-top: 4px; font-size: 12px; font-weight: 400; color: rgb(var(--a-ink-2)); }
.label[data-gba] { color: rgb(var(--a-warning)); background: rgba(var(--a-warning), 0.07); box-shadow: inset 0 0 0 1px rgba(var(--a-warning), 0.3); }
body > .label:last-child { margin-top: 36px; }
.note { font-size: 12px; line-height: 1.5; color: rgb(var(--a-ink-3)); }
:root[lang='ar'] .note { line-height: 1.65; }
.source { direction: ltr; text-align: left; }
img {
  display: block; max-width: 100%; height: auto; margin: 8px 0 20px;
  border-radius: 8px; box-shadow: 0 0 0 1px rgb(var(--a-border));
}
::selection { background: rgba(var(--a-ink), 0.16); }
@media print {
  html { background: none; }
  body { padding: 0; }
  h2 { break-after: avoid; }
  table, img { break-inside: avoid; }
}
`
}

/** Add (or replace) the Atlas stylesheet in the framed report; the report's own stylesheet and content stay. */
export function applyReportCss(doc: Document, css: string): void {
  let el = doc.getElementById(STYLE_ID) as HTMLStyleElement | null
  if (!el) {
    el = doc.createElement('style')
    el.id = STYLE_ID
    ;(doc.head ?? doc.documentElement).appendChild(el)
  }
  if (el.textContent !== css) el.textContent = css
}
