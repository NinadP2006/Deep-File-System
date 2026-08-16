from functools import lru_cache
from typing import TYPE_CHECKING, Any

import boto3
from botocore.config import Config

from app.config import get_settings

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client
    from mypy_boto3_sqs.client import SQSClient

_BOTO_CONFIG = Config(
    signature_version="s3v4",
    retries={"max_attempts": 5, "mode": "standard"},
)


@lru_cache
def s3_client() -> "S3Client":
    return boto3.client("s3", region_name=get_settings().aws_region, config=_BOTO_CONFIG)


@lru_cache
def dynamodb_table() -> Any:
    settings = get_settings()
    resource = boto3.resource("dynamodb", region_name=settings.aws_region)
    return resource.Table(settings.dynamodb_table)


@lru_cache
def sqs_client() -> "SQSClient":
    return boto3.client("sqs", region_name=get_settings().aws_region)


def reset_clients() -> None:
    """Drop cached clients; used by tests that swap AWS credentials or endpoints."""
    s3_client.cache_clear()
    dynamodb_table.cache_clear()
    sqs_client.cache_clear()
