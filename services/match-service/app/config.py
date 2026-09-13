from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    redis_url: str
    frontend_origin: str = "http://localhost:5173"
    consumer_group: str = "match-service-group"
    consumer_name: str = "match-service-1"
    match_state_cache_ttl_seconds: int = 3600


settings = Settings()
