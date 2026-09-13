from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    redis_url: str
    frontend_origin: str = "http://localhost:5173"
    consumer_group: str = "winprob-service-group"
    consumer_name: str = "winprob-service-1"
    winprob_cache_ttl_seconds: int = 3600
    active_model_version: str = "baseline-heuristic-v1"


settings = Settings()
