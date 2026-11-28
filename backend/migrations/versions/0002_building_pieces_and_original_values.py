"""building pieces and original values: a building id may stand for several footprints (pieces of one OSM
multipolygon); the untouched original height values (OSM tags, conflict flag) and structure tags; roadmap purpose
and reference licence.

Revision ID: 0002
Revises: 0001
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# 0001 left the unique key of buildings unnamed; batch mode needs a name to drop it
NAMES = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def upgrade() -> None:
    # the unique key changes, which SQLite can only do by rebuilding the table (batch mode); foreign keys are off
    # during migrations (bns_studio.database.engine.upgrade), so the rebuild cascades nothing; ids are kept, so the
    # R*Tree rows stay valid; the delete trigger lives on the table and is recreated
    op.execute("DROP TRIGGER IF EXISTS buildings_rtree_delete")
    with op.batch_alter_table("buildings", recreate="always", naming_convention=NAMES) as b:
        b.add_column(sa.Column("piece", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("structure_tags", sa.JSON(), nullable=True))
        b.drop_constraint("uq_buildings_scene_build_id", type_="unique")
        b.create_unique_constraint("uq_buildings_scene_build_id", ["scene_build_id", "building_key", "piece"])
    op.execute("CREATE TRIGGER buildings_rtree_delete AFTER DELETE ON buildings "
               "BEGIN DELETE FROM buildings_rtree WHERE id = OLD.id; END")
    with op.batch_alter_table("building_height_history") as b:
        b.add_column(sa.Column("original_height_tag", sa.Text(), nullable=True))
        b.add_column(sa.Column("original_levels_tag", sa.Text(), nullable=True))
        b.add_column(sa.Column("height_conflict", sa.Boolean(), nullable=True))
    with op.batch_alter_table("roadmap_stages") as b:
        b.add_column(sa.Column("purpose", sa.Text(), nullable=True))
    with op.batch_alter_table("references") as b:
        b.add_column(sa.Column("licence", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("references") as b:
        b.drop_column("licence")
    with op.batch_alter_table("roadmap_stages") as b:
        b.drop_column("purpose")
    with op.batch_alter_table("building_height_history") as b:
        b.drop_column("height_conflict")
        b.drop_column("original_levels_tag")
        b.drop_column("original_height_tag")
    op.execute("DROP TRIGGER IF EXISTS buildings_rtree_delete")
    with op.batch_alter_table("buildings", recreate="always", naming_convention=NAMES) as b:
        b.drop_constraint("uq_buildings_scene_build_id", type_="unique")
        b.create_unique_constraint("uq_buildings_scene_build_id", ["scene_build_id", "building_key"])
        b.drop_column("structure_tags")
        b.drop_column("piece")
    op.execute("CREATE TRIGGER buildings_rtree_delete AFTER DELETE ON buildings "
               "BEGIN DELETE FROM buildings_rtree WHERE id = OLD.id; END")
