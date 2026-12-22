"""Select the infrastructure from the settings."""

from sqlalchemy import Engine, create_engine

from oncall_copilot.config import Settings, get_settings
from oncall_copilot.providers.base import InfrastructureProvider
from oncall_copilot.providers.simulated import SimulatedProvider


def infrastructure_provider(settings: Settings | None = None, engine: Engine | None = None) -> InfrastructureProvider:
    """Return the implementation that INFRA_PROVIDER selects.

    Call this function at startup. It raises an error if the configuration is not complete, so that the app does not
    stop during an incident.
    """
    settings = settings or get_settings()
    if settings.infra_provider == "kubernetes":
        raise ValueError("INFRA_PROVIDER=kubernetes is not available yet. Use INFRA_PROVIDER=simulated")
    if engine is None:
        if settings.database_url is None:
            raise ValueError("Set DATABASE_URL when INFRA_PROVIDER=simulated")
        engine = create_engine(settings.database_url.get_secret_value())
    return SimulatedProvider(engine)
