"""Add GitLab provider support

Revision ID: 567625313573
Revises: c1a2b3d4e5f6
Create Date: 2026-02-22 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "567625313573"
down_revision: Union[str, Sequence[str], None] = "c1a2b3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gitlab_connection",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False, index=True),
        sa.Column("base_url", sa.String(512), nullable=False),
        sa.Column("username", sa.String(255), nullable=False),
        sa.Column("token", sa.String(2048), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "base_url", name="uq_gitlab_connection_user_url"),
    )

    # Add gitlab to repo_provider enum
    op.execute("ALTER TYPE repo_provider ADD VALUE IF NOT EXISTS 'gitlab'")

    op.add_column(
        "project",
        sa.Column(
            "gitlab_connection_id",
            sa.Integer(),
            sa.ForeignKey("gitlab_connection.id"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_project_gitlab_connection_id",
        "project",
        ["gitlab_connection_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_project_gitlab_connection_id", table_name="project")
    op.drop_column("project", "gitlab_connection_id")
    op.drop_table("gitlab_connection")
