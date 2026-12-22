"""Make sure that the simulated provider reports the sample values and restarts a service only one time."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import Connection, Engine, create_engine, insert, select, update

from oncall_copilot.config import Settings
from oncall_copilot.db.models import Conversation, Restart, Service
from oncall_copilot.providers import RecordOutcome, RestartOutcome, UnknownServiceError, infrastructure_provider
from oncall_copilot.providers.simulated import SampleValues, SimulatedProvider

NOW = datetime(2026, 1, 15, 9, 12, tzinfo=UTC)


@pytest.fixture
def provider(own_database: Engine) -> SimulatedProvider:
    return SimulatedProvider(own_database)


def approved_restart(engine: Engine, service: str) -> UUID:
    """Add a `pending` restart, as after an approval."""
    thread_id, approval_id = uuid4(), uuid4()
    with engine.begin() as connection:
        connection.execute(insert(Conversation).values(thread_id=thread_id, owner="sam@example.com"))
        connection.execute(
            insert(Restart).values(
                approval_id=approval_id,
                thread_id=thread_id,
                service=service,
                reason="Memory is full",
                runbook=f"{service}.md",
                requested_by="sam@example.com",
                requested_at=NOW,
                expires_at=NOW + timedelta(minutes=30),
                status="pending",
                decided_by="approver@example.com",
                decided_at=NOW,
            )
        )
    return approval_id


def recorder(approval_id: UUID, calls: list[RestartOutcome]) -> RecordOutcome:
    """Record the outcome as the restart tool does: only if the row is still `pending`."""

    def record(connection: Connection, outcome: RestartOutcome) -> bool:
        calls.append(outcome)
        result = connection.execute(
            update(Restart)
            .where(Restart.approval_id == approval_id, Restart.status == "pending")
            .values(status=outcome.status, finished_at=NOW, detail=outcome.detail)
        )
        return result.rowcount == 1

    return record


def restart_status(engine: Engine, approval_id: UUID) -> str | None:
    with engine.connect() as connection:
        return connection.scalar(select(Restart.status).where(Restart.approval_id == approval_id))


def test_list_services(provider: SimulatedProvider) -> None:
    statuses = provider.list_services()
    assert [(s.service, s.health) for s in statuses] == [
        ("checkout-api", "degraded"),
        ("payments-worker", "down"),
        ("redis-cache", "degraded"),
    ]


def test_status_shows_the_fault(provider: SimulatedProvider) -> None:
    status = provider.get_status("redis-cache")
    assert status.workload == "redis-cache"
    assert {m.name: (m.value, m.above_threshold) for m in status.metrics} == {
        "memory": (97, True),
        "evictions": (1200, True),
    }
    payments = provider.get_status("payments-worker")
    assert payments.metrics == []
    assert "provider API key expired" in payments.logs[0]


def test_missing_values_are_unknown(provider: SimulatedProvider, own_database: Engine) -> None:
    with own_database.begin() as connection:
        connection.execute(
            update(Service).where(Service.name == "redis-cache").values(sample_status=None, sample_metrics={})
        )
    status = provider.get_status("redis-cache")
    assert status.health == "unknown"
    assert [(m.value, m.above_threshold) for m in status.metrics] == [(None, None), (None, None)]


def test_unknown_service(provider: SimulatedProvider) -> None:
    with pytest.raises(UnknownServiceError):
        provider.get_status("no-such-service")
    with pytest.raises(UnknownServiceError):
        provider.restart("no-such-service", uuid4(), recorder(uuid4(), []))


def test_restart_corrects_the_fault_and_the_symptom(provider: SimulatedProvider, own_database: Engine) -> None:
    approval_id = approved_restart(own_database, "redis-cache")
    assert not provider.restart_started("redis-cache", approval_id)

    calls: list[RestartOutcome] = []
    outcome = provider.restart("redis-cache", approval_id, recorder(approval_id, calls))

    assert outcome is not None and outcome.status == "succeeded"
    assert outcome.service_status.health == "healthy"
    assert not any(m.above_threshold for m in outcome.service_status.metrics)
    assert calls == [outcome]
    assert restart_status(own_database, approval_id) == "succeeded"
    assert provider.restart_started("redis-cache", approval_id)
    assert provider.get_status("redis-cache") == outcome.service_status
    assert provider.get_status("checkout-api").health == "healthy"
    assert provider.get_status("payments-worker").health == "down"


def test_restart_does_not_correct_an_expired_key(provider: SimulatedProvider, own_database: Engine) -> None:
    before = provider.get_status("payments-worker")
    approval_id = approved_restart(own_database, "payments-worker")
    outcome = provider.restart("payments-worker", approval_id, recorder(approval_id, []))
    assert outcome is not None and outcome.status == "succeeded"
    assert outcome.service_status == before


def test_no_restart_when_the_outcome_is_already_recorded(provider: SimulatedProvider, own_database: Engine) -> None:
    approval_id = approved_restart(own_database, "redis-cache")
    record = recorder(approval_id, [])
    assert provider.restart("redis-cache", approval_id, record) is not None
    with own_database.begin() as connection:
        connection.execute(update(Service).where(Service.name == "redis-cache").values(sample_status="down"))

    assert provider.restart("redis-cache", approval_id, record) is None
    assert provider.get_status("redis-cache").health == "down"


def test_no_restart_when_the_outcome_cannot_be_recorded(provider: SimulatedProvider, own_database: Engine) -> None:
    approval_id = approved_restart(own_database, "redis-cache")

    def broken(connection: Connection, outcome: RestartOutcome) -> bool:
        raise RuntimeError("the database stopped")

    with pytest.raises(RuntimeError):
        provider.restart("redis-cache", approval_id, broken)
    assert provider.get_status("redis-cache").health == "degraded"
    assert restart_status(own_database, approval_id) == "pending"
    assert not provider.restart_started("redis-cache", approval_id)


def test_sample_values_change_only_the_values_given() -> None:
    assert SampleValues.model_validate({"status": "healthy", "detail": None}).columns() == {
        "sample_status": "healthy",
        "sample_detail": None,
    }
    with pytest.raises(ValidationError):
        SampleValues.model_validate({"health": "healthy"})
    with pytest.raises(ValidationError):
        SampleValues.model_validate({"status": "fine"})


def test_factory_selects_the_simulated_provider() -> None:
    engine = create_engine("postgresql://localhost/none")
    assert isinstance(infrastructure_provider(Settings(infra_provider="simulated"), engine), SimulatedProvider)
    url = Settings(infra_provider="simulated", database_url="postgresql://localhost/none")
    assert isinstance(infrastructure_provider(url), SimulatedProvider)


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        (Settings(infra_provider="kubernetes"), "INFRA_PROVIDER=kubernetes"),
        (Settings(infra_provider="simulated", database_url=None), "DATABASE_URL"),
    ],
)
def test_factory_refuses_an_incomplete_configuration(settings: Settings, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        infrastructure_provider(settings)
