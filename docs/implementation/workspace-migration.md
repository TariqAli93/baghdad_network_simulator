# Moving an installation to a workspace folder

The studio stores user data either in the repository itself (the **legacy layout**, the default) or in a
**workspace folder** outside it (`BNS_WORKSPACE`, Task 02, `src/bns/storage.py`). The migration copies an existing
installation into a workspace folder. It never changes, moves or deletes anything in the installation.

Do not run it on the research installation without the owner's explicit approval.

## Steps

Stop the studio (and wait for running simulations) first. Then, from the repository folder:

```
uv run python -m bns_studio.migration.workspace plan    --target "D:\BNS workspace"
uv run python -m bns_studio.migration.workspace migrate --target "D:\BNS workspace" --confirm
uv run python -m bns_studio.migration.workspace verify  --target "D:\BNS workspace"
uv run python -m bns_studio.migration.workspace status  --target "D:\BNS workspace"
```

- `plan` is a dry run. It reads the installation and the target, and writes nothing. Add
  `--report FILE.json` to keep the report (JSON and `.md`). The exit code is 1 when there are conflicts.
- `migrate` (needs `--confirm`) refuses while a studio server or a simulation job uses the database. It works in
  this order:
  1. It backs up the database with SQLite's online backup, then checks the copy (integrity, row counts per
     table). It also copies `configs/study_area.yaml`. Both go to
     `<target>/studio/backups/pre-workspace-migration-<UTC>/`.
  2. It copies the files: scenes, runs, datasets, experiments (including `.deleted/`), run-control folders,
     preferences, validation results, maps, study-area records and the studio folder. It also copies the
     path-gain cache and the user's own raw data (snapshots and height files of studio-created areas, and
     observation files). Each file is copied under a temporary name, its SHA-256 is checked, then it is renamed.
  3. It writes the study areas created in the studio to `<target>/study_areas/study_area.yaml`.
  4. It copies the database with SQLite's online backup, **unchanged**.
  5. It verifies the result.
- `verify` repeats the checks:
  - the checksums of every copied file;
  - `PRAGMA integrity_check` and `foreign_key_check`;
  - the row count of every table;
  - every study area created in the studio;
  - every recorded path: one that names a file in the installation must name a file in the workspace.
- The switch is explicit: set `BNS_WORKSPACE` to the target folder, then start the studio.

## What stays in the repository

- The research configuration (`configs/`).
- The committed research raw data (`data/raw/`).
- Compiled kernels (`data/cache/drjit`, rebuilt on the first trace).
- Temporary work folders.
- `outputs/` folders that have no workspace location yet (roadmap notes, acceptance records, launcher logs,
  screenshots, atmosphere tables). The `plan` report lists each one.

The application keeps reading these from the repository.

## Recorded paths, IDs and provenance

The database is copied as it is. Rows, UUIDs, classifications, run records (immutable by trigger), manifests and
import records are unchanged.

Recorded paths are layout-independent *record keys*: `data/scenes/<area>/<variant>` names `<workspace>/scenes/...`
in a workspace (`Workspace.record_key` / `Workspace.recorded`). The importer writes the same keys in both layouts,
so an import in the workspace recognises everything imported before.

## Conflicts, duplicates, missing records

- **A target file with other bytes** is a conflict. Nothing is overwritten and the migration stops before the
  database. Move the target file aside by hand, then run `migrate` again.
- **A target file with the same bytes** counts as already copied. This is what makes a second run a no-op and
  lets an interrupted run continue.
- **An existing `bns.sqlite` in the target that this migration did not make** is never replaced.
- **A study area in the target's file:**
  - an identical entry is the same record;
  - a different entry is a conflict;
  - a study area whose identical entry appears in both the research configuration and the workspace file is read
    once.
- **Run folders without a manifest** are copied and listed as warnings. **Recorded paths that were already
  missing in the installation** are reported (`missing_before`); they are not failures.
- **Two source files for one target** are reported as duplicates (not possible with the current layouts).

## Rollback and recovery

The installation was only read, so there is nothing to undo.

- **To go back:** close the studio and remove the `BNS_WORKSPACE` setting. The application uses the repository
  exactly as before.
- **The workspace folder** can be kept or moved aside. Delete it only by hand, once it is no longer needed.
- **An interrupted migration:** run `migrate` again. The state file
  `<target>/studio/migrations/workspace-migration.json` records the phase and every copied file.
- **A damaged workspace database:** restore it from the pre-migration backup in
  `<target>/studio/backups/pre-workspace-migration-<UTC>/bns.sqlite`, or run the migration into a new, empty
  folder.

## Not covered

- New data written in the repository after a migration is not copied automatically. Running `migrate` again
  copies new files, but the database is copied only once. If the installation's database changed afterwards,
  `verify` reports different row counts; migrate into a new, empty folder instead.
- Moving a workspace to another folder is a plain folder copy: records are relative to the workspace.
