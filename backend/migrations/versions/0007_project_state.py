"""project state and last opening

- projects.state: what the user had open in the project (screen, study area, experiment), saved by the interface
  (project-driven Task 04); JSON, empty for imported projects until first opened.
- projects.last_opened_at: when the project was last opened (UTC ISO 8601), for the recent-projects order.

Additive only: existing rows keep their values; a project still needs no study area.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-01
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('state', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('last_opened_at', sa.String(length=40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('last_opened_at')
        batch_op.drop_column('state')
