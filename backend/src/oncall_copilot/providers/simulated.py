"""The simulated implementation: sample values in the services table.

A restart applies the sample values of `sample_restart`. The service change and the outcome are in one transaction.
Thus, a restart row that is still `pending` shows that the restart did not occur.
"""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection, Engine, Row, select, update

from oncall_copilot.db.models import Restart, Service
from oncall_copilot.providers.base import (
    Health,
    InfrastructureProvider,
    Metric,
    RecordOutcome,
    RestartOutcome,
    ServiceStatus,
    UnknownServiceError,
)

SERVICES = Service.__table__


class SampleValues(BaseModel):
    """The new sample values of one service after a restart. A value that is not given does not change."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Health | None = None
    detail: str | None = None
    logs: list[str] | None = None
    metrics: dict[str, float | None] | None = None

    def columns(self) -> dict[str, Any]:
        values = self.model_dump(include=self.model_fields_set)
        return {f"sample_{name}": value for name, value in values.items()}


class SimulatedProvider(InfrastructureProvider):
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list_services(self) -> list[ServiceStatus]:
        with self._engine.connect() as connection:
            rows = connection.execute(select(SERVICES).order_by(SERVICES.c.name))
            return [_status(row) for row in rows]

    def get_status(self, service: str) -> ServiceStatus:
        with self._engine.connect() as connection:
            return _read_status(connection, service)

    def restart_started(self, service: str, approval_id: UUID) -> bool:
        # The restart and the `succeeded` status are in one transaction, and a simulated restart cannot fail
        with self._engine.connect() as connection:
            status = connection.scalar(select(Restart.status).where(Restart.approval_id == approval_id))
        return status == "succeeded"

    def restart(self, service: str, approval_id: UUID, record_outcome: RecordOutcome) -> RestartOutcome | None:
        with self._engine.connect() as connection:
            # The lock makes a second restart of the service wait until the first one has an outcome
            row = connection.execute(
                select(SERVICES.c.sample_restart).where(SERVICES.c.name == service).with_for_update()
            ).first()
            if row is None:
                raise UnknownServiceError(service)
            for name, values in (row.sample_restart or {}).items():
                columns = SampleValues.model_validate(values).columns()
                if columns:
                    connection.execute(update(SERVICES).where(SERVICES.c.name == name).values(columns))
            outcome = RestartOutcome(status="succeeded", detail=None, service_status=_read_status(connection, service))
            if not record_outcome(connection, outcome):
                # A different process recorded the outcome first, so this restart must not occur
                connection.rollback()
                return None
            connection.commit()
            return outcome


def _read_status(connection: Connection, service: str) -> ServiceStatus:
    row = connection.execute(select(SERVICES).where(SERVICES.c.name == service)).first()
    if row is None:
        raise UnknownServiceError(service)
    return _status(row)


def _status(row: Row[Any]) -> ServiceStatus:
    metrics = [
        Metric(
            name=metric["name"],
            unit=metric["unit"],
            threshold=metric["threshold"],
            value=row.sample_metrics.get(metric["name"]),
        )
        for metric in row.metrics
    ]
    return ServiceStatus(
        service=row.name,
        workload=row.workload,
        health=row.sample_status or "unknown",
        detail=row.sample_detail,
        metrics=metrics,
        logs=list(row.sample_logs),
    )
