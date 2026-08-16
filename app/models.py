from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FileStatus(str, Enum):
    UPLOADING = "UPLOADING"
    ACTIVE = "ACTIVE"
    DELETED = "DELETED"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class FileRecord(BaseModel):
    """Row of the DynamoDB `Files` table (design doc §8)."""

    model_config = ConfigDict(use_enum_values=True)

    fileId: str
    ownerId: str
    fileName: str
    s3Bucket: str
    s3Key: str
    sizeBytes: int
    contentType: str
    checksum: str | None = None
    status: str = FileStatus.UPLOADING.value
    tags: dict[str, str] = Field(default_factory=dict)
    description: str | None = None
    multipartUploadId: str | None = None
    createdAt: str = Field(default_factory=utc_now_iso)
    updatedAt: str = Field(default_factory=utc_now_iso)
    deletedAt: str | None = None

    def to_item(self) -> dict[str, Any]:
        return {k: v for k, v in self.model_dump().items() if v is not None}


class UploadUrlRequest(BaseModel):
    fileName: str = Field(min_length=1, max_length=255)
    sizeBytes: int = Field(ge=0)
    contentType: str = "application/octet-stream"
    checksum: str | None = Field(default=None, description="Client-computed SHA-256, base64 or hex")
    tags: dict[str, str] = Field(default_factory=dict)
    description: str | None = None

    @field_validator("fileName")
    @classmethod
    def reject_path_separators(cls, value: str) -> str:
        if "/" in value or "\\" in value or value in {".", ".."}:
            raise ValueError("fileName must not contain path separators")
        return value


class PartUploadUrl(BaseModel):
    partNumber: int
    url: str


class UploadUrlResponse(BaseModel):
    fileId: str
    uploadType: str
    url: str | None = None
    fields: dict[str, str] | None = None
    multipartUploadId: str | None = None
    parts: list[PartUploadUrl] | None = None
    partSizeBytes: int | None = None
    expiresInSeconds: int


class CompletedPart(BaseModel):
    partNumber: int = Field(ge=1, le=10000)
    etag: str


class CompleteUploadRequest(BaseModel):
    parts: list[CompletedPart] = Field(default_factory=list)


class UpdateFileRequest(BaseModel):
    fileName: str | None = Field(default=None, min_length=1, max_length=255)
    tags: dict[str, str] | None = None
    description: str | None = None

    @field_validator("fileName")
    @classmethod
    def reject_path_separators(cls, value: str | None) -> str | None:
        if value is not None and ("/" in value or "\\" in value or value in {".", ".."}):
            raise ValueError("fileName must not contain path separators")
        return value


class FileMetadata(BaseModel):
    fileId: str
    ownerId: str
    fileName: str
    sizeBytes: int
    contentType: str
    checksum: str | None
    status: str
    tags: dict[str, str]
    description: str | None
    createdAt: str
    updatedAt: str

    @classmethod
    def from_record(cls, record: FileRecord) -> "FileMetadata":
        return cls(**record.model_dump(include=set(cls.model_fields)))


class FileWithDownload(FileMetadata):
    downloadUrl: str
    downloadUrlExpiresInSeconds: int


class FileListResponse(BaseModel):
    items: list[FileMetadata]
    nextCursor: str | None = None
