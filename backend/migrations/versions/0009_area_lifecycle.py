"""Project study-area display metadata, lifecycle and immutable geometry ancestry.

Revision ID: 0009
Revises: 0008
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("study_areas", sa.Column("display_name", sa.String(200), nullable=True))
    op.add_column("study_areas", sa.Column("description", sa.Text(), nullable=True))
    for field in ("archived_at", "deleted_at"):
        op.add_column("study_areas", sa.Column(field, sa.String(40), nullable=True))
    for field in ("revised_from", "duplicated_from"):
        op.add_column("study_areas", sa.Column(field, sa.String(36), nullable=True))


def downgrade() -> None:
    for field in ("duplicated_from", "revised_from", "deleted_at", "archived_at", "description", "display_name"):
        op.drop_column("study_areas", field)
