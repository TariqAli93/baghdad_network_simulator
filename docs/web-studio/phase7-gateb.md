# Local Web Studio — Phase 7 gate B record (2026-11-30)

All seven screens rebuilt in the approved Atlas direction (gate A decision, `phase7-prototypes.md`). Parts:
`design-system.md`, `phase7-gateb-studio.md`, `phase7-gateb-projects.md`, `phase7-gateb-planning-analysis.md`,
`phase7-gateb-roadmap-reports.md`; functional completion `phase7-functional-completion-audit.md`.

Commits: bb560e1 foundation · f57eca3 Studio · 06fd466 + a71d730 Planning/Analysis · 54723f7 + b65a007
Roadmap/Reports · fd0095b Projects/Study Area/data · 1a2c375 small items and prototype removal · 53171e9 review fixes.

## Combined independent review

No critical finding; 3 major (Study Area zero-count rows below contrast; Studio result views ellipsized at 1366/1440
with the card open; a finished outline not used as the area source) and 7 minor, fixed in 53171e9 except the Arabic
percentage order, which glyph positions showed to be correct. Verified by the review: scientific core untouched,
values equal to the API, exact classification codes, mixed-generation networks, no phase/coming-soon/placeholder text,
no sideways scroll at 1366/1440/1920 in ar/en and light/dark, complete visible keyboard focus, no v-html.

## Final verification (actual results)

| Check | Result |
|---|---|
| typecheck, ESLint | clean |
| frontend unit tests | 313 passed |
| Playwright full suite (temporary data, final build) | 95 passed, 15 skipped, 0 failed, no server 500 |
| Playwright temporary-root specs | 13 passed (2 halves skipped by design on the other root type) |
| pytest; ruff | 1,539 passed, 1 skipped; clean |
| Streamlit pages | 66 passed |
| scientific regression (`phase4_regression_check.py`) | 27 runs, 660 arrays identical, 1,757 summary values 0 mismatches |
| offline | 0 requests left the computer over 84 screen loads |
| screenshots 7 screens × ar/en × light/dark × 1366/1440/1920 | 84, 0 page errors, 0 clipped text (in-page check) |

## Performance against Phase 6 (`frontend/tests/perf` start-up series, interleaved, two rounds each, medians)

| Measure | Phase 6 | Gate B |
|---|---|---|
| eager code gzip | 369.7 kB + 219.6 kB woff2 at first paint | 379.2 kB, no web fonts (about −210 kB transferred) |
| Studio cold first paint / blocking | 388–412 / 167–181 ms | 420–428 / 140–142 ms |
| Studio warm first paint / blocking | 252–256 / 178–179 ms | 304–312 / 144–148 ms |
| Studio cold map idle | 1,399–1,444 ms | 1,727 ms |
| Projects cold first paint / blocking | 384–388 / 113–114 ms | 436–448 / 114–116 ms |

Blocking time is lower; first paint is 25–55 ms slower; the map becomes idle about 300 ms later. Investigated: one
container resize only (no resize churn); the edge-to-edge map draws about twice the area of Phase 6's map between side
panels, so more tiles are fetched and drawn (the map-first layout the brief requires). The machine alternates between a
fast and a slow clock state (Phase 6's own build measured 200 ms and later 284–412 ms first paint), so only interleaved
runs compare.

## Remaining limitations

Not built: importing an archive whose area is not configured here; a full project copy; an audit-log viewer. Deferred:
8×8 beam steering, A18 server sync. Owner decisions open: the result ramp and basemap street labels (unchanged), the
research decisions (`phase7-research-decisions.md`).

**Gate B: awaiting the owner's final visual and functional approval.** Phase 8 does not start without it.
