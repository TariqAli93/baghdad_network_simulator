# Legacy retirement — review candidate

Base master: 66f742b0c4b2365fe497409970b019a88a26f532. The owner requested retirement on a new branch following the merged launcher cleanup.

- Remove root Streamlit UI, its configuration, Streamlit-specific UI tests and archived PS1/CMD launchers. Git history retains the previous source.
- Atlas remains the only application. CustomTkinter launcher, BAT fallback, diagnostic/build tools and existing data import stay.
- Remove Streamlit and Plotly from the direct requirements and prune only unreachable entries from the existing universal lock; preserve versions, sources and hashes of retained packages. Declare python-multipart 0.0.34 explicitly: FastAPI uses UploadFile/File/Form, previously supplied transitively.
- Remove the duplicate generated requirements.lock; uv.lock is authoritative. If a requirements export is needed: uv export --locked --no-hashes --format requirements-txt -o requirements.lock.
- Keep the scientific engine, shared src/bns/app, all datasets, outputs, reports, migration/import code, validation and historical engineering records. No research results are deleted.
- Keep historical bilingual legacy guides as archived documentation, not active startup instructions.
- Keep default port 8600, loopback and conflict guards; remove the obsolete 8501 reservation.
- Update distribution rules, developer launch config and test references.

## Verification required before merge

The original Gate B record reported successful scientific and browser regressions, but still recorded outstanding archive portability, full-project copy and audit log viewer limitations. This retirement does not implement those features or assert parity beyond the recorded evidence.

The repository was accessed via GitHub API. The isolated environment cannot clone GitHub or run Windows/engine tests. The lock is graph-pruned, not re-resolved by uv; validate it with `uv lock --check` and `uv sync --locked` before release, without upgrading existing pins. Run the full Python/backend test suite, engine regression, frontend unit and browser tests, distribution build, and Windows GUI/BAT startup (including installation, upload/import, offline start and recovery) before merging. Do not delete ignored local research data.
