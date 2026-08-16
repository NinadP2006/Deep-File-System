import json
import math
import uuid

from app.aws import sqs_client
from app.config import get_settings
from app.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UploadIncompleteError,
    ValidationError,
)
from app.models import (
    CompleteUploadRequest,
    FileListResponse,
    FileMetadata,
    FileRecord,
    FileStatus,
    FileWithDownload,
    PartUploadUrl,
    UpdateFileRequest,
    UploadUrlRequest,
    UploadUrlResponse,
)
from app.repository import ConditionFailed, FileRepository
from app.storage import ObjectStore

SINGLE_PART = "single"
MULTIPART = "multipart"


class FileService:
    def __init__(self, repository: FileRepository, store: ObjectStore) -> None:
        self.repository = repository
        self.store = store

    def create_upload(self, owner_id: str, request: UploadUrlRequest) -> UploadUrlResponse:
        settings = get_settings()
        if request.sizeBytes > settings.max_object_size_bytes:
            raise ValidationError("sizeBytes exceeds the 5TB S3 object limit")

        file_id = str(uuid.uuid4())
        key = f"{owner_id}/{file_id}"
        record = FileRecord(
            fileId=file_id,
            ownerId=owner_id,
            fileName=request.fileName,
            s3Bucket=settings.s3_bucket,
            s3Key=key,
            sizeBytes=request.sizeBytes,
            contentType=request.contentType,
            checksum=request.checksum,
            tags=request.tags,
            description=request.description,
        )

        # Metadata is written before the URL is issued (FR-2) so an abandoned upload is
        # always visible for reconciliation instead of becoming an orphan object.
        if request.sizeBytes >= settings.multipart_threshold_bytes:
            upload_id = self.store.create_multipart_upload(key, request.contentType)
            record.multipartUploadId = upload_id
            self.repository.put_new(record)
            part_count = max(1, math.ceil(request.sizeBytes / settings.multipart_part_size_bytes))
            urls = self.store.presigned_part_urls(key, upload_id, part_count)
            return UploadUrlResponse(
                fileId=file_id,
                uploadType=MULTIPART,
                multipartUploadId=upload_id,
                parts=[
                    PartUploadUrl(partNumber=index + 1, url=url) for index, url in enumerate(urls)
                ],
                partSizeBytes=settings.multipart_part_size_bytes,
                expiresInSeconds=settings.presigned_url_ttl_seconds,
            )

        self.repository.put_new(record)
        return UploadUrlResponse(
            fileId=file_id,
            uploadType=SINGLE_PART,
            url=self.store.presigned_put(key, request.contentType),
            expiresInSeconds=settings.presigned_url_ttl_seconds,
        )

    def complete_upload(
        self, owner_id: str, file_id: str, request: CompleteUploadRequest
    ) -> FileMetadata:
        record = self._owned_record(owner_id, file_id)
        if record.status == FileStatus.DELETED.value:
            raise ConflictError("File has been deleted")

        if record.multipartUploadId:
            if not request.parts:
                raise ValidationError("parts is required to complete a multipart upload")
            self.store.complete_multipart_upload(
                record.s3Key, record.multipartUploadId, request.parts
            )

        head = self.store.head(record.s3Key)
        if head is None:
            raise UploadIncompleteError("No object found in S3 for this file")

        actual_size = int(head["ContentLength"])
        s3_checksum = head.get("ChecksumSHA256")
        if record.checksum and s3_checksum and s3_checksum != record.checksum:
            raise ValidationError("Checksum mismatch between client and S3")

        updated = self.repository.mark_active(
            file_id=file_id,
            owner_id=owner_id,
            size_bytes=actual_size,
            checksum=s3_checksum or record.checksum,
        )
        return FileMetadata.from_record(updated)

    def get_with_download_url(self, owner_id: str, file_id: str) -> FileWithDownload:
        record = self._owned_record(owner_id, file_id)
        if record.status != FileStatus.ACTIVE.value:
            if record.status == FileStatus.DELETED.value:
                raise NotFoundError("File not found")
            raise UploadIncompleteError("File upload has not been completed")

        settings = get_settings()
        return FileWithDownload(
            **FileMetadata.from_record(record).model_dump(),
            downloadUrl=self.store.presigned_get(record.s3Key, record.fileName),
            downloadUrlExpiresInSeconds=settings.presigned_url_ttl_seconds,
        )

    def list_files(self, owner_id: str, limit: int, cursor: str | None) -> FileListResponse:
        try:
            records, next_cursor = self.repository.list_by_owner(owner_id, limit, cursor)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        return FileListResponse(
            items=[FileMetadata.from_record(record) for record in records],
            nextCursor=next_cursor,
        )

    def update_metadata(
        self, owner_id: str, file_id: str, request: UpdateFileRequest
    ) -> FileMetadata:
        if request.fileName is None and request.tags is None and request.description is None:
            raise ValidationError("At least one field must be provided")

        self._owned_record(owner_id, file_id)
        try:
            updated = self.repository.update_metadata(
                file_id=file_id,
                owner_id=owner_id,
                file_name=request.fileName,
                tags=request.tags,
                description=request.description,
            )
        except ConditionFailed as exc:
            raise ConflictError("File is not in ACTIVE state") from exc
        return FileMetadata.from_record(updated)

    def delete(self, owner_id: str, file_id: str) -> None:
        record = self._owned_record(owner_id, file_id)
        if record.status == FileStatus.DELETED.value:
            return

        try:
            self.repository.soft_delete(file_id, owner_id)
        except ConditionFailed:
            return

        if record.multipartUploadId:
            self.store.abort_multipart_upload(record.s3Key, record.multipartUploadId)
        self._enqueue_hard_delete(record)

    def _enqueue_hard_delete(self, record: FileRecord) -> None:
        queue_url = get_settings().delete_queue_url
        if not queue_url:
            return
        sqs_client().send_message(
            QueueUrl=queue_url,
            MessageBody=json.dumps(
                {
                    "fileId": record.fileId,
                    "ownerId": record.ownerId,
                    "s3Bucket": record.s3Bucket,
                    "s3Key": record.s3Key,
                }
            ),
        )

    def _owned_record(self, owner_id: str, file_id: str) -> FileRecord:
        record = self.repository.get(file_id)
        if record is None:
            raise NotFoundError("File not found")
        if record.ownerId != owner_id:
            # Deliberately distinct from 404 only after ownership is known; the record
            # exists but belongs to somebody else.
            raise ForbiddenError("You do not have access to this file")
        return record
