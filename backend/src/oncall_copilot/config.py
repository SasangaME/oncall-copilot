"""Settings from environment variables and the .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Docker Compose gives the variables to the container. The files are for commands that you run from backend/ or
    # from the root of the repository. Environment variables have priority over the files.
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), env_ignore_empty=True, extra="ignore")

    llm_provider: Literal["claude-code", "anthropic"] = "claude-code"
    llm_model: str = "claude-haiku-5-5"
    anthropic_api_key: SecretStr | None = None
    claude_code_oauth_token: SecretStr | None = None
    runbook_index_dir: Path = Path("data/runbook-index")
    database_url: SecretStr | None = None  # secret, because it contains the password
    infra_provider: Literal["simulated", "kubernetes"] = "simulated"


@lru_cache
def get_settings() -> Settings:
    return Settings()
