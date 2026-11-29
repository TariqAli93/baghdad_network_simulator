# Local Web Studio — Phase 6: backend performance and technical cleanup (2026-11-29)

Brief §18: performance work is evidence-driven. Everything below was measured on the development PC with
`backend/tools/phase6_backend_perf.py`; every number is in `docs/web-studio/phase6-backend-perf.json` (machine, CPU
load before each series, the code that ran, the changes `C1`–`C6` and `D1`–`D4`). These are measurements of this
run on this computer, not targets. Nothing in the scientific core changed: no ray count, profile, configuration,
radio value or cache key; `src/bns`, `scripts/`, `configs/`, `app/` and `frontend/` are untouched.

## How it was measured

- **Machine:** Intel Core (Family 6 Model 191), 16 logical CPUs, Windows 11 Pro 10.0.26300, power plan Ultimate
  Performance, NVIDIA RTX 3060 12 GB, Python 3.13.9. The user's own studio was live on 8600 during every series
  (read from the socket table, never contacted). A frontend engineer measured on the same PC; every series ran under
  a shared lock. CPU load (2 s) at the start of a series: 1.0–14.9 % in the comparison rounds.
- **Data:** a copy of the real data under a temporary base (configs, 49 runs, 6 experiments, 37 workspace run
  folders, scenes, raw snapshots, 2,170 path-gain entries and the kernel cache: 5,986 files, 165 MiB in all), with a studio
  database imported from that copy (36.8 MiB) and restored from its pristine copy before every session. The user's
  database was never opened. Jobs, traces and cancellations ran on a second temporary root (the demonstration
  project of the study district) with an empty kernel cache of its own (`DRJIT_CACHE_DIR`), so nothing reached
  `outputs/`, `data/cache/` or the user's database.
- **Before and after:** "before" is the committed code (HEAD `8d256ce`): its `backend/` exported and put first on
  `PYTHONPATH` of the measured processes (recorded as `machine.backend_code`); "after" is the working tree.
  Start-up, API, database and cache ran in two back-to-back rounds (before, after, before-2, after-2, 08:00–08:11
  UTC); round 2 reproduced round 1 within a few percent.
- **API latency:** a real uvicorn server, `httpx` with keep-alive (as a browser), one first request timed on its own,
  then 30 requests (20 for the slow ones); median and nearest-rank p95.
- **A finding about the measurement itself:** two runs of the same code two hours apart differed by about 2×. The
  cause is Windows power throttling of a process started from a background window (the effect the engine workers
  already opt out of, `docs/benchmarks.md` §11): the same request work ran 2.1–2.6× slower with the system default
  (section `throttle`). The measuring servers and step processes therefore opt out; the end-to-end start-up runs the
  product as it is. The studio server now opts out itself (C2).

## Bottlenecks found and what was changed (medians; before → after, rounds 1 and 2)

| Measurement | Before | After | Change |
|---|---|---|---|
| Start-up, `uv run python -m bns_studio --no-browser` to the first 200 of `/health`, new data folder | 6.95–8.02 s (median 7.21 / 7.10) | 2.36–2.54 s (2.42 / 2.45); after the review fix of C1: 2.55–2.69 s (2.62) | C1, C2 |
| Start-up, same data folder again | 6.68–7.62 s (6.82 / 6.86) | 2.27–2.54 s (2.30 / 2.29); after the review fix of C1: 2.49–2.67 s (2.56) | C1, C2 |
| `GET /api/v1/data/storage` (storage panel) | 692.7 / 697.8 ms (p95 770–780) | 142.3 / 145.2 ms (p95 148–155) | C4 |
| `GET /api/v1/runs/incomplete` (projects page) | 312.2 / 312.7 ms | 7.8 / 7.9 ms | C3 |
| `GET /api/v1/storage` (settings dialog) | 340.4 / 340.0 ms | 265.9 / 267.2 ms | C3 |
| `GET /api/v1/experiments` | 91.4 / 96.3 ms | 10.0 / 9.7 ms | C5 |
| `GET /api/v1/experiments/{id}` (repeat; the first request, n = 1 per round: 688 → 648 ms in round 1, 706 → 712 ms in round 2, so no gain is claimed for it) | 17.8 / 18.8 ms | 6.9 / 6.8 ms | C5, C6 |
| `POST /experiments/evaluate`, the same design again (answered from memory) | 118.3 / 119.4 ms | 39.8 / 40.5 ms | C5 |
| `POST /experiments/evaluate`, a new noise figure each request (re-evaluated from cached traces) | 226.7 / 227.3 ms | 147.8 / 146.7 ms | C5 |
| `POST /experiments/validate` (live validation on every edit) | 75.7 / 76.1 ms | 38.0 / 38.3 ms | C5 |
| `POST /experiments/trace-status`, fully / partly / not cached | 31.7 / 35.6 / 30.2 ms | 18.2 / 22.0 / 16.2 ms | C5 |
| `POST /api/v1/preview`, first request of a design | 372.5 ms | 244.0 ms | C6 |

