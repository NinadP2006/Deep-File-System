import os
from collections.abc import Iterator

import boto3
import jwt
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

REGION = "us-east-1"
BUCKET = "test-files-bucket"
TABLE = "TestFiles"
INDEX = "ownerId-createdAt-index"


@pytest.fixture(autouse=True)
def aws_environment() -> Iterator[None]:
    os.environ.update(
        {
            "AWS_ACCESS_KEY_ID": "testing",
            "AWS_SECRET_ACCESS_KEY": "testing",
            "AWS_SESSION_TOKEN": "testing",
            "AWS_DEFAULT_REGION": REGION,
            "AWS_REGION": REGION,
            "S3_BUCKET": BUCKET,
            "DYNAMODB_TABLE": TABLE,
            "DYNAMODB_OWNER_INDEX": INDEX,
            "JWT_SECRET": "test-secret",
            "MULTIPART_THRESHOLD_BYTES": str(10 * 1024 * 1024),
            "MULTIPART_PART_SIZE_BYTES": str(5 * 1024 * 1024),
        }
    )

    from app.aws import reset_clients
    from app.config import get_settings

    get_settings.cache_clear()
    reset_clients()

    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(Bucket=BUCKET)
        s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})

        dynamodb = boto3.client("dynamodb", region_name=REGION)
        dynamodb.create_table(
            TableName=TABLE,
            KeySchema=[{"AttributeName": "fileId", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "fileId", "AttributeType": "S"},
                {"AttributeName": "ownerId", "AttributeType": "S"},
                {"AttributeName": "createdAt", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
            GlobalSecondaryIndexes=[
                {
                    "IndexName": INDEX,
                    "KeySchema": [
                        {"AttributeName": "ownerId", "KeyType": "HASH"},
                        {"AttributeName": "createdAt", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        )

        sqs = boto3.client("sqs", region_name=REGION)
        queue_url = sqs.create_queue(QueueName="delete-queue")["QueueUrl"]
        os.environ["DELETE_QUEUE_URL"] = queue_url
        get_settings.cache_clear()
        reset_clients()

        yield

    get_settings.cache_clear()
    reset_clients()


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def auth_header(user_id: str = "user-1") -> dict[str, str]:
    token = jwt.encode({"sub": user_id}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def owner_headers() -> dict[str, str]:
    return auth_header("user-1")


@pytest.fixture
def other_headers() -> dict[str, str]:
    return auth_header("user-2")


@pytest.fixture
def s3():  # type: ignore[no-untyped-def]
    return boto3.client("s3", region_name=REGION)


@pytest.fixture
def sqs():  # type: ignore[no-untyped-def]
    return boto3.client("sqs", region_name=REGION)
