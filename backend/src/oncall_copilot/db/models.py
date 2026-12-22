"""The PostgreSQL tables. docs/design.md describes them in "Data model".

The migrations in backend/migrations/ create the tables. After a change here, add a migration. LangGraph creates its own
checkpoint tables, so they are not here.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {
        str: Text,
        datetime: DateTime(timezone=True),
        list[str]: ARRAY(Text),
        list[dict[str, Any]]: JSONB,
        dict[str, float | None]: JSONB,
        dict[str, dict[str, Any]]: JSONB,
    }


class Service(Base):
    """One service of the catalog. Only the simulated mode uses the sample columns."""

    __tablename__ = "services"
    __table_args__ = (
        CheckConstraint(
            "sample_status IN ('healthy', 'degraded', 'down', 'unknown')", name="ck_services_sample_status"
        ),
    )

    name: Mapped[str] = mapped_column(primary_key=True)
    workload: Mapped[str]  # the name of the Kubernetes Deployment
    # Each item has name, unit, threshold (a higher value is a fault) and query (PromQL, or null if there is none)
    metrics: Mapped[list[dict[str, Any]]] = mapped_column(server_default=text("'[]'"))
    sample_status: Mapped[str | None]
    sample_detail: Mapped[str | None]
    sample_logs: Mapped[list[str]] = mapped_column(server_default=text("'{}'"))
    # The value of each metric, by name. Null shows that the metric is not available
    sample_metrics: Mapped[dict[str, float | None]] = mapped_column(server_default=text("'{}'"))
    # The new sample values after a restart, by service: a restart can also correct a different service. Each item can
    # have status, detail, logs and metrics. A value that is not given does not change. Null: no value changes
    sample_restart: Mapped[dict[str, dict[str, Any]] | None]


class Conversation(Base):
    """The owner of a thread, and the lease of the process that runs its graph."""

    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint("(lease_holder IS NULL) = (lease_expires_at IS NULL)", name="ck_conversations_lease"),
    )

    thread_id: Mapped[UUID] = mapped_column(primary_key=True)
    owner: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    lease_holder: Mapped[str | None]
    lease_expires_at: Mapped[datetime | None]
    recovery_attempts: Mapped[int] = mapped_column(server_default=text("0"))


class Restart(Base):
    """One restart request, from the request to the outcome. This is the only record of an approval."""

    __tablename__ = "restarts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('awaiting_approval', 'pending', 'rejected', 'expired', 'cancelled', 'succeeded', 'failed')",
            name="ck_restarts_status",
        ),
        CheckConstraint("expires_at > requested_at", name="ck_restarts_expiry"),
        # No restart can be approved or have an outcome without the name of the approver
        CheckConstraint(
            "CASE WHEN status IN ('awaiting_approval', 'expired')"
            " THEN decided_by IS NULL AND decided_at IS NULL AND note IS NULL"
            " ELSE decided_by IS NOT NULL AND decided_at IS NOT NULL END",
            name="ck_restarts_decision",
        ),
        CheckConstraint(
            "(status IN ('cancelled', 'succeeded', 'failed')) = (finished_at IS NOT NULL)",
            name="ck_restarts_outcome",
        ),
        Index(
            "uq_restarts_awaiting_thread",
            "thread_id",
            unique=True,
            postgresql_where=text("status = 'awaiting_approval'"),
        ),
        Index(
            "uq_restarts_active_service",
            "service",
            unique=True,
            postgresql_where=text("status IN ('awaiting_approval', 'pending')"),
        ),
    )

    approval_id: Mapped[UUID] = mapped_column(primary_key=True)
    thread_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.thread_id"))
    service: Mapped[str] = mapped_column(ForeignKey("services.name"))
    reason: Mapped[str]
    runbook: Mapped[str]
    requested_by: Mapped[str]
    requested_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(server_default=text("'awaiting_approval'"))
    decided_by: Mapped[str | None]
    decided_at: Mapped[datetime | None]
    note: Mapped[str | None]
    finished_at: Mapped[datetime | None]
    detail: Mapped[str | None]


class Notification(Base):
    """Outbox of the Slack messages. Each event of a restart occurs one time."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "event IN ('approval_requested', 'approved', 'rejected', 'expired', 'finished')",
            name="ck_notifications_event",
        ),
        CheckConstraint("status IN ('pending', 'sent', 'failed')", name="ck_notifications_status"),
        UniqueConstraint("approval_id", "event", name="uq_notifications_approval_event"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    approval_id: Mapped[UUID] = mapped_column(ForeignKey("restarts.approval_id"))
    event: Mapped[str]
    message: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    status: Mapped[str] = mapped_column(server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    slack_thread_id: Mapped[str | None]


class Session(Base):
    """A signed-in user. The table contains only the hash of the session ID."""

    __tablename__ = "sessions"

    session_hash: Mapped[str] = mapped_column(primary_key=True)
    username: Mapped[str]
    groups: Mapped[list[str]]
    expires_at: Mapped[datetime]
