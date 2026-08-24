"""audit log table

Revision ID: a3b4c5d6e7f8
Revises: d258f272db14
Create Date: 2025-01-20 12:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = "a3b4c5d6e7f8"
down_revision = "d258f272db14"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("user.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "team_id",
            sa.String(32),
            sa.ForeignKey("team.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "project_id",
            sa.String(32),
            sa.ForeignKey("project.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("resource_type", sa.String(50), nullable=True),
        sa.Column("resource_id", sa.String(64), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(256), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_user_id", "audit_log", ["user_id"])
    op.create_index("ix_audit_log_team_id", "audit_log", ["team_id"])
    op.create_index("ix_audit_log_project_id", "audit_log", ["project_id"])
    op.create_index("ix_audit_log_action", "audit_log", ["action"])
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])

    op.create_table(
        "notification",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("user.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            sa.String(32),
            sa.ForeignKey("team.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "project_id",
            sa.String(32),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("type", sa.String(50), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("link", sa.String(500), nullable=True),
        sa.Column("read", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notification_user_id", "notification", ["user_id"])
    op.create_index("ix_notification_team_id", "notification", ["team_id"])
    op.create_index("ix_notification_project_id", "notification", ["project_id"])
    op.create_index("ix_notification_read", "notification", ["read"])
    op.create_index("ix_notification_created_at", "notification", ["created_at"])

    op.create_table(
        "redirect_rule",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column(
            "project_id",
            sa.String(32),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_path", sa.String(500), nullable=False),
        sa.Column("target_url", sa.String(500), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False, server_default="301"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_redirect_rule_project_id", "redirect_rule", ["project_id"])

    op.create_table(
        "project_webhook",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column(
            "project_id",
            sa.String(32),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("url", sa.String(2048), nullable=False),
        sa.Column("secret", sa.String(512), nullable=True),
        sa.Column("events", sa.JSON(), nullable=False),
        sa.Column("status", sa.Enum("active", "disabled", name="project_webhook_status"), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_webhook_project_id", "project_webhook", ["project_id"])
    op.create_index("ix_project_webhook_created_at", "project_webhook", ["created_at"])

    op.create_table(
        "cron_job",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column(
            "project_id",
            sa.String(32),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("schedule", sa.String(100), nullable=False),
        sa.Column("branch", sa.String(200), nullable=False, server_default="main"),
        sa.Column("environment_id", sa.String(50), nullable=True),
        sa.Column("status", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_cron_job_project_id", "cron_job", ["project_id"])
    op.create_index("ix_cron_job_next_run_at", "cron_job", ["next_run_at"])

    op.create_table(
        "project_permission",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "project_id",
            sa.String(32),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("user.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.Enum("owner", "admin", "creator", "member", name="project_permission_role"), nullable=False, server_default="member"),
        sa.Column("can_deploy", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("can_view_logs", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("can_manage_settings", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("can_manage_env_vars", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("can_manage_domains", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("can_delete", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "user_id", name="uq_project_permission_project_user"),
    )
    op.create_index("ix_project_permission_project_id", "project_permission", ["project_id"])
    op.create_index("ix_project_permission_user_id", "project_permission", ["user_id"])

    op.create_table(
        "api_key",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("user.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("token", sa.String(128), nullable=False),
        sa.Column("status", sa.Enum("active", "revoked", name="api_key_status"), nullable=False, server_default="active"),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token", name="uq_api_key_token"),
    )
    op.create_index("ix_api_key_user_id", "api_key", ["user_id"])

    op.create_table(
        "queue_worker",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column(
            "project_id",
            sa.String(32),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("redis_db", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worker_command", sa.String(500), nullable=False, server_default=""),
        sa.Column("worker_container_id", sa.String(64), nullable=True),
        sa.Column("status", sa.Enum("pending", "active", "stopped", "error", name="queue_worker_status"), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_queue_worker_project_id", "queue_worker", ["project_id"])

    op.create_table(
        "bitbucket_connection",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("user.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("workspace", sa.String(100), nullable=False),
        sa.Column("token", sa.String(512), nullable=False),
        sa.Column("token_type", sa.String(20), nullable=False, server_default="app"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bitbucket_connection_user_id", "bitbucket_connection", ["user_id"])

    op.create_table(
        "remote_node",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("host", sa.String(255), nullable=False),
        sa.Column("docker_url", sa.String(255), nullable=False),
        sa.Column("tls_ca", sa.Text(), nullable=True),
        sa.Column("tls_cert", sa.Text(), nullable=True),
        sa.Column("tls_key", sa.Text(), nullable=True),
        sa.Column("labels", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("status", sa.Enum("online", "offline", "disabled", name="remote_node_status"), nullable=False, server_default="online"),
        sa.Column("max_deployments", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
    )

    op.add_column("project", sa.Column("remote_node_id", sa.String(32), sa.ForeignKey("remote_node.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_project_remote_node_id", "project", ["remote_node_id"])


def downgrade() -> None:
    op.drop_index("ix_project_remote_node_id", table_name="project")
    op.drop_column("project", "remote_node_id")
    op.drop_table("remote_node")
    op.drop_index("ix_bitbucket_connection_user_id", table_name="bitbucket_connection")
    op.drop_table("bitbucket_connection")
    op.drop_index("ix_queue_worker_project_id", table_name="queue_worker")
    op.drop_table("queue_worker")
    op.drop_index("ix_api_key_user_id", table_name="api_key")
    op.drop_table("api_key")
    op.drop_index("ix_project_permission_user_id", table_name="project_permission")
    op.drop_index("ix_project_permission_project_id", table_name="project_permission")
    op.drop_table("project_permission")
    op.drop_index("ix_cron_job_next_run_at", table_name="cron_job")
    op.drop_index("ix_cron_job_project_id", table_name="cron_job")
    op.drop_table("cron_job")
    op.drop_index("ix_project_webhook_created_at", table_name="project_webhook")
    op.drop_index("ix_project_webhook_project_id", table_name="project_webhook")
    op.drop_table("project_webhook")
    op.drop_index("ix_redirect_rule_project_id", table_name="redirect_rule")
    op.drop_table("redirect_rule")
    op.drop_index("ix_notification_created_at", table_name="notification")
    op.drop_index("ix_notification_read", table_name="notification")
    op.drop_index("ix_notification_project_id", table_name="notification")
    op.drop_index("ix_notification_team_id", table_name="notification")
    op.drop_index("ix_notification_user_id", table_name="notification")
    op.drop_table("notification")
    op.drop_index("ix_audit_log_created_at", table_name="audit_log")
    op.drop_index("ix_audit_log_action", table_name="audit_log")
    op.drop_index("ix_audit_log_project_id", table_name="audit_log")
    op.drop_index("ix_audit_log_team_id", table_name="audit_log")
    op.drop_index("ix_audit_log_user_id", table_name="audit_log")
    op.drop_table("audit_log")
