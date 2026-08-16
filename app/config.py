from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    aws_region: str = "us-east-1"
    s3_bucket: str = "dfs-files-dev"
    dynamodb_table: str = "Files"
    dynamodb_owner_index: str = "ownerId-createdAt-index"
    delete_queue_url: str = ""

    presigned_url_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    multipart_threshold_bytes: int = 100 * 1024 * 1024
    multipart_part_size_bytes: int = 100 * 1024 * 1024
    max_object_size_bytes: int = 5 * 1024**4

    jwt_secret: str = "dev-only-insecure-secret"
    jwt_algorithm: str = "HS256"
    jwt_audience: str | None = None

    max_page_size: int = 100
    default_page_size: int = 25


@lru_cache
def get_settings() -> Settings:
    return Settings()
