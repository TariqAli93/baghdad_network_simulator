"""job indexes: one job per legacy run folder (unique), listing by creation time.

Revision ID: 0003
Revises: 0002
"""
from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # duplicates adopted before this revision (none expected: adoption ran under the supervisor lease) would stop
    # the unique index: they are reported, never deleted
    dup = op.get_bind().exec_driver_sql(
        "SELECT legacy_folder, COUNT(*) FROM jobs WHERE legacy_folder IS NOT NULL GROUP BY legacy_folder "
        "HAVING COUNT(*) > 1").fetchall()
    if dup:
        raise RuntimeError(f"jobs share a legacy folder, resolve before migrating: {dup[:5]}")
    op.create_index("ux_jobs_legacy_folder", "jobs", ["legacy_folder"], unique=True)
    op.create_index("ix_jobs_created_at", "jobs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_jobs_created_at", table_name="jobs")
    op.drop_index("ux_jobs_legacy_folder", table_name="jobs")
