from typing import TYPE_CHECKING

from botocore.exceptions import ClientError

from app.aws import s3_client
from app.config import get_settings
from app.models import CompletedPart

if TYPE_CHECKING:
    from mypy_boto3_s3.type_defs import ObjectIdentifierTypeDef


class ObjectStore:
    """Thin S3 wrapper. The API only ever hands out presigned URLs — file bytes never
    pass through the application tier (FR-1, FR-6)."""

    def presigned_put(self, key: str, content_type: str) -> str:
        settings = get_settings()
        return s3_client().generate_presigned_url(
            "put_object",
            Params={
                "Bucket": settings.s3_bucket,
                "Key": key,
                "ContentType": content_type,
            },
            ExpiresIn=settings.presigned_url_ttl_seconds,
        )

    def presigned_get(self, key: str, file_name: str) -> str:
        settings = get_settings()
        return s3_client().generate_presigned_url(
            "get_object",
            Params={
                "Bucket": settings.s3_bucket,
                "Key": key,
                "ResponseContentDisposition": f'attachment; filename="{file_name}"',
            },
            ExpiresIn=settings.presigned_url_ttl_seconds,
        )

    def create_multipart_upload(self, key: str, content_type: str) -> str:
        settings = get_settings()
        response = s3_client().create_multipart_upload(
            Bucket=settings.s3_bucket,
            Key=key,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )
        return str(response["UploadId"])

    def presigned_part_urls(self, key: str, upload_id: str, part_count: int) -> list[str]:
        settings = get_settings()
        return [
            s3_client().generate_presigned_url(
                "upload_part",
                Params={
                    "Bucket": settings.s3_bucket,
                    "Key": key,
                    "UploadId": upload_id,
                    "PartNumber": part_number,
                },
                ExpiresIn=settings.presigned_url_ttl_seconds,
            )
            for part_number in range(1, part_count + 1)
        ]

    def complete_multipart_upload(
        self, key: str, upload_id: str, parts: list[CompletedPart]
    ) -> None:
        s3_client().complete_multipart_upload(
            Bucket=get_settings().s3_bucket,
            Key=key,
            UploadId=upload_id,
            MultipartUpload={
                "Parts": [
                    {"PartNumber": part.partNumber, "ETag": part.etag}
                    for part in sorted(parts, key=lambda p: p.partNumber)
                ]
            },
        )

    def abort_multipart_upload(self, key: str, upload_id: str) -> None:
        try:
            s3_client().abort_multipart_upload(
                Bucket=get_settings().s3_bucket, Key=key, UploadId=upload_id
            )
        except ClientError:
            pass

    def head(self, key: str) -> dict | None:
        try:
            return dict(s3_client().head_object(Bucket=get_settings().s3_bucket, Key=key))
        except ClientError as exc:
            if exc.response["Error"]["Code"] in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise

    def delete_all_versions(self, key: str) -> int:
        """Bucket versioning is on, so a plain delete only writes a marker. The async
        cleanup worker must remove every version to actually free storage."""
        settings = get_settings()
        client = s3_client()
        deleted = 0
        paginator = client.get_paginator("list_object_versions")
        for page in paginator.paginate(Bucket=settings.s3_bucket, Prefix=key):
            targets: list[ObjectIdentifierTypeDef] = [
                {"Key": version["Key"], "VersionId": version["VersionId"]}
                for version in page.get("Versions", []) + page.get("DeleteMarkers", [])
                if version["Key"] == key
            ]
            if targets:
                client.delete_objects(Bucket=settings.s3_bucket, Delete={"Objects": targets})
                deleted += len(targets)
        return deleted
