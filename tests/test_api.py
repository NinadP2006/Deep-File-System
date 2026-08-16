import os

import pytest
import requests
from fastapi.testclient import TestClient

from tests.conftest import BUCKET


def _request_upload(client: TestClient, headers: dict[str, str], **overrides) -> dict:
    payload = {
        "fileName": "report.pdf",
        "sizeBytes": 11,
        "contentType": "application/pdf",
    }
    payload.update(overrides)
    response = client.post("/files/upload-url", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _upload_bytes(url: str, content: bytes, content_type: str) -> None:
    response = requests.put(url, data=content, headers={"Content-Type": content_type})
    assert response.status_code == 200, response.text


def _create_active_file(client: TestClient, headers: dict[str, str], **overrides) -> str:
    upload = _request_upload(client, headers, **overrides)
    _upload_bytes(upload["url"], b"hello world", "application/pdf")
    response = client.post(f"/files/{upload['fileId']}/complete", json={}, headers=headers)
    assert response.status_code == 200, response.text
    return str(upload["fileId"])


def test_health_needs_no_auth(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_requests_without_token_are_rejected(client: TestClient) -> None:
    response = client.get("/files")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_upload_url_creates_uploading_record(
    client: TestClient, owner_headers: dict[str, str], s3
) -> None:
    upload = _request_upload(client, owner_headers)
    assert upload["uploadType"] == "single"

    # Nothing is downloadable until the upload is confirmed.
    pending = client.get(f"/files/{upload['fileId']}", headers=owner_headers)
    assert pending.status_code == 409
    assert pending.json()["error"]["code"] == "upload_incomplete"
    assert client.get("/files", headers=owner_headers).json()["items"] == []


def test_complete_requires_the_object_to_exist(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    upload = _request_upload(client, owner_headers)
    response = client.post(f"/files/{upload['fileId']}/complete", json={}, headers=owner_headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "upload_incomplete"


def test_upload_download_roundtrip(client: TestClient, owner_headers: dict[str, str]) -> None:
    file_id = _create_active_file(client, owner_headers)

    response = client.get(f"/files/{file_id}", headers=owner_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ACTIVE"
    assert body["sizeBytes"] == 11
    assert requests.get(body["downloadUrl"]).content == b"hello world"


def test_file_bytes_never_touch_local_disk(
    client: TestClient, owner_headers: dict[str, str], tmp_path
) -> None:
    before = set(os.listdir("/tmp"))
    file_id = _create_active_file(client, owner_headers)
    assert client.get(f"/files/{file_id}", headers=owner_headers).status_code == 200
    assert set(os.listdir("/tmp")) == before


def test_listing_is_owner_scoped_and_paginated(
    client: TestClient, owner_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    for index in range(3):
        _create_active_file(client, owner_headers, fileName=f"file-{index}.pdf")
    _create_active_file(client, other_headers, fileName="not-mine.pdf")

    page = client.get("/files?limit=2", headers=owner_headers).json()
    assert len(page["items"]) == 2
    assert page["nextCursor"]

    second = client.get(f"/files?limit=2&cursor={page['nextCursor']}", headers=owner_headers).json()
    seen = {item["fileName"] for item in page["items"] + second["items"]}
    assert seen == {"file-0.pdf", "file-1.pdf", "file-2.pdf"}

    others = client.get("/files", headers=other_headers).json()
    assert [item["fileName"] for item in others["items"]] == ["not-mine.pdf"]


def test_malformed_cursor_is_a_client_error(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    response = client.get("/files?cursor=not-base64", headers=owner_headers)
    assert response.status_code == 400


def test_rename_does_not_touch_the_s3_object(
    client: TestClient, owner_headers: dict[str, str], s3
) -> None:
    file_id = _create_active_file(client, owner_headers)
    key = f"user-1/{file_id}"
    original = s3.head_object(Bucket=BUCKET, Key=key)

    response = client.patch(
        f"/files/{file_id}",
        json={"fileName": "renamed.pdf", "tags": {"project": "atlas"}},
        headers=owner_headers,
    )
    assert response.status_code == 200
    assert response.json()["fileName"] == "renamed.pdf"
    assert response.json()["tags"] == {"project": "atlas"}
    assert s3.head_object(Bucket=BUCKET, Key=key)["ETag"] == original["ETag"]


def test_patch_requires_a_field(client: TestClient, owner_headers: dict[str, str]) -> None:
    file_id = _create_active_file(client, owner_headers)
    assert client.patch(f"/files/{file_id}", json={}, headers=owner_headers).status_code == 400


@pytest.mark.parametrize("bad_name", ["../escape.pdf", "nested/file.pdf"])
def test_file_names_cannot_contain_path_separators(
    client: TestClient, owner_headers: dict[str, str], bad_name: str
) -> None:
    response = client.post(
        "/files/upload-url",
        json={"fileName": bad_name, "sizeBytes": 1},
        headers=owner_headers,
    )
    assert response.status_code == 422


def test_other_users_cannot_read_or_mutate(
    client: TestClient, owner_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    file_id = _create_active_file(client, owner_headers)
    for call in (
        lambda: client.get(f"/files/{file_id}", headers=other_headers),
        lambda: client.patch(f"/files/{file_id}", json={"fileName": "x"}, headers=other_headers),
        lambda: client.delete(f"/files/{file_id}", headers=other_headers),
    ):
        assert call().status_code == 403


def test_delete_is_soft_then_queued(
    client: TestClient, owner_headers: dict[str, str], s3, sqs
) -> None:
    file_id = _create_active_file(client, owner_headers)

    assert client.delete(f"/files/{file_id}", headers=owner_headers).status_code == 204
    assert client.get(f"/files/{file_id}", headers=owner_headers).status_code == 404
    assert client.get("/files", headers=owner_headers).json()["items"] == []

    # Object still exists until the async worker runs (FR-11/FR-12).
    assert s3.head_object(Bucket=BUCKET, Key=f"user-1/{file_id}")["ContentLength"] == 11

    messages = sqs.receive_message(QueueUrl=os.environ["DELETE_QUEUE_URL"], MaxNumberOfMessages=10)[
        "Messages"
    ]
    assert [m for m in messages if file_id in m["Body"]]


def test_delete_is_idempotent(client: TestClient, owner_headers: dict[str, str]) -> None:
    file_id = _create_active_file(client, owner_headers)
    assert client.delete(f"/files/{file_id}", headers=owner_headers).status_code == 204
    assert client.delete(f"/files/{file_id}", headers=owner_headers).status_code == 204


def test_unknown_file_is_404(client: TestClient, owner_headers: dict[str, str]) -> None:
    assert client.get("/files/does-not-exist", headers=owner_headers).status_code == 404
