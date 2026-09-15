from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WINPROB_", extra="ignore")

    database_url: str
    consumer_group: str = "winprob-service-group"
    consumer_name: str = "winprob-service-1"
    winprob_cache_ttl_seconds: int = 3600

    # MinIO — real trained model artifact (app/winprob/model_loader.py).
    # An explicit `validation_alias` bypasses the class-level WINPROB_
    # prefix for just these fields, since they're the same shared MinIO
    # connection details every artifact consumer/producer uses
    # (training/winprob/train.py included) — the same MINIO_* vars
    # docker-compose.yml already defines for minio-init.
    minio_endpoint: str = Field(default="minio:9000", validation_alias="MINIO_ENDPOINT")
    minio_root_user: str = Field(default="footrealm", validation_alias="MINIO_ROOT_USER")
    minio_root_password: str = Field(default="minio_dev_password", validation_alias="MINIO_ROOT_PASSWORD")
    minio_bucket_models: str = Field(default="winprob-models", validation_alias="MINIO_BUCKET_MODELS")


settings = Settings()
