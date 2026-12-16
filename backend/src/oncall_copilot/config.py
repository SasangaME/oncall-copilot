"""Settings from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    runbook_index_dir: Path = Path("data/runbook-index")


@lru_cache
def get_settings() -> Settings:
    return Settings()
