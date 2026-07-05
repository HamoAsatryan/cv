"""add the cameras table

Revision ID: 0002_cameras
Revises: 0001_initial
Create Date: 2026-07-05

Additive migration introducing the Camera Management module's single table. It
depends only on the existing ``projects`` table (a camera belongs to exactly one
project, cascade-deleted with it) and touches nothing else in the schema.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_cameras"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the ``cameras`` table."""
    op.create_table(
        "cameras",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("stream_url", sa.String(length=2048), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("last_error", sa.String(length=1024), nullable=True),
        sa.Column("last_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("project_id", "name", name="uq_camera_project_name"),
    )
    op.create_index("ix_cameras_project_id", "cameras", ["project_id"])
    op.create_index("ix_cameras_name", "cameras", ["name"])


def downgrade() -> None:
    """Drop the ``cameras`` table."""
    op.drop_index("ix_cameras_name", table_name="cameras")
    op.drop_index("ix_cameras_project_id", table_name="cameras")
    op.drop_table("cameras")
