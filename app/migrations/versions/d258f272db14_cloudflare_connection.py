"""Add Cloudflare connection with OAuth and tunnel support

Revision ID: d258f272db14
Revises: 567625313573
Create Date: 2026-02-22 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d258f272db14"
down_revision: Union[str, Sequence[str], None] = "567625313573"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "cloudflare_connection",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(32), sa.ForeignKey("team.id"), nullable=False, index=True),
        sa.Column("account_id", sa.String(64), nullable=False),
        sa.Column("account_name", sa.String(255), nullable=False, server_default=""),
        sa.Column(
            "auth_method",
            sa.Enum("oauth", "api_token", name="cloudflare_auth_method"),
            nullable=False,
            server_default="api_token",
        ),
        sa.Column("api_token", sa.String(2048), nullable=False),
        sa.Column("oauth_refresh_token", sa.String(2048), nullable=True),
        sa.Column("oauth_expires_at", sa.DateTime(), nullable=True),
        sa.Column("tunnel_id", sa.String(64), nullable=True),
        sa.Column("tunnel_name", sa.String(255), nullable=True),
        sa.Column("tunnel_token", sa.String(4096), nullable=True),
        sa.Column("tunnel_container_id", sa.String(64), nullable=True),
        sa.Column(
            "created_by_user_id",
            sa.Integer(),
            sa.ForeignKey("user.id", use_alter=True, ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("team_id", "account_id", name="uq_cloudflare_connection_team_account"),
    )

    op.add_column(
        "domain",
        sa.Column("cloudflare_zone_id", sa.String(64), nullable=True),
    )
    op.add_column(
        "domain",
        sa.Column("cloudflare_record_id", sa.String(64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("domain", "cloudflare_record_id")
    op.drop_column("domain", "cloudflare_zone_id")
    op.drop_table("cloudflare_connection")
    op.execute("DROP TYPE IF EXISTS cloudflare_auth_method")