What each change is:

- **C1 — start-up probes** (`bns_studio/__main__.py`). On this PC a connection to a closed loopback port is refused
  only after 2.0 s (section `closed_port`: 2,018–2,060 ms for `connect_ex`, 2,009–2,031 ms for the `urlopen` health
  probe; binding the port 0.11–0.16 ms). The launcher asked a
  free port twice ("is a studio there?", "is it free?") before starting, about 4 s of every start. A free port is now
  recognised by binding it and by one connection attempt with a 0.25 s timeout (the review fix below); the slow
  probes run only when something holds the port (a running studio is still opened instead of a second server;
  another program is still refused), and the browser waits with 0.25 s connect timeouts. The remaining 2.3 s: `uv run` 0.10 s, the imports 1.60–1.66 s,
  start-up services 0.18–0.27 s, the first health request 0.10 s (engine versions and `nvidia-smi`, once).
- **C2 — power throttling** (`__main__.py`). The server process calls `bns.runtime.disable_power_throttling()` before
  it imports the application (`BNS_ALLOW_POWER_THROTTLING=1` keeps the default, as for the workers). A/B in fresh
  processes, alternating six times: `PathGainCache.has` 1.47 → 0.71 ms, parsing the 49 run manifests 36.3 →
  14.2 ms. Scheduling only, never results.
- **C3 — no checksums for counts** (`migration/discover.py`, `api/storage.py`, `api/runs.py`). Both endpoints called
  the import's inventory, which hashes every manifest and array file (75 MB of runs), and used no checksum.
  `discover(root, checksums=False)` gives the same summary and warnings without hashing (the import keeps the
  checksummed inventory); `incomplete(root)` lists the run folders without a manifest without reading a manifest.
  The remaining 266 ms of `/storage` are its folder walks and the manifest reads it needs for its counts.
- **C4 — storage usage scans once** (`services/storage.py`). The usage read every manifest and listed the 4,340
  cache files twice (once for the categories, once for the cleanup offer), stat-ed each file several times (13,000
  stat calls a request) and resolved the three cleanable roots for every file it guarded. Now: one manifest scan,
  one listing per cache shard (`os.scandir`: on Windows the listing carries type and size), the roots resolved once
  per call. Every offered file is still guarded (tested), and the categories and offers are the same numbers.
- **C5 — core lookups remembered by the files they read** (`services/design.py`, `api/experiments.py`).
  `bns.app.experiments.overrides` parsed four configuration files and was called up to six times a request (the
  context key and every carrier's evaluation key); `runs_of` read all 49 manifests once per experiment; the live
  validation's profile values parsed the files twice. They are remembered under the stamps (path, modification
  time, size) of exactly the files they read (`configs/*.yaml`; `outputs/runs/*/*/manifest.json`), so a changed or
  new file is read again; the core functions compute every value and callers get copies. Validate and evaluate
  classify on every request. The experiment detail's classification was already remembered before Phase 6
  (`_CLASSIFIED`); its key lacked the MATLAB evidence and part of the scene (review m8, fixed below).
- **C6 — one loaded context** (`api/experiments.py`, `api/preview.py`). The experiment detail's classification and the
  preview loaded the experiment context themselves (0.13–0.3 s each) although the design service holds the same one
  (`dz.context`, keyed by the dataset, profile, backend, overrides, configuration files and, since the review fix,
  every scene file the context and the scene fingerprint read). Opening an experiment now loads it once.

API shapes are unchanged: no endpoint, field or model changed; the generated client needs no regeneration.

## Measured and left alone

