from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str
    github_token: str = ""
    log_level: str = "INFO"
    scrape_on_startup: bool = False
    signal_lookback_days: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()
