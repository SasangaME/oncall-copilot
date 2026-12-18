"""Make sure that the migrations agree with the models, and that the database enforces the limits of the design."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic import command
from conftest import alembic_config
from sqlalchemy import Connection, Engine, insert, inspect, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from oncall_copilot.db.models import Base, Conversation, Notification, Restart, Service

NOW = datetime(2026, 1, 15, 9, 12, tzinfo=UTC)
DECISION = {"decided_by": "approver@example.com", "decided_at": NOW}
OUTCOME = {"finished_at": NOW}


def new_thread(db: Connection) -> UUID:
    thread_id = uuid4()
    db.execute(insert(Conversation).values(thread_id=thread_id, owner="sam@example.com"))
    return thread_id


def request(thread_id: UUID, service: str = "redis-cache", **values: Any) -> dict[str, Any]:
    return {
        "approval_id": uuid4(),
        "thread_id": thread_id,
        "service": service,
        "reason": "Memory is full",
        "runbook": "redis-cache.md",
        "requested_by": "sam@example.com",
        "requested_at": NOW,
        "expires_at": NOW + timedelta(minutes=30),
        **values,
    }


def refused_by(db: Connection, statement: Any) -> str | None:
    """Return the name of the constraint that refuses this statement."""
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.execute(statement)
    return error.value.orig.diag.constraint_name


def test_migrations_agree_with_the_models(migrated_database: Engine) -> None:
    with migrated_database.connect() as connection:
        command.check(alembic_config(connection))
        inspector = inspect(connection)
        for table in Base.metadata.tables.values():
            in_models = {c.name for c in table.constraints if str(c.name).startswith("ck_")}
            assert {c["name"] for c in inspector.get_check_constraints(table.name)} == in_models


def test_migrations_can_be_undone(empty_database: Engine) -> None:
    with empty_database.connect() as connection:
        config = alembic_config(connection)
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        assert inspect(connection).get_table_names() == ["alembic_version"]
        command.upgrade(config, "head")


def test_sample_services(db: Connection) -> None:
    services = {row.name: row for row in db.execute(select(Service.__table__))}
    assert {name: row.sample_status for name, row in services.items()} == {
        "checkout-api": "degraded",
        "redis-cache": "degraded",
        "payments-worker": "down",
    }
    for row in services.values():
        assert {metric["name"] for metric in row.metrics} == set(row.sample_metrics)
    assert services["redis-cache"].sample_metrics["memory"] > 90
    assert "provider API key expired" in services["payments-worker"].sample_detail


def test_one_waiting_request_for_each_conversation(db: Connection) -> None:
    thread_id = new_thread(db)
    db.execute(insert(Restart).values(request(thread_id)))
    second = request(thread_id, "checkout-api")
    assert refused_by(db, insert(Restart).values(second)) == "uq_restarts_awaiting_thread"


@pytest.mark.parametrize("active", [{}, {"status": "pending", **DECISION}])
def test_one_active_request_for_each_service(db: Connection, active: dict[str, Any]) -> None:
    db.execute(insert(Restart).values(request(new_thread(db), **active)))
    second = request(new_thread(db))
    assert refused_by(db, insert(Restart).values(second)) == "uq_restarts_active_service"
    # The restart tool uses this statement. It must not raise an error
    new_row = pg_insert(Restart).values(second).on_conflict_do_nothing().returning(Restart.approval_id)
    assert db.execute(new_row).first() is None


@pytest.mark.parametrize(
    "ended",
    [
        {"status": "rejected", **DECISION},
        {"status": "expired"},
        {"status": "cancelled", **DECISION, **OUTCOME},
        {"status": "succeeded", **DECISION, **OUTCOME},
        {"status": "failed", **DECISION, **OUTCOME},
    ],
    ids=lambda values: values["status"],
)
def test_new_request_after_the_first_one_ended(db: Connection, ended: dict[str, Any]) -> None:
    thread_id = new_thread(db)
    db.execute(insert(Restart).values(request(thread_id, **ended)))
    db.execute(insert(Restart).values(request(thread_id)))


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"status": "approved", **DECISION}, "ck_restarts_status"),
        ({"status": "pending"}, "ck_restarts_decision"),
        ({"status": "succeeded", **OUTCOME}, "ck_restarts_decision"),
        ({"status": "expired", **DECISION}, "ck_restarts_decision"),
        ({"status": "succeeded", **DECISION}, "ck_restarts_outcome"),
        ({"status": "pending", **DECISION, **OUTCOME}, "ck_restarts_outcome"),
        ({"expires_at": NOW}, "ck_restarts_expiry"),
    ],
)
def test_incorrect_restart_is_refused(db: Connection, values: dict[str, Any], constraint: str) -> None:
    row = request(new_thread(db), **values)
    assert refused_by(db, insert(Restart).values(row)) == constraint


def test_unknown_service_is_refused(db: Connection) -> None:
    row = request(new_thread(db), "no-such-service")
    assert refused_by(db, insert(Restart).values(row)) == "restarts_service_fkey"


def test_one_notification_for_each_event(db: Connection) -> None:
    row = request(new_thread(db))
    db.execute(insert(Restart).values(row))
    event = insert(Notification).values(approval_id=row["approval_id"], event="approval_requested", message="Restart?")
    db.execute(event)
    assert refused_by(db, event) == "uq_notifications_approval_event"


def test_lease_has_a_holder_and_an_expiry_time(db: Connection) -> None:
    thread_id = new_thread(db)
    lease = update(Conversation).where(Conversation.thread_id == thread_id)
    assert refused_by(db, lease.values(lease_holder="replica-1")) == "ck_conversations_lease"
    db.execute(lease.values(lease_holder="replica-1", lease_expires_at=NOW))
