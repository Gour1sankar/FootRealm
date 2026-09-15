from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INGESTION_", extra="ignore")

    database_url: str

    # CLAUDE.md §9 "Local dev without a live feed" — "mock" (default) needs
    # zero external dependencies; "football_data" polls football-data.org
    # for real live matches (app/ingestion/providers/football_data_provider.py).
    provider: str = "mock"
    football_data_api_key: str = ""
    football_data_competition: str = "all"
    football_data_poll_interval_seconds: int = 30


settings = Settings()
