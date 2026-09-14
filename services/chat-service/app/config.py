from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    mongo_url: str
    redis_url: str
    frontend_origin: str = "http://localhost:5173"
    consumer_group: str = "chat-service-group"
    consumer_name: str = "chat-service-1"


settings = Settings()
