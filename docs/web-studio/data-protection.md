# Local Web Studio — data protection before Phase 2

Recorded 2026-11-28, before any database or migration code ran.

## Recovery points

| What | Where |
|---|---|
| Git checkpoint before the studio | tag `checkpoint/pre-local-web-studio` → `370af3f` |
| Git checkpoint before Phase 2 | tag `checkpoint/pre-phase2` → `03249eb` |
| Legacy data backup | `outputs/studio/backups/legacy-20261128T015451Z.zip` (73 MB compressed, 127.1 MB of files, 4,951 files) with `legacy-20261128T015451Z.manifest.json` (path, size and SHA-256 of every file); every archive entry was read back and matched its checksum |
| Delivery fallback | `dist/baghdad-network-simulator-delivery-candidate-349526a.zip` (unchanged) |

The backup covers `outputs/experiments` (with `.deleted/`), `outputs/runs`, `outputs/validation`,
`outputs/datasets`, `outputs/roadmap`, `outputs/app_runs`, `outputs/atmosphere`, `configs`, `data/scenes`,
`data/cache/pathgain` (every trace computed so far) and `validation/`. Not included: `data/raw` (immutable, hashed,
in git), compiled kernels and work folders (rebuilt). `outputs/studio/` is git-ignored, so neither `git clean -fd`
nor a "discard untracked changes" removes it. Tool: `uv run python -m bns_studio.backup legacy` (never overwrites;
`database` makes a consistent SQLite copy with the online backup API once the studio database exists).

## Missing historical files (documented, not restored)

Read-only listing of the Windows Recycle Bin (`outputs/studio/phase2/recycle-bin.json`, 63 items from this
project). Nothing was restored, moved or deleted.

| Deleted (local time) | Files | From |
|---|---|---|
| 2026-11-27 18:48 | 4 experiments: `exp-20261127T145355-4b3a.json` ("شبكة العرض التوضيحي"), `exp-20261127T150425-verification-5g-and-candidate-6g-a098.json`, `exp-20261127T150905-verification-same-stations-candi-cfb6.json`, `exp-20261127T151827-verification-cancel-and-resume-s-75ca.json` | `outputs/experiments` |
| 2026-11-27 23:47 | 8 files each (manifest, summary, network.npz, figures, summary.md) of 6 runs: `…-osm+fp_3d_globfp-standard-3sites-ws-20261127T193108Z`, `…-synthetic_urban-…-standard-1sites-ws-20261127T160224Z`, `…-preview-4sites-ws-20261127T201025Z`, `…T201600Z`, `…T202256Z`, `…T202922Z` | `outputs/runs/development` |
| 2026-11-27 03:57–03:59 | 9 files of `multi_site-…-osm+fp_3d_globfp-standard-1sites-20261127T005005Z` | `outputs/runs/development` |
| 2026-11-27 15:57 | `report-en.html`, `report-ar.html` of `…-standard-1sites-20261127T121824Z` (generated reports; the run itself is complete) | `outputs/runs/development` |

The 7 run folders keep only their git-ignored `cells_*.csv`; the studio lists them as incomplete runs and imports
nothing from them. The experiments' configurations are also recorded in their runs' manifests where those runs
survived.

**If you restore them** (Explorer → Recycle Bin → select → Restore): each file returns to its own folder; none
of these folders holds a newer file of the same name, so nothing is overwritten. Re-run the inventory afterwards
(`uv run python -m bns_studio.migration.discover`) and the migration (idempotent) to import the restored runs.

## Rules the migration follows

- Reads legacy files, never writes, renames or deletes them; records each file's SHA-256.
- Idempotent: a file already imported with the same checksum is skipped; a changed file is reported, not merged.
- Missing or incomplete records are reported; nothing is invented for them.
- The database is backed up with the SQLite backup API before every schema migration.
