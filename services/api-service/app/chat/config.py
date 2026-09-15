from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CHAT_", extra="ignore")

    mongo_url: str
    consumer_group: str = "chat-service-group"
    consumer_name: str = "chat-service-1"


settings = Settings()
