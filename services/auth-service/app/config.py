from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    private_key_path: str = "/app/keys/private.pem"
    public_key_path: str = "/app/keys/public.pem"
    jwt_kid: str = "auth-key-1"
    jwt_issuer: str = "footrealm-auth-service"
    frontend_origin: str = "http://localhost:5173"


settings = Settings()
