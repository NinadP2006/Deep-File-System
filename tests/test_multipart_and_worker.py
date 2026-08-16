import os

import boto3
import requests
from fastapi.testclient import TestClient

from app.repository import FileRepository
from app.storage import ObjectStore
from app.worker import process_message
from tests.conftest import BUCKET, REGION

PART_SIZE = 5 * 1024 * 1024


def test_large_file_uses_multipart(client: TestClient, owner_headers: dict[str, str]) -> None:
    size = 12 * 1024 * 1024  # above the 10MB test threshold
    upload = client.post(
        "/files/upload-url",
        json={"fileName": "big.bin", "sizeBytes": size},
        headers=owner_headers,
    ).json()

    assert upload["uploadType"] == "multipart"
    assert upload["multipartUploadId"]
    assert [part["partNumber"] for part in upload["parts"]] == [1, 2, 3]

    payloads = [b"a" * PART_SIZE, b"b" * PART_SIZE, b"c" * (size - 2 * PART_SIZE)]
    completed = []
    for part, data in zip(upload["parts"], payloads, strict=True):
        response = requests.put(part["url"], data=data)
        assert response.status_code == 200, response.text
        completed.append({"partNumber": part["partNumber"], "etag": response.headers["ETag"]})

    result = client.post(
        f"/files/{upload['fileId']}/complete",
        json={"parts": completed},
        headers=owner_headers,
    )
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "ACTIVE"
    assert result.json()["sizeBytes"] == size

    s3 = boto3.client("s3", region_name=REGION)
    assert s3.head_object(Bucket=BUCKET, Key=f"user-1/{upload['fileId']}")["ContentLength"] == size


def test_multipart_complete_requires_parts(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    upload = client.post(
        "/files/upload-url",
        json={"fileName": "big.bin", "sizeBytes": 12 * 1024 * 1024},
        headers=owner_headers,
    ).json()
    response = client.post(
        f"/files/{upload['fileId']}/complete", json={"parts": []}, headers=owner_headers
    )
    assert response.status_code == 400


def test_worker_removes_every_object_version(
    client: TestClient, owner_headers: dict[str, str], s3, sqs
) -> None:
    upload = client.post(
        "/files/upload-url",
        json={"fileName": "doc.txt", "sizeBytes": 5},
        headers=owner_headers,
    ).json()
    file_id = upload["fileId"]
    key = f"user-1/{file_id}"

    requests.put(upload["url"], data=b"v1")
    s3.put_object(Bucket=BUCKET, Key=key, Body=b"v2")  # second version
    client.post(f"/files/{file_id}/complete", json={}, headers=owner_headers)
    client.delete(f"/files/{file_id}", headers=owner_headers)

    message = sqs.receive_message(QueueUrl=os.environ["DELETE_QUEUE_URL"])["Messages"][0]
    process_message(message["Body"], FileRepository(), ObjectStore())

    assert "Versions" not in s3.list_object_versions(Bucket=BUCKET, Prefix=key)
    assert FileRepository().get(file_id) is None


def test_worker_skips_records_that_are_no_longer_deleted(
    client: TestClient, owner_headers: dict[str, str], s3, sqs
) -> None:
    upload = client.post(
        "/files/upload-url",
        json={"fileName": "doc.txt", "sizeBytes": 5},
        headers=owner_headers,
    ).json()
    file_id = upload["fileId"]
    requests.put(upload["url"], data=b"v1")
    client.post(f"/files/{file_id}/complete", json={}, headers=owner_headers)

    body = f'{{"fileId": "{file_id}", "s3Key": "user-1/{file_id}"}}'
    process_message(body, FileRepository(), ObjectStore())

    assert FileRepository().get(file_id) is not None
    assert s3.head_object(Bucket=BUCKET, Key=f"user-1/{file_id}")
