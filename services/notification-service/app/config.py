from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    redis_url: str
    frontend_origin: str = "http://localhost:5173"
    match_consumer_group: str = "notification-service-match-group"
    consumer_name: str = "notification-service-1"
    kickoff_reminder_minutes: int = 15


settings = Settings()
