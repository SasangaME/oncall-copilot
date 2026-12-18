"""Create the tables"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "services",
        sa.Column("name", sa.Text, primary_key=True),
        sa.Column("workload", sa.Text, nullable=False),
        sa.Column("metrics", postgresql.JSONB, server_default=sa.text("'[]'"), nullable=False),
        sa.Column("sample_status", sa.Text),
        sa.Column("sample_detail", sa.Text),
        sa.Column("sample_logs", postgresql.ARRAY(sa.Text), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("sample_metrics", postgresql.JSONB, server_default=sa.text("'{}'"), nullable=False),
        sa.CheckConstraint(
            "sample_status IN ('healthy', 'degraded', 'down', 'unknown')", name="ck_services_sample_status"
        ),
    )
    op.create_table(
        "conversations",
        sa.Column("thread_id", sa.Uuid, primary_key=True),
        sa.Column("owner", sa.Text, nullable=False),
        sa.Column("created_at", TIME, server_default=sa.func.now(), nullable=False),
        sa.Column("lease_holder", sa.Text),
        sa.Column("lease_expires_at", TIME),
        sa.Column("recovery_attempts", sa.Integer, server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint("(lease_holder IS NULL) = (lease_expires_at IS NULL)", name="ck_conversations_lease"),
    )
    op.create_table(
        "restarts",
        sa.Column("approval_id", sa.Uuid, primary_key=True),
        sa.Column("thread_id", sa.Uuid, sa.ForeignKey("conversations.thread_id"), nullable=False),
        sa.Column("service", sa.Text, sa.ForeignKey("services.name"), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("runbook", sa.Text, nullable=False),
        sa.Column("requested_by", sa.Text, nullable=False),
        sa.Column("requested_at", TIME, server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", TIME, nullable=False),
        sa.Column("status", sa.Text, server_default=sa.text("'awaiting_approval'"), nullable=False),
        sa.Column("decided_by", sa.Text),
        sa.Column("decided_at", TIME),
        sa.Column("note", sa.Text),
        sa.Column("finished_at", TIME),
        sa.Column("detail", sa.Text),
        sa.CheckConstraint(
            "status IN ('awaiting_approval', 'pending', 'rejected', 'expired', 'cancelled', 'succeeded', 'failed')",
            name="ck_restarts_status",
        ),
        sa.CheckConstraint("expires_at > requested_at", name="ck_restarts_expiry"),
        sa.CheckConstraint(
            "CASE WHEN status IN ('awaiting_approval', 'expired')"
            " THEN decided_by IS NULL AND decided_at IS NULL AND note IS NULL"
            " ELSE decided_by IS NOT NULL AND decided_at IS NOT NULL END",
            name="ck_restarts_decision",
        ),
        sa.CheckConstraint(
            "(status IN ('cancelled', 'succeeded', 'failed')) = (finished_at IS NOT NULL)",
            name="ck_restarts_outcome",
        ),
    )
    op.create_index(
        "uq_restarts_awaiting_thread",
        "restarts",
        ["thread_id"],
        unique=True,
        postgresql_where=sa.text("status = 'awaiting_approval'"),
    )
    op.create_index(
        "uq_restarts_active_service",
        "restarts",
        ["service"],
        unique=True,
        postgresql_where=sa.text("status IN ('awaiting_approval', 'pending')"),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("approval_id", sa.Uuid, sa.ForeignKey("restarts.approval_id"), nullable=False),
        sa.Column("event", sa.Text, nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("created_at", TIME, server_default=sa.func.now(), nullable=False),
        sa.Column("status", sa.Text, server_default=sa.text("'pending'"), nullable=False),
        sa.Column("attempts", sa.Integer, server_default=sa.text("0"), nullable=False),
        sa.Column("slack_thread_id", sa.Text),
        sa.CheckConstraint(
            "event IN ('approval_requested', 'approved', 'rejected', 'expired', 'finished')",
            name="ck_notifications_event",
        ),
        sa.CheckConstraint("status IN ('pending', 'sent', 'failed')", name="ck_notifications_status"),
        sa.UniqueConstraint("approval_id", "event", name="uq_notifications_approval_event"),
    )
    op.create_table(
        "sessions",
        sa.Column("session_hash", sa.Text, primary_key=True),
        sa.Column("username", sa.Text, nullable=False),
        sa.Column("groups", postgresql.ARRAY(sa.Text), nullable=False),
        sa.Column("expires_at", TIME, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("sessions")
    op.drop_table("notifications")
    op.drop_table("restarts")
    op.drop_table("conversations")
    op.drop_table("services")