| Measurement | Value (after) | Why it was left |
|---|---|---|
| Runs list, run detail, grid metadata, binary grid, 304 revalidation | 32–35 ms; 2.4; 2.0; 2.4; 1.7 ms | grids are already binary (float32) with strong ETags; the list parses 49 manifests + summaries in `bns.app.results.list_runs` (a cache keyed by ~170 file stamps would save ~20 ms) |
| Site plans | 65–67 ms (p95 135–140) | two `bns.app.evidence` calls that each list the runs inside the core |
| Buildings layer (891 KB GeoJSON, gzip) | 16.4–17.0 ms | fast |
| Comparison CDF, run distribution, jobs, projects, study areas, technologies, tiles, validation overview, research status, integrity, presentation | 1–8 ms | fast |
| Preview drag (a new roof position each request) | 60–63 ms (p95 74–76) | the approximate model's computation (`bns.analysis.approximate`) |
| Trace status, first request of a minute | 232–285 ms in-process; through the API 467–475 ms after, 439 ms before (n = 1 per round: about 40 ms slower in both rounds, weak evidence) | `bns.app.workspace_runs.expected_trace_seconds` reads all 2,170 cache metadata files; the backend already keeps its answer 60 s |
| Event stream, time to `hello` | 1.7–8.2 ms (p95 16–27) | fast |
| Imports at start-up (1.60–1.66 s) | `bns_studio.api.analysis` 0.88 s (report module: matplotlib 0.20 s; scipy via the preview 0.17 s), FastAPI 0.30 s | lazy imports would move these to the first page (`/presentation` needs matplotlib's colour maps) |
| First health request | 0.10 s | engine versions and `nvidia-smi`, once per process |
| Re-evaluation with a new radio value | 147 ms | the core's evaluation of five carriers and its classification |

**Database** (SQLAlchemy cursor events, in-process, 20 rounds of the database-backed endpoints plus 5 s of supervisor
ticks): 109 distinct statements, 1,111–1,177 executions, 126–157 ms in total. The heaviest is the jobs list's log
tail (window function over `job_events`): median 1.0 ms, using `ix_job_events_job_id` with a temporary B-tree for
the order; the project summaries' building counts use covering indexes (0.3–0.7 ms). The 15 heaviest statements all search
or scan through an index (`EXPLAIN QUERY PLAN` in the record). Rows: job_events 772, buildings 24,499 (R*Tree 24,499),
events 62, jobs 37, runs 49. No change: nothing is slow. The log-tail query sorts the listed jobs' events; with far
more log lines per job a `(job_id, type, id)` index would be the next step, not needed at these sizes.

**Path-gain cache** (in-process): `PathGainCache.has` re-hashes the entry each call: 0.80–0.84 ms per entry (41 KiB
npz); the API's `TraceCache` costs 0.94–0.98 ms the first time and 0.07 ms after (it remembers a valid entry by its
files' stamps); a missing entry 0.03 ms. Phase 0 risk 4 is therefore handled by the existing `TraceCache`; nothing
changed. Trace status of the demonstration (15 jobs): fully cached, partly (a second station, 30 jobs, 15 cached)
and not cached gave the expected counts.

**Jobs** (temporary root, before 07:40 on HEAD code, after 07:53; the job code is unchanged):

| | Before | After |
|---|---|---|
| Cancel a queued job (scheduled an hour ahead): to `cancelled` | 12 ms (response 7.7 ms) | 13 ms |
| Cancel while a worker traces: to `cancelled`, process tree gone | 0.19 s (1.0 s in a first series, repeated because a test run of mine overlapped it) | 0.19 s |
| Cancel during evaluation | completes after 2.2 s ("not interruptible", recorded) | 2.3 s |

The cancel is honoured within the run's 0.1 s poll plus the supervisor's 1 s tick (0.19–1.0 s measured); the worker
and the run process are gone at the same moment. Evaluation is not interruptible (documented behaviour, unchanged).

**Ray tracing** (one station, three sectors, 1.8 GHz, through the job system):

| | Per trace (worker's own time) | Job wall time | Notes |
|---|---|---|---|
| CPU preview (1e8 rays, 25 m), empty kernel cache | 7.7–8.8 s | 52–66 s | 7–10 worker attempts crashed at start or exit (Windows first-compile crashes, retried) |
| CPU preview, kernels cached | 7.7–8.2 s | 29–31 s | one worker for the band |
| CPU standard (1e9 rays, 10 m) | 77.7–83.5 s | 417 s | two of three traces were traced twice: the worker crashed at exit (0xC0000374) after an 80–85 s trace and its result was discarded |
| GPU preview (`cuda_ad_mono_polarized`, custom experiment) | 0.67–1.30 s | 9–14 s | no crash |

Compile versus trace (`scripts/diagnose_trace_time.py --cold`, temporary kernel cache, development dataset): the
first call 7.6 s, the second 7.4 s: compilation is about 0.2 s of a preview trace; the cold cost on this PC is the
crashed first-compile attempts, not the compilation. **The largest measured cost of the whole system is the worker
crashing at exit after a finished trace** (about 40 % of the standard job's wall time in this series). It was left
alone on purpose: results are accepted only from a worker that exits with 0 (`CLAUDE.md`), and the engine is not
changed in this phase. It is recorded for the owner.

**Memory:** the API server during the series: peak 282–293 MiB resident (peak working set 299–300 MiB); a GPU
availability probe (`bns.runtime.probe_gpu`, a child process of 171 MiB) ran once during each session. A run's
process tree during a trace: peak 422–430 MiB resident; a worker's own peak working set 0.32–0.35 GB (commit
0.86 GB in the diagnostic).

**GPU memory** (`nvidia-smi` every 0.25 s, the whole GPU): 2,158 MiB in use before the jobs (desktop and other
programs), peak 2,436 MiB during the two preview traces: +278 MiB for the simulation.

## Technical cleanup

- **Dead code removed** (no reference in `backend/`, `tests/`, `src/`, `app/`, `scripts/`, `validation/` or
  `frontend/src`, checked by an identifier scan of every definition): the constants `RECORD_SUFFIX`
  (`api/tiles.py`), `STATION_FIELDS` (`migration/importer.py`), `STATION_OPS` (`services/design.py`),
  `REEVALUATION_LAYERS` (`services/planning.py`). No module or function of the backend is unused. No test covered
  them; no test was removed.
- **Endpoints:** every endpoint has a caller in the frontend or in the backend tests. Four have no frontend caller
  but are tested and documented API, so they stay: `GET /api/v1/events/since` (the stream's REST reconciliation),
  `GET /api/v1/validation/scopes/{run_id}`, `GET /api/v1/exports/runs/{run_id}/files/{name}`,
  `GET /api/v1/references`.
- **Dependencies:** none removed. Every runtime dependency is imported (sionna 1 module, scipy 3, matplotlib 14,
  psutil 17, pyyaml 57, shapely 40, pyproj 8, mapbox-earcut 1, pyshp 2, streamlit 16, plotly 6, itur 1, fastapi 46,
  sqlalchemy 32, alembic 9, uvicorn 8; numpy throughout) and so is every development one (httpx 9, pmtiles 4,
  pytest 111; ruff is the linter). `uv.lock` is unchanged.
- **Duplication resolved:** D1 `display_category` was a copy of `bns.app.area_statistics.display_category` (now
  imported in `api/areas.py` and the importer); D2 `api/storage.folder_size` was a copy of
  `services/storage.folder_size`; D3 `api/experiments._carriers` was a copy of `services/design.carriers_of`.
- **Kept on purpose:** the separate reference-registry parsers (Phase 4, `test_registry_parsers.py`); the Streamlit
  application; `backup._alive` (it also accepts a record without a start time, unlike `bns.app.control._alive`);
  `api/runs.distribution` and `services/analysis.cdf` (both call `bns.app.results.comparison_cdf`; their response
  models differ).

## Tests added

New behaviour was written test-first (those tests failed before the change); a few tests pin behaviour that
must not change and passed before it (a held port refused, a running studio opened, every offered file guarded).

`backend/tests/test_launcher.py` (9: bind check, short probes, a running studio opened, a held port refused, the
browser opened once the studio answers, the opt-out before the application is imported),
`backend/tests/test_phase6_lookups.py` (7: overrides, runs_of and profiles equal to the core's and read again when a
file changes, copies handed out, the experiment list reading each experiment's runs once, a remembered evaluation
parsing no configuration file with an identical answer, one context for detail, design and preview),
`backend/tests/test_storage.py` (+3: the counts-only inventory hashes nothing and counts the same, the incomplete
runs without an inventory, neither endpoint hashing), `backend/tests/test_phase5_storage.py` (+3: one manifest scan
and one cache listing per usage with the same offers, every offered file still guarded, the shard listing equal to
the per-file glob).

## Checks (2026-11-29, after all changes)

Run under the measurement lock, with a temporary kernel cache (`DRJIT_CACHE_DIR`), on the working tree:

- `uv run ruff check backend`: all checks passed.
- `uv run pytest`: 1,524 passed, 1 skipped (392 s; Phase 5: 1,502, the 22 new tests above). A first run failed one
  test, `test_contract.py`: a changed route docstring had changed the OpenAPI description; the docstring was
  restored and the contract is identical to `frontend/openapi.json` again (no client regeneration needed).
- `uv run pytest -m app`: 66 passed. `-m perf`: 3 passed. `-m engine`: 7 passed (real Sionna RT, 76 s).
- `uv run python backend/tools/phase4_regression_check.py --out <scratch>`: 27 workspace runs compared, 660 arrays,
  **0 differing**; 1,757 summary values, 0 mismatches (the committed record: 26 runs, 637 arrays, 0 differing; one
  more workspace run exists now). `docs/web-studio/phase4-regression-check.json` was not rewritten.

## Limits and what was not measured

- A cold start after a reboot was not possible; "first run" means a new data folder (schema created), with a warm file
  cache.
- The user's database was never opened; the measured database is an import of a copy of the same files, so tables
  that grow with use (events, job events, audit) are smaller than on the user's studio.
- One standard-profile CPU job (three traces) was measured; no standard-profile GPU trace was run (the GPU backend is
  a custom experiment; two preview jobs measured its time and memory).
- Concurrency (several browser tabs, many event streams) was not measured in this phase (Phase 2 and 5 covered it
  functionally).
- The end-to-end start-up is measured with the process started from a background shell; a studio started from a
  visible console may not have been throttled before C2, so its gain from C2 may be smaller than measured here.

## Independent review (2026-11-29) and fixes

A read-only review of `8d256ce..0c0c1a1` found no critical finding, one major and several minor ones (backend):

- **M1 — the launcher no longer refused a port held on every interface (fixed).** On Windows a bind to 127.0.0.1
  succeeds beside a program listening on 0.0.0.0 or a dual-stack [::], and the studio would then have taken over that
  program's loopback traffic; the old connection probe had refused it. A port is now free only when it binds and
  nothing accepts a connection within 0.25 s (`_port_available`); tests with a 0.0.0.0 and a dual-stack [::] holder
  (`test_launcher.py`) failed before the fix. Cost, measured (`runs.after-review` in `phase6-backend-perf.json`, CPU
  load 4.2 %): start to the first `/health` 200 is 2.55–2.69 s (median 2.62) on a new data folder and 2.49–2.67 s
  (2.56) again, about 0.2 s more than before the fix and still 4.5 s less than at `8d256ce`.
- **m3 — selective first-request numbers (corrected in the tables above).**
- **m6 — the stamp keys have a theoretical stale window.** A key is (path, mtime_ns, size); the reviewer saw 4 of
  3,000 immediate same-size rewrites keep an identical stamp, and a `copy2`-style restore can keep one. Run manifests
  are written once (`bns.app.run_record`), and the existing `TraceCache` and context cache use the same stamps; the
  limit is stated, not changed.
- **m8 — the detail's classification key (fixed).** `_CLASSIFIED` (before Phase 6) was keyed by the experiment file,
  the configuration files and the scene's `*.json`; the validation class also reads the MATLAB comparisons
  (`validation/**`, `outputs/validation/**`: `comparison.json`, `case.json`), and the scene fingerprint hashes
  `scene.xml` and `meshes/*.ply`. The key (and the context key) now takes `dz.scene_signature` and
  `dz.validation_signature` (both under 1 ms on this PC: 7 scene files, 12 validation files; tests in
  `test_phase6_lookups.py` failed before the fix). The convergence records are in `configs/simulation.yaml`, already
  in the key.

Verified by the review: C3/C4 old vs new identical on a copy with edge cases; C5 picks up added, removed and rewritten
manifests and config edits, hands out copies, is bounded and thread-safe (16 readers with a writer); no second
path-gain key; C6 contexts are frozen and shared only for identical inputs; nothing removed is used elsewhere.
