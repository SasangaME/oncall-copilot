"""The interface that the tools of the agent call. docs/design.md describes it in "Infrastructure monitoring".

The tools do not know which implementation the app uses. The INFRA_PROVIDER variable selects it.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection

Health = Literal["healthy", "degraded", "down", "unknown"]


class UnknownServiceError(LookupError):
    """The service is not in the catalog."""

    def __init__(self, service: str) -> None:
        super().__init__(f"{service} is not in the service catalog")
        self.service = service


class Metric(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    unit: str
    threshold: float  # a value above the threshold is a fault
    value: float | None  # None: the metric is not available

    @property
    def above_threshold(self) -> bool | None:
        return None if self.value is None else self.value > self.threshold


class ServiceStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    service: str
    workload: str  # the name of the Kubernetes Deployment
    health: Health
    detail: str | None  # the reason for the health, for example the crash reason
    metrics: list[Metric]
    logs: list[str]  # recent log lines, the most recent last


class RestartOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Literal["succeeded", "failed"]
    detail: str | None  # the reason for a failure
    service_status: ServiceStatus  # the status after the restart


RecordOutcome = Callable[[Connection, RestartOutcome], bool]
"""Records the outcome of a restart on the connection, in its transaction.

It returns False if it did not record the outcome, because the restart is no longer pending. The restart tool supplies
this function. It changes the restart row and adds the notification.
"""


class InfrastructureProvider(ABC):
    @abstractmethod
    def list_services(self) -> list[ServiceStatus]:
        """Return the status of each service in the catalog, in the order of the names."""

    @abstractmethod
    def get_status(self, service: str) -> ServiceStatus:
        """Return the current status of a service. Raise UnknownServiceError if it is not in the catalog."""

    @abstractmethod
    def restart_started(self, service: str, approval_id: UUID) -> bool:
        """Return True if the restart with this approval ID started.

        The restart tool asks this before it reads the status again after an approval. Without this check, the tool
        could find a service that is healthy because of the restart, and cancel a restart that occurred.
        """

    @abstractmethod
    def restart(self, service: str, approval_id: UUID, record_outcome: RecordOutcome) -> RestartOutcome | None:
        """Restart the service, wait for the result and record it with record_outcome.

        If the restart with this approval ID started before, do not start it again: wait for its result. Return the
        outcome, or None if record_outcome did not record it. In that case, the restart row has the outcome.
        """
