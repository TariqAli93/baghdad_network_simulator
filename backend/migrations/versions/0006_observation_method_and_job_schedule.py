"""observation method and job schedule

- building_observations.method: how the height was obtained, in words (the method class says what kind it is); the
  observations file the core reads has a method column, empty until now (Phase 3 open point).
- jobs.not_before: a scheduled job (A17) is not started before this UTC time.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-28
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('building_observations', schema=None) as batch_op:
        batch_op.add_column(sa.Column('method', sa.Text(), nullable=False, server_default=''))
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('not_before', sa.String(length=40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.drop_column('not_before')
    with op.batch_alter_table('building_observations', schema=None) as batch_op:
        batch_op.drop_column('method')
