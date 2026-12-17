"""Settings from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_ignore_empty=True)

    llm_provider: Literal["claude-code", "anthropic"] = "claude-code"
    llm_model: str = "claude-haiku-5-5"
    anthropic_api_key: SecretStr | None = None
    claude_code_oauth_token: SecretStr | None = None
    runbook_index_dir: Path = Path("data/runbook-index")


@lru_cache
def get_settings() -> Settings:
    return Settings()
