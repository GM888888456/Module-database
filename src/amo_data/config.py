from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AMO_DATA_", env_file=".env", extra="ignore")

    env: str = "development"
    host: str = "0.0.0.0"
    port: int = 8090
    database_url: str = "postgresql://amo_data_runtime:change-me@localhost:5432/amo_data"
    migration_database_url: str | None = None
    auth_mode: str = "token"
    log_level: str = "INFO"
    retrieval_default_limit: int = 12
    retrieval_max_limit: int = 50
    job_lease_seconds: int = 90
    job_poll_seconds: float = 1.0
    scheduler_poll_seconds: float = 1.0


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
