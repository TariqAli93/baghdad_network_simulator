"""project lifecycle: archive, trash, duplication provenance

- projects.archived_at: archived (read-only, hidden from the register by default); restored by clearing it.
- projects.deleted_at: moved to the trash (soft deletion, the default and reversible); restored by clearing it.
  Permanent deletion removes database records only, after the trash and an explicit confirmation; files are never
  deleted (project-driven Task 05).
- projects.duplicated_from: the project a duplicate was made from (its configuration copied, its results referenced).

Additive only: existing projects are active (both timestamps null).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-01
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('archived_at', sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column('deleted_at', sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column('duplicated_from', sa.String(length=36), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('duplicated_from')
        batch_op.drop_column('deleted_at')
        batch_op.drop_column('archived_at')
