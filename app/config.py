from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from environment variables, see .env.example."""

    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    ingest_token: str = Field(min_length=16)
    retention_days: int = Field(default=90, ge=1)
    softbox_socket: str = "/run/softbox/softbox.sock"
    app_version: str = "dev"


@lru_cache
def get_settings() -> Settings:
    return Settings()
