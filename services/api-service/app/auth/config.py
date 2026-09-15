from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTH_", extra="ignore")

    database_url: str
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    private_key_path: str = "/app/keys/private.pem"
    public_key_path: str = "/app/keys/public.pem"
    jwt_kid: str = "auth-key-1"
    jwt_issuer: str = "footrealm-auth-service"

    # MinIO — profile-picture storage (app/auth/routers/auth.py). Same
    # shared connection details every MinIO consumer uses (see
    # app/winprob/config.py), bypassing the AUTH_ prefix via validation_alias
    # since these are the same MINIO_* vars docker-compose.yml already
    # defines for minio-init.
    minio_endpoint: str = Field(default="minio:9000", validation_alias="MINIO_ENDPOINT")
    minio_root_user: str = Field(default="footrealm", validation_alias="MINIO_ROOT_USER")
    minio_root_password: str = Field(default="minio_dev_password", validation_alias="MINIO_ROOT_PASSWORD")
    minio_bucket_avatars: str = Field(default="avatars", validation_alias="MINIO_BUCKET_AVATARS")


settings = Settings()
