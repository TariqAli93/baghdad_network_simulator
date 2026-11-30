# Cleanup and unified launcher — historical record

**Historical record:** the subsequent [legacy retirement](legacy-retirement.md) removes the archived launchers and legacy UI. This record describes the earlier cleanup before retirement.

Base: 1a052e5d98c9c920e97907cdf3bf67cbfa0a6961. This change makes the Atlas web application the normal installation and startup path.

- The graphical CustomTkinter launcher is the new Windows UX candidate; it shares
  `scripts/launcher.py` with the supported BAT fallback. See [native launcher](native-launcher.md).
- The GUI build uses a separate environment, so its dependencies never enter the scientific lock.
  The source and build recipe are included in this review; the compiled EXE has not been built or tested here.
- Check → list mandatory gaps and optional warnings → request consent → repair only approved missing
  requirements → repeat the checks → start the existing `bns_studio` lifecycle on 8600 only if ready.
- Python/uv bootstrap also asks before installing either tool; no automatic Python download during probing.
- Node/pnpm are needed only for missing/stale production builds. The build fingerprint tracks source and lock
  inputs; first adoption of an unstamped build requires one approved rebuild.
- Previous PS1/CMD scripts are relocated to `scripts/legacy/` for review/rollback until Windows acceptance; they are excluded
  from student distribution. No PowerShell is required for the new path.
- `scripts/legacy/run-legacy.ps1` holds the old Streamlit launcher, for parity review only.
- Database initialization and schema upgrades remain in the server's existing guarded startup path.
  Legacy import is still available explicitly and on first startup according to existing behavior.
  (Superseded 2026-11-30, project-driven Task 01: no import at first startup unless `BNS_STUDIO_AUTO_IMPORT=1`;
  an interrupted import is still resumed; `docs/implementation/PROGRESS.md`.)
- Offline basemap acquisition stays explicit and confirmed in the existing UI. Setup diagnostics report missing maps;
  they do not overwrite a map archive or its provenance record.
- Diagnostics inspect the production frontend, package availability, port, database (read-only), schema and tile headers.
  They do not create or migrate a database. Existing research/engine checks remain.
- The distribution manifest requires the web build sources, backend, migration and launch scripts.
- The CMD wrappers preserve their exit codes. Added focused regression tests for launcher delegation and read-only diagnostics in `backend/tests/test_installation.py` (not run here).
- The canonical bilingual guides describe the new application. Historical Streamlit guides are marked separately.
- VS Code workspace exclusions hide local environments, caches and development tool state only. Research data and build output remain visible; no local files are deleted.

## Retirement and release gate

The recorded Gate B report still awaits owner acceptance and lists incomplete archive portability, full project
copy and audit-log viewing. Keep the root legacy application, its tests and dependencies until the owner confirms
functional/scientific parity and authorizes retirement. The cleanup does not remove scientific code, data, manifests,
dependency locks, research tools or local files. No destructive local cleanup is performed remotely.

## Review checklist (not yet executed on Windows)

- Fresh Windows 10/11 installation with no Python/uv; consent denied, installation accepted, PATH refresh, recheck.
- Ready installation launches offline without modifying dependencies or building; missing dependencies, stale assets,
  unsupported OS and failed installation refuse startup. Unit cases in tests/unit/test_smart_launcher.py (not executed here).
- Upgrade a copy of an existing database and confirm the migration backup and old results.
- Test the GUI EXE on clean Windows without installed Python, including user approval, log streaming, failed repair, recheck, external browser launch, owned graceful stop, and already-running server. Verify the BAT fallback.
- Offline start after map preparation; check all seven screens and real simulation.
- Run frontend typecheck/lint/unit/browser, backend and engine suites and scientific regression.
- Run the distribution build and verify required files and restricted-data exclusions.
- Decide on Streamlit retirement only after acceptance; then remove verified legacy-only code and dependencies
  with a minimal lock update. Do not delete the compatibility importer or `src/bns/app`.
