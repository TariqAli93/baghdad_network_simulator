"""runs fully immutable: every recorded column protected, runs and results never deleted

A run records what was computed; only its invalidation (status, invalid_reason, from configs/invalidated_runs.yaml)
and its links (project, experiment) may change. Revision 0001 protected the identity and the manifest; the engine
backend, scene fingerprint, engine versions, area, variant, profile and the other recorded values were still
writable, and result rows could be deleted and inserted again. Validation scope (bns.analysis.validation_scope)
compares exactly these values.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-28
"""
from __future__ import annotations

from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

RECORDED = ("id", "run_key", "legacy_experiment_id", "kind", "source", "manifest_generation", "mode_folder", "path",
            "area", "variant", "profile", "backend", "created_utc", "classification", "classification_result",
            "scene_fingerprint", "engine_versions", "manifest", "manifest_sha256", "summary_sha256", "arrays_sha256",
            "imported_at")
RESULTS = ("result_grids", "result_metrics", "result_distributions", "planning_results", "validation_results")


def upgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS runs_immutable")
    op.execute(f"CREATE TRIGGER runs_immutable BEFORE UPDATE OF {', '.join(RECORDED)} ON runs "
               "BEGIN SELECT RAISE(ABORT, 'runs are immutable'); END")
    for table in ("runs", *RESULTS):
        op.execute(f"CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table} "
                   f"BEGIN SELECT RAISE(ABORT, '{table} rows are never deleted'); END")


def downgrade() -> None:
    for table in ("runs", *RESULTS):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_delete")
    op.execute("DROP TRIGGER IF EXISTS runs_immutable")
    op.execute("CREATE TRIGGER runs_immutable BEFORE UPDATE OF run_key, path, kind, source, manifest, "
               "manifest_sha256, summary_sha256, arrays_sha256, classification, classification_result, created_utc "
               "ON runs BEGIN SELECT RAISE(ABORT, 'runs are immutable'); END")
