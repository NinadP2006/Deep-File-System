import base64
import json
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from app.aws import dynamodb_table
from app.config import get_settings
from app.models import FileRecord, FileStatus, utc_now_iso


class ConditionFailed(Exception):
    """Raised when a conditional DynamoDB write is rejected."""


def _encode_cursor(key: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(key, default=str).encode()).decode()


def _decode_cursor(cursor: str) -> dict[str, Any]:
    try:
        return json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
    except Exception as exc:  # noqa: BLE001 - any malformed cursor is a client error
        raise ValueError("Malformed cursor") from exc


class FileRepository:
    """All metadata access. Every mutation is conditional so that concurrent, stateless
    app servers can never clobber each other's writes."""

    def put_new(self, record: FileRecord) -> None:
        dynamodb_table().put_item(
            Item=record.to_item(),
            ConditionExpression=Attr("fileId").not_exists(),
        )

    def get(self, file_id: str) -> FileRecord | None:
        response = dynamodb_table().get_item(Key={"fileId": file_id})
        item = response.get("Item")
        return FileRecord(**item) if item else None

    def mark_active(
        self, file_id: str, owner_id: str, size_bytes: int, checksum: str | None
    ) -> FileRecord:
        expression = (
            "SET #status = :active, sizeBytes = :size, updatedAt = :now REMOVE multipartUploadId"
        )
        values: dict[str, Any] = {
            ":active": FileStatus.ACTIVE.value,
            ":uploading": FileStatus.UPLOADING.value,
            ":size": size_bytes,
            ":now": utc_now_iso(),
            ":owner": owner_id,
        }
        if checksum is not None:
            expression = expression.replace("SET ", "SET checksum = :checksum, ", 1)
            values[":checksum"] = checksum

        return self._conditional_update(
            file_id=file_id,
            update_expression=expression,
            condition="#status IN (:uploading, :active) AND ownerId = :owner",
            names={"#status": "status"},
            values=values,
        )

    def update_metadata(
        self,
        file_id: str,
        owner_id: str,
        file_name: str | None,
        tags: dict[str, str] | None,
        description: str | None,
    ) -> FileRecord:
        sets = ["updatedAt = :now"]
        values: dict[str, Any] = {
            ":now": utc_now_iso(),
            ":owner": owner_id,
            ":active": FileStatus.ACTIVE.value,
        }
        names = {"#status": "status"}

        if file_name is not None:
            sets.append("fileName = :fileName")
            values[":fileName"] = file_name
        if tags is not None:
            sets.append("tags = :tags")
            values[":tags"] = tags
        if description is not None:
            sets.append("description = :description")
            values[":description"] = description

        return self._conditional_update(
            file_id=file_id,
            update_expression="SET " + ", ".join(sets),
            condition="#status = :active AND ownerId = :owner",
            names=names,
            values=values,
        )

    def soft_delete(self, file_id: str, owner_id: str) -> FileRecord:
        now = utc_now_iso()
        return self._conditional_update(
            file_id=file_id,
            update_expression="SET #status = :deleted, deletedAt = :now, updatedAt = :now",
            condition="#status <> :deleted AND ownerId = :owner",
            names={"#status": "status"},
            values={
                ":deleted": FileStatus.DELETED.value,
                ":now": now,
                ":owner": owner_id,
            },
        )

    def hard_delete(self, file_id: str) -> None:
        dynamodb_table().delete_item(Key={"fileId": file_id})

    def list_by_owner(
        self, owner_id: str, limit: int, cursor: str | None
    ) -> tuple[list[FileRecord], str | None]:
        settings = get_settings()
        kwargs: dict[str, Any] = {
            "IndexName": settings.dynamodb_owner_index,
            "KeyConditionExpression": Key("ownerId").eq(owner_id),
            "FilterExpression": Attr("status").eq(FileStatus.ACTIVE.value),
            "ScanIndexForward": False,
            "Limit": limit,
        }
        if cursor:
            kwargs["ExclusiveStartKey"] = _decode_cursor(cursor)

        response = dynamodb_table().query(**kwargs)
        records = [FileRecord(**item) for item in response.get("Items", [])]
        last_key = response.get("LastEvaluatedKey")
        return records, _encode_cursor(last_key) if last_key else None

    def _conditional_update(
        self,
        file_id: str,
        update_expression: str,
        condition: str,
        names: dict[str, str],
        values: dict[str, Any],
    ) -> FileRecord:
        try:
            response = dynamodb_table().update_item(
                Key={"fileId": file_id},
                UpdateExpression=update_expression,
                ConditionExpression=condition,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ConditionFailed(file_id) from exc
            raise
        return FileRecord(**response["Attributes"])
